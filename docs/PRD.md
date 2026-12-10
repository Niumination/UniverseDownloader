# PRD — UniverseDownloader

**Proyek:** `UniverseDownloader`
**Repo:** `zv-rea-uncen/projects/UniverseDownloader`
**Versi dokumen:** 0.1 (draft)
**Tanggal:** 3 Desember 2026
**Bahasa:** Bahasa Indonesia
**Status:** Tugas pertama — PRD; belum ada kode

---

## 1. Ringkasan

**UniverseDownloader** adalah aplikasi **downloader universal**: satu aplikasi
yang bisa mengunduh **apa pun dari internet** — file langsung apa pun, video,
audio, gambar, dokumen, arsip, halaman web, stream, torrent/magnet, dan sumber
lain yang bisa diakses — dengan satu pintu masuk, antrean yang andal, dukungan
resume, dan output yang teratur. Antarmuka utama **TUI + CLI**, dengan inti
sebagai library yang bisa dipakai ulang.

Tagline internal: *satu URL masuk, file keluar; apa pun yang bisa dijangkau,
bisa diunduh.*

## 2. Masalah yang diselesaikan

- Saat ini pengguna butuh banyak tool terpisah: `curl`/`wget` untuk file,
  `yt-dlp` untuk video, `gallery-dl` untuk gambar, klien torrent untuk magnet,
  `aria2` untuk multi-koneksi, per tool konfigurasi berbeda, tanpa antrean
  terpadu, tanpa resume lintas sumber, tanpa penamaan/layout output seragam.
- Tidak ada satu aplikasi yang menerima **sembarang** sumber dari internet,
  mendeteksi jenisnya, memilih mesin terbaik, lalu mengunduh dengan antrean,
  retry, resume, dan verifikasi integritas.

## 3. Tujuan (Goals)

1. **Universal input:** satu kolom/argumen menerima URL apa pun (http/https,
   ftp, sftp, magnet, torrent, jalur cloud share, halaman web, stream).
2. **Any content type:** tidak membatasi ekstensi/MIME; file apa pun yang
   bisa dijangkau publik bisa diunduh utuh.
3. **Reliability:** resume parsial, retry dengan backoff, checksum/ukuran
   terverifikasi, antrean tahan crash (state di disk).
4. **Mesin terbaik per sumber:** adapter/extractor yang memilih mesin tepat;
   fallback ke mesin generik HTTP bila tidak ada extractor spesifik.
5. **Teratur:** penamaan & layout output bisa diatur template; metadata
   disimpan; tidak ada file setengah tulis (atomic rename dari `.part`).
6. **Praktis:** CLI + TUI lintas platform (Linux/macOS/Windows), offline-first
   core, tanpa telemetry.

### Kriteria sukses (ukur)

- ≥ 95% unduhan file langsung selesai utuh (checksum cocok) pada kondisi
  jaringan normal; file rusak tidak pernah diam-diam dilaporkan sukses.
- Resume: unduhan terputus di 50% lalu dilanjutkan menghasilkan file identik
  dengan unduhan penuh (verifikasi hash).
- Satu perintah untuk mengunduh sembarang URL yang diuji dalam test matrix.
- Extractor spesifik menangani kasus nyata (situs video/gambar umum) tanpa
  pengguna mengonfigurasi apa pun; sumber tak dikenal jatuh ke fallback HTTP
  yang tetap mengunduh file bila ada link file.
- Antrean tahan restart aplikasi; tidak ada job hilang.

## 4. Non-goals (batas)

- **Tidak melanggar DRM.** Konten ber-DRM (mis. layanan streaming berbayar
  dengan enkripsi) tidak bisa diunduh; aplikasi tidak menyediakan bypass DRM.
- **Tidak menyediakan kredensial.** Unduhan di balik login hanya dengan
  cookie/header yang **diberikan pengguna sendiri** (opsional, tersimpan
  aman, tidak di-commit). Aplikasi tidak membobol auth, tidak scraping data
  pribadi, tidak melanggar ToS/Hak Cipta pengguna; kepatuhan pengguna adalah
  tanggung jawab pengguna.
