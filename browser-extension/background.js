// UniverseDownloader Bridge — service worker (MV3).
// Popup mengirim {type:"queue", url, mode}; worker meneruskannya ke
// POST <server>/api/queue milik GUI lokal lalu membalas {ok, status, detail}.

const DEFAULT_SERVER = "http://127.0.0.1:8765";

// Server aktif: chrome.storage.sync, fallback ke default. Trailing slash dibuang
// supaya `${server}/api/queue` tidak pernah jadi `//api/queue`.
async function getServerUrl() {
  try {
    const { serverUrl } = await chrome.storage.sync.get("serverUrl");
    const raw = (serverUrl || DEFAULT_SERVER).trim().replace(/\/+$/, "");
    return raw || DEFAULT_SERVER;
  } catch {
    return DEFAULT_SERVER;
  }
}

function parseBody(text) {
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

// FastAPI mengirim error sebagai {"detail": "..."} atau {"detail": [{...}]}.
function detailOf(body, status) {
  if (body && typeof body === "object" && body.detail !== undefined) {
    return typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
  }
  if (typeof body === "string" && body.trim()) return body.trim().slice(0, 400);
  return `HTTP ${status}`;
}

async function enqueue(url, mode) {
  if (typeof url !== "string" || !url.trim()) {
    return { ok: false, status: 0, detail: "URL kosong — tidak ada yang dikirim." };
  }
  const server = await getServerUrl();
  const payload = { urls: [url.trim()], mode: mode || null };

  let res;
  try {
    res = await fetch(`${server}/api/queue`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } catch (err) {
    return {
      ok: false,
      status: 0,
      detail:
        `Tidak bisa menghubungi ${server} (${err.message}). ` +
        "Pastikan GUI berjalan: universedownloader web",
    };
  }

  const body = parseBody(await res.text());
  if (!res.ok) {
    return { ok: false, status: res.status, detail: detailOf(body, res.status) };
  }
  const jobs = body && Array.isArray(body.added) ? body.added : [];
  const first = jobs[0] || {};
  const detail = jobs.length
    ? `${jobs.length} job masuk antrean${first.id ? ` (id ${first.id})` : ""}`
    : "Server menerima permintaan.";
  return { ok: true, status: res.status, detail };
}

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (!message || message.type !== "queue") return false;
  enqueue(message.url, message.mode)
    .then(sendResponse)
    .catch((err) => sendResponse({ ok: false, status: 0, detail: String(err?.message || err) }));
  return true; // kanal async: sendResponse dipanggil setelah fetch selesai
});
