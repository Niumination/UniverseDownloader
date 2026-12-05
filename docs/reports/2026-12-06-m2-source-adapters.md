# M2 Source Adapters — status (6 Desember 2026)

**PRD:** `docs/PRD.md` §12 M2, FR-06, FR-18..FR-21
**Sebelumnya:** M1 Core HTTP (`fc2d38d`, `e88e66f`, `ecddf2a`)

## Yang diimplementasi (`universedownloader/streams.py`, wiring di `download.py`)

- **HLS (FR-21):** parse master/media playlist; pilih variant `BANDWIDTH`
  tertinggi; unduh segmen; gabung apa adanya — `.ts` untuk segmen TS,
  `.mp4` bila ada init segment fMP4 / segmen `.m4s`. `--max-segments`
  untuk cuplikan (`partial=true`).
- **DASH (FR-21):** parse MPD; `SegmentTemplate` (`$Number$`,
  `$Number%0Nd$`, `$RepresentationID$`, `$Bandwidth$`, initialization) dan
  `SegmentList`; representation video bandwidth tertinggi; audio terbaik
  diunduh terpisah lalu di-mux `ffmpeg -c copy` bila ffmpeg ada & berhasil,
  selain itu berkas tetap terpisah dan dilaporkan apa adanya.
- **Scan halaman (FR-06/FR-19):** dari markup halaman (atribut
  `src`/`href`, konfigurasi JS berisi `file`/`source`/`src`/`url`/`hls`/
  `dash`, string URL media eksplisit) diambil kandidat `.m3u8`/`.mpd`
  di atas video, video di atas audio; kandidat pertama diunduh
  (rekursi dibatasi).
- **Feed:** enclosure RSS `<enclosure url>` / Atom `link rel=enclosure`
  pertama diunduh sebagai berkas langsung.
- **FTP/FTPS:** `ftplib` (+ `prot_p()` untuk FTPS), kredensial dari URL.
- **CLI/antrean:** `--max-segments` pada `download`/`add`, field
  `max_segments` pada job antrean, diteruskan saat `run`.
- Hasil stream membawa `partial`, `stream_note`, dan `retries` nyata;
  metadata JSON tetap ditulis.

## Verifikasi nyata (dijalankan sesi ini)

```bash
PYTHONPATH=. python3 -m unittest discover -s tests   # Ran 29 tests … OK
```

Test baru `tests/test_streams_http.py` (server HTTP lokal; tanpa internet):

- HLS master memilih variant 800.000, gabungan 3 segmen high persis,
  `kind=stream-hls`, sha256 cocok
- `--max-segments 2` → `partial=true`, isi 2 segmen pertama persis
- Playlist DRM (`EXT-X-KEY METHOD=SAMPLE-AES`) → ditolak
  `UnsupportedSource`, tidak ada berkas keluaran
- DASH SegmentTemplate: video terbaik + audio; segmen uji palsu bukan
  MP4 valid sehingga mux gagal aman → video utama + audio terpisah
  (isi keduanya persis gabungan init+segmen; bila mux berhasil di
  lingkungan lain, test menerima jalur `dash-muxed-ffmpeg-copy`)
- Halaman berisi kandidat `.m3u8` → hasil gabungan segmen high
- Feed RSS enclosure → payload berkas persis
- Helper: prioritas scan (stream > file), parse URL FTP

**Internet nyata — HLS Mux:**
`https://test-streams.mux.dev/x36xhzz/x36xhzz.m3u8` dengan
`--max-segments 3` → `x36xhzz.ts`, **25.004.000 byte**, `segments=3`,
`partial=true`, byte pertama `0x47` (sinkron TS), dan
`ffprobe` membaca format **`mpegts`**.

## Bug ditemukan trial & diperbaiki dalam putaran M2 ini

1. **Parser DASH:** elemen `<SegmentTemplate/>` kosong bernilai falsy di
   Python sehingga operator `or` membuangnya. Diperbaiki dengan cek
   `None` eksplisit.
2. **Klasifikasi HLS:** CDN Mux mengirim `Content-Type: audio/mpegurl`;
   cabang generik `audio/*` menandainya `direct-file` sehingga playlist
   terunduh mentah sebagai berkas .m3u8. Ditambahkan
   `audio/mpegurl`/`audio/x-mpegurl`/`application/mpegurl` ke tipe HLS,
   dengan regresi test. Setelah perbaikan probe melaporkan
   `stream-hls` dan unduhan menghasilkan `.ts` di atas.

## Batas jujur M2 ini

- **Torrent/magnet, SFTP, cloud, git** tetap dideteksi lalu
  `UnsupportedSource` (butuh engine/lib pihak ketiga; PRD M2/M3).
- **FTP live belum teruji** terhadap server FTP nyata di sesi ini (hanya
  parse URL + jalur kode `ftplib`); server uji lokal tidak dibuat untuk
  FTP. Jangan dibaca sebagai "FTP terverifikasi".
- **DASH `SegmentTimeline`** belum didukung (error eksplisit, bukan gagal diam).
- DASH/HLS terenkripsi DRM (`EXT-X-KEY` non-NONE,
  `ContentProtection`) **ditolak eksplisit**; tidak ada bypass DRM/auth.
- Mux DASH→MP4 bergantung ffmpeg terpasang; bila tidak ada/gagal,
  keluaran tetap video (+audio terpisah) dan `stream_note` mencatatnya.
- Scan halaman hanya mengikuti kandidat media yang **eksplisit di markup**;
  halaman tanpa kandidat dilaporkan jujur, tidak ditebak.
- Trial internet HLS memakai batas 3 segmen (cuplikan); stream penuh
  tidak diunduh pada uji ini, dan angka kecepatan tidak diklaim.
- Belum: extractor situs (`yt-dlp` dkk., M3), TUI (M4), GUI, browser
  extension; belum ada remote repo.
