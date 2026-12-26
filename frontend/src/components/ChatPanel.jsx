import { useEffect, useRef } from "react";
import MessageBubble from "./MessageBubble.jsx";

// Generic starter prompts — make no claims about what is inside the user's PDFs.
const STARTER_PROMPTS = [
  "Summarize the main points of this document.",
  "What key dates, numbers, or rules are mentioned?",
  "What limitations or open questions are discussed?",
];

function prefersReducedMotion() {
  return typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Scrollable chat thread. Scrolls ONLY the .chat-scroll container (never window):
 * - When a new assistant answer arrives, scrolls the TOP of that answer into view.
 * - When the user sends a message (or thinking starts), scrolls to show the pending state.
 */
export default function ChatPanel({ messages, sending, hasDocuments, dailyRemaining, onPickPrompt }) {
  const scrollRef = useRef(null);
  const msgRefs = useRef(new Map());
  const prevLenRef = useRef(0);
  const quotaReached = dailyRemaining === 0;

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;
    const behavior = prefersReducedMotion() ? "auto" : "smooth";

    if (messages.length > prevLenRef.current) {
      const latest = messages[messages.length - 1];
      const node = msgRefs.current.get(latest.id);
      if (latest.role === "assistant" && node) {
        // Compute offset inside .chat-scroll so the outer document never scrolls.
        const containerTop = container.getBoundingClientRect().top;
        const nodeTop = node.getBoundingClientRect().top;
        const nextTop = container.scrollTop + (nodeTop - containerTop) - 16;
        container.scrollTo({ top: Math.max(0, nextTop), behavior });
      } else {
        container.scrollTo({ top: container.scrollHeight, behavior });
      }
    } else if (sending) {
      container.scrollTo({ top: container.scrollHeight, behavior });
    }
    prevLenRef.current = messages.length;
  }, [messages, sending]);

  return (
    <div ref={scrollRef} className="chat-scroll" aria-live="polite">
      <div className="chat-inner">
        {messages.length === 0 ? (
          <section className="empty-chat" aria-label="Getting started">
            <h2>{quotaReached ? "Daily demo quota reached" : "Ask your documents anything"}</h2>
            <p className="empty-note">
              {quotaReached
                ? "Today's free demo allowance has been used up. Please check back later once the quota resets."
                : hasDocuments
                  ? "Pick a scope in the sidebar and ask a question, or try a starter prompt below."
                  : "Upload a PDF in the sidebar to index it, then ask grounded questions here."}
            </p>
            {hasDocuments && !quotaReached && (
              <div className="starter-grid">
                {STARTER_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="starter-btn"
                    disabled={sending}
                    onClick={() => onPickPrompt(prompt)}
                  >
                    {prompt}
                  </button>
                ))}
              </div>
            )}
          </section>
        ) : (
          messages.map((msg) => (
            <div
              key={msg.id}
              ref={(el) => {
                if (el) msgRefs.current.set(msg.id, el);
                else msgRefs.current.delete(msg.id);
              }}
            >
              <MessageBubble message={msg} />
            </div>
          ))
        )}

        {sending && (
          <div className="msg-assistant" role="status" aria-live="polite">
            <span className="msg-role">Thinking…</span>
            <p className="empty-note">Retrieving relevant passages and generating an answer.</p>
          </div>
        )}
      </div>
    </div>
  );
}
