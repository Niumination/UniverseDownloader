"""Adapter torrent/magnet (FR-03 `torrent`/`magnet`).

Metadata torrent dibaca sendiri (bencode murni Python), lalu unduhan
dijalankan oleh engine eksternal yang terpasang di mesin pengguna
(`aria2c`, `transmission-cli`, atau `webtorrent`). Tanpa engine,
adapter melaporkan persis apa yang kurang alih-alih berpura-pura.
"""
from __future__ import annotations

import hashlib
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

__all__ = [
    "TorrentError", "TorrentInfo", "MagnetInfo", "bdecode", "bencode",
    "parse_torrent", "parse_magnet", "find_torrent_engine", "download_torrent",
]


class TorrentError(Exception):
    """Metadata torrent tidak valid atau engine gagal."""


# ---------------------------------------------------------------- bencode
def bdecode(data: bytes) -> object:
    """Decode bencode ketat; sisa byte setelah objek utama ditolak."""
    def parse(i: int) -> tuple[object, int]:
        if i >= len(data):
            raise TorrentError("bencode terpotong")
        ch = data[i:i + 1]
        if ch == b"i":
            end = data.find(b"e", i)
            if end < 0:
                raise TorrentError("integer tanpa 'e'")
            try:
                return int(data[i + 1:end]), end + 1
            except ValueError as e:
                raise TorrentError(f"integer tidak valid: {e}") from e
        if ch == b"l":
            i += 1
            out = []
            while i < len(data) and data[i:i + 1] != b"e":
                item, i = parse(i)
                out.append(item)
            if i >= len(data):
                raise TorrentError("list tanpa 'e'")
            return out, i + 1
        if ch == b"d":
            i += 1
            out = {}
            while i < len(data) and data[i:i + 1] != b"e":
                key, i = parse(i)
                if not isinstance(key, bytes):
                    raise TorrentError("key dict harus bytes")
                val, i = parse(i)
                out[key] = val
            if i >= len(data):
                raise TorrentError("dict tanpa 'e'")
            return out, i + 1
        if ch.isdigit():
            colon = data.find(b":", i)
            if colon < 0:
                raise TorrentError("string tanpa ':'")
            try:
                n = int(data[i:colon])
            except ValueError as e:
                raise TorrentError(f"panjang string tidak valid: {e}") from e
            start = colon + 1
            end = start + n
            if n < 0 or end > len(data):
                raise TorrentError("string melebihi data")
            return data[start:end], end
        raise TorrentError(f"token bencode tidak dikenal: {ch!r}")

    obj, pos = parse(0)
    if pos != len(data):
        raise TorrentError(f"{len(data) - pos} byte sisa setelah objek utama")
    return obj


def bencode(obj: object) -> bytes:
    if isinstance(obj, bool):
        raise TorrentError("bool bukan tipe bencode")
    if isinstance(obj, int):
        return b"i" + str(obj).encode() + b"e"
    if isinstance(obj, bytes):
        return str(len(obj)).encode() + b":" + obj
    if isinstance(obj, str):
        raw = obj.encode()
        return str(len(raw)).encode() + b":" + raw
    if isinstance(obj, list):
        return b"l" + b"".join(bencode(x) for x in obj) + b"e"
    if isinstance(obj, dict):
        items = sorted((k if isinstance(k, bytes) else str(k).encode(), v)
                       for k, v in obj.items())
        return b"d" + b"".join(bencode(k) + bencode(v) for k, v in items) + b"e"
    raise TorrentError(f"tipe tidak bisa di-bencode: {type(obj).__name__}")


# ---------------------------------------------------------------- metadata
@dataclass
class TorrentInfo:
    name: str
    info_hash: str          # sha1 hex dari dict info
    total_length: int
    piece_length: int
    pieces: int
    files: int
    announce: list[str] = field(default_factory=list)
    private: bool = False
    is_dir: bool = False

    def to_json(self) -> dict:
        return {
            "name": self.name, "info_hash": self.info_hash,
            "total_length": self.total_length, "piece_length": self.piece_length,
            "pieces": self.pieces, "files": self.files,
            "announce": self.announce, "private": self.private,
            "is_dir": self.is_dir,
        }