- Bukan editor media, bukan komposer video (sibling project `anichin-dl` /
  HyperFrames memenuhi domain lain), bukan klien torrent penuh (boleh
  mendelegasikan ke engine torrent), bukan cloud sync storage.
- Tidak ada telemetry dan tidak ada pengumpulan data pengguna.

## 5. Pengguna target

- **Pengguna desktop** yang ingin satu tool untuk mengunduh apa pun.
- **Power user / admin** yang membutuhkan antrean massal, rate limit, retry,
  output teratur, CLI untuk otomasi (cron, script, agent).
- **Developer/agent** yang memakai UniverseDownloader sebagai library
  (`core` API) atau memanggil CLI dari skill/agent.

## 6. Cakupan sumber (source coverage)

Tingkat dukungan (target, verifikasi implementasi per source):

| Tingkat | Sumber |
|---|---|
| **Core (MVP)** | `http://`, `https://` direct link ke **file apa pun** (apa pun ekstensi/MIME, chunked, redirect, resume `Range`); URL halaman web yang langsung menunjuk file; `.torrent`; `magnet:` (delegasi ke engine torrent); `ftp://`, `ftps://`; `sftp://` (kredensial pengguna); `file://` lokal; `data:` URI |
| **Extractor (v1)** | Halaman situs umum video/audio/gambar/dokumen via extractor (gaya `yt-dlp`/`gallery-dl`); streaming `.m3u8` (HLS), `.mpd` (DASH), `.ts`; situs cloud share publik; git repo; RSS/feed enclosure; podcast feeds |
| **Opsional/lanjut** | Browser-extension handoff; clipboard watch; scheduled downloads; tautan dari situs di balik login dengan cookie pengguna; S3-compatible endpoint dengan kredensial pengguna |

"Apapun dari internet" berarti **apa pun yang bisa dijangkau mesin dan boleh
diakses**; batas keras hanya Non-goals §4.

## 7. Fitur fungsional

### 7.1 Input & klasifikasi

- **FR-01** Terima satu URL, banyak URL, atau file daftar URL (`.txt`).
- **FR-02** Normalisasi URL; validasi skema; tolak skema berbahaya.
- **FR-03** **Klasifikasi sumber otomatis**: `direct-file`, `web-page`,
  `stream-hls`, `stream-dash`, `torrent`, `magnet`, `ftp`, `sftp`, `cloud`,
  `git`, `feed`, `unknown` → pilih adapter.
- **FR-04** Probe ringan (HEAD/GET kecil, `Content-Type`, `Content-Length`,
  `Content-Disposition`, `Accept-Ranges`) sebelum unduhan penuh.
- **FR-05** Fallback: sumber tak dikenal → mesin HTTP generik; halaman web
  tanpa extractor spesifik → scan tautan file obvious (opsional).
- **FR-06** **Media sniffing halaman (fallback):** scan `<video>/<source>/
  <track>`, atribut `src`/`data-*`, konfigurasi player JS untuk menemukan
  kandidat stream/file sebelum menyerah; (detail FR-19).

### 7.2 Unduhan inti

- **FR-10** Unduh file apa pun; streaming ke `.part`, **atomic rename** saat
  selesai; tidak pernah menulis setengah file sebagai "selesai".
- **FR-11** **Resume**: lanjut dari byte terakhir bila server mendukung
  `Range`; state antrean di disk; aman dari crash/kill.
- **FR-12** **Retry** dengan exponential backoff + jitter; batas percobaan
  bisa diatur; membedakan error permanen (404) vs sementara (5xx/timeout).
- **FR-13** **Multi-koneksi paralel** per file + konkurensi antrean banyak
  file; rate limit (bandwidth) dan rate limit request; jitter.
- **FR-14** **Verifikasi integritas**: ukuran; checksum jika server/sumber
  memberi (ETag hash, `.sha256`, `.md5`, `.sig`); hash hasil selalu dihitung
  dan dilaporkan.
- **FR-15** **Dedup**: skip file yang sudah ada dan identik; nama konflik
  dibuat unik (tidak overwrite silent).
