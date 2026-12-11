# Penemuan daftar terbaru per sumber (12 Desember 2026)

**Tujuan:** seperti anichin-dl yang menampilkan rilis terbaru/hari sebelumnya,
di sini tiap sumber bisa diminta 10–20 item terakhirnya.

## Mekanisme (`universedownloader/discover.py`)

Satu bentuk keluaran (`DiscoverItem`: judul, URL, thumbnail, durasi, tanggal,
sumber), tiga cara mengambil:

| metode | sumber | cara |
|---|---|---|
| `feed` | RSS/Atom (podcast, berita, feed channel) | parse XML, ambil entri teratas; enclosure menang atas link |
| `archive` | Archive.org | `advancedsearch.php`, urut `addeddate desc` |
| `ytdlp` | apa pun yang didukung yt-dlp (YouTube, drama China, situs dewasa) | `yt-dlp -J --flat-playlist --playlist-end N` |

Preset di `registry.py` (`DISCOVER`): Archive.org film/audio, podcast, YouTube
pencarian, YouTube channel (unggahan terbaru), channel dewasa, daftar drama.
CLI: `universedownloader discover <url> [--method …] [--limit 10..50]`.
API: `GET /api/discover?preset=…&limit=…[&url=…]`.

GUI: kartu **Terbaru** — pilih sumber, jumlah (10/20), URL override opsional;
daftar tampil dengan thumbnail, tanggal, durasi, tombol **+ antrean**.

## Bukti live (12 Des 2026)

- Archive.org (`mediatype:(movies)`, limit 5): 5 item, urut `addeddate`
  (2026-12-11 20:50, 20:48, …) — sempat kosong karena bug `urlencode`
  list tanpa `doseq`; diperbaiki, lalu lolos.
- Podcast (Simplecast feed, limit 4): 4 episode terbaru dengan tanggal,
  judul, dan URL enclosure mp3.
- YouTube channel `@YouTube/videos` (limit 4): 4 unggahan terbaru dengan
  judul + durasi.
- YouTube pencarian `ytsearch5:` (limit 5): 5 hasil.
- GUI: preset `archive-baru` → **20 item** tampil di kartu Terbaru,
  nol error console.

## Catatan jujur

- **YouTube trending/“populer hari ini” tidak bisa dienumerasi**: URL
  `/feed/trending` sekarang diarahkan ke beranda dan gagal di yt-dlp.
  Yang tersedia: unggahan terbaru channel, playlist, dan pencarian. Ini
  dicatat juga di preset GUI.
- Situs drama AI (Hongguo/Douyin/Mango TV) berbasis aplikasi/login;
  preset drama memakai URL daftar/serial yang bisa ditempel operator.
- Situs dewasa: preset channel/model memakai yt-dlp; halaman daftar per
  situs berbeda-beda sehingga URL-nya operator yang menentukan.
- Feed yang tidak menyediakan enclosure hanya menghasilkan tautan halaman;
  item tanpa target diunduh dilewati.
