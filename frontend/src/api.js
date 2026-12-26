/**
 * Single API module wrapping all FastAPI backend calls.
 * Uses VITE_API_URL when set (no API keys ever belong in frontend code).
 */

export const API_BASE = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

/** Convert FastAPI HTTP errors and network failures into friendly messages. */
function formatError(status, detail) {
  const hint = typeof detail === "string" ? detail : "";
  if (status === 400) return hint || "Invalid request. Check your file or question and try again.";
  if (status === 404) return hint || "That document was not found. Refresh the library and try again.";
  if (status === 413) return hint || "That PDF exceeds the 20 MB upload limit.";
  if (status === 422) {
    if (Array.isArray(detail) && detail[0]?.msg) return `Input error: ${detail[0].msg}.`;
    return "Your request was missing a required field or had an invalid value.";
  }
  if (status === 503) return hint || "The backend LLM service is unavailable (check GROQ_API_KEY in .env).";
  if (status >= 500) return hint || "The server hit an unexpected error. Check backend logs.";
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
    // fetch throws TypeError when the backend is stopped or blocked by CORS.
    throw new Error(`Could not reach the backend at ${API_BASE}. Is uvicorn running?`);
  }
  const data = await parseJsonSafe(res);
  if (!res.ok) {
    throw new Error(formatError(res.status, data?.detail));
  }
  return data;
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

export function deleteDocument(file) {
  return request(`/documents/${encodeURIComponent(file)}`, { method: "DELETE" });
}

/**
 * Upload a PDF using XMLHttpRequest because fetch() does not expose upload
 * byte-progress events. Fires onProgress({ phase, percent }).
 */
export function uploadDocument(file, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}/upload`);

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
        reject(new Error(formatError(xhr.status, data?.detail)));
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
