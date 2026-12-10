"""Adapter SFTP (M5) — paramiko opsional, tidak wajib untuk CLI inti.

Batas keras:
- paramiko tidak terpasang -> ``SftpUnavailable`` (satu pesan jelas, bukan
  traceback); CLI inti M1–M4 tetap berjalan tanpa dependensi ini.
- Resume lewat ``.part``: offset lokal dipakai sebagai titik mulai remote,
  selesai -> atomic rename, ukuran diverifikasi terhadap ``st_size``.
- Host key diverifikasi terhadap ``known_hosts`` sistem. Menerima host baru
  hanya bila ``USD_SFTP_TRUST_NEW=1`` di-set eksplisit (opt-in).
- Username/password dari URL tidak pernah ditulis ke metadata, log, atau
  queue; hanya host+path yang dilaporkan.

Pemanggil bisa menyuntikkan ``client_factory`` (uji tanpa jaringan):
factory menerima ``(info, timeout)`` dan mengembalikan ``(sftp, closer)``.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlsplit

__all__ = [
    "SftpError", "SftpUnavailable", "SftpCancelled", "SftpResult",
    "parse_sftp_url", "download_sftp", "CHUNK",
]

CHUNK = 64 * 1024


class SftpError(Exception):
    """Gagal SFTP (path remote hilang, koneksi putus, ukuran tak cocok)."""


class SftpUnavailable(SftpError):
    """paramiko tidak terpasang di mesin ini."""


class SftpCancelled(SftpError):
    """Dibatalkan pemanggil; ``.part`` dipertahankan untuk resume."""


@dataclass
class SftpResult:
    path: Path
    total_bytes: int
    resumed: bool = False
    note: str = ""


def parse_sftp_url(url: str) -> dict:
    """Pecah ``sftp://user:pass@host:port/path`` tanpa membocorkan kredensial."""
    parts = urlsplit((url or "").strip())
    if parts.scheme.lower() != "sftp":
        raise SftpError(f"bukan URL sftp: {parts.scheme!r}")
    host = parts.hostname
    if not host:
        raise SftpError("host SFTP kosong")
    path = unquote(parts.path or "")
    if not path or path.endswith("/"):
        raise SftpError("URL SFTP harus menunjuk satu berkas, bukan folder")
    return {
        "host": host,
        "port": parts.port or 22,
        "username": unquote(parts.username) if parts.username else None,
        "password": unquote(parts.password) if parts.password else None,
        "path": path,
    }


def _check_cancel(cancel) -> None:
    """Dukung CancelToken engine (raise_if_cancelled) maupun objek is_cancelled."""
    if cancel is None:
        return
    raise_if = getattr(cancel, "raise_if_cancelled", None)
    if raise_if is not None:
        try:
            raise_if()
        except Exception as exc:  # DownloadCancelled milik engine
            raise SftpCancelled("unduhan SFTP dibatalkan") from exc
        return
    if getattr(cancel, "is_cancelled", lambda: False)():
        raise SftpCancelled("unduhan SFTP dibatalkan")


def _default_client_factory(info: dict, timeout: float):
    try:
        import paramiko  # noqa: PLC0415 — opsional, sengaja malas
    except ImportError as exc:
        raise SftpUnavailable(
            "paramiko tidak terpasang: pip install 'universedownloader[sftp]'"
        ) from exc

    client = paramiko.SSHClient()
    client.load_system_host_keys()
    if os.environ.get("USD_SFTP_TRUST_NEW") == "1":
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    else:
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    try:
        client.connect(
            info["host"],
            port=info["port"],
            username=info["username"],
            password=info["password"],
            timeout=timeout,
            banner_timeout=timeout,
            auth_timeout=timeout,
            look_for_keys=info["password"] is None,
            allow_agent=info["password"] is None,
        )
        return client.open_sftp(), client
    except Exception as exc:  # SSHException, auth, socket, hostkey mismatch
        try:
            client.close()
        except Exception:
            pass
        raise SftpError(f"koneksi SFTP gagal ke {info['host']}:{info['port']}: {exc}") from exc


def download_sftp(
    url: str,
    dest: str | Path,
    *,
    timeout: float = 30.0,
    progress=None,
    cancel=None,
    client_factory=None,
) -> SftpResult:
    """Unduh satu berkas SFTP ke ``dest`` dengan resume + atomic rename."""
    info = parse_sftp_url(url)
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")

    _check_cancel(cancel)
    factory = client_factory or _default_client_factory
    sftp, closer = factory(info, timeout)
    try:
        try:
            st = sftp.stat(info["path"])
        except SftpError:
            raise
        except Exception as exc:
            raise SftpError(f"stat remote gagal: {info['path']}: {exc}") from exc
        total = getattr(st, "st_size", None)
        if not isinstance(total, int):
            total = None

        offset = part.stat().st_size if part.exists() else 0
        resumed = offset > 0
        if total is not None and offset > total:
            # `.part` lebih besar dari remote: sisa unduhan versi lama.
            part.unlink()
            offset, resumed = 0, False
        if total is not None and resumed and offset == total:
            os.replace(part, dest)
            return SftpResult(path=dest, total_bytes=total, resumed=True,
                              note="berkas .part sudah lengkap; di-rename")

        try:
            remote = sftp.open(info["path"], "rb")
        except SftpError:
            raise
        except Exception as exc:
            raise SftpError(f"buka remote gagal: {info['path']}: {exc}") from exc
        try:
            if offset:
                remote.seek(offset)
            done = offset
            with open(part, "ab" if offset else "wb") as out:
                while True:
                    _check_cancel(cancel)
                    chunk = remote.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if progress:
                        progress(done, total)
        finally:
            try:
                remote.close()
            except Exception:
                pass

        if total is not None and done != total:
            raise SftpError(f"ukuran tidak cocok: diterima {done} != remote {total}")
        os.replace(part, dest)
        return SftpResult(path=dest, total_bytes=done, resumed=resumed,
                          note=f"sftp {info['host']}:{info['port']}")
    finally:
        for closer_obj, method in ((closer, "close"), (sftp, "close")):
            if closer_obj is None:
                continue
            try:
                getattr(closer_obj, method)()
            except Exception:
                pass