- **FR-16** Headers kustom; cookie file pengguna (opsional, opt-in); user
  agent; proxy; timeout; redirect policy; TLS verify (default on).
- **FR-17** Redirect & mirror: ikuti redirect; dukung daftar mirror/fallback
  URL per job; (inspirasi: `anichin-dl` mirrors + host health).
- **FR-18** **Dynamic segmentation kuat (pola IDM):** split file N segmen,
  multi-koneksi paralel, re-split dinamis + reassign koneksi idle; reuse
  koneksi persistent tanpa re-login per chunk; butuh server
  `Accept-Ranges: bytes` + `Content-Length`; fallback single-stream bila
  tidak; (lihat `docs/reports/2026-12-03-riset-idm-uc-browser-downloader.md`).
- **FR-19** **Media sniffing / grabber (pola IDM + UC Browser):** sniff
  trafik halaman & pemain; deteksi kandidat stream (`Content-Type`
  `video/*`/`audio/*`/`application/x-mpegURL`/`application/dash+xml`;
  ekstensi `.mp4 .webm .mkv .m3u8 .mpd .ts .flv .mp3 .m4a .aac`;
  `<video>/<source>/<track>`; konfigurasi JS player; HLS `.m3u8` / DASH
  `.mpd`; segmen `.ts`/`.m4s`; `blob:`/MSE → sniff segmen jaringan, bukan
  URL `blob:`); tampilkan pilihan kualitas; unduh **tanpa opsi download
  resmi hanya bila stream boleh diakses & tidak di-DRM**; **tidak bypass
  DRM/auth**; batas konten tetap berlaku.
- **FR-20** **Session capture opt-in (aman):** teruskan cookies/referer/
  user-agent/header relevan dari browser/pemain untuk akses yang sah;
  **tidak** mengambil kredensial; **tidak** menyimpan secret di repo/log;
  kredensial hanya milik pengguna; (inspirasi IDM Integration Module).
- **FR-21** **Rekonstruksi streaming + remux:** HLS baca master/media
  playlist, unduh segmen berurutan (`.ts`/`.m4s`), pilih satu variant
  konsisten, remux FFmpeg `-c copy` ke MP4 bila codec cocok; DASH unduh
  video + audio terpisah lalu mux; **ClearKey** hanya bila bukan DRM;
  **tidak** Widevine/PlayReady/FairPlay; integritas segmen + laporan.

### 7.3 Output

- **FR-24** **Template nama & path**: variabel (nama sumber, judul, domain,
  tanggal, ekstensi, id, indeks); sanitasi nama file lintas platform.
- **FR-25** Folder output konfigurasi; layout per domain/sumber opsional.
- **FR-26** Simpan **metadata** (`.json`) per unduhan: URL asal, waktu,
  headers relevan, hash, ukuran, mesin yang dipakai; tidak menyimpan secret.
- **FR-27** Pilihan sidecar: subtitle, thumbnail, deskripsi, nfo (bila
  source menyediakan).

### 7.4 Antrean & kontrol

- **FR-30** Antrean persisten; tambah/hapus/reorder; pause/resume per job
  & global; batalkan; retry job gagal; retry-all.
- **FR-31** Status per job: `queued`, `probing`, `downloading`, `paused`,
  `completed`, `failed`, `skipped`, `cancelled`; progress bytes/%/speed/ETA.
- **FR-32** Event/progress stream untuk frontend & agent (JSON lines / API).

### 7.5 Antarmuka

- **FR-40** **CLI**: `universedownloader <url...> [options]`; subperintah
  (`add`, `queue`, `pause`, `resume`, `cancel`, `list`, `config`, `check`);
  output `--json`; exit code jelas; bash/zsh/fish completion.
- **FR-41** **TUI** (Textual-style seperti `anichin-dl`): cari/tempel URL,
  lihat klasifikasi, antrean, progress real-time, kontrol pause/resume,
  filter, log.
