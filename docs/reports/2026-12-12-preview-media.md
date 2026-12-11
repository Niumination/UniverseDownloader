# Pratinjau media di GUI web (12 Desember 2026)

**Tujuan:** setiap pilihan/URL yang akan diunduh tampil sebagai gambar atau
potongan video di GUI, bukan teks saja.

## Acuan & riset

- **anichin-dl** (`projects/anichin-dl`): pola poster di frontend
  `thumbSrc(ep) -> /api/thumb?u=...` dengan proksi+cache di server dan
  fallback placeholder. Pola itu diterapkan di sini.
- **yt-dlp** info dict: field `thumbnail`, `title`, `duration`, `ext`,
  `extractor` dipakai untuk metadata pratinjau.
- **ffmpeg/ffprobe** (terpasang di mesin ini): poster video = satu bingkai
  pada detik awal (maks. 1/3 durasi), di-cache.

## Yang dibangun

`universedownloader/web/server.py`:

- `GET /api/thumb?u=` — proksi gambar remote, cache
  `.universedownloader/thumbs/`, wajib `image/*`, batas 15 MiB, menolak
  skema non-http(s) dan host privat/loopback (penjaga SSRF).
- `GET /api/media?path=` — menyajikan berkas **hanya di bawah folder
  output** (path traversal ditolak 403), mendukung Range untuk pemutar.
- `GET /api/preview?path=` — gambar → URL langsung; video → URL + poster
  bingkai pertama (`ffmpeg`, cache per path+mtime+size); lainnya → `other`.
- `POST /api/probe` kini menyertakan `extract` best-effort
  (judul/thumbnail/durasi/extractor); kegagalan extractor tidak
  menggagalkan probe HTTP.

Frontend (`web/static/`):

- Setelah **Probe**: panel pratinjau gambar (bila thumbnail ada) + meta
  judul · durasi · extractor.
- Job **selesai**: `<img>` untuk gambar, `<video controls poster>` untuk
  video (poster dari server), diisi sekali per path.
- Chip/mode sumber tetap seperti sebelumnya.

## Bukti

```bash
.venv/bin/pytest -q
# 86 passed

# browser dalam aplikasi (127.0.0.1:8765):
# probe commons.wikimedia.org File:Example.ogg -> meta "Example · 6 dtk · wikimedia.org"
# probe v.qq.com -> meta "vqq-video video #q326831cny0 · vqq:video"
# unduh HLS bipbop_4x3 -> job 590037d0afcd completed
#   path bipbop_4x3_variant.ts -> /api/preview kind=video,
#   poster .universedownloader/thumbs/ed2fb48e….jpg terpasang di <video>
```

## Skill yang dipakai

Tidak ada skill khusus GUI di ekosistem ini maupun Niumination
(satu-satunya kandidat adalah skill browser bawaan sesi). Dipakai:
skill **browser** untuk membuka & memeriksa GUI, dan alur **forge**
sebagai build default.

## Batas jujur

- Pratinjau gambar hanya muncul bila sumber menyediakan thumbnail;
  situs tanpa thumbnail hanya menampilkan metadata.
- Pemutaran `.ts` HLS di Chromium bergantung codec; poster selalu tampil.
- Thumbnail remote diambil same-origin lewat proksi: host privat ditolak,
  tetapi tetap butuh jaringan.