@dataclass
class MagnetInfo:
    info_hash: str | None
    name: str | None
    trackers: list[str] = field(default_factory=list)

    def to_json(self) -> dict:
        return {"info_hash": self.info_hash, "name": self.name,
                "trackers": self.trackers}


def parse_torrent(data: bytes) -> TorrentInfo:
    meta = bdecode(data)
    if not isinstance(meta, dict) or b"info" not in meta:
        raise TorrentError("bukan torrent: dict 'info' tidak ada")
    info = meta[b"info"]
    if not isinstance(info, dict):
        raise TorrentError("'info' bukan dict")
    name_raw = info.get(b"name")
    if not isinstance(name_raw, bytes) or not name_raw:
        raise TorrentError("'info.name' tidak ada")
    name = name_raw.decode("utf-8", errors="replace")

    piece_length = info.get(b"piece length")
    pieces_raw = info.get(b"pieces")
    if not isinstance(piece_length, int) or piece_length <= 0:
        raise TorrentError("'piece length' tidak valid")
    if not isinstance(pieces_raw, bytes) or len(pieces_raw) % 20:
        raise TorrentError("'pieces' tidak valid")

    files_raw = info.get(b"files")
    if files_raw is None:
        total = info.get(b"length")
        if not isinstance(total, int):
            raise TorrentError("'length' tidak ada untuk torrent satu berkas")
        files = 1
        is_dir = False
    else:
        if not isinstance(files_raw, list) or not files_raw:
            raise TorrentError("'files' kosong")
        total = 0
        for f in files_raw:
            if not isinstance(f, dict) or not isinstance(f.get(b"length"), int):
                raise TorrentError("entri 'files' tidak valid")
            total += f[b"length"]
        files = len(files_raw)
        is_dir = True

    announce: list[str] = []
    raw_ann = meta.get(b"announce")
    if isinstance(raw_ann, bytes):
        announce.append(raw_ann.decode("utf-8", errors="replace"))
    tiers = meta.get(b"announce-list")
    if isinstance(tiers, list):
        for tier in tiers:
            if isinstance(tier, list):
                for u in tier:
                    if isinstance(u, bytes):
                        s = u.decode("utf-8", errors="replace")
                        if s not in announce:
                            announce.append(s)

    return TorrentInfo(
        name=name,
        info_hash=hashlib.sha1(bencode(info)).hexdigest(),
        total_length=total,
        piece_length=piece_length,
        pieces=len(pieces_raw) // 20,
        files=files,
        announce=announce,
        private=bool(info.get(b"private") == 1),
        is_dir=is_dir,
    )


_BTIH_BASE32 = set("abcdefghijklmnopqrstuvwxyz234567")


def parse_magnet(uri: str) -> MagnetInfo:
    parts = urlsplit(uri)
    if parts.scheme.lower() != "magnet":
        raise TorrentError("bukan URI magnet")
    qs = parse_qs(parts.query)
    info_hash = None
    for xt in qs.get("xt", []):
        if xt.lower().startswith("urn:btih:"):
            raw = xt.split(":", 3)[-1]
            if len(raw) == 40 and all(c in "0123456789abcdefABCDEF" for c in raw):
                info_hash = raw.lower()
            elif len(raw) == 32 and set(raw.lower()) <= _BTIH_BASE32:
                import base64
                info_hash = base64.b32decode(raw.upper()).hex()
            break
    if info_hash is None:
        raise TorrentError("magnet tanpa xt=urn:btih yang valid")
    return MagnetInfo(
        info_hash=info_hash,
        name=(qs.get("dn") or [None])[0],
        trackers=qs.get("tr", []),
    )