- **FR-42** **Library API** (`core`) untuk embedding; stabil semver.
- **FR-43** (opsional v2) GUI desktop; (opsional) browser extension;
  (opsional) **Agent Skill** packaging sesuai standar Agent Skills agar
  agent AI bisa memanggil aplikasi.

### 7.6 Konfigurasi

- **FR-50** Config file (TOML/JSON) + env vars + flag CLI; precedence
  flag > env > file > default; profil bernama; path template; secret hanya
  via file aman/env, **tidak** di repo.

## 8. Kebutuhan non-fungsional

- **Reliability:** tidak ada kehilangan data; state konsisten; recovery
  otomatis; tidak pernah mengklaim sukses tanpa verifikasi (repo rule:
  "angka nyata, bukan 'seharusnya jalan'").
- **Performance:** streaming konstan memori (tidak load file ke RAM); throughput
  mendekati kapasitas jaringan; konkurensi efisien.
- **Security:** HTTPS verify default; tidak menyimpan secret di repo/log;
  sanitasi path traversal dari nama file sumber (anti zip-slip); tidak
  mengeksekusi konten unduhan; dependency di-pin + audit.
- **Cross-platform:** Linux, macOS, Windows; path handling benar.
- **Offline-first core:** inti unduhan tidak butuh layanan eksternal; hanya
  target internet.
- **Observability:** log terstruktur; tidak ada secret di log; `--json`.
- **i18n:** UI Bahasa Indonesia + English; pesan error jelas.

## 9. Arsitektur (rekomendasi)

```
UniverseDownloader
├── core/                # library: classifier, probing, scheduler, queue, integrity, naming
│   ├── source/          # adapters per skema/situs (plugin)
│   ├── engine/          # mesin unduhan (http, stream, torrent, ftp, sftp) + wrapping engine eksternal
│   └── store/           # state antrean di disk, metadata, config
├── cli/                 # frontend CLI
├── tui/                 # frontend TUI (Textual)
└── adapters/            # paket extractor pihak ketiga (opsional)
```

- **Prinsip:** reuse, jangan re-implement 1000 extractor. Bangun **core
  queue/progress/verification/output** sendiri; **delegasikan** extractor
  situs ke engine open-source yang matang.
- **Mesin kandidat** (pilih & pin versi saat implementasi; verifikasi
  lisensi & perilaku, bukan asumsi): **yt-dlp** (video/audio/stream,
  1000+ site extractor, lisensi Unlicense), **gallery-dl** (gambar/galeri),
  **aria2** (multi-protokol multi-koneksi), **libtorrent** (torrent/magnet),
  **curl/httpx** (HTTP), **FFmpeg** (remux/repair stream, bukan sumber).
- **Adapter interface** seragam: `probe(url) -> SourceInfo`,
  `plan(url, options) -> Job[]`, `download(job, ctx) -> Result`.
- **Plugin** extractor bisa ditambah tanpa menyentuh core.

### Prior art di workspace ini

- **`/Users/zaryu/outputs/anichin-dl`** (`anichin-dl v0.1.0`, git, remote
  `github.com/Niumination/anichin-dl`, Python 3.10+, **Textual** TUI + CLI,
  `textual`/`requests`/`beautifulsoup4`, venv `.venv`): downloader Donghua
  Sub Indo dari anichin.moe dengan antrean (`jobs.py`), resume, **mirrors +
  host health** (`mirrors.py`, `health.py`), `__main__.py` CLI, `tui.py`,
  cache `~/.cache/anichin-dl/hosts.json`, tests. **Bukan** universal — tapi
  konvensi TUI/CLI, job model, mirror fallback, health, testing bisa dijadikan
  referensi; pengalaman TUI Downloader sebelumnya.
- Konvensi repo `zv-rea-uncen`: proyek di `projects/`, repo terpisah,
  `.gitignore`, `ecosystem.json`, `docs/registry/project-catalog.md`,
  `docs/reports/`, status jujur (lihat `docs/reports/` di proyek lain).

## 10. Tech stack (rekomendasi awal)

> Final setelah spike teknis; **pin versi** & verifikasi saat implementasi.

