#!/usr/bin/env python3
"""Generate ikon PNG 16/48/128 untuk UniverseDownloader Bridge.

Murni stdlib (zlib + struct): raster RGBA kecil dengan supersampling 4x,
gradien aksen #6ea8fe -> #9b8cff, panah unduh gelap. Chrome hanya menerima
PNG untuk ikon manifest, jadi SVG sumber tidak cukup.
"""
from __future__ import annotations

import struct
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZES = (16, 48, 128)
SS = 4  # supersampling per sumbu

BG_TOP = (110, 168, 254)   # #6ea8fe
BG_BOT = (155, 140, 255)   # #9b8cff
INK = (6, 16, 30)          # #06101e
RADIUS = 0.26             # sudut membulat, fraksi sisi


def _lerp(a, b, t):
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def _rounded(u: float, v: float) -> bool:
    """True bila titik (u, v) di [0,1]^2 ada di dalam kotak membulat."""
    r = RADIUS
    x = min(max(u, r), 1 - r)
    y = min(max(v, r), 1 - r)
    return (u - x) ** 2 + (v - y) ** 2 <= r * r


def _arrow(u: float, v: float) -> bool:
    """Panah ke bawah: batang persegi + kepala segitiga."""
    if abs(u - 0.5) <= 0.075 and 0.20 <= v <= 0.54:
        return True
    if 0.48 <= v <= 0.78:
        half = 0.30 * (0.78 - v) / (0.78 - 0.48)
        return abs(u - 0.5) <= half
    return False


def _sample(u: float, v: float):
    if not _rounded(u, v):
        return (0, 0, 0, 0)
    if _arrow(u, v):
        return (*INK, 255)
    return (*_lerp(BG_TOP, BG_BOT, (u + v) / 2), 255)


def raster(size: int) -> list[bytearray]:
    rows: list[bytearray] = []
    inv = 1.0 / (size * SS)
    for py in range(size):
        row = bytearray()
        for px in range(size):
            r = g = b = a = 0
            for sy in range(SS):
                v = (py * SS + sy + 0.5) * inv
                for sx in range(SS):
                    u = (px * SS + sx + 0.5) * inv
                    cr, cg, cb, ca = _sample(u, v)
                    r += cr * ca
                    g += cg * ca
                    b += cb * ca
                    a += ca
            n = SS * SS
            if a:
                row += bytes((round(r / a), round(g / a), round(b / a), round(a / n)))
            else:
                row += bytes((0, 0, 0, 0))
        rows.append(row)
    return rows


def _chunk(tag: bytes, data: bytes) -> bytes:
    return (struct.pack(">I", len(data)) + tag + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))


def write_png(path: Path, size: int) -> None:
    raw = b"".join(b"\x00" + bytes(row) for row in raster(size))
    png = b"\x89PNG\r\n\x1a\n"
    png += _chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
    png += _chunk(b"IDAT", zlib.compress(raw, 9))
    png += _chunk(b"IEND", b"")
    path.write_bytes(png)
    print(f"  {path.name}: {len(png)} byte")


def main() -> None:
    print("ikon UniverseDownloader Bridge:")
    for size in SIZES:
        write_png(HERE / f"icon{size}.png", size)


if __name__ == "__main__":
    main()
