# Riset: Internet Download Manager (IDM) & UC Browser downloader

**Tujuan:** pelajari cara kerja IDM (Windows) dan downloader UC Browser,
terutama bagaimana keduanya bisa mengunduh **video streaming tanpa opsi
download resmi**, lalu petakan mekanisme ke **UniverseDownloader**.
**Proyek:** `zv-rea-uncen/projects/UniverseDownloader`
**Tanggal:** 3 Desember 2026
**Repo PRD:** `docs/PRD.md`

---

## 0. Status verifikasi & kejujuran

- **Sumber:** situs resmi vendor (`internetdownloadmanager.com`,
  `ucweb.com`, di-fetch 3 Dec 2026), pengetahuan publik tentang perilaku
  produk, standar protokol terbuka (HTTP `Range`, HLS, DASH, FFmpeg), dan
  observasi trafik jaringan yang secara umum diketahui. `websearch` tidak
  menghasilkan; `webfetch` situs resmi berhasil.
- **Dokumen vs inferensi vs belum diverifikasi:**

| Tanda | Arti |
|---|---|
| **[dokumen]** | dinyatakan eksplisit di sumber resmi |
| **[perilaku]** | perilaku yang dapat diamati & dilaporkan luas; wajar secara protokol |
| **[inferensi]** | rekonstruksi kerja internal yang masuk akal; **bukan** kode sumber |
| **[belum diverifikasi]** | perlu uji pada target nyata + versi engine final |

- **IDM & UC Browser proprietary.** Keduanya **tidak open-source**; kode
  internal **tidak** dipelajari/dibuka. Tidak ada salinan biner, tidak ada
  reverse engineering di sesi ini. **Tidak** menyalin kode mereka.
- **"Tidak ada opsi download resmi" ≠ tidak ada DRM.** Meski situs tidak
  menyediakan tombol download, konten bisa tetap **di-DRM** (Widevine/
  PlayReady/FairPlay), terenkripsi, di-*geoblock*, atau di balik auth.
  **Tidak ada bypass DRM/auth.** Mekanisme yang dijelaskan hanya menyalin
  apa yang **pemain/klien itu sendiri boleh tampilkan**.
- **Tidak ada klaim angka pasti.** Klaim vendor (mis. IDM "up to 8 times",
  UC "20GB cloud", "1B users") adalah pemasaran **[dokumen]**, bukan
  benchmark independen. Performa bergantung server `Range`, kondisi
  jaringan, ukuran file, throttling.

---

## 1. Internet Download Manager (IDM) — Windows

**Vendor:** Tonec FZE. **Platform:** Windows 7/8/8.1/10/11. **Proprietary.**
**Situs resmi:** `https://www.internetdownloadmanager.com`. Versi publik
terbaru saat fetch: v6.4x (mis. `idman643build19.exe`). **Lisensi
komersial** (trial 30 hari); **tidak** open-source. **[dokumen]**

### 1.1 Apa yang IDM klaim

- *"download accelerator ... increase speeds by up to 8 times"*, resume,
  organize, schedule. **[dokumen]**
- Engine *"uses unique algorithms to receive Internet data in a fastest
  possible way"* + *"innovative **dynamic file segmentation** technology"*.
  **[dokumen]**

### 1.2 Engine download (inti "kenapa bisa cepat")

