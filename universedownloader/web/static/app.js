/* UniverseDownloader web GUI — vanilla JS, tanpa build step. */
"use strict";

const $ = (sel) => document.querySelector(sel);

/* ------------------------------------------------------------ util */
function fmtBytes(n) {
  if (n === null || n === undefined) return "?";
  if (n < 1024) return `${n} B`;
  const units = ["KiB", "MiB", "GiB", "TiB"];
  let v = n, i = -1;
  do { v /= 1024; i++; } while (v >= 1024 && i < units.length - 1);
  return `${v.toFixed(v >= 100 ? 0 : 1)} ${units[i]}`;
}

function fmtSpeed(bps) {
  return bps && bps > 0 ? `${fmtBytes(bps)}/s` : "";
}

function fmtDur(s) {
  if (!s) return "";
  const m = Math.floor(s / 60), ss = Math.round(s % 60);
  return m ? `${m}m ${ss}s` : `${ss}s`;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

const logEl = $("#log");
const logLines = [];
function addLog(msg, level = "info") {
  logLines.push(`${new Date().toLocaleTimeString()}  ${level.toUpperCase().padEnd(5)} ${msg}`);
  while (logLines.length > 300) logLines.shift();
  logEl.textContent = logLines.join("\n");
  logEl.scrollTop = logEl.scrollHeight;
}

const toastBox = $("#toasts");
function toast(msg, level = "info") {
  const el = document.createElement("div");
  el.className = `toast ${level}`;
  el.textContent = msg;
  toastBox.appendChild(el);
  setTimeout(() => {
    el.classList.add("out");
    setTimeout(() => el.remove(), 400);
  }, 4200);
}

/* ------------------------------------------------------------ api */
async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  let body = null;
  try { body = await res.json(); } catch { /* kosong */ }
  if (!res.ok) {
    const detail = body && body.detail ? body.detail : `HTTP ${res.status}`;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return body;
}

/* ------------------------------------------------------------ form */
let registry = null;
let discoverPresets = [];

function renderRegistry(reg) {
  registry = reg;
  $("#mode").innerHTML = reg.modes.map((m) =>
    `<option value="${esc(m.id)}" title="${esc(m.note || "")}">${esc(m.label)}</option>`
  ).join("");
  $("#chips").innerHTML = reg.sources.map((s) =>
    `<span class="chip ${esc(s.status || "belum")}" data-src="${esc(s.id)}" ` +
    `title="${esc(s.note || s.label)}"><span class="dot"></span>${esc(s.label)}</span>`
  ).join("");
  renderDiscover(reg);
}

function renderDiscover(reg) {
  discoverPresets = reg.discover || [];
  $("#disc-preset").innerHTML = discoverPresets.map((p) =>
    `<option value="${esc(p.id)}">${esc(p.label)}</option>`
  ).join("");
  syncDiscoverPreset();
}

function syncDiscoverPreset() {
  const p = discoverPresets.find((x) => x.id === $("#disc-preset").value);
  if (!p) return;
  $("#disc-url").placeholder = p.url ? `override: ${p.url}` : "tempel URL sumber…";
  $("#disc-note").textContent = p.note || "";
}

$("#disc-preset").addEventListener("change", syncDiscoverPreset);

function applySourceChip(id) {
  const src = registry && registry.sources.find((s) => s.id === id);
  if (!src) return;
  if (src.mode) $("#mode").value = src.mode;
  const urls = $("#urls");
  if (src.example && !urls.value.trim()) urls.value = src.example;
  addLog(`sumber dipilih: ${src.label}${src.example ? " (contoh URL diisi)" : ""}`);
}

function readForm() {
  const urls = $("#urls").value.split("\n").map((s) => s.trim()).filter(Boolean);
  if (!urls.length) throw new Error("URL masih kosong");
  const maxSeg = $("#max-segments").value.trim();
  const ext = $("#extractor").value;
  return {
    urls,
    output: $("#output").value.trim() || null,
    connections: Number($("#connections").value) || 4,
    retry: Number($("#retry").value) || 3,
    max_segments: maxSeg ? Number(maxSeg) : null,
    extractor: ext === "" ? null : ext === "1",
    mode: $("#mode").value || null,
    cookies: $("#cookies").value.trim() || null,
  };
}

function withBusy(btn, fn) {
  return async (...args) => {
    btn.disabled = true;
    try { await fn(...args); }
    catch (e) { addLog(e.message, "error"); toast(e.message, "error"); }
    finally { btn.disabled = false; }
  };
}

/* ------------------------------------------------------------ actions */
const probeOut = $("#probe-out");
const probePreview = $("#probe-preview");

function remoteThumb(url) {
  return `/api/thumb?u=${encodeURIComponent(url)}`;
}

function renderProbePreview(r) {
  const ex = r.extract || {};
  const parts = [];
  if (ex.thumbnail) {
    parts.push(`<a href="${remoteThumb(ex.thumbnail)}" target="_blank" rel="noreferrer">` +
      `<img src="${remoteThumb(ex.thumbnail)}" loading="lazy" alt=""></a>`);
  } else if (r.kind === "direct-file" &&
             /\.(png|jpe?g|gif|webp|avif)$/i.test(r.filename || r.url || "")) {
    parts.push(`<a href="${remoteThumb(r.url)}" target="_blank" rel="noreferrer">` +
      `<img src="${remoteThumb(r.url)}" loading="lazy" alt=""></a>`);
  }
  const meta = [];
  if (ex.title) meta.push(`<strong>${esc(ex.title)}</strong>`);
  if (ex.duration) meta.push(`${Math.round(ex.duration)} dtk`);
  if (ex.extractor) meta.push(esc(ex.extractor));
  if (meta.length) parts.push(`<div class="preview-meta">${meta.join(" · ")}</div>`);
  if (!parts.length) {
    probePreview.classList.add("hidden");
    probePreview.innerHTML = "";
    return;
  }
  probePreview.innerHTML = parts.join("");
  probePreview.classList.remove("hidden");
}

$("#btn-probe").addEventListener("click", withBusy($("#btn-probe"), async () => {
  const url = $("#urls").value.split("\n").map((s) => s.trim()).filter(Boolean)[0];
  if (!url) throw new Error("URL masih kosong");
  addLog(`probe ${url}`);
  const r = await api("/api/probe", { method: "POST", body: JSON.stringify({ url }) });
  probeOut.classList.remove("hidden");
  probeOut.textContent = Object.entries(r)
    .filter(([k]) => k !== "extract")
    .map(([k, v]) => `${k.padEnd(15)} ${v === null ? "—" : v}`)
    .join("\n");
  renderProbePreview(r);
}));

$("#btn-add").addEventListener("click", withBusy($("#btn-add"), async () => {
  const r = await api("/api/queue", { method: "POST", body: JSON.stringify(readForm()) });
  const n = r.added.length, skip = (r.skipped || []).length;
  addLog(`${n} URL masuk antrean${skip ? `, ${skip} duplikat dilewati` : ""}`);
  toast(`${n} URL masuk antrean${skip ? ` (${skip} duplikat)` : ""}`, "ok");
  await refreshQueue();
}));

$("#btn-download").addEventListener("click", withBusy($("#btn-download"), async () => {
  const r = await api("/api/download", { method: "POST", body: JSON.stringify(readForm()) });
  addLog(`${r.jobs.length} unduhan dimulai sekarang`);
  toast(`${r.jobs.length} unduhan dimulai`, "ok");
  await refreshJobs();
}));

$("#btn-run").addEventListener("click", withBusy($("#btn-run"), async () => {
  const r = await api("/api/queue/run", { method: "POST" });
  addLog(r.started ? `runner antrean jalan (${r.pending} job)` : "antrean kosong");
  toast(r.started ? `runner jalan: ${r.pending} job` : "antrean kosong");
  await refreshQueue();
}));

$("#btn-clear-queue").addEventListener("click", withBusy($("#btn-clear-queue"), async () => {
  await api("/api/queue/clear", { method: "POST" });
  addLog("antrean dikosongkan");
  toast("antrean dikosongkan");
  await refreshQueue();
}));

$("#btn-clear-jobs").addEventListener("click", withBusy($("#btn-clear-jobs"), async () => {
  const r = await api("/api/jobs/clear", { method: "POST" });
  addLog(`${r.cleared} riwayat job dibersihkan`);
  await refreshJobs();
}));

$("#btn-discover").addEventListener("click", withBusy($("#btn-discover"), async () => {
  const q = new URLSearchParams({
    preset: $("#disc-preset").value,
    limit: $("#disc-limit").value,
  });
  const url = $("#disc-url").value.trim();
  if (url) q.set("url", url);
  addLog(`ambil terbaru: ${$("#disc-preset").value}`);
  const r = await api(`/api/discover?${q}`);
  renderDiscoverList(r.items);
  addLog(`${r.count} item terbaru dimuat`);
}));

function renderDiscoverList(items) {
  const box = $("#disc-list");
  if (!items.length) {
    box.innerHTML = `<p class="empty">tidak ada item terbaru.</p>`;
    return;
  }
  box.innerHTML = items.map((it) => `
    <div class="disc-item">
      ${it.thumbnail
        ? `<img src="${remoteThumb(it.thumbnail)}" loading="lazy" alt="">`
        : `<span class="disc-nothumb"></span>`}
      <div class="disc-meta">
        <div class="disc-title" title="${esc(it.title)}">${esc(it.title)}</div>
        <div class="note">${[it.date, fmtDur(it.duration), it.source]
          .filter(Boolean).map(esc).join(" · ")}</div>
        <div class="note url">${esc(it.url)}</div>
      </div>
      <button class="ghost small-btn" data-add-url="${esc(it.url)}">+ antrean</button>
    </div>`).join("");
}

/* ------------------------------------------------------------ render */
function renderHealth(h) {
  $("#version").innerHTML = `<span class="dot"></span>v${esc(h.version)}`;
  $("#engine-badge").innerHTML =
    `<svg class="ico"><use href="#i-torrent"/></svg>engine: ${esc(h.torrent_engine || "tidak ada")}`;
  $("#out-badge").innerHTML =
    `<svg class="ico"><use href="#i-folder"/></svg>${esc(h.output_dir)}`;
  if (!$("#output").value) $("#output").value = h.output_dir;
}

function jobCard(j) {
  const total = j.total || 0;
  const pct = total > 0 ? Math.min(100, (j.downloaded / total) * 100)
    : (j.status === "completed" ? 100 : 0);
  const cls = j.status === "completed" ? "done" : j.status === "failed" ? "fail" : "";
  const meta = [];
  meta.push(`${fmtBytes(j.downloaded)}${j.total ? ` / ${fmtBytes(j.total)}` : ""}`);
  const sp = fmtSpeed(j.speed);
  if (sp) meta.push(sp);
  if (j.kind) meta.push(j.kind);
  if (j.path) meta.push(esc(j.path));
  if (j.error) meta.push(`<span class="err">${esc(j.error)}</span>`);
  const canCancel = j.status === "downloading" || j.status === "queued";
  return `
    <div class="job ${cls}" data-job="${esc(j.id)}">
      <div class="job-top">
        <span class="job-url" title="${esc(j.url)}">${esc(j.url)}</span>
        <span class="status ${esc(j.status)}">${esc(j.status)}</span>
      </div>
      <div class="bar"><i style="width:${pct.toFixed(1)}%"></i></div>
      <div class="job-meta">
        ${meta.map((m) => `<span>${m}</span>`).join("")}
        ${canCancel ? `<button class="ghost small-btn" data-cancel="${esc(j.id)}">Batal</button>` : ""}
      </div>
      <div class="job-preview" data-preview="${esc(j.id)}"></div>
    </div>`;
}

/* Pratinjau hasil unduhan: gambar langsung, video dengan poster bingkai
   pertama (ffmpeg di server) + pemutar. Diambil sekali per path; HTML-nya
   disimpan per job supaya tidak hilang saat daftar job di-render ulang. */
const previewCache = new Map();
const previewHtml = new Map();

async function fillJobPreview(j) {
  const slot = document.querySelector(`.job-preview[data-preview="${j.id}"]`);
  if (!slot || slot.dataset.filled) return;
  if (previewHtml.has(j.id)) {
    slot.innerHTML = previewHtml.get(j.id);
    slot.dataset.filled = "1";
    return;
  }
  let p = previewCache.get(j.path);
  if (p === undefined) {
    try { p = await api(`/api/preview?path=${encodeURIComponent(j.path)}`); }
    catch { p = null; }
    if (p) previewCache.set(j.path, p);   // kegagalan tidak di-cache
  }
  if (!p || p.kind === "other") return;
  const html = p.kind === "image"
    ? `<a href="${p.url}" target="_blank" rel="noreferrer">` +
      `<img src="${p.url}" loading="lazy" alt=""></a>`
    : `<video controls preload="metadata" muted playsinline ` +
      `${p.thumb ? `poster="${p.thumb}" ` : ""}src="${p.url}"></video>`;
  previewHtml.set(j.id, html);
  slot.innerHTML = html;
  slot.dataset.filled = "1";
}

async function refreshJobs() {
  const { jobs } = await api("/api/jobs");
  $("#jobs").innerHTML = jobs.map(jobCard).join("");
  $("#jobs-empty").classList.toggle("hidden", jobs.length > 0);
  jobs.filter((j) => j.status === "completed" && j.path)
      .forEach((j) => { fillJobPreview(j).catch(() => {}); });
}

async function refreshQueue() {
  const { jobs } = await api("/api/queue");
  $("#queue tbody").innerHTML = jobs.map((j) => `
    <tr>
      <td><span class="status ${esc(j.status)}">${esc(j.status)}</span>
          <div class="note">${esc(j.mode || "auto")}</div></td>
      <td class="url">${esc(j.url)}</td>
      <td class="url">${esc(j.output_dir)}</td>
      <td class="note">${esc(j.result_path || j.error || "")}</td>
      <td><button class="ghost small-btn danger" data-remove="${esc(j.id)}">hapus</button></td>
    </tr>`).join("");
  $("#queue-empty").classList.toggle("hidden", jobs.length > 0);
}

/* event delegation untuk tombol per-baris */
document.addEventListener("click", async (ev) => {
  const chip = ev.target.closest && ev.target.closest(".chip");
  const cancelId = ev.target.getAttribute && ev.target.getAttribute("data-cancel");
  const removeId = ev.target.getAttribute && ev.target.getAttribute("data-remove");
  const addUrl = ev.target.getAttribute && ev.target.getAttribute("data-add-url");
  try {
    if (chip) {
      applySourceChip(chip.getAttribute("data-src"));
    } else if (addUrl) {
      await api("/api/queue", { method: "POST", body: JSON.stringify({
        urls: [addUrl], mode: $("#mode").value || null }) });
      addLog(`masuk antrean: ${addUrl}`);
      toast("masuk antrean", "ok");
      await refreshQueue();
    } else if (cancelId) {
      await api(`/api/jobs/${cancelId}/cancel`, { method: "POST" });
      addLog(`batal diminta untuk ${cancelId}`);
      await refreshJobs();
    } else if (removeId) {
      await api(`/api/queue/${removeId}`, { method: "DELETE" });
      addLog(`job ${removeId} dihapus dari antrean`);
      await refreshQueue();
    }
  } catch (e) {
    addLog(e.message, "error");
    toast(e.message, "error");
  }
});

/* pintasan papan tombol */
document.addEventListener("keydown", (ev) => {
  const tag = (document.activeElement && document.activeElement.tagName) || "";
  if (ev.key === "/" && !/INPUT|TEXTAREA|SELECT/.test(tag)) {
    ev.preventDefault();
    $("#urls").focus();
  } else if (ev.key === "Escape") {
    document.activeElement && document.activeElement.blur();
  }
});

/* ------------------------------------------------------------ poll */
let jobsTimer = null, queueTimer = null;

function startPolling() {
  if (jobsTimer) return;
  jobsTimer = setInterval(() => refreshJobs().catch(() => {}), 1000);
  queueTimer = setInterval(() => refreshQueue().catch(() => {}), 2000);
}
function stopPolling() {
  clearInterval(jobsTimer); jobsTimer = null;
  clearInterval(queueTimer); queueTimer = null;
}

document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopPolling();
  else { startPolling(); refreshJobs().catch(() => {}); }
});

/* ------------------------------------------------------------ boot */
(async function boot() {
  try {
    renderHealth(await api("/api/health"));
    renderRegistry(await api("/api/sources"));
    await Promise.all([refreshJobs(), refreshQueue()]);
    startPolling();
    addLog("GUI siap");
  } catch (e) {
    addLog(`gagal memuat server: ${e.message}`, "error");
    toast(`gagal memuat server: ${e.message}`, "error");
  }
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
})();
