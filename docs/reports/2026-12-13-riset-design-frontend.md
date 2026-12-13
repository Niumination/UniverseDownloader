# Riset desain frontend web GUI (13 Desember 2026)

**Objek:** `universedownloader/web/static/` — FastAPI + HTML/CSS/JS vanilla,
tanpa build step, tanpa framework.
**Tujuan:** satu brief yang bisa langsung dieksekusi untuk mengrapikan tampilan
tanpa menambah dependensi.

---

## 0. Ringkasan keputusan

1. **Arah:** "observatorium unduhan" — konsol gelap yang tenang, satu aksen
   ion-blue, status selalu warna **+** label. Bukan glassmorphism di semua
   permukaan.
2. **Token:** satu `tokens.css` semantik (warna, tipe, ruang, bentuk, gerak),
   nilai modern (`color-mix`, `clamp`) hanya di balik `@supports` dengan
   fallback sRGB.
3. **Layout:** grid 12 kolom → 1 kolom; form 8 + rail status 4; job sebagai
   kartu `auto-fit`; tabel antrean jadi kartu di container sempit.
4. **Komponen:** sembilan komponen inti lengkap dengan state
   (hover/fokus/disabled/loading/empty/error) dan fokus dua-cincin.
5. **Performa:** vanilla, tanpa CDN/webfont, ikon SVG inline, SSE untuk progres
   (fallback polling), update DOM ter-key, `content-visibility` untuk daftar
   panjang, `backdrop-filter` hanya di overlay.

---

## 1. Bahan lokal

### Skill desain/frontend yang ditemukan

| Lokasi | Isi |
| --- | --- |
| `~/.config/opencode/skills` | hanya `ast-grep` — **tidak ada** skill desain/UI/CSS |
| `zv-rea-uncen` (seluruh tree) | **tidak ada** `SKILL.md` |
| `~/Desktop/Niumination/skills/design/` | `frontend-design`, `ui-ux-pro-max`, `accessibility`, `web-accessibility-wcag`, `dark-theme-a11y`, `responsive-ui-audit`, `impeccable`, `web-ui-audit-measurement`, `pick-ui-library`, `seo`, `generative-ui-openui`, `mobile-viewport-remediation` |
| `~/Desktop/Niumination/skills/software-development/` | `web-dashboard-maintenance`, `live-ui-audit` |
| `~/Desktop/Niumination/skills/ecosystem/` | `emil-design-eng`, `animation-vocabulary` |

Catatan: skill-skill itu ada sebagai materi di disk, **bukan** terpasang di
sesi OpenCode ini (daftar skill sesi hanya `ast-grep`, `brainstorming`,
`hyperframes*`, `opencode`, dll.). Jadi dipakai sebagai referensi bacaan, bukan
lewat tool `skill`.

### Tool mesin

| Ada | Tidak ada |
| --- | --- |
| `python3`, `pip3`, `rg`, `git` (+ `.venv` proyek) | `node`, `npm`, `npx`, `bun`, `deno`, `pnpm`, `yarn`, `sass`, `playwright` |

Konsekuensi: **tidak ada** build step CSS/JS, **tidak ada** uji visual otomatis.
Semua perubahan harus jalan dengan CSS/JS native dan diverifikasi manual di
browser. Ini sejalan dengan aturan "vanilla, tanpa CDN".

---

## 2. Referensi lokal: anichin-dl

Sumber: `projects/anichin-dl/anichin_dl/web/static/` (`tokens.css` 60 baris,
`style.css` 2003 baris, `index.html` 334 baris).

### Pola yang layak ditiru

- **Satu file token** (`tokens.css`): palet, skala tipe, skala ruang, radius,
  durasi/easing, dan tinggi layout (`--topbar-h`) dalam satu `:root`.
  Nama token pendek dan semantik (`--ink`, `--panel`, `--jade`, `--line`).
- **Motion language tunggal**: `--dur-fast: 180ms`, `--dur-base: 320ms`,
  `--ease: cubic-bezier(0.22, 1, 0.36, 1)`; dipakai konsisten di semua
  transisi.
