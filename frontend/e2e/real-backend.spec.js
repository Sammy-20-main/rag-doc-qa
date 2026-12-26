import { test, expect } from "@playwright/test";
import path from "node:path";

const SHOTS = path.join("e2e", "screenshots");
const REAL_PDF = path.resolve("..", "data", "RAG_Test_Document.pdf");

test("real backend: .txt error, PDF upload/scope/chat/delete + Escape cancel", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  await page.waitForSelector(".doc-item");

  // 1. Upload .txt -> expect inline error.
  const fileInput = page.locator('input[type="file"]');
  await fileInput.setInputFiles({
    name: "notes.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("not a pdf"),
  });
  await expect(page.getByRole("alert")).toContainText(/only pdf/i);
  console.log("[Real] .txt inline error:", await page.getByRole("alert").first().textContent());

  // 2. Upload a small copy of RAG_Test_Document.pdf under a temp name.
  const fs = await import("node:fs");
  const tmpName = "_e2e_verify_copy.pdf";
  await fileInput.setInputFiles({
    name: tmpName,
    mimeType: "application/pdf",
    buffer: fs.readFileSync(REAL_PDF),
  });
  await expect(page.locator(".banner", { hasText: tmpName })).toBeVisible({ timeout: 30_000 });
  console.log("[Real] PDF uploaded:", tmpName);

  // 3. Scope to the temp PDF and send 1 real chat question (max 3 budget).
  await page.getByRole("radio", { name: new RegExp(tmpName) }).check();
  await expect(page.locator(".scope-pill")).toContainText(tmpName);
  await page.locator("#chat-question").fill("What is the overdue fine per book per day?");
  await page.locator("#chat-question").press("Enter");
  await expect(page.locator(".msg-assistant").first().locator(".msg-markdown")).toContainText(/5/, { timeout: 30_000 });
  console.log("[Real] Scoped answer snippet:", (await page.locator(".msg-assistant").first().locator(".msg-markdown").textContent()).slice(0, 140));

  // 4. Delete confirm flow: Escape cancels, then Confirm deletes.
  const delBtn = page.getByRole("button", { name: `Delete ${tmpName}` });
  await delBtn.click();
  await expect(page.getByRole("button", { name: "Confirm" })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("button", { name: "Confirm" })).toHaveCount(0);
  console.log("[Real] Escape canceled delete confirm");

  await delBtn.click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.locator(".doc-name", { hasText: tmpName })).toHaveCount(0, { timeout: 15_000 });
  await expect(page.locator(".scope-pill")).toContainText("All documents");
  console.log("[Real] Temp PDF deleted and scope reset to All documents");
});

test("network failure shows friendly error (screenshot)", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/documents", (route) => route.abort("connectionrefused"));
  await page.goto("/");
  const alert = page.getByRole("alert");
  await expect(alert).toContainText(/Could not reach the backend/i);
  await page.screenshot({ path: path.join(SHOTS, "06-error-network-desktop.png") });
  console.log("[Real/NetErr] Error banner:", await alert.textContent());
});
