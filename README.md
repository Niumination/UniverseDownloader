# UniverseDownloader

**Universal downloader** — satu pintu unduh apa pun dari internet.
Status repo: **M1 Core HTTP + M2 Source Adapters + M3 Extractor Engine +
M4 TUI** (PRD `docs/PRD.md`, riset
`docs/reports/2026-12-03-riset-idm-uc-browser-downloader.md`, laporan M2
`docs/reports/2026-12-06-m2-source-adapters.md`, laporan M3
`docs/reports/2026-12-06-m3-extractor-engine.md`, laporan M4
`docs/reports/2026-12-06-m4-tui.md`).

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
- **M2 (terpasang):** unduh **HLS** (master→variant bandwidth tertinggi,
  segmen digabung `.ts`/`.mp4`) dan **DASH** (SegmentTemplate/List, video
  bandwidth tertinggi + audio; mux `ffmpeg -c copy` bila tersedia,
  selain itu berkas terpisah), **scan halaman** untuk kandidat stream
  eksplisit di markup, **enclosure feed** RSS/Atom, dan **FTP/FTPS**;
  opsi `--max-segments` untuk cuplikan stream (`partial=true`).
  Stream terenkripsi DRM ditolak eksplisit.
- **M3 (terpasang):** engine extractor membungkus **yt-dlp** (probe &
  unduh media tunggal, `--extract` paksa lewat `--extractor`, fallback
  otomatis setelah scan halaman kosong, `--cookies` opt-in) dan adapter
  **gallery-dl** (live belum teruji: binary tidak terpasang di mesin
  pengembang). Kegagalan situs dilaporkan apa adanya.
- **M4 (terpasang):** TUI Textual (`universedownloader tui`, extra
  `universedownloader[tui]`) — input URL/output, Probe/Unduh/Antrean,
  tabel antrean persisten bersama CLI, log progres, dan tombol
  **Batal** yang mengirim `CancelToken` ke engine (berhenti di batas
  chunk; single-stream menyisakan `.part` untuk resume, multi-segmen
  membuang `.part` berongga). CLI: Ctrl+C pertama = batal rapi (kode
  keluar 130), `.part` disimpan.
- **M5 awal (terpasang):** adapter **git** (`git clone --depth 1` /
  `pull --ff-only` bila repo sudah ada, byte = isi kerja tanpa `.git`)
  dan **SFTP** (`sftp://`, paramiko opsional, extra
  `universedownloader[sftp]`, resume dari `.part`, host key dari
  `known_hosts`; host baru hanya bila `USD_SFTP_TRUST_NEW=1`).
- **Belum** (milestone berikutnya di PRD): torrent/magnet, cloud,
  playlist multi-berkas, **browser extension**, GUI. Sumber itu
  **dideteksi & dilaporkan**, belum diunduh.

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