- **Disiplin `:focus-visible`**: outline global, lalu
  `button:focus:not(:focus-visible) { outline: none; }`; ada blok
  `@media (forced-colors: active)`.
- **Skeleton shimmer** yang dimatikan di `prefers-reduced-motion`, dan
  `content-visibility: auto` + `contain-intrinsic-size` untuk grid panjang.
- **Kartu kosong in-line** dengan glyph, judul, satu kalimat, aksi.
- **Thumbnail `loading="lazy"`**, `aria-hidden` pada ikon dekoratif,
  `aria-pressed` pada tombol segmented, `aria-live="polite"` untuk status.

### Yang tidak perlu ditiru

- 5 file CSS + GSAP + Three.js untuk sebuah UI unduhan — beban tanpa manfaat.
- Overlay empty-state `position: fixed` menutupi seluruh layar; untuk viewer
  unduhan, empty state sebaiknya in-line agar konteks tidak hilang.
- Tipografi display serif untuk aplikasi developer-tool; lebih cocok sans
  sistem + mono untuk data.
- `backdrop-filter` di banyak panel; mahal saat scroll. Batasi ke
  toast/modal/popover.

---

## 3. Arah visual

**Konsol observatorium.** Permukaan hampir hitam dengan sedikit biru dingin,
hierarki lewat kecerahan permukaan (bukan bayangan tebal), satu aksen
ion-blue untuk aksi utama, amber untuk antrean/pause, merah hanya untuk gagal,
mint untuk selesai. Data (URL, ukuran, kecepatan, log) selalu monospace;
label dan judul sans. Kerapatan tinggi tapi bernapas: baris tabel 36–40px,
padding kartu 16–20px.

Prinsip:

- **Warna hanya untuk state dan aksi.** Bukan dekorasi.
- **Garis tipis > bayangan.** `1px` border `--line` sebagai pemisah utama.
- **Angka rata dan stabil.** Ukuran/kecepatan pakai `font-variant-numeric:
  tabular-nums`.
- **Gerak menjelaskan perubahan.** Progress dan masuknya item; tidak ada
  animasi hias.

---

## 4. Palet dan token

