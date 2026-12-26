import { test, expect } from "@playwright/test";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";

/**
 * Serve the real production dist/ bundle with the exact headers from dist/_headers
 * (adapted only for the local API origin) so CSP is verified without Vite dev-mode
 * inline refresh scripts.
 */
function readProdHeaders() {
  const raw = fs.readFileSync(path.join("dist", "_headers"), "utf-8");
  const out = {};
  for (const line of raw.split(/\r?\n/)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed === "/*") continue;
    const idx = trimmed.indexOf(":");
    if (idx > 0) {
      out[trimmed.slice(0, idx).trim()] = trimmed.slice(idx + 1).trim();
    }
  }
  return out;
}

const MIME = {
  ".html": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
};

test("dist/_headers CSP allows production bundle, fonts, styles, SVG data URIs, and API calls with zero violations", async ({ page }) => {
  const prodHeaders = readProdHeaders();
  const prodCsp = prodHeaders["Content-Security-Policy"] || "";
  expect(prodCsp).toContain("frame-ancestors 'none'");
  expect(prodCsp).toContain("script-src 'self'");
  expect(prodCsp).toContain("https://fonts.googleapis.com");
  expect(prodCsp).toContain("https://fonts.gstatic.com");
  expect(prodCsp).toContain("https://rag-doc-qa-api.onrender.com");
  expect(prodHeaders["X-Content-Type-Options"]).toBe("nosniff");
  expect(prodHeaders["Referrer-Policy"]).toBe("strict-origin-when-cross-origin");

  // Allow localhost API origin during local test while keeping every other directive identical.
  const testHeaders = {
    ...prodHeaders,
    "Content-Security-Policy": prodCsp.replace(
      "connect-src 'self' https://rag-doc-qa-api.onrender.com",
      "connect-src 'self' https://rag-doc-qa-api.onrender.com http://127.0.0.1:8000"
    ),
  };

  const server = http.createServer((req, res) => {
    const reqPath = (req.url || "/").split("?")[0];
    const rel = reqPath === "/" ? "index.html" : reqPath.replace(/^\/+/, "");
    const full = path.join("dist", rel);
    if (!fs.existsSync(full) || fs.statSync(full).isDirectory()) {
      res.writeHead(404);
      res.end("Not found");
      return;
    }
    const ext = path.extname(full);
    res.writeHead(200, {
      ...testHeaders,
      "Content-Type": MIME[ext] || "application/octet-stream",
    });
    fs.createReadStream(full).pipe(res);
  });

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const origin = `http://127.0.0.1:${port}`;

  try {
    const violations = [];
    page.on("console", (msg) => {
      if (msg.type() === "error" && /Content Security Policy|Refused to/i.test(msg.text())) {
        violations.push(msg.text());
      }
    });
    await page.addInitScript(() => {
      window.__cspViolations = [];
      document.addEventListener("securitypolicyviolation", (e) => {
        window.__cspViolations.push({ directive: e.violatedDirective, blockedURI: e.blockedURI });
      });
    });

    await page.route("**/status", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ uploads_enabled: false, daily_remaining: 27, demo_mode: true }),
      })
    );
    await page.route("**/documents", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ documents: [{ file: "sample.pdf", chunks: 8 }] }),
      })
    );
    await page.route("**/chat", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          answer: "CSP check answer [sample.pdf, p. 1].",
          sources: [{ file: "sample.pdf", page: 1, similarity: 0.82, text: "Sample excerpt." }],
        }),
      })
    );

    await page.goto(`${origin}/`);
    await page.waitForSelector(".doc-item");
    await page.locator("#chat-question").fill("Does CSP allow everything?");
    await page.locator("#chat-question").press("Enter");
    await expect(page.getByText("CSP check answer")).toBeVisible();

    const fonts = await page.evaluate(async () => {
      await document.fonts.ready;
      return {
        bricolage: document.fonts.check('800 20px "Bricolage Grotesque"'),
        atkinson: document.fonts.check('400 15px "Atkinson Hyperlegible"'),
        jetbrains: document.fonts.check('700 13px "JetBrains Mono"'),
      };
    });
    const docViolations = await page.evaluate(() => window.__cspViolations);
    console.log("[CSP] fonts=", JSON.stringify(fonts), "docViolations=", JSON.stringify(docViolations), "consoleViolations=", JSON.stringify(violations));
    expect(docViolations).toEqual([]);
    expect(violations).toEqual([]);
    expect(fonts).toEqual({ bricolage: true, atkinson: true, jetbrains: true });
  } finally {
    server.close();
  }
});