| Mekanisme | Penjelasan | Tanda |
|---|---|---|
| **Dynamic segmentation** | File dipecah jadi **banyak segmen**; diunduh **paralel multi-koneksi**. **Satu file bisa punya beberapa koneksi bersamaan.** | **[dokumen]** + **[perilaku]** |
| **Segmentasi dinamis / re-split** | *"segments downloaded files dynamically during download process"*; **menyesuaikan ulang** batas segmen; koneksi yang idle/cepat mengambil alih sisa segmen; **menyeimbangkan beban** agar semua koneksi tetap sibuk. | **[dokumen]** + **[inferensi]** |
| **Reuse koneksi** | *"reuses available connections without additional connect and login stages"*; **tidak login ulang per chunk**; koneksi persistent. | **[dokumen]** + **[inferensi]** |
| **HTTP `Range` / byte ranges** | Unduhan paralel + resume butuh **`Accept-Ranges: bytes`** & **`Content-Length`**. Bila server **tidak** dukung `Range` → **fallback single-stream**. Streaming/chunked/unknown-length → tidak bisa multi-segmen. | **[inferensi]** + **[perilaku]** |
| **Rate limit / concurrency** | Atur bandwidth & jumlah koneksi. | **[perilaku]** |
| **Protokol** | HTTP, HTTPS, FTP (+ auth/proxy/cookie). | **[dokumen]** + **[perilaku]** |

**Konsekuensi jujur:** pemisahan 8x adalah **klaim vendor**; speedup
nyata hanya bila server mengizinkan `Range`, tidak membatasi throughput,
dan jaringan kamu bukan penghambat. Server single-thread / API throttling
tetap membatasi. **[belum diverifikasi]**

### 1.3 Resume & integritas

- *"repair broken and resume interrupted downloads due to lost
  connections, network problems, computer shutdowns, or unexpected power
  outages."* **[dokumen]**
- State unduhan + segmen disimpan; saat lanjut, **re-request byte-range
  yang kurang**; verifikasi **ukuran**; **[inferensi]**. (IDM tidak
  selalu menampilkan verifikasi hash kuat; integritas kuat perlu
  checksum sisi server.) **[belum diverifikasi]**
- Partial/temp files + **atomic rename** saat selesai (pola umum;
  penamaan temp IDM internal **[belum diverifikasi]**).

### 1.4 Integrasi browser (kenapa IDM "menangkap" download)

- **"IDM Integration Module" browser extension.** Extension wajib aktif
  agar *"take over downloads from the browsers"* + menu klik-kanan +
  tombol **"Download with IDM"**. **[dokumen]**
- Browser: Chrome, Firefox, Edge, Opera, Safari, + lainnya. **[dokumen]**
- **Multi-select link** → "Download selected files with IDM". **[dokumen]**
- **Dioperkan ke IDM:** URL final + **konteks sesi**: **cookies**,
  **referer**, **user-agent**, headers relevan (auth, accept, origin),
  redirect chain, nama file dari `Content-Disposition`. Inilah kunci unduh
  konten yang **butuh sesi login / hotlink-protection**. **[inferensi]**
  (header pasti yang dikirim **[belum diverifikasi]**; perilaku secara
  umum diketahui.)
- **IDM Grabber / Site Grabber:** crawl halaman, kumpulkan link, unduh
  file tertaut. **[dokumen]**

### 1.5 Media grabber — video streaming **tanpa opsi download resmi**

Ini jawaban inti pertanyaan kamu. IDM bisa mengunduh video yang situs
**tidak sediakan tombol download** karena ia **menangkap stream yang
pemain sendiri minta**, bukan mencari tombol. **[dokumen] + [perilaku] +
[inferensi]**