```css
/* tokens.css — satu sumber: warna, tipe, ruang, bentuk, gerak. Tanpa build step. */
:root {
  color-scheme: dark;

  /* --- permukaan & garis (sRGB fallback) --- */
  --bg: #070b13;
  --bg-elev: #0b1220;
  --surface-1: #0f1728;
  --surface-2: #141f34;
  --surface-3: #1b2942;
  --line: rgba(122, 162, 255, 0.16);
  --line-strong: rgba(122, 162, 255, 0.32);

  /* --- teks --- */
  --text: #e9eefb;
  --text-muted: #9aa8c4;
  --text-faint: #6d7c9b;

  /* --- aksen & status --- */
  --accent: #6ea8fe;        /* ion — aksi utama, tautan, fokus */
  --accent-2: #9b8cff;      /* hanya gradien logo, bukan UI */
  --accent-ink: #06101e;    /* teks di atas aksen */
  --accent-soft: rgba(110, 168, 254, 0.14);
  --ok: #3ddc97;
  --warn: #f2c14e;
  --bad: #ff6b6b;
  --focus: #a7c8ff;

  /* --- tipografi --- */
  --font-ui: ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI",
    Roboto, "Helvetica Neue", Arial, sans-serif;
  --font-mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas,
    "Liberation Mono", monospace;

  --fs-2xs: 10.5px;                                   /* eyebrow/label mikro */
  --fs-xs: 11.5px;                                   /* badge, header tabel */
  --fs-sm: 12.5px;                                   /* hint, log, meta */
  --fs-base: clamp(14px, 0.2vw + 13.4px, 15px);       /* body, input */
  --fs-md: clamp(15.5px, 0.3vw + 14.8px, 17px);       /* judul kartu */
  --fs-lg: clamp(18px, 0.6vw + 16px, 22px);           /* judul seksi */
  --fs-xl: clamp(22px, 1vw + 19px, 28px);             /* judul halaman */
  --fs-display: clamp(28px, 2.2vw + 21px, 40px);      /* brand/hero saja */
  --lh-tight: 1.15;
  --lh-base: 1.5;
  --lh-loose: 1.7;
  --tracking-label: 0.08em;

  /* --- ruang (skala 4px) --- */
  --space-1: 4px;  --space-2: 8px;  --space-3: 12px; --space-4: 16px;
  --space-5: 20px; --space-6: 24px; --space-7: 32px; --space-8: 40px;
  --space-9: 48px; --space-10: 64px;
  --gutter: clamp(16px, 4vw, 32px);
  --page-max: 1200px;

  /* --- bentuk --- */
  --r-xs: 6px; --r-sm: 10px; --r-md: 14px; --r-lg: 20px; --r-pill: 999px;

  /* --- gerak --- */
  --dur-1: 120ms;  /* hover/press */
  --dur-2: 180ms;  /* fokus/expand */
  --dur-3: 320ms;  /* progress/toast */
  --dur-4: 600ms;  /* view transition */
  --ease-out: cubic-bezier(0.22, 1, 0.36, 1);
  --ease-in-out: cubic-bezier(0.65, 0, 0.35, 1);

  /* --- bayangan (hemat) --- */
  --shadow-1: 0 1px 2px rgba(0, 0, 0, 0.4);
  --shadow-2: 0 12px 32px rgba(0, 0, 0, 0.35);
}

/* Turunan modern hanya bila didukung; nilai di atas tetap jadi fallback. */
@supports (color: color-mix(in oklch, white, black)) {
  :root {
    --line: color-mix(in oklch, var(--accent) 16%, transparent);
    --line-strong: color-mix(in oklch, var(--accent) 32%, transparent);
    --accent-soft: color-mix(in oklch, var(--accent) 14%, transparent);
    --text-muted: color-mix(in oklch, var(--text) 62%, var(--bg));
    --text-faint: color-mix(in oklch, var(--text) 42%, var(--bg));
  }
}

@media (prefers-reduced-motion: reduce) {
  :root { --dur-1: 0.01ms; --dur-2: 0.01ms; --dur-3: 0.01ms; --dur-4: 0.01ms; }
}
```

Aturan pakai: warna mentah hanya boleh muncul di `tokens.css`. Komponen selalu
memakai token semantik (`--surface-1`, `--text-muted`, `--ok`), tidak pernah
hex langsung.

---

## 5. Skala tipografi

| Token | Ukuran | Pemakaian |
| --- | --- | --- |
| `--fs-2xs` | 10.5px | eyebrow, label mikro uppercase + `--tracking-label` |
| `--fs-xs` | 11.5px | badge, header tabel, chip kecil |
| `--fs-sm` | 12.5px | hint, log, meta job, status |
| `--fs-base` | 14–15px | body, input, tombol, sel tabel |
| `--fs-md` | 15.5–17px | judul kartu (`h2`) |
| `--fs-lg` | 18–22px | judul seksi |
| `--fs-xl` | 22–28px | judul halaman |
| `--fs-display` | 28–40px | hanya brand/hero |

Mono hanya untuk: URL, path output, ukuran/kecepatan, ID job, isi log.
Semua angka metrik: `font-variant-numeric: tabular-nums`.

---

## 6. Spacing, radius, motion

| Aspek | Skala | Aturan |
| --- | --- | --- |
| Spacing | 4, 8, 12, 16, 20, 24, 32, 40, 48, 64 | gap antarkartu `--space-4`; padding kartu `--space-5`; jarak field `--space-2` |
| Radius | 6 (chip kecil), 10 (input/tombol), 14 (kartu), 20 (modal), 999 (pill) | tabel & bar progress pakai pill hanya untuk bar |
| Motion | 120 / 180 / 320 / 600ms | hover & press `--dur-1`; fokus/expand `--dur-2`; progress & toast `--dur-3`; view transition hanya progressive `--dur-4` |
| Properti animasi | `transform`, `opacity`, warna, `border-color` | progress pakai `transform: scaleX()` (compositor), bukan `width` |
| Reduced motion | `@media (prefers-reduced-motion: reduce)` | matikan shimmer, slide, dan view transition; pertahankan perubahan state instan |

