"""Penamaan file aman + template.

Sanitasi nama dari sumber (anti path traversal / zip-slip), lintas platform.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

__all__ = ["sanitize_filename", "safe_join", "filename_from_url", "filename_from_headers", "render_template"]

# Karakter terlarang Windows + kontrol; plus '/' '\' NUL.
_INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED_WIN = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
MAX_NAME = 200


def sanitize_filename(name: str, fallback: str = "download") -> str:
    name = unquote(name or "").strip().replace("\r", " ").replace("\n", " ")
    name = _INVALID.sub("_", name)
    name = name.strip(" .")
    # Anti path traversal: buang komponen direktori.
    name = name.replace("..", "_").strip(" .")
    if not name:
        name = fallback
    # Nama perangkat reserved Windows (CON, PRN, COM1, ...), dengan/tanpa ekstensi.
    if "." in name:
        stem, dot, ext = name.rpartition(".")
    else:
        stem, dot, ext = name, "", ""
    if stem.upper() in _RESERVED_WIN or name.upper() in _RESERVED_WIN:
        name = stem + "_" + (dot + ext if dot else "")
    if len(name) > MAX_NAME:
        stem, dot, ext = name.rpartition(".")
        keep = MAX_NAME - (len(ext) + 1 if dot else 0)
        name = stem[:keep] + (dot + ext if dot else "")
    return name or fallback


def safe_join(root: str | Path, name: str) -> Path:
    """Gabungkan root + name tapi pastikan hasil tetap di dalam root."""
    root_p = Path(root).resolve()
    name = sanitize_filename(name)
    dest = (root_p / name).resolve()
    if dest != root_p and root_p not in dest.parents:
        raise ValueError(f"path keluar dari output dir: {name!r}")
    return dest


def filename_from_url(url: str, fallback: str = "download") -> str:
    path = urlsplit(url).path
    name = path.rsplit("/", 1)[-1]
    return sanitize_filename(name, fallback)


def filename_from_headers(headers: dict, url: str, fallback: str = "download") -> str:
    """Prioritas: Content-Disposition filename* / filename; lalu URL; lalu fallback."""
    cd = headers.get("content-disposition", "") or headers.get("Content-Disposition", "")
    if cd:
        m = re.search(r"filename\*\s*=\s*[^']*''([^;]+)", cd, re.I)
        if m:
            return sanitize_filename(unquote(m.group(1)), fallback)
        m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
        if m:
            return sanitize_filename(m.group(1), fallback)
    return filename_from_url(url, fallback)


def render_template(template: str, variables: dict, fallback: str = "download") -> str:
    """Template nama sederhana `{var}`; variabel tak dikenal jadi kosong."""
    def repl(m: re.Match) -> str:
        return str(variables.get(m.group(1), ""))
    out = re.sub(r"\{(\w+)\}", repl, template or "{name}")
    return sanitize_filename(out, fallback)
