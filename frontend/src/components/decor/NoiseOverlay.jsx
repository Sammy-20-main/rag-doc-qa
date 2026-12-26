/**
 * Static tiled SVG grain overlay (no live feTurbulence, no animation).
 * Purely decorative: pointer-events disabled and aria-hidden="true".
 */
export default function NoiseOverlay() {
  return <div className="noise-overlay" aria-hidden="true" />;
}