```css
@media (prefers-reduced-motion: no-preference) and (prefers-reduced-transparency: no-preference) {
  .card { transition: border-color var(--dur-2) var(--ease-out); }
}
```

---

## 7. Struktur layout

```
┌─ topbar sticky ────────────────────────────────────────────────────────────┐
│ ↓ UniverseDownloader   v0.x   ● sehat   engine: aria2   output: ~/Downloads │
├─ main (max 1200px, grid 12 kolom, gap 16) ─────────────────────────────────┤
│ ┌ form card (span 8) ────────────────────┐ ┌ rail status (span 4) ────────┐ │
│ │ textarea URL (mono, auto-grow 3–8)      │ │ status mesin + health        │ │
│ │ baris: mode · chip sumber · opsi      │ │ output folder (truncate)      │ │
│ │ actions: Probe  Tambah  Unduh  Jalankan│ │ engine torrent · versi       │ │
│ │ preview / probe output (collapsible)   │ │ antrean ringkas (3 angka)     │ │
│ └───────────────────────────────────────┘ └──────────────────────────────┘ │
│ ┌ discover card (span 8) ────────────────┐ ┌ log (span 4, sticky) ────────┐ │
│ │ preset · jumlah · URL override         │ │ <pre role="log">             │ │
│ │ daftar item: thumb 96×54 + meta + aksi  │ │ max-height 320px, mono 12px  │ │
│ └───────────────────────────────────────┘ └──────────────────────────────┘ │
│ ┌ job aktif (span 12) ────────────────────────────────────────────────────┐ │
│ │ kartu job auto-fit minmax(320px, 1fr)                                   │ │
│ └─────────────────────────────────────────────────────────────────────────┘ │
│ ┌ antrean (span 12) ──────────────────────────────────────────────────────┐ │
│ │ tabel: status · URL · output · hasil/error · aksi                       │ │
│ └─────────────────────────────────────────────────────────────────────────┘ │
└────────────────────────────────────────────────────────────────────────────┘
```

- **Topbar:** brand + versi + dot health + dua badge (engine, output). Badge
  `max-width` + ellipsis + `title`.
- **Breakpoint:** `@media (min-width: 1024px)` untuk grid 12 kolom;
  di bawahnya satu kolom. Rail status turun menjadi strip ringkas di atas form.
- **Mobile (< 640px):** action bar form jadi sticky di bawah
  (`position: sticky; bottom: env(safe-area-inset-bottom)`) berisi
  Tambah/Unduh/Jalankan; tombol sekunder masuk `details`.
- **Container queries:** kartu job dan item discover mendengarkan lebar
  container, bukan viewport:
  `@container job (min-width: 420px) { ... }`.
- **Log:** `details` terbuka di desktop, tertutup di mobile; `role="log"`,
  `aria-live="polite"`, maksimum 300 baris (sudah ada di `app.js`).

---

## 8. Inventaris komponen

