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
  // Wake-up banner for sleeping free-tier servers (>3s or network retry during cold start).
  const [serverWaking, setServerWaking] = useState(false);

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

  const loadStatus = useCallback(async () => {
    try {
      const s = await getStatus();
      setStatus(s);
      setServerWaking(false);
      return true;
    } catch {
      // Keep safe read-only default if /status cannot be reached.
      setStatus((prev) => ({ ...prev, uploads_enabled: false }));
      return false;
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    let retryTimer = null;
    let attempts = 0;
    const maxRetries = 12;

    const wakeTimer = setTimeout(() => {
      if (!cancelled) setServerWaking(true);
    }, 3000);

    async function pollStatus() {
      try {
        const s = await getStatus();
        if (cancelled) return;
        clearTimeout(wakeTimer);
        setStatus(s);
        setServerWaking(false);
        // If docs failed during cold wake, refresh them once the server responds.
        if (attempts > 0) loadDocuments();
      } catch (err) {
        if (cancelled) return;
        setStatus((prev) => ({ ...prev, uploads_enabled: false }));
        if (err?.isNetworkError && attempts < maxRetries) {
          attempts += 1;
          setServerWaking(true);
          const delayMs = Math.min(2000 + attempts * 1000, 6000);
          retryTimer = setTimeout(pollStatus, delayMs);
        } else {
          clearTimeout(wakeTimer);
          setServerWaking(false);
        }
      }
    }

    pollStatus();
    loadDocuments();
    return () => {
      cancelled = true;
      clearTimeout(wakeTimer);
      clearTimeout(retryTimer);
    };
  }, [loadDocuments]);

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
            <StickerBadge text={status.demo_mode ? "DEMO" : "LOCAL"} />
          </div>
          {messages.length > 0 && (
            <button type="button" className="btn-ghost" onClick={() => setMessages([])}>
              Clear chat
            </button>
          )}
        </header>

        {serverWaking && (
          <div className="wake-banner" role="status" aria-live="polite">
            Waking up the free server… this can take about a minute after idle.
          </div>
        )}

        <ChatPanel
          messages={messages}
          sending={sending}
          hasDocuments={documents.length > 0}
          dailyRemaining={status.daily_remaining}
          demoMode={status.demo_mode}
          documents={documents}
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
