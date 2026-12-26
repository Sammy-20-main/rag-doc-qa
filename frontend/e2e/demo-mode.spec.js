import { test, expect } from "@playwright/test";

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