| Komponen | Anatomi & ukuran | State | Catatan a11y |
| --- | --- | --- | --- |
| **Tombol** | tinggi 36px (sm 28px); padding 8–16px; radius 10; ikon 16–18px + gap 8 | default, hover, active (`translateY(1px)`), disabled (`opacity .5`), loading (spinner inline + teks tetap) | `<button>` asli; `:focus-visible` dua cincin; loading pakai `aria-busy="true"` + `disabled`; jangan hapus label saat loading |
| **Input** (text, number, textarea, select) | tinggi 36px; radius 10; border `--line`; latar `--bg-elev` inset; label 12.5px di atas; hint di kanan label | default, hover, fokus, invalid, disabled | `<label for>`; hint & error via `aria-describedby`; `aria-invalid`; textarea mono untuk URL |
| **Chip** | pill; dot 7px + label 11.5–12px; padding 4–10px | interaktif (hover, `aria-pressed`), status (`teruji` mint, `terbatas` amber, `belum` abu), disabled | chip status non-interaktif = `<span>`; chip pilihan = `<button aria-pressed>`; status tidak hanya warna — teks tetap ada |
| **Tabel** | header uppercase 11.5px sticky; baris 36–40px; URL mono `max-width` + ellipsis + `title`; kolom aksi rata kanan | row hover, baris terpilih, kosong, error | `<caption class="sr-only">`; `th scope="col"`; di container < 640px ubah ke daftar kartu dengan label per sel |
| **Progress** | track 6–8px pill; fill gradient aksen; meta di bawah (ukuran · kecepatan · sisa) | determinate, indeterminate (shimmer), paused (amber), failed (merah), done (mint) | `role="progressbar"` + `aria-valuemin/max/now` + `aria-valuetext` ("12 MiB dari 40 MiB · 30%"); update via `transform: scaleX()` |
| **Card** | `--surface-1`; border 1px; radius 14; padding 16–20; header flex (judul + aksi); tanpa shadow di daftar | default, hover (border menguat), dense (padding 12) | jangan jadikan seluruh kartu tombol; heading nyata (`h2`) untuk landmark |
| **Toast** | fixed bawah tengah; pill; mono 12px; max 3 tumpuk; `role="status"` | info 4s, error 8s (dismiss manual), enter/exit `--dur-3` | `aria-live="polite"`; error kritikal pakai `role="alert"`; jangan andalkan toast untuk error form |
| **Skeleton** | shimmer gradient; bentuk meniru baris tabel, kartu job, item discover; `aria-hidden="true"` | animasi 1.4s; mati saat reduced motion | container `aria-busy="true"`; jangan tampilkan skeleton selamanya — batas 10s lalu empty/error |
| **Empty state** | in-line; glyph SVG 32–40px; satu kalimat 13px; aksi opsional | per konteks: antrean kosong, tidak ada item terbaru, log kosong | teks biasa, bukan heading palsu; tidak `position: fixed` |

Ikon: inline SVG `viewBox="0 0 24 24"`, `fill="none"`, `stroke="currentColor"`,
`stroke-width="1.6"`, `stroke-linecap="round"`, `aria-hidden="true"`; tombol
ikon wajib punya `aria-label` atau teks tersembunyi.

```html
<!-- chip status: warna + teks, bukan warna saja -->
<span class="chip chip--ok"><span class="dot" aria-hidden="true"></span>teruji</span>

<!-- tombol ikon: label tetap ada untuk pembaca layar -->
<button class="btn btn--icon" type="button" aria-label="Batal unduh" data-cancel="j_42">
  <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>
</button>
```

---

## 9. Aksesibilitas

Target: **WCAG 2.2 AA**, dengan arah ke 2.4.13 (Focus Appearance, AAA).

- **Kontras:** teks ≥ 4.5:1, teks besar ≥ 3:1, komponen/fokus ≥ 3:1.
  Verifikasi pada latar sebenarnya (computed style), bukan hanya nilai CSS —
  jebakan khas tema gelap transparan.
- **Target ukuran (2.5.8):** minimal 24×24px; tombol kecil 28px tinggi atau
  padding tak terlihat 4px.
- **Fokus:** `:focus-visible` dengan cincin dua warna
  (`box-shadow: 0 0 0 2px var(--bg), 0 0 0 4px var(--focus)`) agar terlihat di
  semua permukaan; jangan pernah `outline: none` tanpa pengganti.
- **Status bukan warna saja:** dot + teks ("gagal"), progress + angka.
- **Live region:** satu `role="status"` untuk transisi status job; **bukan**
  setiap tick 1 detik. Log: `role="log"` + `aria-live="polite"`.
- **Form:** label eksplisit, error di bawah field, `aria-invalid`,
  `aria-describedby`; placeholder bukan label.
- **Tabel:** caption tersembunyi, `th scope`, kolom URL bisa di-copy penuh.
- **Keyboard:** urutan DOM logis, skip link ke `#main`, `details/summary`
  native, semua aksi bisa tanpa hover.
- **Reflow:** 320px & zoom 200% tanpa scroll horizontal; tabel berubah jadi
  kartu.
