# M3 Extractor Engine — status (6 Desember 2026)

**PRD:** `docs/PRD.md` §12 M3, FR-19/FR-21 (lanjutan)
**Sebelumnya:** M2 (`7a08672`)

## Yang diimplementasi (`universedownloader/extractor.py`)

- **yt-dlp** (binary di PATH, subprocess):
  - `probe_extracted`: `yt-dlp -j --no-playlist` → metadata judul/id/durasi.
  - `download_extracted`: format default
    `bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b/best`, `--merge-output-format mp4`,
    template `%(title).180B [%(id)s].%(ext)s`, `--print after_move:filepath`
    untuk menemukan berkas hasil apa adanya dari stdout.
  - Bila `node` terpasang di PATH, ditambahkan `--js-runtimes node`
    (yt-dlp 2025+ membutuhkannya untuk situs dengan JS challenge tertentu).
- **gallery-dl:** adapter `download_gallery` memakai `-g` (daftar URL),
  mengunduh tiap berkas dan melaporkan jumlahnya. Di mesin ini binary
  gallery-dl **tidak terpasang**, jadi jalur ini teruji hanya lewat stub
  (lihat bawah) — bukan klaim live.
- **Kegagalan jujur:** binary hilang → `ExtractorUnavailable`; situs
  menolak/berubah/bot-check → `ExtractorError` berisi ekor stderr.
- **Cookies opt-in:** path berkas cookies milik pemanggil diteruskan
  sebagai `--cookies` bila diberikan; isinya tidak disalin ke
  log/metadata/repo.

## Integrasi (`download.py`, CLI, antrean)

- Halaman web: mode paksa (`--extractor` / `use_extractor=True`) mencoba
  yt-dlp lebih dulu; mode otomatis (default) memakai scan markup M2
  lebih dulu, lalu fallback yt-dlp, lalu gallery-dl; mode off
  (`--no-extractor` / `use_extractor=False`) melewatkan extractor.
- `--cookies PATH` pada `download` dan `add`; field antrean
  `use_extractor` + `cookies`, diteruskan saat `run`.
- Hasil extractor masuk jalur finalisasi M1/M2 yang sama: sha256/md5,
  metadata JSON, `stream_note` berisi ringkasan engine.

## Verifikasi nyata

Suite: `Ran 33 tests … OK` — termasuk test baru `tests/test_extractor.py`
dengan binary stub lokal (kontrak CLI yt-dlp/gallery-dl ditiru tanpa
jaringan): probe JSON, unduh stub, binary hilang, gallery 2 berkas, dan
fallback halaman otomatis. Uji halaman tanpa kandidat kini memakai
`use_extractor=False` agar deterministik.

Internet nyata (yt-dlp 2026.08.19, node v24 terpasang):

| Target | Hasil |
|---|---|
| Probe `youtube.com/watch?v=BaW_jenozKc` | **gagal jujur**: `This video is unavailable` (video uji lama sudah tidak tersedia; bukan bug adapter) |
| Probe `youtube.com/watch?v=dQw4w9WgXcQ` | ok: extractor `youtube`, judul & durasi 213 dtk terbaca |
| Probe `commons.wikimedia.org/wiki/File:Example.ogg` | ok: extractor `wikimedia.org`, durasi ~6,1 dtk |
| Probe `archive.org/details/BigBuckBunny_124` | ok: extractor `archive.org` |
| Download Wikimedia via CLI `--extractor` | ok: `Example [2435766].ogg`, **104.793 byte**, sha256 `f57b56d8…182a`, ffprobe `ogg`; `stream_note=yt-dlp files=1` |
| Download YouTube via CLI `--extractor` | ok: satu MP4 gabungan **243.823.846 byte**, sha256 `a290cb7c…27b3`, ffprobe `mov,mp4,m4a,3gp,3g2,mj2` |

Ukuran unduhan YouTube besar adalah konsekuensi selector default
(kualitas mp4 tertinggi yang tersedia). Belum ada opsi CLI untuk
memilih format/resolusi; itu pekerjaan lanjutan yang disengaja dicatat.

## Batas jujur M3 ini

- **Playlist hanya media tunggal** (`--no-playlist`); unduhan playlist
  banyak berkas belum.
- **gallery-dl live belum teruji** (binary tidak terpasang di mesin
  ini); hanya stub. Pasang gallery-dl lalu jalankan satu galeri nyata
  sebelum mengklaimnya bekerja.
- Situs yang menuntut cookie/login/geo/DRM tetap gagal terbuka sebagai
  `ExtractorError`; tidak ada bypass. Cookies hanya yang diberikan
  pemanggil sendiri.
- Versi yt-dlp di mesin pemanggil menentukan dukungan situs; versi
  **belum dipin** oleh proyek (binary eksternal, bukan dependensi pip).
- Hasil extractor berperilaku sebagai satu berkas utama; berkas
  pendamping gallery tercatat pada `stream_note`/metadata, bukan
  field terpisah di `DownloadResult`.
- Belum: torrent/magnet, SFTP, cloud, git, TUI (M4), GUI, browser
  extension; remote repo belum dibuat.