Mekanisme umum (keluarga "media sniffing"; IDM menyebutnya *video
download panel* + *media grabber*; v6.40 *"Improved media grabber to save
media files from web players"* **[dokumen]**):

1. **Sniff trafik jaringan** halaman; identifikasi request media. **[inferensi]**
2. **Deteksi kandidat stream**, berdasarkan (kombinasi, **[inferensi]**):
   - `Content-Type` seperti `video/*`, `audio/*`, `application/x-mpegURL`
     (HLS `.m3u8`), `application/dash+xml` (DASH `.mpd`), `video/mp2t`
     (`.ts`), `application/octet-stream` ber-ekstensi video;
   - **ekstensi URL** `.mp4 .webm .mkv .m3u8 .mpd .ts .flv .mp3 .m4a .aac`;
   - `<video>` / `<source>`, `<audio>`, `<track>`, atribut `src`,
     `data-*`;
   - **konfigurasi JS player** (JSON di halaman/JS): `file`, `sources`,
     `src`, `playlist`, `hls`, `dash`, manifest URL, `blob:` (lihat catatan
     blob di bawah);
   - **network request** yang diisuer pemain (HLS/DASH segment requests,
     `Range` requests, preflight).
3. **Tampilkan "video download panel"** + pilihan kualitas/format;
   sebagian halaman memerlukan **memulai pemutaran** dulu agar stream
   terpicu. **[perilaku] + [inferensi]**
4. **Unduh + susun:**
   - **File langsung** (`.mp4`/`.webm`/...): unduh apa adanya (multi-segmen
     bila `Range`). **[perilaku]**
   - **HLS (`.m3u8`):** baca manifest (master → pilih variant; media
     playlist), **unduh semua segmen `.ts`/`.m4s`**, urutkan, **remux ke
     MP4** (tanpa re-encode bila codec cocok; FFmpeg `-c copy`); ambil
     key **hanya bila bukan DRM** (lihat §5). **[inferensi] + [perilaku]**
   - **DASH (`.mpd`):** baca manifest, **video + audio terpisah**, unduh
     segmen, **mux bersama**. **[inferensi] + [perilaku]**
   - **Segmen adaptive:** resolusi/quality berubah per segmen; pilih satu
     variant konsisten. **[inferensi]**
5. **Konteks sesi** (cookies/referer/UA) dioper agar segmen boleh diakses.
   **[inferensi] + [perilaku]**
6. **`blob:` / MSE (Media Source Extensions):** pemain menyusun stream di
   memori; **URL `blob:` tidak bisa di-fetch ulang**. Solusi: sniff
   **request segmen asli** di jaringan (bukan `blob:`), atau tangkap
   data segmen. **[inferensi] + [perilaku]**
7. **ClearKey vs DRM:** key clear sederhana bisa berfungsi; **Widevine/
   PlayReady/FairPlay (CDM/EME) TIDAK**. **[inferensi] + known limit]**

**Sumber terbuka setara (bukan kode IDM):** `yt-dlp`, `streamlink`,
`gallery-dl`, `ffmpeg` (`-i m3u8 ... -c copy`), `m3u8-downloader`,
`N_m3u8DL-RE`, `media-downloader`. Ini membuktikan mekanisme (sniff +
segmen + remux) **tanpa** menyalin IDM. **[perilaku]**

### 1.6 Queue, scheduler, kategori, organisasi

