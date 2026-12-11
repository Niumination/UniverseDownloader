// UniverseDownloader Bridge — popup.
// Membaca tab aktif, menyimpan server URL di chrome.storage.sync, dan
// meminta service worker mengirim URL ke POST /api/queue.

const DEFAULT_SERVER = "http://127.0.0.1:8765";

// Skema halaman internal browser: tidak ada yang bisa diunduh dari sini.
const BLOCKED_SCHEME = /^(chrome|edge|about|devtools|chrome-extension|moz-extension|view-source):/i;

const $ = (id) => document.getElementById(id);

let currentTab = null;

function setStatus(text, kind = "info") {
  const el = $("status");
  if (!text) {
    el.classList.add("hidden");
    el.textContent = "";
    return;
  }
  el.textContent = text;
  el.className = `status ${kind}`;
}

function isBlocked(url) {
  return !url || BLOCKED_SCHEME.test(url);
}

function updateServerNote() {
  const raw = $("server").value.trim() || DEFAULT_SERVER;
  const note = $("server-note");
  let origin = "";
  try {
    origin = new URL(raw).origin;
  } catch {
    note.textContent = "URL server tidak valid.";
    note.classList.remove("hidden");
    return;
  }
  if (origin !== "http://127.0.0.1:8765") {
    note.textContent =
      "Manifest hanya mengizinkan http://127.0.0.1:8765/*. " +
      "Untuk host/port lain, ubah host_permissions di manifest.json.";
    note.classList.remove("hidden");
  } else {
    note.classList.add("hidden");
  }
}

async function init() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  currentTab = tab || null;
  const url = currentTab?.url || "";
  const urlEl = $("tab-url");
  urlEl.textContent = url || "(URL tab tidak tersedia)";
  urlEl.title = url;

  if (isBlocked(url)) {
    $("btn-add").disabled = true;
    setStatus("Halaman internal browser — tidak ada URL yang bisa dikirim.", "warn");
  }

  const { serverUrl } = await chrome.storage.sync.get("serverUrl");
  $("server").value = serverUrl || DEFAULT_SERVER;
  updateServerNote();
}

$("server").addEventListener("change", () => {
  const value = $("server").value.trim() || DEFAULT_SERVER;
  $("server").value = value;
  chrome.storage.sync.set({ serverUrl: value });
  updateServerNote();
});

$("server").addEventListener("input", updateServerNote);

$("btn-add").addEventListener("click", async () => {
  const url = currentTab?.url || "";
  if (isBlocked(url)) return;

  $("btn-add").disabled = true;
  setStatus("mengirim…", "info");
  try {
    const res = await chrome.runtime.sendMessage({
      type: "queue",
      url,
      mode: $("mode").value,
    });
    if (res?.ok) {
      setStatus(`✓ ${res.detail}`, "ok");
    } else {
      setStatus(`✗ ${res?.detail || "gagal mengirim ke server"}`, "bad");
    }
  } catch (err) {
    setStatus(`✗ ${err?.message || err}`, "bad");
  } finally {
    $("btn-add").disabled = false;
  }
});

init().catch((err) => setStatus(`✗ ${err?.message || err}`, "bad"));