# ---------------------------------------------------------------- engine
# Perintah per engine: (argv builder, apakah dukung magnet, apakah dukung file)
def _engine_argv(engine: str, target: str, output_dir: Path) -> list[str]:
    if engine == "aria2c":
        return ["aria2c", "--dir", str(output_dir), "--seed-time=0",
                "--bt-stop-timeout=120", "--summary-interval=5", target]
    if engine == "transmission-cli":
        return ["transmission-cli", "-w", str(output_dir), target]
    if engine == "webtorrent":
        return ["webtorrent", target, "--out", str(output_dir)]
    raise TorrentError(f"engine tidak dikenal: {engine}")


_ENGINES = ("aria2c", "transmission-cli", "webtorrent")


def find_torrent_engine() -> str | None:
    for name in _ENGINES:
        if shutil.which(name):
            return name
    return None


def _run_engine(argv: list[str], *, timeout: float, cancel=None) -> None:
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)
    deadline = time.monotonic() + timeout
    try:
        while proc.poll() is None:
            if cancel is not None and cancel.is_cancelled():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise TorrentError("dibatalkan")
            if time.monotonic() > deadline:
                proc.kill()
                raise TorrentError(f"engine melebihi timeout {timeout:.0f} dtk")
            time.sleep(0.25)
        _, stderr = proc.communicate()
        if proc.returncode != 0:
            raise TorrentError(
                f"engine keluar dengan kode {proc.returncode}: "
                f"{(stderr or '').strip()[-400:]}")
    finally:
        if proc.poll() is None:
            proc.kill()


def download_torrent(url: str, output_dir: str | Path, *, filename: str | None = None,
                     timeout: float = 600.0, headers: dict | None = None,
                     cancel=None, write_metadata: bool = True):
    """Unduh torrent/magnet lewat engine eksternal; metadata dibaca dulu."""
    from .download import CancelToken, DownloadResult, UnsupportedSource, _write_metadata
    from .source import SourceKind

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    engine = find_torrent_engine()
    is_magnet = url.lower().startswith("magnet:")
    torrent_file: Path | None = None
    info: TorrentInfo | None = None
    magnet: MagnetInfo | None = None

    try:
        if is_magnet:
            magnet = parse_magnet(url)
            target = url
            display_name = magnet.name or (magnet.info_hash or "magnet")[:12]
        else:
            from .streams import fetch_bytes
            data, final_url, _ = fetch_bytes(url, headers=headers, timeout=min(timeout, 120))
            info = parse_torrent(data)
            display_name = info.name
            # Engine diberi berkas lokal: metadata sudah diunduh & diverifikasi.
            torrent_file = output_dir / f".{info.info_hash}.torrent"
            torrent_file.write_bytes(data)
            target = str(torrent_file)
    except TorrentError as e:
        raise UnsupportedSource(f"torrent tidak valid: {e}") from e

    if engine is None:
        raise UnsupportedSource(
            "torrent terdeteksi tetapi tidak ada engine torrent di mesin ini "
            "(aria2c / transmission-cli / webtorrent). Pasang salah satunya, "
            "mis. `brew install aria2`, lalu ulangi."
        )

    try:
        _run_engine(_engine_argv(engine, target, output_dir), timeout=timeout, cancel=cancel)
    except TorrentError as e:
        raise UnsupportedSource(f"engine torrent gagal: {e}") from e
    finally:
        if torrent_file is not None and torrent_file.exists():
            torrent_file.unlink()

    total = info.total_length if info else 0
    res = DownloadResult(
        url=url, path=str(output_dir / display_name), bytes=total,
        kind=SourceKind.MAGNET if is_magnet else SourceKind.TORRENT,
        filename=display_name,
        stream_note=f"engine={engine}",
    )
    if write_metadata:
        res.metadata_path = _write_metadata(res, meta_root=output_dir)
    return res
