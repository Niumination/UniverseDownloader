# Adaptasi struktur situs untuk penemuan daftar (12 Desember 2026)

**Masalah:** tiap situs berbeda struktur — HTML listing, API JSON, playlist
yt-dlp, feed XML, halaman app-only. Satu metode tidak pernah cukup.

## Solusi

### 1. Profil situs (`universedownloader/sites.py`)

Tabel 11 keluarga situs: host, metode utama, dan pola tautan item untuk
halaman listing (`listing_re`), plus pola media generik sebagai cadangan.
Contoh: Wikimedia `/wiki/File:`, Tencent `/x/(page|cover)/`, Pornhub
`/view_video.php?viewkey=`, XVideos `/video...`, YouTube `watch?v=`.

### 2. Scan listing HTML (`discover_html`)

Parser `html.parser` stdlib (tanpa dependensi): kumpulkan `<a>` yang cocok
dengan pola profil (atau ekstensi media generik), dedupe, ambil N pertama,
judul dari teks anchor.

### 3. Tangga adaptif (`discover`)

Mencoba berurutan sampai ada hasil, lalu mencatat `extra.metode`:

1. metode utama profil (atau jenis URL: archive/feed/ytdlp),
2. `ytdlp` flat playlist,
3. `html` listing,
4. `feed`.

Semua gagal → `RuntimeError` dengan ringkasan tiap metode (tidak ada
kegagalan senyap). Preset GUI yang berbasis yt-dlp kini `auto`, jadi
fallback ikut aktif; Archive.org dan feed tetap eksplisit.

## Bukti

```bash
.venv/bin/pytest -q        # 102 passed

# live, 12 Des 2026:
# archive.org (API)                    -> 5 item addeddate desc
# podcast feed                         -> 4 episode + enclosure
# youtube @YouTube/videos              -> 4 unggahan terbaru
# ytsearch                             -> 5 hasil
# commons.wikimedia.org Category       -> yt-dlp gagal, HTML fallback -> 5 File:
# pornhub.com/model/zoe_ph            -> yt-dlp flat playlist -> 5 video terbaru
```

## Batas jujur

- HTML listing hanya menghasilkan judul + URL; thumbnail/tanggal tidak
  selalu ada di markup listing.
- Halaman listing yang dirender JavaScript (mis. sebagian halaman Tencent)
  bisa kosong -> dilaporkan sebagai error gabungan, bukan hasil palsu.
- Konten di balik login/usia tetap butuh cookies milik pengguna.
- YouTube trending tetap tidak bisa dienumerasi; channel/playlist/pencarian bisa.
