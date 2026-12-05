# Perbaikan Sisa Putaran 2 — 6 Desember 2026

Tindak lanjut `2026-12-06-uji-coba-putaran-2.md`. Dua catatan batas
di laporan itu kini ditutup:

## 1. Klasifikasi file tanpa ekstensi

- **Masalah:** URL tanpa ekstensi + `text/plain` (mis.
  `raw.githubusercontent.com/python/cpython/main/LICENSE`) terklasifikasi
  `unknown`, bukan `direct-file`.
- **Perbaikan (`source.py`):** selain jalur HTML yang sudah ada,
  `text/*` non-HTML kini `DIRECT_FILE`. HTML tetap `WEB_PAGE`
  (`example.com/` terverifikasi tetap `web-page`).
- **Verifikasi:**
  - Unit: assert LICENSE tanpa ekstensi → `DIRECT_FILE` (suite tetap hijau).
  - Internet nyata: probe `LICENSE` kini `kind=direct-file`,
    `status=200`, `content_length=13804`; download ok
    `verified_size=true`, dan **identik byte-per-byte dengan curl**
    (sha256 `b0e25a78…010231`, 13.804 byte).

## 2. Penghitung `retries` selalu 0

- **Masalah:** `DownloadResult.retries` selalu 0; percobaan ulang internal
  berjalan tapi tidak dilaporkan.
- **Perbaikan (`download.py`):** satu penghitung thread-safe
  (`threading.Lock`) di `download()`; `retries_counter=_bump_retry`
  diteruskan ke single-stream dan multi-segmen; hasil memakai nilai
  penghitung nyata.
- **Verifikasi:** test drop kini menegaskan `r.retries >= 1` dan lulus
  dalam suite. Download bersih tanpa kegagalan tetap melaporkan
  `retries=0` dengan benar (terlihat pada download LICENSE di atas).

## Status suite

`Ran 21 tests … OK` (assertion baru di dalam test yang ada; jumlah test
tidak berubah).

## Batas yang masih terbuka (bukan disembunyikan)

- Situs streaming/video nyata, HLS/DASH remux, torrent/magnet,
  FTP/SFTP, cloud, TUI, browser extension: milestone berikutnya di PRD.
- Jaringan nyata berat (loss/captive portal) belum teruji; chaos lokal
  adalah simulator.
