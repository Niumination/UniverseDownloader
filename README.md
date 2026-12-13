# UniverseDownloader

**Universal downloader** — satu pintu unduh apa pun dari internet.
Status repo: **M1–M4 selesai; M5 inti selesai; M6 sebagian** (PRD `docs/PRD.md`).
M5: adapter git/SFTP/cloud/torrent, Batal/Pause, rate limit, dedup, i18n,
CI, packaging rilis. M6: GUI web (FastAPI + PWA), ekstensi browser,
scheduler, mirror/host health. Sisa: shell native Tauri, playlist
multi-berkas, engine torrent eksternal. Laporan per milestone ada di
`docs/reports/` (riset awal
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
- **M5 lanjutan (12 Des):** adapter **cloud** (Google Drive/Dropbox/
  OneDrive/MediaFire/Pixeldrain/GoFile/Terabox lewat tautan langsung atau
  extractor; Mega dilaporkan butuh klien khusus), **torrent/magnet**
  (metadata dibaca sendiri; unduhan lewat engine `aria2c`/
  `transmission-cli`/`webtorrent` bila terpasang), dan **GUI web lokal**
  (FastAPI + PWA statis, `universedownloader web`, extra
  `universedownloader[web]`) — stack yang sama dengan `anichin-dl`;
  pratinjau media di GUI (thumbnail lewat proksi, poster video dari
  bingkai pertama via ffmpeg, pemutar inline untuk hasil unduhan).
- **Sisa** (belum): shell native Tauri, playlist multi-berkas, engine
  torrent eksternal (tidak terpasang di mesin pengembang), unduhan penuh
  per situs drama/dewasa, gallery-dl live end-to-end. Ekstensi browser
  ada di `browser-extension/` (MV3, load unpacked).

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

# GUI web lokal (butuh extra web) — buka http://127.0.0.1:8765
universedownloader web -o ./downloads --open

# TUI Textual (butuh extra tui)
universedownloader tui
```

Header kustom (opt-in sesi kamu sendiri): `--header "Cookie: ..." --header "Referer: ..."`.

## Sumber & mode

`universedownloader sources` menampilkan registry sumber yang dipetakan per
kategori (umum, video, arsip, galeri, feed, torrent, cloud, dev, jaringan,
dewasa, drama). GUI web menampilkan kategori itu sebagai chip dan mode
unduhan yang bisa dipilih: `auto`, `langsung`, `video`, `arsip`, `galeri`,
`feed`, `git`, `torrent`, `cloud`, `jaringan`, `dewasa`.

Registry bisa diperluas tanpa mengubah kode:
`<output>/.universedownloader/sources.json` dengan bentuk
`{"modes": {"nama": {"label": "...", "use_extractor": true}}, "sources": [{"id": "...", "label": "...", "category": "...", "mode": "...", "example": "..."}]}`.

Matriks uji live 5 sumber (`scripts/uji_sumber.py`, 12 Des 2026) — **5/5 hijau**:

| Sumber | Bukti |
|---|---|
| Archive.org (langsung) | `direct-file`, 590 B, 3.5 dtk |
| Wikimedia (extractor) | `yt-dlp files=1`, 104.793 B, 5.6 dtk |
| HLS (Apple bipbop 4x3) | 2 segmen, 3.7 MB, `partial=True`, 8.3 dtk |
| DASH (akamai bbb) | 2 segmen, 9.5 MB, `partial=True`, 11.4 dtk |
| Git (GitHub) | `git`, 13 B, 2.3 dtk |

Probe drama China (Tencent) dan satu situs dewasa (XVideos) lolos lewat
extractor; unduhan penuh dan situs lain belum diverifikasi.

## Terbaru (discover)

Kartu **Terbaru** di GUI (dan `universedownloader discover <url>`) menarik
10–20 item terakhir dari satu sumber: feed RSS/Atom, Archive.org
(`addeddate desc`), atau daftar/playlist/channel apa pun lewat yt-dlp
(YouTube, drama, situs dewasa). Trending YouTube tidak lagi bisa
dienumerasi; unggahan terbaru channel/playlist bisa.

Struktur situs yang berbeda ditangani adaptif: profil per situs
(`sites.py`) menentukan metode utama dan pola tautan listing, lalu
`discover` mencoba yt-dlp -> scan HTML -> feed sampai ada hasil, dan
melaporkan semua kegagalan bila tidak ada yang cocok.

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
