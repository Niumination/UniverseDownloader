# GUI web (stack anichin-dl) + adapter cloud/torrent (12 Desember 2026)

**Sebelumnya:** M5 awal (`aab988c`) — git/SFTP/Batal.
**Stack acuan:** `anichin-dl` (`projects/anichin-dl`) — server FastAPI lokal +
frontend statis PWA, dengan shell native Tauri di lapisan luar.

## Yang dibangun

### 1. GUI web lokal (`universedownloader/web/`)

Meniru pola anichin-dl: satu server FastAPI lokal menyajikan frontend
statis dan API JSON. Shell native (Tauri) **belum** dibawa.

- `web/server.py` — `create_app(output_dir)`, `serve(...)`:
  - `GET /` frontend, `/static/*`, `favicon.svg`, `manifest.webmanifest`, `sw.js`
  - `GET /api/health` — versi, folder output, daftar kind, engine torrent
  - `POST /api/probe` — probe satu URL (kind non-HTTP dilaporkan tanpa jaringan)
  - `GET/POST /api/queue`, `DELETE /api/queue/{id}`, `POST /api/queue/clear`,
    `POST /api/queue/run` — antrean persisten yang sama dengan CLI/TUI
  - `POST /api/download` — unduh langsung di thread latar
  - `GET /api/jobs`, `POST /api/jobs/{id}/cancel`, `POST /api/jobs/clear`
  - Runner antrean tunggal; bind default `127.0.0.1` (GUI lokal, bukan layanan).
- `web/static/` — `index.html`, `style.css`, `app.js` (vanilla, tanpa build),
  `manifest.webmanifest`, `sw.js` (cache shell; API selalu jaringan), `favicon.svg`.
- CLI: `universedownloader web [-o DIR] [--host H] [--port P] [--open]`.
- Extra `web = ["fastapi>=0.110", "uvicorn>=0.29"]`; `httpx` masuk extra `dev`
  untuk `TestClient`.

### 2. Sumber cloud (`universedownloader/cloud.py`)

- Provider dari host: Google Drive, Dropbox, OneDrive, MediaFire, Pixeldrain,
  GoFile, Terabox, Mega.
- Normalisasi tautan langsung: Drive `uc?export=download&id=`, Dropbox `dl=1`,
  OneDrive `download=1` (path `/download` dikenali).
- Jalur: tautan langsung dulu; bila ditolak, extractor yt-dlp.
- Mega dilaporkan eksplisit butuh klien khusus (tidak ditebak).

### 3. Torrent/magnet (`universedownloader/torrent.py`)

- Bencode murni Python (decode ketat + encode), parse `.torrent`
  (nama, total, piece length, jumlah piece/berkas, info hash SHA-1,
  tracker, private) dan magnet (`btih` hex/base32, `dn`, `tr`).
- Unduhan oleh engine eksternal: `aria2c`, `transmission-cli`, `webtorrent`.
- Tanpa engine → `UnsupportedSource` dengan perintah pasang yang tepat.
- Routing `download.py`: `cloud` dan `magnet` ditangani sebelum probe HTTP;
  `torrent` setelah probe. `NOT_YET_DOWNLOADABLE` di `source.py` kini kosong.

## Bukti

```bash
.venv/bin/pytest -q
# 76 passed, 1 warning in 31.27s

# server live (uvicorn 127.0.0.1:8799), diuji dengan curl:
# GET /api/health            -> 200 JSON (kinds lengkap, torrent_engine null)
# GET /                    -> 200 (index)
# GET /static/app.js        -> 200
# POST /api/queue           -> 200 job queued
# GET /api/queue            -> 200 1 job
# POST /api/probe (magnet)  -> 200 kind=magnet, note non-HTTP
# GET /api/jobs             -> 200 []
```

Tes baru: `tests/test_web.py` (8), `tests/test_cloud.py` (6),
`tests/test_torrent.py` (9).

## Batas jujur

- **Engine torrent belum diverifikasi live**: tidak ada `aria2c`,
  `transmission-cli`, maupun `webtorrent` di mesin ini, dan `libtorrent`
  tidak punya wheel untuk CPython 3.14. Metadata/parse & pelaporan
  tanpa-engine teruji; jalur unduh engine hanya teruji bentuk kodenya.
- **Cloud live belum diuji end-to-end** (butuh akun/berkas nyata); yang
  teruji: deteksi provider, normalisasi tautan, dan jalur Mega.
- Shell native **Tauri** dari anichin-dl belum dibawa; GUI web bisa
  dipasang sebagai PWA.
- Gallery-dl tetap belum diuji live end-to-end.
