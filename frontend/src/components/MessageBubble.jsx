import { useEffect, useMemo, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import { linkifyCitations } from "../utils/citations.js";
import SourcesTray from "./SourcesTray.jsx";

/** Renders one user or assistant message with markdown and clickable citations. */
export default function MessageBubble({ message }) {
  const [trayOpen, setTrayOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(null);
  const timerRef = useRef(null);

  useEffect(() => () => clearTimeout(timerRef.current), []);

  const { markdown, citations } = useMemo(
    () => linkifyCitations(message.content, message.sources, message.scopeFile),
    [message.content, message.sources, message.scopeFile]
  );

  if (message.role === "user") {
    return (
      <div className="msg-row">
        <div className="msg-user">
          <span className="sr-only">You asked: </span>
          {message.content}
        </div>
      </div>
    );
  }

  function handleCitationClick(citation) {
    setTrayOpen(true);
    setHighlightedIndex(citation.sourceIndex);
    clearTimeout(timerRef.current);
    timerRef.current = setTimeout(() => setHighlightedIndex(null), 2200);
  }

  const mdComponents = {
    a({ href, children, ...props }) {
      if (href && href.startsWith("#cite-")) {
        const id = Number(href.replace("#cite-", ""));
        const match = citations.find((c) => c.id === id);
        if (match) {
          return (
            <button
              type="button"
              className="citation-chip"
              title={`Open source: ${match.file}, page ${match.page}`}
              onClick={() => handleCitationClick(match)}
            >
              {children}
            </button>
          );
        }
        return <span>{children}</span>;
      }
      return (
        <a href={href} target="_blank" rel="noreferrer" {...props}>
          {children}
        </a>
      );
    },
  };

  return (
    <div className="msg-row">
      <article className="msg-assistant">
        <span className="msg-role">
          {message.scopeFile ? `Answer · ${message.scopeFile}` : "Answer · All documents"}
        </span>

        {message.error ? (
          <div className="banner banner-error" role="alert">
            {message.content}
          </div>
        ) : (
          <div className="msg-markdown">
            <ReactMarkdown components={mdComponents}>{markdown}</ReactMarkdown>
          </div>
        )}

        <SourcesTray
          sources={message.sources}
          open={trayOpen}
          onToggle={() => setTrayOpen((prev) => !prev)}
          highlightedIndex={highlightedIndex}
        />
      </article>
    </div>
  );
}
