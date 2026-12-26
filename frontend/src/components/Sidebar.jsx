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
}) {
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

        <UploadZone onUploaded={onUploaded} />

        <DocumentList
          documents={documents}
          loading={loadingDocs}
          error={docsError}
          selectedFile={selectedFile}
          onSelectFile={onSelectFile}
          onDelete={onDelete}
          onRetry={onRetryDocs}
        />
      </aside>
    </>
  );
}
