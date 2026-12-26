import { useRef, useState } from "react";
import { uploadDocument } from "../api.js";

const MAX_MB = 20;
const MAX_BYTES = MAX_MB * 1024 * 1024;

/**
 * Drag-and-drop + click-to-browse PDF uploader with real XHR byte progress
 * followed by an indexing indicator while the backend chunks and embeds.
 */
export default function UploadZone({ onUploaded, adminKey = "" }) {
  const inputRef = useRef(null);
  const [dragging, setDragging] = useState(false);
  const [progress, setProgress] = useState(null); // { phase, percent } | null
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");

  async function handleFile(file) {
    setError("");
    setSuccess("");
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Only PDF files are supported.");
      return;
    }
    if (file.size > MAX_BYTES) {
      setError(`That file exceeds the ${MAX_MB} MB limit.`);
      return;
    }
    try {
      setProgress({ phase: "uploading", percent: 0 });
      const res = await uploadDocument(file, setProgress, adminKey);
      setSuccess(`Added ${res.filename} (${res.chunks_added} chunks).`);
      if (onUploaded) await onUploaded(res);
    } catch (err) {
      setError(err.message || "Upload failed.");
    } finally {
      setProgress(null);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  function onDrop(e) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer?.files?.[0];
    handleFile(file);
  }

  const busy = progress !== null;

  return (
    <section aria-label="Upload PDF">
      <div
        className={`upload-zone${dragging ? " is-dragging" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <p className="upload-title">Drop a PDF here</p>
        <p className="upload-hint">Max {MAX_MB} MB · selectable text</p>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          className="sr-only"
          aria-label="Choose a PDF file to upload"
          onChange={(e) => handleFile(e.target.files?.[0])}
          disabled={busy}
        />
        <button
          type="button"
          className="btn-primary"
          onClick={() => inputRef.current?.click()}
          disabled={busy}
        >
          {busy ? "Working…" : "Choose PDF"}
        </button>

        {busy && (
          <div className="progress-wrap" role="status" aria-live="polite">
            <span className="upload-hint">
              {progress.phase === "indexing"
                ? "Indexing & embedding chunks…"
                : `Uploading… ${progress.percent}%`}
            </span>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${progress.percent}%` }} />
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="banner banner-error" role="alert" style={{ marginTop: "8px" }}>
          {error}
        </div>
      )}
      {success && (
        <div className="banner" role="status" aria-live="polite" style={{ marginTop: "8px" }}>
          {success}
        </div>
      )}
    </section>
  );
}
