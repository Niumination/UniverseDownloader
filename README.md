# UniverseDownloader

**Universal downloader** — satu pintu unduh apa pun dari internet.
Status repo: **M1 Core HTTP** (PRD `docs/PRD.md`, riset
`docs/reports/2026-12-03-riset-idm-uc-browser-downloader.md`).

## M1 (terpasang)

- Klasifikasi sumber (`direct-file`, `web-page`, `stream-hls`, `stream-dash`,
  `torrent`, `magnet`, `ftp`, `sftp`, `cloud`, `git`, `feed`, `unknown`).
- Probing HTTP (HEAD + `Range: bytes=0-0`, `Content-Length`, `Content-Type`,
  `Content-Disposition`, `Accept-Ranges`, `ETag`, `Last-Modified`, redirect).
- Unduh **file apa pun**: streaming `.part`, **atomic rename**, **resume**
  `Range`, **retry** exponential backoff + jitter, **dynamic segmentation**
  multi-koneksi (`--connections`) bila server `Accept-Ranges` + panjang
  diketahui, **checksum** (sha256/md5), **ukuran** terverifikasi, penamaan
  aman + template, **antrean persisten** (`add`/`list`/`run`/`clear`),
  `--json`, header kustom opt-in.
- **Belum** di M1 (lihat PRD milestone berikutnya): extractor halaman
  streaming (FR-19/21), HLS/DASH, torrent, FTP/SFTP/cloud, **TUI**,
  **media sniffing**, **browser extension**, GUI. M1 hanya **direct-file**
  + fallback HTTP; source lain **dideteksi & dilaporkan**, belum diunduh.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e .          # atau jalankan langsung dari repo
```

## Pakai

```bash
# unduh langsung
universedownloader https://example.com/file.bin -o ./downloads
universedownloader URL1 URL2 --connections 8 --checksum sha256 --json

# antrean persisten
universedownloader add https://example.com/a.zip https://example.com/b.zip -o ./downloads
universedownloader list
universedownloader run            # proses antrean
universedownloader clear
```

Header kustom (opt-in sesi kamu sendiri): `--header "Cookie: ..." --header "Referer: ..."`.

## Test

```bash
python3 -m unittest discover -s tests -v     # stdlib, tanpa dependency
# atau: .venv/bin/pytest
```

## Catatan

UniverseDownloader **tidak bypass DRM/auth**, **tidak** mengambil kredensial,
**tidak** mengunduh konten ilegal; **konten seksual yang melibatkan minor
tidak pernah**. Kepatuhan ToS/Hak Cipta/hukum = tanggung jawab kamu.
**Tidak ada telemetry; local-only.** Lihat `docs/PRD.md`.
