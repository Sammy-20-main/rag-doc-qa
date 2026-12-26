import DocumentList from "./DocumentList.jsx";
import UploadZone from "./UploadZone.jsx";

/** Left panel containing PDF upload, document library, and scope selection. */
export default function Sidebar({
  open,
  onClose,
  documents,
  loadingDocs,
  docsError,
  selectedFile,
  onSelectFile,
  onUploaded,
  onDelete,
  onRetryDocs,
  status,
  adminKey,
  onAdminKeyChange,
  canManage,
}) {
  const uploadsEnabled = Boolean(status?.uploads_enabled);
  const dailyRemaining = status?.daily_remaining;

  return (
    <>
      <div
        className={`sidebar-backdrop${open ? " is-open" : ""}`}
        aria-hidden="true"
        onClick={onClose}
      />
      <aside className={`sidebar${open ? " is-open" : ""}`} aria-label="Documents sidebar">
        <div className="sidebar-header">
          <span className="section-label">Documents</span>
          <button
            type="button"
            className="drawer-close"
            onClick={onClose}
            aria-label="Close documents drawer"
          >
            Close
          </button>
        </div>

        {!uploadsEnabled ? (
          <div className="banner" role="status">
            <strong>Read-only demo</strong>
            {typeof dailyRemaining === "number" && (
              <div className="doc-chunks">{dailyRemaining} questions left today</div>
            )}
          </div>
        ) : (
          <div className="doc-item">
            <label htmlFor="admin-key-input" className="doc-name">
              Admin key (in memory only)
            </label>
            <input
              id="admin-key-input"
              type="password"
              autoComplete="off"
              className="composer-input"
              style={{ minHeight: "36px", padding: "6px 10px" }}
              placeholder="Enter key to upload or delete"
              value={adminKey}
              onChange={(e) => onAdminKeyChange(e.target.value)}
            />
            {typeof dailyRemaining === "number" && (
              <span className="doc-chunks">{dailyRemaining} questions left today</span>
            )}
          </div>
        )}

        {canManage && <UploadZone onUploaded={onUploaded} adminKey={adminKey} />}

        <DocumentList
          documents={documents}
          loading={loadingDocs}
          error={docsError}
          selectedFile={selectedFile}
          onSelectFile={onSelectFile}
          onDelete={onDelete}
          onRetry={onRetryDocs}
          canManage={canManage}
        />
      </aside>
    </>
  );
}
