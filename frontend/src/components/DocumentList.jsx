import { useEffect, useState } from "react";

/**
 * Lists ingested PDFs with a scope radio selector ("All documents" or one file)
 * and an inline delete confirmation (never uses window.confirm).
 */
export default function DocumentList({
  documents,
  loading,
  error,
  selectedFile,
  onSelectFile,
  onDelete,
  onRetry,
  canManage = false,
}) {
  const [confirmFile, setConfirmFile] = useState(null);
  const [deletingFile, setDeletingFile] = useState(null);

  useEffect(() => {
    if (!confirmFile) return undefined;
    // Listen on window so Escape cancels even after the Delete button unmounts.
    function onWindowKey(e) {
      if (e.key === "Escape") setConfirmFile(null);
    }
    window.addEventListener("keydown", onWindowKey);
    return () => window.removeEventListener("keydown", onWindowKey);
  }, [confirmFile]);

  async function handleConfirmDelete(file) {
    setDeletingFile(file);
    try {
      await onDelete(file);
    } finally {
      setDeletingFile(null);
      setConfirmFile(null);
    }
  }

  return (
    <section aria-label="Document library">
      <h2 className="section-label" style={{ marginBottom: "8px" }}>
        <span className="section-numeral" aria-hidden="true">01</span>
        Library
      </h2>

      {error && (
        <div className="banner banner-error" role="alert" style={{ marginBottom: "8px" }}>
          <div>{error}</div>
          <button
            type="button"
            className="btn-ghost"
            style={{ marginTop: "6px" }}
            onClick={onRetry}
          >
            Retry
          </button>
        </div>
      )}

      {loading ? (
        <p className="empty-note" role="status">Loading documents…</p>
      ) : (
        <div className="doc-list" role="radiogroup" aria-label="Search scope">
          <div className={`doc-item${selectedFile === null ? " is-selected" : ""}`}>
            <label className="doc-radio-row">
              <input
                type="radio"
                name="doc-scope"
                checked={selectedFile === null}
                onChange={() => onSelectFile(null)}
              />
              <span className="doc-meta">
                <span className="doc-name">All documents</span>
                <span className="doc-chunks">
                  {documents.length} {documents.length === 1 ? "file" : "files"} indexed
                </span>
              </span>
            </label>
          </div>

          {documents.length === 0 && !error && (
            <p className="empty-note">No PDFs ingested yet. Upload one above to begin.</p>
          )}

          {documents.map((doc) => {
            const isConfirming = confirmFile === doc.file;
            const isDeleting = deletingFile === doc.file;
            return (
              <div
                key={doc.file}
                className={`doc-item${selectedFile === doc.file ? " is-selected" : ""}`}
              >
                <label className="doc-radio-row">
                  <input
                    type="radio"
                    name="doc-scope"
                    checked={selectedFile === doc.file}
                    onChange={() => onSelectFile(doc.file)}
                  />
                  <span className="doc-meta">
                    <span className="doc-name">{doc.file}</span>
                    <span className="doc-chunks">{doc.chunks} chunks</span>
                  </span>
                </label>

                {canManage && (
                  <div className="doc-actions">
                    {isConfirming ? (
                      <>
                        <span className="sr-only">Confirm deletion of {doc.file}</span>
                        <button
                          type="button"
                          className="btn-danger"
                          disabled={isDeleting}
                          onClick={() => handleConfirmDelete(doc.file)}
                        >
                          {isDeleting ? "Deleting…" : "Confirm"}
                        </button>
                        <button
                          type="button"
                          className="btn-ghost"
                          disabled={isDeleting}
                          onClick={() => setConfirmFile(null)}
                        >
                          Cancel
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        className="btn-ghost"
                        aria-label={`Delete ${doc.file}`}
                        onClick={() => setConfirmFile(doc.file)}
                      >
                        Delete
                      </button>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
