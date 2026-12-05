# Uji Coba Putaran 2 — 6 Desember 2026

**Lanjutan dari:** `2026-12-06-uji-coba-m1.md` (19 tests)
**Server:** lokal port 8902, payload deterministik `UVTRIAL2-` × 200.000
= 1.800.000 byte, sha256 `7f5b381084799a9bafb32c50c9584312e3fffedf5b3a42da8fa16b0fe0871e2d`
**Internet:** `raw.githubusercontent.com`, `gnu.org`, `example.com`, Google (putaran 1)

## Hasil

| Uji | Hasil nyata |
|---|---|
| HEAD 405 (`/head405`) | probe fallback GET-range probe → `direct-file`, `supports_range=true`; download ok, 1.800.000 byte sha256 cocok |
| Header wajib tanpa header | gagal jujur exit 1 (`multi-segmen gagal: segmen 1 gagal: range status 403`); `.part` tertinggal untuk resume, bukan file selesai palsu |
| Header wajib dengan `--header "X-Uvd-Trial: yesval"` | ok 1.800.000 byte sha256 cocok |
| Tanpa Content-Disposition (`/nodispfile.dat`) | nama dari URL, ok sha256 cocok |
| Chunked (tanpa Content-Length) | probe `content_length=null`, download single-stream ok 1.800.000 byte sha256 cocok, `verified_size=null` (jujur: tak ada total) |
| **Drop koneksi di tengah (bug ditemukan)** | putaran pertama uji: gagal `ukuran tidak cocok: diunduh 300000 != total 1800000` — single-stream menganggap EOF putus sebagai selesai bersih, tanpa retry |
| **Perbaikan drop** | `_download_single` kini cek `written < total` → `OSError short read` → retry loop resume via `Range` dari `.part`. Uji drop ulang: ok 1.800.000 byte sha256 cocok, `.part` hilang |
| Regresi test drop | ditambahkan `test_drop_mid_download_retries_and_resumes`; suite kini **21 tests OK** |
| Dua download paralel (2 proses CLI) | keduanya ok, sha256 cocok |
| **Install venv nyata** | `python3 -m venv` + `pip install -e .` sukses; entry point `universedownloader 0.1.0` terpasang; download via entry point terinstall ok sha256 cocok. (Putaran 1 belum diverifikasi; sekarang terverifikasi.) |
| Internet `README.rst` (raw.githubusercontent, 8.920 byte) | ok `verified_size=true`; **identik byte-per-byte dengan curl** (sha256 `c13615d8…53f2`) |
| Internet `gpl-3.0.txt` (gnu.org, 35.149 byte) | ok; **identik dengan curl** (sha256 `3972dc97…b36986`) |
| Internet `example.com/` probe | `web-page`; URL 404 probe melaporkan `status=404` (bukan sukses diam-diam) |

## Bug kedua ditemukan & diperbaiki (klasifikasi git)

- URL uji internet awal salah pilih: `.../LICENSE.txt` pada repo CPython
  memang **404** (curl: 14 byte `404: Not Found`) — bukan bug downloader.
- Saat diuji, klasifikasi memberi `git` untuk
  `raw.githubusercontent.com/...` karena hint substring `.git` menabrak
  awal domain `.github...`. **Perbaikan:** git hanya bila host persis
  `github.com`/`gitlab.com`/`bitbucket.org` atau path berakhiran `.git`.
  Regresi `test_git_host_vs_raw_file` ditambahkan.
- Catatan jujur: file tanpa ekstensi + `text/plain` (mis. `.../LICENSE`)
  terklasifikasi `unknown` — tetap bisa diunduh di M1 (`unknown` termasuk
  downloadable), tapi tidak sekuat file berekstensi; kandidat perbaikan
  classifier di milestone berikutnya, bukan blocker M1.

## Batas putaran 2 (jujur)

- Server chaos lokal adalah simulator buatan; perilaku jaringan nyata
  (packet loss, captive portal, TLS reset) belum teruji.
- Belum: situs streaming/video nyata (`pornhub.com` dll), HLS/DASH remux,
  torrent/magnet, FTP/SFTP, cloud, TUI, browser extension. Di M1 sumber
  itu dideteksi lalu `UnsupportedSource`.
- Internet yang teruji: 3 file langsung kecil (Google PNG putaran 1,
  README.rst, GPL). Bukan uji throughput/kecepatan; angka kecepatan
  tidak diklaim.
- Field `retries` di `DownloadResult` masih selalu 0 (retry internal
  berjalan; penghitung belum diisi ke hasil).
- Artefak uji di folder temp sesi; server uji dimatikan setelah uji.
