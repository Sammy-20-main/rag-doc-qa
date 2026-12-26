/** Inline SVG starburst sticker badge (decorative, aria-hidden="true"). */
export default function StickerBadge({ text = "LOCAL" }) {
  return (
    <span className="sticker-badge" aria-hidden="true">
      <svg className="sticker-icon" width="14" height="14" viewBox="0 0 24 24" fill="currentColor">
        <path d="M12 1l2.8 6.4L22 8.2l-5.2 4.8L18.2 20 12 16.4 5.8 20l1.4-7L2 8.2l7.2-.8L12 1z" />
      </svg>
      <span>{text}</span>
    </span>
  );
}
