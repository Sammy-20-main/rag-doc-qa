import { useEffect, useRef } from "react";

/**
 * Expandable Sources tray for an assistant answer.
 * Scrolls to and briefly highlights the card matching a clicked citation chip.
 */
export default function SourcesTray({ sources, open, onToggle, highlightedIndex }) {
  const cardRefs = useRef([]);

  useEffect(() => {
    if (open && highlightedIndex !== null && highlightedIndex >= 0) {
      const node = cardRefs.current[highlightedIndex];
      if (node && typeof node.scrollIntoView === "function") {
        // Respect prefers-reduced-motion because CSS doesn't override JS scroll behavior.
        const reduced =
          typeof window !== "undefined" &&
          window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
        node.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
      }
    }
  }, [open, highlightedIndex]);

  if (!Array.isArray(sources) || sources.length === 0) {
    return null;
  }

  return (
    <div>
      <button
        type="button"
        className="sources-toggle"
        aria-expanded={open}
        onClick={onToggle}
      >
        <span>{open ? "Hide" : "Show"} sources ({sources.length})</span>
      </button>

      {open && (
        <div className="sources-list" role="region" aria-label="Retrieved source passages">
          {sources.map((src, idx) => {
            const pct = Math.max(0, Math.min(100, Math.round((src.similarity ?? 0) * 100)));
            const isHighlighted = highlightedIndex === idx;
            return (
              <article
                key={`${src.file}-${src.page}-${idx}`}
                ref={(el) => {
                  cardRefs.current[idx] = el;
                }}
                className={`source-card${isHighlighted ? " is-highlighted" : ""}`}
              >
                <header className="source-head">
                  <span className="source-file">
                    {src.file}, p. {src.page}
                  </span>
                  <div className="source-score">
                    <span>{Number(src.similarity ?? 0).toFixed(3)}</span>
                    <div
                      className="meter-track"
                      role="meter"
                      aria-label="Similarity score"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={pct}
                    >
                      <div className="meter-fill" style={{ width: `${pct}%` }} />
                    </div>
                  </div>
                </header>
                <p className="source-text" tabIndex={0} aria-label={`Passage from ${src.file}, page ${src.page}`}>
                  {src.text}
                </p>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