- **Gerak:** hormati `prefers-reduced-motion`; tidak ada autoplay video
  (`preload="metadata"`, `muted`, `playsinline`).
- **Forced colors:** border nyata dan ikon `currentColor`; sediakan blok
  `@media (forced-colors: active)`.
- **Bahasa:** `lang="id"` di `<html>`; istilah teknis di dalam `<code>`.

---

## 10. Strategi performa

**Anggaran kasar** (lokal): CSS ≤ 25KB gzip, JS ≤ 20KB gzip, HTML ≤ 15KB,
LCP < 1s, INP < 100ms, CLS < 0.05.

- **Tanpa CDN, tanpa webfont.** Font sistem (`--font-ui`/`--font-mono`),
  tidak ada `@import` eksternal.
- **Ikon SVG inline.** Sprite `<symbol>` di awal `<body>` (satu definisi),
  dipakai `<svg><use href="#i-plus"/></svg>`; `currentColor` mengikuti teks.
- **CSS native.** Satu file dengan `@layer reset, tokens, base, layout,
  components, utilities`; nesting native; `clamp()`; `:has()` untuk state form
  (`field:has(input:invalid)`); container queries untuk komponen;
  `color-mix()` di balik `@supports`.
- **JS vanilla.** Modul ES2022, tanpa framework. Fetch dengan
  `AbortController`; debounce input; `template` + `cloneNode`/`DocumentFragment`
  untuk daftar.
- **Update DOM ter-key, bukan `innerHTML` per detik.** Saat ini
  `refreshJobs()` menimpa seluruh daftar tiap 1 detik. Simpan node per
  `job.id`, update hanya teks progress/kecepatan dan `transform`.
  Keuntungan: fokus, video/preview, dan selection tidak hilang.
- **Progres push, bukan poll.** PRD FR-32 sudah menjanjikan stream event:
  pakai `EventSource` (`/api/events`) bila tersedia, fallback polling 2 detik;
  hentikan saat `document.hidden` (sudah ada di `app.js`).
- **Media.** Thumbnail `loading="lazy" decoding="async"` + `aspect-ratio`
  eksplisit; preview video baru dimuat via `IntersectionObserver`;
  `/api/thumb` di-cache HTTP.
- **Daftar panjang.** `content-visibility: auto` +
  `contain-intrinsic-size` pada baris/kartu di luar viewport.
- **Efek mahal.** `backdrop-filter` hanya toast/modal/popover; jangan di kartu
  yang ikut scroll.
- **Service worker.** Cache shell berversi; `/api/*` selalu network; static
  pakai stale-while-revalidate. Jangan cache respons dinamis.
- **Jaringan.** Pastikan gzip/brotli aktif di uvicorn; ETag untuk
  `/api/sources` yang stabil.
- **Ukur.** DevTools Performance + Lighthouse lokal (tanpa Playwright di mesin
  ini, verifikasi manual). Tidak ada klaim "cepat" tanpa angka.

---

## 11. Urutan implementasi yang disarankan

1. Ekstrak `tokens.css` dari `style.css` sekarang; ganti semua hex literal
   komponen dengan token.
2. Rapikan layout grid + topbar + sticky action bar mobile.
3. Ganti render job/queue ke DOM ter-key; tambah skeleton & empty state
   in-line.
4. Tambah toast, fokus dua cincin, `aria-live`, dan audit kontras.
5. Opsional: SSE progres, view transition untuk buka/tutup log,
   `content-visibility` bila daftar > 50.

## 12. Batasan riset

- Tidak ada tool CSS/JS terpasang di mesin ini (`node`, `sass`, `playwright`
  tidak ada), jadi tidak ada build atau tangkapan layar otomatis.
- Skill desain hanya tersedia sebagai materi di `Niumination`, tidak
  terpasang di sesi ini.
- Rekomendasi browser-support mengacu pada status Baseline 2025–2026:
  container queries, `:has()`, `clamp()` dan `color-mix()` sudah aman;
  View Transitions tetap progressive enhancement dengan `@supports`.
