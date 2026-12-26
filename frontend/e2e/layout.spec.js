import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import path from "node:path";

const SHOTS = path.join("e2e", "screenshots");
const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "tablet", width: 768, height: 1024 },
  { name: "mobile", width: 375, height: 812 },
];

const MOCK_DOCS = Array.from({ length: 10 }, (_, i) => ({
  file: `mock_document_${String(i + 1).padStart(2, "0")}.pdf`,
  chunks: 12 + i * 7,
}));

const VERY_LONG_PASSAGE = Array.from(
  { length: 24 },
  (_, i) =>
    `Sentence ${i + 1}: This deliberately long retrieved passage tests internal vertical scrolling inside the source ticket stub without stretching the surrounding chat layout or pushing the input bar off-screen.`
).join(" ");

function buildMockChat(turn) {
  const sources = Array.from({ length: 6 }, (_, i) => ({
    file: MOCK_DOCS[i % MOCK_DOCS.length].file,
    page: i + 1,
    similarity: Number((0.88 - i * 0.08).toFixed(3)),
    text:
      i === 1
        ? VERY_LONG_PASSAGE
        : `Supporting excerpt ${i + 1} for answer #${turn}, covering policy details, measurements, and verifiable facts from page ${i + 1}.`,
  }));
  const answer = [
    `## Answer #${turn} Overview`,
    "",
    `First key finding from the indexed corpus [${sources[0].file}, p. 1] confirms the baseline behavior.`,
    "",
    `Second finding uses fullwidth brackets 【${sources[1].file}, p. 2】 and compares against the later section [p. 3].`,
    "",
    Array.from(
      { length: 6 },
      (_, j) =>
        `- **Point ${j + 1}:** Detailed multi-line explanation for turn ${turn} verifying that long markdown answers scroll smoothly inside the single chat container without overflowing the viewport.`
    ).join("\n"),
  ].join("\n");
  return { answer, sources };
}

async function mockApi(page) {
  let chatCount = 0;
  await page.route("**/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ uploads_enabled: true, daily_remaining: 55, demo_mode: false }),
    })
  );
  await page.route("**/documents", (route) => {
    if (route.request().method() === "GET") {
      return route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ documents: MOCK_DOCS }),
      });
    }
    return route.continue();
  });
  await page.route("**/chat", async (route) => {
    chatCount += 1;
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(buildMockChat(chatCount)),
    });
  });
}

async function sendMessage(page, text) {
  const box = page.locator("#chat-question");
  await box.fill(text);
  await box.press("Enter");
}

