import { useEffect, useRef, useState } from "react";

/** Message composer: Enter sends, Shift+Enter inserts a newline. */
export default function ChatInput({ selectedFile, disabled, onSend }) {
  const [text, setText] = useState("");
  const inputRef = useRef(null);

  useEffect(() => {
    const el = inputRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 160)}px`;
  }, [text]);

  function submit() {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;
    onSend(trimmed);
    setText("");
  }

  function onKeyDown(e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  }

  return (
    <form
      className="chat-composer"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <div className="composer-inner">
        <span className="scope-pill" title={selectedFile || "All documents"}>
          Scope: {selectedFile || "All documents"}
        </span>
        <div className="composer-row">
          <label htmlFor="chat-question" className="sr-only">
            Ask a question
          </label>
          <textarea
            id="chat-question"
            ref={inputRef}
            className="composer-input"
            rows={1}
            placeholder="Ask a question about your PDFs… (Enter to send, Shift+Enter for newline)"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            disabled={disabled}
          />
          <button
            type="submit"
            className="btn-primary composer-send"
            disabled={disabled || !text.trim()}
          >
            {disabled ? "Sending…" : "Send"}
          </button>
        </div>
      </div>
    </form>
  );
}
