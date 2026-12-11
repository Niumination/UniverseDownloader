"""Internasionalisasi ringan: kamus locale bawaan + translator dengan fallback.

Locale global disimpan thread-safe; tanpa dependensi eksternal.
"""
from __future__ import annotations

import os
import threading
from typing import Any

__all__ = [
    "DEFAULT_LOCALE", "FALLBACK_LOCALE", "LOCALES", "Translator",
    "available", "get_locale", "locale_from_env", "set_locale",
]

DEFAULT_LOCALE = "id"
FALLBACK_LOCALE = "en"

LOCALES: dict[str, dict[str, str]] = {
    "id": {
        "app.name": "Universe Downloader",
        "download.start": "Mulai unduh: {name}",
        "download.done": "Unduhan selesai: {name}",
        "download.failed": "Unduhan gagal: {name} ({reason})",
        "download.cancel": "Unduhan dibatalkan",
        "download.progress": "Mengunduh {name}: {percent}%",
        "queue.empty": "Tidak ada item di antrean",
        "queue.added": "{name} ditambahkan ke antrean",
        "queue.position": "Posisi antrean: {position}",
        "queue.cleared": "Antrean dikosongkan",
        "probe.start": "Memeriksa sumber: {url}",
        "probe.done": "Probe selesai: {size}",
        "probe.failed": "Probe gagal: {reason}",
        "latest.version": "Versi terbaru: {version}",
        "latest.none": "Tidak ada versi terbaru ditemukan",
        "mode.label": "Mode: {mode}",
        "source.label": "Sumber: {source}",
        "output.folder": "Folder output: {path}",
        "count.items": "{count} item",
        "count.files": "{count} berkas",
        "error.generic": "Terjadi kesalahan: {reason}",
        "error.invalid_url": "URL tidak valid: {url}",
        "error.not_found": "Tidak ditemukan: {target}",
        "cancel.done": "Dibatalkan",
        "done.label": "Selesai",
        "failed.label": "Gagal",
        "none.label": "Tidak ada item",
    },
    "en": {
        "app.name": "Universe Downloader",
        "download.start": "Starting download: {name}",
        "download.done": "Download complete: {name}",
        "download.failed": "Download failed: {name} ({reason})",
        "download.cancel": "Download cancelled",
        "download.progress": "Downloading {name}: {percent}%",
        "queue.empty": "No items in queue",
        "queue.added": "{name} added to queue",
        "queue.position": "Queue position: {position}",
        "queue.cleared": "Queue cleared",
        "probe.start": "Probing source: {url}",
        "probe.done": "Probe complete: {size}",
        "probe.failed": "Probe failed: {reason}",
        "latest.version": "Latest version: {version}",
        "latest.none": "No latest version found",
        "mode.label": "Mode: {mode}",
        "source.label": "Source: {source}",
        "output.folder": "Output folder: {path}",
        "count.items": "{count} items",
        "count.files": "{count} files",
        "error.generic": "An error occurred: {reason}",
        "error.invalid_url": "Invalid URL: {url}",
        "error.not_found": "Not found: {target}",
        "cancel.done": "Cancelled",
        "done.label": "Done",
        "failed.label": "Failed",
        "none.label": "No items",
    },
}

_lock = threading.Lock()
_locale = DEFAULT_LOCALE


def _normalize_locale(locale: str) -> str:
    """`id_ID.UTF-8` / `en-US` -> kode utama (`id` / `en`); kosong -> default."""
    code = (locale or "").strip().lower().replace("-", "_").split("_", 1)[0].split(".", 1)[0]
    return code or DEFAULT_LOCALE


class Translator:
    """Penerjemah pesan: locale aktif -> fallback `en` -> key mentah."""

    def __init__(self, locale: str = DEFAULT_LOCALE) -> None:
        self._locale = _normalize_locale(locale)

    @property
    def locale(self) -> str:
        return self._locale

    def t(self, key: str, **fmt: Any) -> str:
        """Terjemahkan `key`; format dengan `fmt` hanya bila aman."""
        text = LOCALES.get(self._locale, {}).get(key)
        if text is None:
            text = LOCALES[FALLBACK_LOCALE].get(key, key)
        if not fmt:
            return text
        try:
            return text.format(**fmt)
        except (KeyError, IndexError, ValueError):
            return text


def set_locale(locale: str) -> None:
    """Set locale global (thread-safe)."""
    global _locale
    with _lock:
        _locale = _normalize_locale(locale)


def get_locale() -> str:
    """Locale global saat ini."""
    with _lock:
        return _locale


def available() -> list[str]:
    """Daftar kode locale yang didukung, terurut."""
    return sorted(LOCALES)


def locale_from_env() -> str:
    """Locale dari `USD_LANG` lalu `LANG`: `id*` -> `id`, lainnya `en`, kosong -> `id`."""
    raw = (os.environ.get("USD_LANG") or os.environ.get("LANG") or "").strip()
    if not raw:
        return DEFAULT_LOCALE
    return "id" if raw.lower().startswith("id") else "en"