for (const vp of VIEWPORTS) {
  test(`layout, scroll, passage & doc-list checks at ${vp.width}x${vp.height}`, async ({ page }) => {
    await page.setViewportSize({ width: vp.width, height: vp.height });
    await mockApi(page);
    await page.goto("/");
    await page.waitForSelector(".doc-item");

    if (vp.name === "desktop") {
      await page.screenshot({ path: path.join(SHOTS, "01-empty-desktop.png") });
    }

    // Check 4: enter admin key (in memory only) so UploadZone & Delete render for layout test.
    if (vp.width <= 768) {
      await page.getByRole("button", { name: /Docs \(/i }).click();
      await expect(page.locator(".sidebar")).toHaveClass(/is-open/);
    }
    await page.locator("#admin-key-input").fill("e2e-admin-key");
    await expect(page.locator('section[aria-label="Upload PDF"]')).toBeVisible();
    const docMetrics = await page.evaluate(() => {
      const list = document.querySelector(".doc-list");
      const upload = document.querySelector('section[aria-label="Upload PDF"]');
      const before = upload.getBoundingClientRect().top;
      list.scrollTop = 250;
      const after = upload.getBoundingClientRect().top;
      return {
        docScrollHeight: list.scrollHeight,
        docClientHeight: list.clientHeight,
        uploadMovedPx: Math.abs(after - before),
      };
    });
    console.log(`[${vp.name}] Check 4 doc-list:`, JSON.stringify(docMetrics));
    expect(docMetrics.docScrollHeight).toBeGreaterThan(docMetrics.docClientHeight);
    expect(docMetrics.uploadMovedPx).toBe(0);

    // Check 5: Mobile drawer open/close via button, backdrop, and Escape.
    if (vp.width <= 768) {
      if (vp.name === "mobile") {
        // Wait for 140ms slide-in CSS transition to finish before screenshot.
        await page.waitForTimeout(250);
        await page.screenshot({ path: path.join(SHOTS, "04-drawer-open-375px.png") });
      }
      await page.keyboard.press("Escape");
      await expect(page.locator(".sidebar")).not.toHaveClass(/is-open/);
      await page.getByRole("button", { name: /Docs \(/i }).click();
      await expect(page.locator(".sidebar")).toHaveClass(/is-open/);
      await page.locator(".sidebar-backdrop").click({ position: { x: vp.width - 10, y: 100 } });
      await expect(page.locator(".sidebar")).not.toHaveClass(/is-open/);
    }

    // Checks 1 & 2: Send 16 long mocked answers; open Sources tray on the last 4 answers.
    for (let i = 1; i <= 16; i += 1) {
      await sendMessage(page, `Long layout stress test question #${i}`);
      await expect(page.getByRole("heading", { name: `Answer #${i} Overview` })).toBeVisible();
      if (i === 16) {
        // Wait until smooth scroll reaches its final settled offset near chatTop + 16.
        await page.waitForFunction(() => {
          const chat = document.querySelector(".chat-scroll");
          const articles = document.querySelectorAll(".msg-assistant");
          const last = articles[articles.length - 1];
          if (!chat || !last) return false;
          const cr = chat.getBoundingClientRect();
          const lr = last.getBoundingClientRect();
          const atBottom = Math.abs(chat.scrollTop + chat.clientHeight - chat.scrollHeight) <= 2;
          return lr.top >= cr.top - 4 && (Math.abs(lr.top - (cr.top + 16)) <= 36 || atBottom);
        }, { timeout: 6000 });
        const topVis = await page.evaluate(() => {
          const chat = document.querySelector(".chat-scroll");
          const articles = document.querySelectorAll(".msg-assistant");
          const last = articles[articles.length - 1];
          const cr = chat.getBoundingClientRect();
          const lr = last.getBoundingClientRect();
          return { lastTop: Math.round(lr.top), chatTop: Math.round(cr.top), chatBottom: Math.round(cr.bottom), scrollTop: Math.round(chat.scrollTop) };
        });
        console.log(`[${vp.name}] Check 2 newest answer top:`, JSON.stringify(topVis));
        expect(topVis.lastTop).toBeGreaterThanOrEqual(topVis.chatTop - 4);
        expect(topVis.lastTop).toBeLessThan(topVis.chatBottom);
      }
    }

    // Open Sources trays for the last 4 answers so layout stress is real.
    const toggles = page.locator(".sources-toggle");
    const totalToggles = await toggles.count();
    for (let t = Math.max(0, totalToggles - 4); t < totalToggles; t += 1) {
      await toggles.nth(t).click();
    }

    // Check 6: Click citation chip on answer #1 -> opens tray & highlights source card.
    const firstChip = page.locator(".msg-assistant").first().locator(".citation-chip").nth(1);
    await firstChip.click();
    const highlighted = page.locator(".msg-assistant").first().locator(".source-card.is-highlighted");
    await expect(highlighted).toHaveCount(1);

    // Check 3: Long source passage scrolls inside its own box.
    const passageMetrics = await page.locator(".msg-assistant").first().locator(".source-text").nth(1).evaluate((el) => ({
      scrollHeight: el.scrollHeight,
      clientHeight: el.clientHeight,
      overflowY: getComputedStyle(el).overflowY,
    }));
    console.log(`[${vp.name}] Check 3 long passage:`, JSON.stringify(passageMetrics));
    expect(passageMetrics.scrollHeight).toBeGreaterThan(passageMetrics.clientHeight);
    expect(["auto", "scroll"]).toContain(passageMetrics.overflowY);

    // Check 1: Viewport lock, single chat scroller, composer visible at bottom.
    const layoutMetrics = await page.evaluate(() => {
      const docEl = document.documentElement;
      const composer = document.querySelector(".chat-composer").getBoundingClientRect();
      const scrollables = Array.from(document.querySelectorAll("*")).filter((el) => {
        if (el.closest(".source-text") || el.closest(".doc-list") || el.closest(".composer-input")) return false;
        const st = getComputedStyle(el);
        return (st.overflowY === "auto" || st.overflowY === "scroll") && el.scrollHeight > el.clientHeight + 2;
      });
      return {
        scrollHeight: docEl.scrollHeight,
        innerHeight: window.innerHeight,
        scrollWidth: docEl.scrollWidth,
        innerWidth: window.innerWidth,
        composerBottom: Math.round(composer.bottom),
        scrollableChatRegions: scrollables.map((el) => el.className || el.tagName),
      };
    });
    console.log(`[${vp.name}] Check 1 viewport lock:`, JSON.stringify(layoutMetrics));
    expect(layoutMetrics.scrollHeight).toBe(layoutMetrics.innerHeight);
    expect(layoutMetrics.scrollWidth).toBeLessThanOrEqual(layoutMetrics.innerWidth);
    expect(layoutMetrics.composerBottom).toBeLessThanOrEqual(layoutMetrics.innerHeight + 1);
    expect(layoutMetrics.scrollableChatRegions).toEqual(["chat-scroll"]);

    // Capture screenshots for visual inspection.
    if (vp.name === "desktop") {
      await page.locator(".msg-assistant").last().scrollIntoViewIfNeeded();
      await page.waitForTimeout(200);
      await page.screenshot({ path: path.join(SHOTS, "02-answer-sources-open-desktop.png") });
    } else if (vp.name === "tablet") {
      await page.screenshot({ path: path.join(SHOTS, "05-tablet-768px.png") });
    } else if (vp.name === "mobile") {
      await page.screenshot({ path: path.join(SHOTS, "03-chat-375px.png") });
    }
  });
}

test("axe-core, reduced motion, Google Fonts, and Tab focus rings", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await mockApi(page);
  await page.goto("/");
  await page.waitForSelector(".doc-item");

  // Check 10: Google Fonts loaded.
  const fonts = await page.evaluate(async () => {
    await document.fonts.ready;
    const loaded = [...document.fonts].filter((f) => f.status === "loaded").map((f) => f.family);
    return {
      loadedFamilies: [...new Set(loaded)],
      bricolage: document.fonts.check('800 20px "Bricolage Grotesque"'),
      atkinson: document.fonts.check('400 15px "Atkinson Hyperlegible"'),
      jetbrains: document.fonts.check('700 13px "JetBrains Mono"'),
    };
  });
  console.log("[Fonts] Check 10:", JSON.stringify(fonts));

  // Check 8a: axe-core empty state.
  const axeEmpty = await new AxeBuilder({ page }).analyze();
  console.log("[axe empty] violations:", JSON.stringify(axeEmpty.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, sample: v.nodes[0]?.failureSummary }))));

  // Check 8b: axe-core answer with Sources tray open.
  await sendMessage(page, "Check accessibility with tray open");
  await expect(page.getByRole("heading", { name: "Answer #1 Overview" })).toBeVisible();
  await page.locator(".sources-toggle").first().click();
  const axeAnswer = await new AxeBuilder({ page }).analyze();
  console.log("[axe answer+tray] violations:", JSON.stringify(axeAnswer.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.map((n) => n.target) }))));

  // Check 8c: axe-core mobile drawer open at 375x812.
  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: /Docs \(/i }).click();
  await expect(page.locator(".sidebar")).toHaveClass(/is-open/);
  const axeMobile = await new AxeBuilder({ page }).analyze();
  console.log("[axe mobile drawer] violations:", JSON.stringify(axeMobile.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.map((n) => n.target) }))));

  // Check 9: prefers-reduced-motion: reduce stops marquee and entrance animations.
  await page.emulateMedia({ reducedMotion: "reduce" });
  const motion = await page.evaluate(() => {
    const marquee = getComputedStyle(document.querySelector(".marquee-track"));
    const row = getComputedStyle(document.querySelector(".msg-row"));
    return {
      marqueeAnimationName: marquee.animationName,
      msgRowAnimationName: row.animationName,
      prefersReduceMatches: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
    };
  });
  console.log("[Reduced motion] Check 9:", JSON.stringify(motion));
  expect(motion.marqueeAnimationName).toBe("none");
  expect(motion.msgRowAnimationName).toBe("none");

  // Check 11: Tab through desktop controls and verify visible focus ring on each.
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.keyboard.press("Tab");
  const focusResults = [];
  for (let i = 0; i < 12; i += 1) {
    const info = await page.evaluate(() => {
      const el = document.activeElement;
      if (!el || el === document.body) return null;
      const st = getComputedStyle(el);
      return {
        tag: el.tagName,
        text: (el.textContent || el.getAttribute("aria-label") || el.id || "").trim().slice(0, 28),
        outlineStyle: st.outlineStyle,
        outlineWidth: st.outlineWidth,
        boxShadow: st.boxShadow,
      };
    });
    if (info) focusResults.push(info);
    await page.keyboard.press("Tab");
  }
  console.log("[Tab focus] Check 11:", JSON.stringify(focusResults));
  expect(focusResults.length).toBeGreaterThan(5);
  for (const r of focusResults) {
    const hasRing = (r.outlineStyle !== "none" && parseFloat(r.outlineWidth) > 0) || r.boxShadow !== "none";
    expect(hasRing, `No focus ring on ${r.tag}:${r.text}`).toBe(true);
  }
});