- **Bahasa:** **Python 3.11+** (simetris dengan `anichin-dl`, ekosistem
  extractor kuat, TUI Textual matang) — alternatif **Rust** bila prioritas
  single-binary/performance. Rekomendasi awal: **Python**.
- **CLI:** `argparse`/`typer`; **TUI:** `textual`.
- **HTTP:** `httpx` (async, HTTP/2) atau `requests`; resume `Range`.
- **Engine:** `yt-dlp` (lib), `gallery-dl`, `aria2` (RPC), `libtorrent`.
- **Media:** FFmpeg (remux/repair, opsional).
- **State:** SQLite (antrean persisten) + file metadata JSON.
- **Packaging:** `pyproject.toml`, venv, `pipx`/`uv`; single binary opsional.
- **Testing:** `pytest`, `pytest-asyncio`, respx/httpx mock, test server
  lokal; matrix source test; `hypothesis` untuk naming/sanitasi.
- **CI:** lint (`ruff`), type (`mypy`), test, build lintas OS.

## 11. Skills yang dicari & tersedia

Permintaan: *cari skill yang bisa digunakan di lokal atau dapatkan dari
internet.* Temuan (3 Desember 2026, diverifikasi di mesin ini; internet via
GitHub/skills.sh; `websearch` tidak menghasilkan, `webfetch` berhasil):

### 11.1 Skill lokal (terpasang di mesin ini)

Registry OpenCode di sesi ini + `~/.config/opencode/skills/` +
`~/.claude/skills/` (10 `SKILL.md` + built-in). Relevansi untuk proyek ini:

| Skill | Lokasi | Relevansi untuk UniverseDownloader |
|---|---|---|
| **media-use** | `~/.config/opencode/skills/media-use`, `~/.claude/skills/media-use` (+ built-in) | **Paling relevan.** "Agent Media OS": resolve BGM/SFX/gambar/ikon/logo/voice/LUT ke file lokal; generate TTS/music/image; transcription/captions; background removal; operasi media cut/reframe; ledger. Tapi **scope HyperFrames**; bisa jadi komponen opsional "resolve media", bukan universal downloader. |
| **hyperframes** + `hyperframes-*` (9) | `~/.config/opencode/skills/hyperframes*`, `~/.claude/skills/hyperframes*` | Komposisi/render video HyperFrames. **Tidak** untuk unduhan universal; hanya relevan bila output diarahkan ke pipeline video. |
| **hyperframes-registry** | sama | Mencari/memasang blok registry HyperFrames. Tidak relevan. |
| **reverse-engineer-anything** / **leanrea** | `~/.claude/skills/...` + built-in | Reverse engineering binary/site; **tidak** downloader. Bisa membantu analisis extractor nanti, bukan unduhan. |
| **opencode** | built-in | Konfigurasi OpenCode itu sendiri. Tidak relevan. |
| **composio** | `~/.config/opencode/skills/composio` + built-in | Integrasi app (Gmail/Slack/GitHub/dll). Tidak relevan. |
| **report** | built-in | Lapor issue OpenCode. Tidak relevan. |
| **pptx-html-fidelity-audit** | `~/.config/opencode/skills/...` | Tidak relevan. |
| **V pin-map** (`web-crawler`, `forge`, `output-routing`, `carrier-reset`, `media-use`, `malware-*`, dll.) | instruksi global, **bukan** skill terpasang | `web-crawler`/`forge`/`output-routing` **tidak ada** sebagai `SKILL.md` di mesin ini; `media-use` ada. Jangan diasumsikan bisa dipanggil. |

**Kesimpulan lokal:** **tidak ada skill "universal downloader" siap pakai.**
Yang paling dekat: `media-use`. Sisanya tidak relevan.

### 11.2 Skill dari internet (bisa ditarik)

- **Standar Agent Skills:** [agentskills.io]; folder + `SKILL.md` frontmatter
  (`name`, `description`). Registry publik: **[skills.sh]** (`npx skills add
  <owner/repo> [--skill <name>]`, `npx skills find ...`); **[anthropics/skills]**
  (GitHub, ~204k★, Apache-2.0, `/plugin marketplace add anthropics/skills`);
  **vercel-labs/skills**. Contoh `anthropics/skills` ships `skill-creator`.
