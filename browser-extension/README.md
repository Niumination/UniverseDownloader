# UniverseDownloader Bridge

Ekstensi browser Manifest V3 yang mengirim URL tab aktif ke antrean GUI
lokal **UniverseDownloader** (`POST /api/queue`).

## Berkas

```
browser-extension/
├── manifest.json      MV3: permissions activeTab+storage, host 127.0.0.1:8765
├── background.js      service worker: baca server URL, fetch /api/queue
├── popup.html         UI popup
├── popup.js           baca tab aktif, simpan server, kirim pesan
├── popup.css          tema gelap (token warna sama dengan GUI)
├── icons/
│   ├── make_icons.py  generator PNG murni Python (zlib+struct)
│   └── icon{16,48,128}.png
└── README.md
```

## Pasang (unpacked)

1. Jalankan GUI-nya dulu:

   ```bash
   universedownloader web            # http://127.0.0.1:8765
   # atau port lain (ekstensi harus diubah, lihat "Batas"):
   universedownloader web --port 8791 -o ./downloads
   ```

2. Buka `chrome://extensions` (Chrome/Edge/Brave), aktifkan
   **Developer mode**.
3. Klik **Load unpacked**, pilih folder `browser-extension/`.
4. Sematkan ekstensi, buka tab yang ingin diunduh, klik ikonnya.

## Alur contoh

1. GUI jalan di `http://127.0.0.1:8765`.
2. Buka `https://archive.org/details/BigBuckBunny_124` (atau tautan file apa pun).
3. Klik ikon ekstensi → URL tab tampil → pilih mode `arsip` → **Tambah ke antrean**.
4. Popup menampilkan `✓ 1 job masuk antrean (id …)`; job muncul di kartu
   **Antrean** GUI. Tekan **Jalankan antrean** di GUI untuk mengunduh.

## Kontrak API yang dipakai

```
POST /api/queue
Content-Type: application/json
{"urls": ["https://…"], "mode": "video" | null}

200 → {"added": [{"id": "…", "url": "…", "status": "queued", …}]}
4xx → {"detail": "…"}          (FastAPI)
```

Mode yang ditawarkan popup: `auto`, `langsung`, `video`, `arsip`, `galeri`,
`feed`, `dewasa` (sesuai registry GUI).

Server URL disimpan di `chrome.storage.sync` (default
`http://127.0.0.1:8765`).

## Ikon

Chrome hanya menerima PNG untuk ikon manifest, jadi `icons/make_icons.py`
menggambar raster RGBA kecil (supersampling 4×, gradien aksen, panah unduh)
dan menulis PNG dengan `zlib` + `struct` — tanpa dependensi. Regenerasi:

```bash
python3 icons/make_icons.py
```

## Batas

- **Hanya `127.0.0.1:8765`.** `host_permissions` di manifest mengunci
  `http://127.0.0.1:8765/*`; URL server lain bisa disimpan di popup tetapi
  `fetch` akan diblokir browser. Untuk port/host lain, ubah
  `host_permissions` di `manifest.json` lalu reload ekstensi.
- **Tanpa remote.** Ekstensi tidak menghubungi server GUI yang bukan di
  mesin ini, dan tidak mengirim data ke mana pun selain server yang
  dikonfigurasi.
- **Butuh server GUI berjalan.** Kalau tidak, popup menampilkan pesan
  `Tidak bisa menghubungi http://127.0.0.1:8765 … Pastikan GUI berjalan`.
- **Halaman internal browser** (`chrome://`, `about:`, `devtools:`) tidak
  punya URL yang bisa diunduh; tombol dinonaktifkan.
- Popup memakai `activeTab` (izin sementara setelah klik ikon), bukan
  `tabs` penuh: hanya tab aktif saat popup dibuka yang terbaca.
- Ekstensi ini hanya menambah ke antrean; ia tidak memulai unduhan
  (jalankan lewat GUI / `POST /api/queue/run`).
