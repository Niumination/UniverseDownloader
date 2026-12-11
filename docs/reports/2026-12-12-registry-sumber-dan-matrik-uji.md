# Registry sumber + mode GUI + matriks 5 sumber (12 Desember 2026)

**Sebelumnya:** GUI web FastAPI/PWA + adapter cloud/torrent
(`2026-12-12-web-gui-sumber-lengkap.md`).

## 1. Registry sumber & mode (`universedownloader/registry.py`)

- **Mode** (strategi unduhan): `auto`, `langsung`, `video`, `arsip`,
  `galeri`, `feed`, `git`, `torrent`, `cloud`, `jaringan`, `dewasa`.
  Mode memetakan opsi engine (mis. `video`/`arsip`/`dewasa` →
  `use_extractor=True`; `langsung` → `False`).
- **Kategori** (tampil di GUI): umum, video, arsip, galeri, feed,
  torrent, cloud, dev, jaringan, dewasa, drama.
- **Sumber** dipetakan per kategori dengan contoh URL, host, catatan,
  dan status (`teruji` / `terbatas` / `belum`): Archive.org, Wikimedia,
  HLS/DASH, YouTube, feed/podcast, torrent, cloud, git, FTP/SFTP,
  situs dewasa (Pornhub, XVideos, xHamster, XNXX, RedTube), drama China
  (Tencent/Youku/iQiyi), drama AI.
- **Bisa disesuaikan tanpa kode:** `<output>/.universedownloader/sources.json`
  (`{"modes": {...}, "sources": [...]}`) di-merge dengan bawaan.
- **GUI:** endpoint `GET /api/sources`; chip kategori mengisi mode dan
  contoh URL; pilihan mode ikut tersimpan di job antrean (kolom `mode`).
- **CLI:** `universedownloader sources [--category …] [--json]`.

## 2. Matriks uji live 5 sumber

Skrip: `scripts/uji_sumber.py` (alarm 50 dtk per kasus; direktori sementara).
Hasil 12 Des 2026:

| # | Sumber | Hasil | Detik | Bukti |
|---|---|---|---|---|
| 1 | Archive.org (tautan langsung) | PASS | 3.5 | `kind=direct-file bytes=590` |
| 2 | Wikimedia (extractor) | PASS | 5.6 | `kind=web-page bytes=104793 note=yt-dlp files=1` |
| 3 | HLS (Apple bipbop 4x3) | PASS | 8.3 | `kind=stream-hls bytes=3717512 segments=2 partial=True note=hls-concat` |
| 4 | DASH (akamai bbb) | PASS | 11.4 | `kind=stream-dash bytes=9499064 segments=2 partial=True note=dash-separate` |
| 5 | Git (GitHub Hello-World) | PASS | 2.3 | `kind=git bytes=13` |

**5/5 hijau.** Catatan: master playlist fMP4 Apple yang dipakai pertama
kali menggantung di segmen (CDN lambat, bukan bug); varian 4x3 dipakai
sebagai target uji yang ringan.

## 3. Uji probe drama China

- Tencent `https://v.qq.com/x/page/q326831cny0.html` → **PASS** probe
  yt-dlp (`vqq-video video #q326831cny0`, mp4). Unduhan penuh belum diuji.
- Situs "drama AI" China (Hongguo/ByteDance, Douyin, Mango TV) berbasis
  aplikasi/layar login; belum ada URL publik yang stabil untuk dipetakan.
  Preset `drama-ai` berstatus belum sampai ada target nyata.

## 4. Uji probe sumber dewasa

- XVideos `https://www.xvideos.com/video.ucuvbkfda4e/...` → **PASS**
  probe (`mp4`, 1238 dtk).
- Pornhub: video uji contoh sudah dinonaktifkan / perlu verifikasi
  (`flagged for verification`) → butuh cookies/akun.
- xHamster: `No video formats found` untuk sampel uji.
- Status: `terbatas`; konten dewasa bebas unduh bisa jalan lewat yt-dlp
  pada sebagian situs, belum 100% — perlu riset per situs + cookie.

## Batas jujur

- Matriks menguji **jalur unduh nyata**, tetapi stream memakai
  `max_segments` (cuplikan `partial=True`), bukan unduhan penuh.
- Unduhan penuh drama/dewasa belum diuji; hanya probe.
- Torrent tetap butuh engine eksternal (tidak terpasang di mesin ini).
- Cloud (Drive/Dropbox/OneDrive) belum diuji live end-to-end.