- **Built-in Scheduler:** connect/download/disconnect/**shutdown**,
  **queue** sebanyak apa pun, **periodic synchronization**. **[dokumen]**
- **Download categories:** auto-organize per tipe file/situs + custom.
  **[dokumen]**
- Antrean + konkurensi + pause/resume + prioritas. **[perilaku]**

### 1.7 Relevansi pertanyaan **pornhub.com** (ringkas)

- Pornhub (situs dewasa 18+) menyajikan banyak video sebagai **streaming
  tanpa tombol download resmi**; IDM-style **media sniffing** menemukan
  stream-nya **bila pemain memuatnya dan tidak di-DRM**. "Bisa IDM?"
  secara teknis sering **ya**, tapi: **[perilaku] + [inferensi] + belum
  diverifikasi]** untuk situs & versi engine final.
- **Tidak ada bypass DRM/auth.** **ToS Pornhub** umumnya **melarang**
  mengunduh/reproduksi konten tanpa izin; sebagian video diizinkan unduh
  hanya oleh **uploader/pemilik**; konten berlisensi berbeda. Tanggung
  jawab **hukum + Hak Cipta + usia konten** kamu. **[dokumen kebijakan
  situs] + [tanggung jawab pengguna]**
- **Batas keras UniverseDownloader & kebijakan:** **konten seksual yang
  melibatkan minor tidak pernah.** Riset ini **tidak** menambah fitur
  bypass; keputusan kamu tetap tunduk pada hukum lokal & ToS situs.

---

## 2. UC Browser downloader

**Vendor:** UCWeb / 广州市动景计算机科技有限公司 (Alibaba group).
**Platform:** **mobile-first Android** (+ versi lain; sebutan "mobile
browser" **[dokumen]**). **Launched 2004; 1B+ users; 30% share India &
Indonesia** — pemasaran **[dokumen]**. **Proprietary; tidak open-source.**
**Bukan satu binary Windows** seperti IDM.**Situs resmi:** `https://www.ucweb.com`.

### 2.1 Fitur downloader resmi (**[dokumen]**)

- **Built-in video downloader** + *"download manager"* + *"offline viewing"*.
- *"Automatically detects online videos"* + **"one-click high-speed
  downloads"** dari **websites & social platforms**.
- *"Seamless downloading for offline viewing."*
- **20 GB free cloud storage** + **cloud** sync/backup; (lihat §2.4).
- Built-in **VPN**, ad-block, data-saving, video acceleration — **terpisah**
  dari downloader; **tidak** relevan ke bypass konten.

### 2.2 Video sniffing — "download streaming **tanpa opsi download resmi**"

Frasa kamu tepat: UC bisa mengunduh video streaming yang **tidak punya
tombol download resmi**. Mekanismenya **familiar dengan IDM** karena
**sama prinsipnya**, tapi konteks **mobile + seluler + cloud** berbeda.
**[perilaku] + [inferensi]**

- **Browser sendiri memuat stream** untuk pemutaran; UC **mendeteksi**
  media di halaman & trafik (`<video>`, `<source>`, HLS `.m3u8`, DASH
  `.mpd`, segmen, `Content-Type video/*`, konfigurasi player) lalu
  menampilkan **tombol download**. **[inferensi] + [perilaku]**
- **"Tidak ada opsi resmi"** artinya **situs tidak memberi tombol**, bukan
  bahwa stream tidak ada / tidak boleh diambil. Butuh stream **boleh
  diakses** + **tidak DRM**. **[inferensi]**
- Segmen streaming **dikumpulkan + remux** ke file offline (keluarga
  FFmpeg `-c copy`). Kualitas bergantung **variant yang tersedia di
  manifest**; tidak bisa membuat kualitas yang **tidak dikirim** situs.
  **[inferensi] + [perilaku]**
- Konteks sesi (cookies/referer/UA) di-forward; hotlink/auth memerlukan
  sesi valid. **[inferensi] + [perilaku]**
- Batas sama seperti IDM: **tidak bypass DRM**, tidak membobol auth,
  tidak mengekstrak `blob:` yang tidak punya segmen jaringan. **[inferensi]
  + known limit]**

### 2.3 Cloud download — **berbeda dari sniffing lokal**

UC punya **cloud** (`UC cloud`, server-side; storage 20GB **[dokumen]**).
Dua hal terpisah:

- **Sniffing lokal** (§2.2): browser menangkap stream dari perangkat kamu.
- **Cloud download / cloud acceleration:** sebagian operasi diakui lewat
  **server UC**; kemungkinan URL dikirim ke server UC untuk diambil/di-
  proses/di-remux/di-cache; **[inferensi] + [belum diverifikasi]** karena
  tidak diverifikasi pada binary/akun nyata.
- **Implikasi privasi:** cloud relay berarti **URL + kemungkinan metadata**
  lewat infrastruktur pihak ketiga. Kebijakan privasi UC berlaku.
  **UniverseDownloader (PRD §4 & §8) memilih local-only, no telemetry,
  offline-first** — **bukan** cloud relay. Kalau v2 menambah cloud, harus
  opt-in + jelas. **[inferensi] + desain]**
- **Hukum/ToS sama** + ketentuan UC cloud.

### 2.4 Skeptisisme jujur UC

- Proprietary; mekanisme internal **tidak** dapat dikutip dari kode.
- VPN & claim kecepatan = pemasaran; **tidak** berarti bypass situs.
- Keandalan bergantung versi app, situs, jaringan seluler, region, DRM.
  **[belum diverifikasi]**

---

## 3. Perbandingan singkat

| Aspek | IDM (Windows) | UC Browser downloader (mobile) |
|---|---|---|
| Bentuk | **Aplikasi terpisah** + browser extension | **Bawaan browser** mobile |
| Platform | Windows only | Android (mobile-first) |
| Lisensi | Proprietary komersial | Proprietary gratis |
| Multi-koneksi | **Dynamic segmentation** (inti) **[dokumen]** | One-click cepat; akselerasi **[perilaku]** |
| Resume | **Resume/repair** kuat **[dokumen]** | Pause/resume download manager **[perilaku]** |
| Streaming | **Media grabber** HLS/DASH **[dokumen]** | **Auto-detect** streaming tanpa tombol **[dokumen+perilaku]** |
| Sniffing | Sniff trafik + extension + Grabber **[inferensi+dokumen]** | Sniff halaman/trafik **[inferensi+perilaku]** |
| Sesi | Cookie/referer/UA pass **[inferensi]** | Cookie/referer/UA pass **[inferensi]** |
| Cloud | Tidak (lokal) | **Cloud storage + cloud download** **[dokumen+inferensi]** |
| Queue | Scheduler/queue/categories **[dokumen]** | Download manager **[perilaku]** |
| DRM | Tidak bypass | Tidak bypass |
| Open source | Tidak | Tidak |

**Kesamaan inti:** keduanya = **sniff stream yang pemain minta → kumpulkan
(segmen) → remux → simpan**, dengan **konteks sesi**, **tanpa tombol resmi
dan tanpa bypass DRM**. **IDM** unggul **engine multi-koneksi + resume +
queue**; **UC** unggul **sniffing mobile + cloud**.

---

## 4. Pola teknis → pemetaan ke **UniverseDownloader**

Sudah ada di PRD (`docs/PRD.md`); ringkas mapping:

| Pola IDM / UC | Sudah di PRD | Tambahkan / perjelas |
|---|---|---|
| Multi-koneksi paralel per file | FR-13 | — |
| **Dynamic segmentation + re-split idle koneksi** | FR-13 parsial | **FR-18: dynamic segmentation kuat + reassign** |
| Reuse koneksi persistent, tidak re-login per chunk | FR-13 inferensi | **FR-18** |
| `Range` detection + fallback single-stream | FR-04 probing | **FR-18 prasyarat `Accept-Ranges`** |
| Resume + retry + repair | FR-11/12 | — |
| Integritas ukuran + checksum | FR-14 | — |
| **Atomic rename `.part`→final** | FR-10 | — |
| **Browser extension handoff** | FR-43 + §6 opsional | **naik ke v1** (opsional M4) |
| **Media sniffing / grabber** | FR-05 scan + §6 stream + M3 | **FR-19: sniffer eksplisit** (§1.5) |
| **Cookie/referer/UA/header capture opt-in** | FR-16 | **FR-20: session capture aman** |
| **HLS/DASH → segmen + remux** | §6 + engine FFmpeg | **FR-21: stream reconstruction + `-c copy`** |
| `blob:`/MSE → sniff segmen | §6 | **FR-19 catatan** |
| **ClearKey vs DRM** | §4 no bypass | **FR-19 batas** |
| Queue/scheduler/categories | FR-30-32 + M4 | — |
| Rate limit | FR-13 | — |
| **Local-only vs cloud relay** | §4 no telemetry + §8 offline-first | **kontras UC §2.3; tidak menyalin cloud** |
| **Source prior art** `anichin-dl` mirrors + health | §9 | sama semangat sniffing sumber |
| `web-crawler`/`forge` etc. | PRD §11 (sebagian tidak terpasang) | catatan jujur |

---

## 5. DRM, auth, ToS, hukum, batas keras

1. **Tidak ada bypass DRM.** Widevine/PlayReady/FairPlay/EME/CDM → **tidak
   diunduh**. Mekanisme hanya menyalin yang **klien sendiri boleh
   tampilkan**. **[known limit]**
2. **Tidak membobol auth.** Cookie/header pengguna **opt-in**, tidak
   mengambil kredensial, tidak login kecuali kamu beri. **PRD §4.**
3. **Tidak ada opsi resmi ≠ tidak ada hak.** Meski tidak ada tombol,
   **ToS situs & Hak Cipta tetap**. **Pornhub ToS** melarang
   mengunduh/reproduksi tanpa izin; izin unduh hanya dari
   uploader/pemilik; konten berlisensi berbeda. **UC ToS & privasi** +
   cloud relay. Kepatuhan = tanggung jawab kamu. **PRD §14.**
4. **Hukum lokal** (rekaman, privasi, usia konten, pelanggaran Hak
   Cipta, penggunaan stream pihak ketiga) = tanggung jawab kamu.
5. **Konten ilegal tidak pernah.**
6. **BATAS KERAS:** **konten seksual yang melibatkan minor tidak pernah.**
   Tidak ada fitur untuk itu; tidak membangun/menjalankan unduhan seperti
   itu. Sisanya adalah **mekanisme teknis**, bukan izin.

---

## 6. Kesimpulan jujur

- IDM & UC bisa "mendownload tanpa opsi download resmi" karena
  **menangkap stream yang pemain/klien sendiri muat** + **mengumpulkan
  segmen + remux** + **konteks sesi**, **bukan** karena membypass DRM/auth.
  Keduanya **proprietary**; **kode tidak disalin**; mekanisme umum
  (juga di `yt-dlp`/`streamlink`/`ffmpeg` terbuka) yang dipelajari.
- **IDM** = engine **dynamic segmentation + resume + queue** + **browser
  extension** + **media grabber** (Windows, komersial).
- **UC** = **built-in sniffing mobile + one-click** + **cloud** (+VPN/
  privacy pemasaran), **bukan** Windows accelerator seperti IDM.
- **UniverseDownloader** harus membangun **core sendiri** + **adapter
  plugin** + **wrapping engine terbuka** (`yt-dlp`, `gallery-dl`, `aria2`,
  `libtorrent`, `FFmpeg`); **media sniffer** + **session capture** +
  **dynamic segmentation** + **HLS/DASH reconstruction**; **no DRM
  bypass**, **no auth bypass**, **no telemetry**, **local-only**; sumber
  kepatuhan = **operator**; **hard line konten-minor tetap**.
- **Belum ada kode**; **belum ditesting pada `pornhub.com`/situs nyata**;
  engine **belum dipin**; klaim kemampuan **belum diverifikasi**. PRD
  diperbarui dengan FR-18/19/20/21 (lihat §4 & `docs/PRD.md` §7).

## 7. Sumber

- IDM resmi: `https://www.internetdownloadmanager.com` (+ `/features2.html`,
  `/support/segmentation.html`, `/support/idm-grabber/`, `/news.html`,
  Dynamic Segmentation & Performance; **IDM Integration Module**
  Chrome/Firefox/Edge; "Downloading videos from web players"; "Downloading
  from sharing sites"; v6.40 notes). Fetch 3 Dec 2026. **proprietary.**
- UC resmi: `https://www.ucweb.com`. Fetch 3 Dec 2026. **proprietary.**
- Standar terbuka: HTTP `Range`/`Accept-Ranges` (RFC 9110), HLS (RFC 8216),
  DASH (ISO/IEC 23009), FFmpeg remux, MSE/`blob:`, EME/DRM. **[known]**
- Engine terbuka setara: `yt-dlp`, `gallery-dl`, `streamlink`, `aria2`,
  `libtorrent`, `FFmpeg`, `N_m3u8DL-RE`. **[known; versi/lisensi dipin
  saat implementasi]**
- **Tidak** ada sumber kode IDM/UC; **tidak** ada reverse engineering;
  `websearch` kosong; `webfetch` situs resmi berhasil.
