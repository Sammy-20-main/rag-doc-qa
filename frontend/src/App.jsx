import { useCallback, useEffect, useState } from "react";
import { askQuestion, deleteDocument, getDocuments, getStatus } from "./api.js";
import ChatInput from "./components/ChatInput.jsx";
import ChatPanel from "./components/ChatPanel.jsx";
import Sidebar from "./components/Sidebar.jsx";
import MarqueeTicker from "./components/decor/MarqueeTicker.jsx";
import NoiseOverlay from "./components/decor/NoiseOverlay.jsx";
import StickerBadge from "./components/decor/StickerBadge.jsx";

let nextId = 1;

/** Root component managing document library, scope selection, and chat thread. */
export default function App() {
  const [documents, setDocuments] = useState([]);
  const [loadingDocs, setLoadingDocs] = useState(true);
  const [docsError, setDocsError] = useState("");
  const [selectedFile, setSelectedFile] = useState(null);
  const [messages, setMessages] = useState([]);
  const [sending, setSending] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  // Safe default until /status loads: treat as read-only demo.
  const [status, setStatus] = useState({ uploads_enabled: false, daily_remaining: null, demo_mode: true });
  // Admin key lives strictly in React state (never localStorage or sessionStorage).
  const [adminKey, setAdminKey] = useState("");

  const loadStatus = useCallback(async () => {
    try {
      const s = await getStatus();
      setStatus(s);
    } catch {
      // Keep safe read-only default if /status cannot be reached.
      setStatus((prev) => ({ ...prev, uploads_enabled: false }));
    }
  }, []);

  const loadDocuments = useCallback(async () => {
    setLoadingDocs(true);
    setDocsError("");
    try {
      const data = await getDocuments();
      setDocuments(data.documents || []);
    } catch (err) {
      setDocsError(err.message || "Could not load documents.");
    } finally {
      setLoadingDocs(false);
    }
  }, []);

  useEffect(() => {
    loadStatus();
    loadDocuments();
  }, [loadStatus, loadDocuments]);

  useEffect(() => {
    function onKeyDown(e) {
      if (e.key === "Escape" && drawerOpen) setDrawerOpen(false);
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [drawerOpen]);

  async function handleDelete(file) {
    setDocsError("");
    try {
      await deleteDocument(file, adminKey);
      if (selectedFile === file) setSelectedFile(null);
      await loadDocuments();
    } catch (err) {
      setDocsError(err.message || "Could not delete document.");
    }
  }

  async function handleSend(question) {
    const scopeFile = selectedFile;
    setMessages((prev) => [...prev, { id: nextId++, role: "user", content: question }]);
    setSending(true);
    try {
      const data = await askQuestion({ question, file: scopeFile || undefined });
      setMessages((prev) => [
        ...prev,
        {
          id: nextId++,
          role: "assistant",
          content: data.answer || "",
          sources: data.sources || [],
          scopeFile,
        },
      ]);
    } catch (err) {
      setMessages((prev) => [
        ...prev,
        {
          id: nextId++,
          role: "assistant",
          content: err.message || "Something went wrong.",
          sources: [],
          scopeFile,
          error: true,
        },
      ]);
    } finally {
      setSending(false);
      loadStatus();
    }
  }

  const canManage = Boolean(status.uploads_enabled && adminKey.trim());

  return (
    <div className="app-shell">
      <NoiseOverlay />
      <Sidebar
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        documents={documents}
        loadingDocs={loadingDocs}
        docsError={docsError}
        selectedFile={selectedFile}
        onSelectFile={(file) => {
          setSelectedFile(file);
          setDrawerOpen(false);
        }}
        onUploaded={loadDocuments}
        onDelete={handleDelete}
        onRetryDocs={() => {
          loadStatus();
          loadDocuments();
        }}
        status={status}
        adminKey={adminKey}
        onAdminKeyChange={setAdminKey}
        canManage={canManage}
      />

      <main className="main-area">
        <MarqueeTicker />
        <header className="app-header">
          <div className="header-left">
            <button
              type="button"
              className="menu-toggle"
              aria-expanded={drawerOpen}
              onClick={() => setDrawerOpen((prev) => !prev)}
            >
              Docs ({documents.length})
            </button>
            <h1 className="app-title">RAG Document Q&amp;A</h1>
            <StickerBadge text="LOCAL" />
          </div>
          {messages.length > 0 && (
            <button type="button" className="btn-ghost" onClick={() => setMessages([])}>
              Clear chat
            </button>
          )}
        </header>

        <ChatPanel
          messages={messages}
          sending={sending}
          hasDocuments={documents.length > 0}
          dailyRemaining={status.daily_remaining}
          onPickPrompt={handleSend}
        />

        <ChatInput
          selectedFile={selectedFile}
          disabled={sending}
          onSend={handleSend}
        />
      </main>
    </div>
  );
}
