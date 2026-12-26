/**
 * Tolerant citation parser for assistant answers.
 * Converts valid citations like [file.pdf, p. 3], 【file.pdf, p. 3】, or [p. 3]
 * into internal #cite-N links so react-markdown can render clickable chips.
 * Any unmatched or malformed citation is left untouched as plain text.
 */

// Matches [ ... ] or fullwidth 【 ... 】 blocks containing a page reference.
const CITATION_BLOCK_RE = /(?:\[([^\]\n]+)\]|【([^】\n]+)】)/g;
const FILE_PAGE_RE = /^(?:Chunk\s+\d+\s*\|\s*)?(.+?\.pdf)\s*[,|]?\s*p\.?\s*(\d+)$/i;
const PAGE_ONLY_RE = /^p\.?\s*(\d+)$/i;

function findSourceIndex(sources, fileHint, pageNum, scopedFile) {
  if (!Array.isArray(sources) || sources.length === 0 || !Number.isFinite(pageNum)) {
    return -1;
  }
  const targetFile = (fileHint || scopedFile || "").trim().toLowerCase();
  if (targetFile) {
    const exact = sources.findIndex(
      (s) => Number(s.page) === pageNum && String(s.file || "").toLowerCase() === targetFile
    );
    if (exact !== -1) return exact;
    // Also tolerate short filename hints without directory or exact casing.
    const suffix = sources.findIndex(
      (s) => Number(s.page) === pageNum && String(s.file || "").toLowerCase().endsWith(targetFile)
    );
    if (suffix !== -1) return suffix;
    if (fileHint) return -1;
  }
  // Fallback for page-only [p. 3]: match the first source on that page.
  return sources.findIndex((s) => Number(s.page) === pageNum);
}

/**
 * Rewrite matched citations in markdown text to safe internal #cite-<index> links.
 * Returns { markdown, citations } without ever throwing on odd LLM formatting.
 */
export function linkifyCitations(text, sources = [], scopedFile = null) {
  const safeText = typeof text === "string" ? text : "";
  const citations = [];
  try {
    const markdown = safeText.replace(CITATION_BLOCK_RE, (fullMatch, asciiInner, fullInner) => {
      const inner = (asciiInner ?? fullInner ?? "").trim();
      if (!inner) return fullMatch;

      // Support single citations and semicolon-separated multi-citations.
      const parts = inner.split(";").map((p) => p.trim()).filter(Boolean);
      const rendered = [];

      for (const part of parts) {
        const fp = part.match(FILE_PAGE_RE);
        const po = !fp ? part.match(PAGE_ONLY_RE) : null;
        if (!fp && !po) {
          // Malformed or non-citation bracket (e.g., markdown link text): leave plain.
          return fullMatch;
        }
        const fileHint = fp ? fp[1].trim() : null;
        const pageNum = Number(fp ? fp[2] : po[1]);
        const sourceIndex = findSourceIndex(sources, fileHint, pageNum, scopedFile);
        if (sourceIndex === -1) {
          return fullMatch;
        }
        const id = citations.length;
        const label = fileHint ? `${fileHint}, p. ${pageNum}` : `p. ${pageNum}`;
        citations.push({ id, sourceIndex, file: sources[sourceIndex].file, page: pageNum, label });
        rendered.push(`[${label}](#cite-${id})`);
      }

      return rendered.length > 0 ? rendered.join(" ") : fullMatch;
    });

    return { markdown, citations };
  } catch {
    return { markdown: safeText, citations: [] };
  }
}
