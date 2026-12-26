/**
 * Single API module wrapping all FastAPI backend calls.
 * Uses VITE_API_URL when set (no API keys ever belong in frontend code).
 */

export const API_BASE = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

/** Convert FastAPI HTTP errors and network failures into friendly messages. */
function formatError(status, detail, retryAfter = "") {
  const hint = typeof detail === "string" ? detail : "";
  if (status === 400) return hint || "Invalid request. Check your file or question and try again.";
  if (status === 401) return hint || "Invalid or missing admin key.";
  if (status === 403) return hint || "Uploads and deletions are disabled in read-only demo mode.";
  if (status === 404) return hint || "That document was not found. Refresh the library and try again.";
  if (status === 413) return hint || "That PDF exceeds the 20 MB upload limit.";
  if (status === 422) {
    if (Array.isArray(detail) && detail[0]?.msg) return `Input error: ${detail[0].msg}.`;
    return "Your request was missing a required field or had an invalid value.";
  }
  if (status === 429) {
    const wait = retryAfter ? ` Try again in ${retryAfter}s.` : "";
    return `${hint || "Rate limit reached. Please wait a moment."}${wait}`.trim();
  }
  if (status === 503) return hint || "The backend LLM service is unavailable right now.";
  if (status >= 500) return hint || "The server hit an unexpected error. Please try again later.";
  return hint || `Request failed (HTTP ${status}).`;
}

async function parseJsonSafe(res) {
  try {
    return await res.json();
  } catch {
    return null;
  }
}

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, options);
  } catch {
    // fetch throws TypeError when the backend is stopped, waking, or blocked by CORS.
    const err = new Error(`Could not reach the backend at ${API_BASE}. Is uvicorn running?`);
    err.isNetworkError = true;
    throw err;
  }
  const data = await parseJsonSafe(res);
  if (!res.ok) {
    const retryAfter = res.headers.get("Retry-After") || "";
    throw new Error(formatError(res.status, data?.detail, retryAfter));
  }
  return data;
}

export function getStatus() {
  return request("/status");
}

export function getDocuments() {
  return request("/documents");
}

export function askQuestion({ question, k, file }) {
  const payload = { question };
  if (typeof k === "number") payload.k = k;
  if (file) payload.file = file;
  return request("/chat", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteDocument(file, adminKey = "") {
  const headers = adminKey ? { "X-API-Key": adminKey } : {};
  return request(`/documents/${encodeURIComponent(file)}`, { method: "DELETE", headers });
}

/**
 * Upload a PDF using XMLHttpRequest because fetch() does not expose upload
 * byte-progress events. Fires onProgress({ phase, percent }).
 */
export function uploadDocument(file, onProgress, adminKey = "") {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}/upload`);
    if (adminKey) {
      xhr.setRequestHeader("X-API-Key", adminKey);
    }

    xhr.upload.onprogress = (evt) => {
      if (!onProgress || !evt.lengthComputable) return;
      const pct = Math.min(100, Math.round((evt.loaded / evt.total) * 100));
      onProgress({ phase: pct >= 100 ? "indexing" : "uploading", percent: pct });
    };

    xhr.onload = () => {
      let data = null;
      try {
        data = JSON.parse(xhr.responseText || "null");
      } catch {
        data = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(data);
      } else {
        const retryAfter = xhr.getResponseHeader("Retry-After") || "";
        reject(new Error(formatError(xhr.status, data?.detail, retryAfter)));
      }
    };

    xhr.onerror = () => {
      reject(new Error(`Could not reach the backend at ${API_BASE}. Is uvicorn running?`));
    };

    const form = new FormData();
    form.append("file", file);
    if (onProgress) onProgress({ phase: "uploading", percent: 0 });
    xhr.send(form);
  });
}