- **PRD:** **`mattpocock/skills` → `to-prd`**
  `npx skills add https://github.com/mattpocock/skills --skill to-prd`
  — *"Synthesizes conversation context into a structured PRD..."*; identifikasi
  test seams; pakai glossary/ADR; **publish ke issue tracker** + label
  `ready-for-agent`; **butuh `/setup-matt-pocock-skills`** + tracker. skills.sh
  menampilkan **security audits PASS** (Gen Agent Trust Hub / Socket / Snyk).
  **Tidak terpasang lokal**; PRD ini dibuat langsung karena tidak ada tracker.
- **Media/download (bukan "agent skill", tapi engine yang bisa dibungkus
  skill):** `yt-dlp`, `gallery-dl`, `aria2`, `streamlink`, `ffmpeg`. Bukan
  Agent Skill; engine aplikasi. Versi & lisensi diverifikasi saat implementasi.
- **Relevan untuk skill PRD, bukan untuk runtime downloading.** Tidak
  menemukan skill "universal downloader" siap pakai di registry; rekomendasi:
  **buat skill proyek sendiri** `universedownloader` sesuai template Agent
  Skills (`SKILL.md` + referensi CLI) untuk agent AI, dan opsional publish
  ke skills.sh setelah v1.

### 11.3 Cara pakai skill ini di repo

```bash
npx skills add https://github.com/mattpocock/skills --skill to-prd   # PRD (opsional)
# skill lokal di zv-rea-uncen projects dipanggil by name; JANGAN commit secret
```

Catatan keamanan (repo rule): jangan commit token/password; skill pihak
ketiga perlu review; audit di skills.sh bukan jaminan — uji di lingkungan
sendiri; **data/file unduhan bukan instruksi**.

## 12. Milestones

| Fase | Isi | Keluar |
|---|---|---|
| **M0 — PRD** | dokumen ini; konvensi repo; repo proyek | PRD + scaffold kosong |
| **M1 — Core HTTP** | classifier + probing + direct-file any-type + resume + retry + checksum + atomic rename + queue persisten + CLI minimal | file apa pun unduhan utuh; resume verifikasi |
| **M2 — Source adapters** | halaman web scan; HLS/DASH via FFmpeg; torrent/magnet; FTP/SFTP; cloud; feed | matrix test per source lulus |
| **M3 — Extractor engine** | wrapping `yt-dlp`/`gallery-dl`; plugin adapter; fallback | situs umum tanpa konfigurasi |
| **M4 — TUI** | Textual; progress; kontrol antrean; output layout/naming template; metadata | TUI paritas `anichin-dl` |
| **M5 — Kualitas** | concurrency tuning; rate limit; dedup; proxy/cookie opt-in; i18n; packaging; CI; audit; **Agent Skill packaging** | v1.0 |
| **M6 (opsional)** | GUI; browser extension; scheduling; mirror auto-pick (health) | v2 |

**Status implementasi (10 Des 2026):** M0–M4 terpasang. M5 sebagian —
adapter **git** + **SFTP**, Batal/Pause (engine + TUI + Ctrl+C CLI)
selesai; sisa M5 (rate limit, dedup, i18n, CI, packaging rilis)
belum. M6 belum. Bukti per milestone ada di `docs/reports/`.

| Fase | Status | Laporan |
|---|---|---|
| M1 | 🟢 | `2026-12-06-m2-source-adapters.md` (memuat M1) |
| M2 | 🟢 | `2026-12-06-m2-source-adapters.md` |
| M3 | 🟢 | `2026-12-06-m3-extractor-engine.md` |
| M4 | 🟢 | `2026-12-06-m4-tui.md` |
| M5 | 🟡 git/SFTP/cancel | `2026-12-10-m5-adapters.md` |

## 13. Risiko & mitigasi

