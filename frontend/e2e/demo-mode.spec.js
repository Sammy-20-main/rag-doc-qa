import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const SAMPLE_DOCS = [
  { file: "sample_handbook.pdf", chunks: 8 },
  { file: "sample_paper.pdf", chunks: 83 },
];

test("demo mode hides upload & delete, shows read-only demo note and remaining quota", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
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
      body: JSON.stringify({ documents: SAMPLE_DOCS }),
    })
  );

  await page.goto("/");
  await page.waitForSelector(".doc-item");
  await expect(page.getByText("Read-only demo")).toBeVisible();
  await expect(page.getByText("27 questions left today")).toBeVisible();
  await expect(page.locator(".sticker-badge")).toHaveText("DEMO");
  await expect(page.locator(".marquee-strip")).toContainText("CITES ITS SOURCES");
  await expect(page.locator(".marquee-strip")).not.toContainText("NO HALLUCINATIONS");
  await expect(page.locator('section[aria-label="Upload PDF"]')).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Delete /i })).toHaveCount(0);
  await expect(page.locator("#admin-key-input")).toHaveCount(0);
  await page.screenshot({ path: "e2e/screenshots/07-demo-mode-desktop.png" });
});

test("demo quota reached shows empty-state notice and hides starter prompts", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ uploads_enabled: false, daily_remaining: 0, demo_mode: true }),
    })
  );
  await page.route("**/documents", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ documents: SAMPLE_DOCS }),
    })
  );

  await page.goto("/");
  await page.waitForSelector(".doc-item");
  await expect(page.getByRole("heading", { name: "Daily demo quota reached" })).toBeVisible();
  await expect(page.getByText("0 questions left today")).toBeVisible();
  await expect(page.locator(".starter-btn")).toHaveCount(0);
});

test("429 chat error shows friendly message with Retry-After seconds", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ uploads_enabled: false, daily_remaining: 0, demo_mode: true }),
    })
  );
  await page.route("**/documents", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ documents: SAMPLE_DOCS }),
    })
  );
  await page.route("**/chat", (route) =>
    route.fulfill({
      status: 429,
      contentType: "application/json",
      headers: { "Retry-After": "45", "Access-Control-Expose-Headers": "Retry-After" },
      body: JSON.stringify({ detail: "Global daily chat limit reached. Please try again later." }),
    })
  );

  await page.goto("/");
  await page.locator("#chat-question").fill("Will this be rate limited?");
  await page.locator("#chat-question").press("Enter");
  const alert = page.getByRole("alert");
  await expect(alert).toContainText(/Global daily chat limit reached/i);
  await expect(alert).toContainText(/45s/);
});

test("admin key stays in memory only and unlocks upload/delete when enabled", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ uploads_enabled: true, daily_remaining: 60, demo_mode: false }),
    })
  );
  await page.route("**/documents", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ documents: SAMPLE_DOCS }),
    })
  );

  await page.goto("/");
  await page.waitForSelector("#admin-key-input");
  await expect(page.locator(".sticker-badge")).toHaveText("LOCAL");
  await expect(page.locator('section[aria-label="Upload PDF"]')).toHaveCount(0);
  await expect(page.getByRole("button", { name: /Delete /i })).toHaveCount(0);

  await page.locator("#admin-key-input").fill("my-secret-admin-key");
  await expect(page.locator('section[aria-label="Upload PDF"]')).toBeVisible();
  await expect(page.getByRole("button", { name: /Delete /i })).toHaveCount(2);

  const storage = await page.evaluate(() => ({
    local: localStorage.length,
    session: sessionStorage.length,
  }));
  expect(storage.local).toBe(0);
  expect(storage.session).toBe(0);
});

test("slow /status (>3s) shows wake-up banner with 0 axe violations and clears on response", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/status", async (route) => {
    await new Promise((r) => setTimeout(r, 5200));
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ uploads_enabled: false, daily_remaining: 30, demo_mode: true }),
    });
  });
  await page.route("**/documents", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ documents: [{ file: "RAG_Test_Document.pdf", chunks: 8 }] }),
    })
  );

  await page.goto("/");
  const banner = page.locator(".wake-banner");
  await expect(banner).toBeVisible({ timeout: 4500 });
  await expect(banner).toContainText(/Waking up the free server/i);
  const axe = await new AxeBuilder({ page }).analyze();
  expect(axe.violations).toEqual([]);
  await expect(banner).toBeHidden({ timeout: 7000 });
  await expect(page.getByText("30 questions left today")).toBeVisible();
});

test("network error on /status shows wake banner and retries automatically", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  let calls = 0;
  await page.route("**/status", async (route) => {
    calls += 1;
    // Fail the first two calls so React StrictMode's dev double-mount still exercises auto-retry.
    if (calls <= 2) {
      await route.abort("failed");
    } else {
      await new Promise((r) => setTimeout(r, 800));
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({ uploads_enabled: false, daily_remaining: 29, demo_mode: true }),
      });
    }
  });
  await page.route("**/documents", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ documents: [{ file: "RAG_Test_Document.pdf", chunks: 8 }] }),
    })
  );

  await page.goto("/");
  const banner = page.locator(".wake-banner");
  await expect(banner).toBeVisible({ timeout: 3000 });
  await expect(banner).toBeHidden({ timeout: 10000 });
  expect(calls).toBeGreaterThanOrEqual(3);
  await expect(page.getByText("29 questions left today")).toBeVisible();
});

test("demo mode with synthetic handbook shows 4 clickable sample questions", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  let askedQuestion = "";
  await page.route("**/status", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ uploads_enabled: false, daily_remaining: 30, demo_mode: true }),
    })
  );
  await page.route("**/documents", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ documents: [{ file: "RAG_Test_Document.pdf", chunks: 8 }] }),
    })
  );
  await page.route("**/chat", async (route) => {
    const body = JSON.parse(route.request().postData() || "{}");
    askedQuestion = body.question || "";
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        answer: "Mocked handbook answer [RAG_Test_Document.pdf, p. 2].",
        sources: [{ file: "RAG_Test_Document.pdf", page: 2, similarity: 0.8, text: "Sample text." }],
      }),
    });
  });

  await page.goto("/");
  const buttons = page.locator(".starter-btn");
  await expect(buttons).toHaveCount(4);
  await expect(buttons.first()).toContainText(/Atlas Library/i);
  await buttons.first().click();
  await expect(page.getByText(/Mocked handbook answer/i)).toBeVisible();
  expect(askedQuestion).toMatch(/Atlas Library/i);
});
