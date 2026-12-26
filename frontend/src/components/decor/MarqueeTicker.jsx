/**
 * Clipped scrolling marquee ticker inside the header chrome.
 * Pauses on hover and stops completely under prefers-reduced-motion.
 */
const ITEMS = [
  "RAG DOC Q&A",
  "COSINE RETRIEVAL",
  "GROUNDED CITATIONS",
  "LOCAL EMBEDDINGS",
  "PDF TICKET STUBS",
  "NO HALLUCINATIONS",
];

export default function MarqueeTicker() {
  const track = (
    <div className="marquee-group">
      {ITEMS.map((item) => (
        <span key={item} className="marquee-item">
          {item}
          <svg
            className="marquee-star"
            width="12"
            height="12"
            viewBox="0 0 12 12"
            fill="currentColor"
          >
            <path d="M6 0L7.6 4.4L12 6L7.6 7.6L6 12L4.4 7.6L0 6L4.4 4.4Z" />
          </svg>
        </span>
      ))}
    </div>
  );

  return (
    <div className="marquee-strip" aria-hidden="true">
      <div className="marquee-track">
        {track}
        {track}
      </div>
    </div>
  );
}