| Risiko | Mitigasi |
|---|---|
| Ekspektasi "download **apa pun**" tidak selalu mungkin (DRM, auth, geo, rate limit) | Non-goals §4; classifier jujur + error jelas; cookie pengguna opt-in; mirror fallback |
| Ketergantungan engine eksternal berubah/istirahat | pin versi; adapter interface; fallback HTTP generik; test matrix |
| Situs memblokir bot / rate limit | rate limit + jitter + backoff; header/cookie pengguna; robots-aware mode; jangan hammer |
| Legal/Hak Cipta/ToS | tidak menyediakan DRM bypass; tidak mengambil kredensial; dokumen kepatuhan; keputusan pengguna |
| Nama file berbahaya dari sumber (path traversal/zip-slip) | sanitasi + batasi ke output dir; tidak eksekusi konten |
| Secret bocor | tidak simpan di repo/log; file aman/env; repo rule zv-rea-uncen |
| Scope creep | MVP M1 dulu; Non-goals ketat |

## 14. Keamanan & hukum

- Tidak ada DRM bypass; tidak ada pembobolan auth; kredensial hanya milik
  pengguna, opt-in, tidak di-log/di-commit.
- Tidak ada telemetry; tidak menyimpan secret; log tersanitasi.
- Kepatuhan Hak Cipta/ToS/lisensi konten = tanggung jawab pengguna; aplikasi
  menyediakan mekanisme, bukan izin.
- Tidak menyalin data pribadi/ASN atau output sensitif ke repo publik
  (repo rule zv-rea-uncen).
- Dependency pihak ketiga di-pin + lisensi dicek; skill pihak ketiga di-review.

## 15. Pertanyaan terbuka

1. **Python vs Rust** sebagai bahasa final? (rekomendasi awal Python +
   Textual, simetris `anichin-dl`.)
2. **Engine utama:** wrapping `yt-dlp` + `gallery-dl` + `aria2` vs engine
   sendiri + plugin? (rekomendasi reuse.)
3. **Nama final & branding**; spelling repo "UniverseDownloader" (koreksi
   typo "UniverseDonwloader"). 
4. **Remote repo:** buat GitHub repo `Niumination/UniverseDownloader` atau
   org lain? Sekarang `git init` lokal, remote belum di-set. **Operator**
   perlu diberi tahu agar katalog Niumination diperbarui.
5. **Daftar source matrix** final untuk v1; prioritas situs/extractor.
6. **DRM policy** wording final legal.
7. **Lisensi** proyek (MIT/Apache-2.0/GPL) — bergantung engine yang di-bundle.
8. **UI scope**: TUI-only MVP vs GUI later; lokasi output default.

## 16. Verifikasi (repo zv-rea-uncen)

Sesuai `AGENTS.md`, sebelum melaporkan selesai:

```bash
git -C ~/Desktop/zv-rea-uncen status --short
git -C ~/Desktop/zv-rea-uncen/projects/UniverseDownloader status --short
# build/test proyek saat sudah ada kode; kalau belum, tulis satu baris
# jujur "belum ada kode / build belum diverifikasi".
```

**Status honesty (tugas ini):** hanya PRD + scaffold repo; **belum ada kode
aplikasi**; build/test **belum diverifikasi**; engine & versi **belum
dipin**; belum ada remote; belum ada commit kode.

## 17. Referensi

- Prior art workspace: `/Users/zaryu/outputs/anichin-dl` (anichin-dl v0.1.0,
  `github.com/Niumination/anichin-dl`, Textual TUI + CLI, jobs/resume,
  mirrors + host health).
- Konvensi repo: `zv-rea-uncen/AGENTS.md`, `ecosystem.json`,
  `docs/registry/project-catalog.md`.
- Agent Skills: <https://agentskills.io>, <https://github.com/anthropics/skills>,
  <https://skills.sh>, <https://github.com/vercel-labs/skills>.
- PRD skill: <https://skills.sh/mattpocock/skills/to-prd>,
  <https://github.com/mattpocock/skills>.
- Engine kandidat (verifikasi versi/lisensi saat implementasi): `yt-dlp`,
  `gallery-dl`, `aria2`, `libtorrent`, `streamlink`, `FFmpeg`, `curl`, `wget`.
