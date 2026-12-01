import { expect, test } from "@playwright/test";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

test.beforeEach(async ({ request }) => {
  const reset = await request.post("http://127.0.0.1:8000/api/demo/reset");
  expect(reset.ok(), await reset.text()).toBeTruthy();
});

test("downloads the verified bytes and independently verifies a local ZIP", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("API connected", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Export verified bundle", exact: true }).click();
  const panel = page.getByRole("region", { name: "Evidence bundles", exact: true });
  const downloadEvent = page.waitForEvent("download");
  await panel.getByRole("link", { name: "Download verified ZIP" }).click();
  const download = await downloadEvent;
  const path = await download.path();
  expect(path).toBeTruthy();
  const bytes = await readFile(path!);
  const sha = createHash("sha256").update(bytes).digest("hex");
  await expect(panel.locator(".exported-bundle")).toContainText(sha);
  await page.setViewportSize({ width: 390, height: 844 });
  const size = await page.evaluate(() => ({
    width: document.documentElement.clientWidth, scroll: document.documentElement.scrollWidth,
  }));
  expect(size.scroll).toBeLessThanOrEqual(size.width);
  await panel.getByLabel("Local evidence ZIP").setInputFiles({
    name: "roundtrip.zip", mimeType: "application/zip", buffer: bytes,
  });
  await panel.getByRole("button", { name: "Verify local ZIP", exact: true }).click();
  await expect(panel.locator(".local-verification")).toContainText(sha);
  await expect(panel.locator(".local-verification")).toContainText("MVS-DEMO-001");
  await panel.getByLabel("Local evidence ZIP").setInputFiles({
    name: "corrupt.zip", mimeType: "application/zip", buffer: Buffer.from("invalid zip"),
  });
  await expect(panel.locator(".local-verification")).toHaveCount(0);
  await panel.getByRole("button", { name: "Verify local ZIP", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("The operation stopped safely");
  await expect(panel.locator(".local-verification")).toHaveCount(0);
});

test("reconnects to a late local API without reloading or mutating cases", async ({ page }) => {
  let unavailable = true;
  let writes = 0;
  page.on("request", (request) => { if (request.method() === "POST") writes += 1; });
  await page.route("**/api/health", async (route) => {
    if (unavailable) await route.abort("connectionrefused");
    else await route.continue();
  });
  await page.goto("/");
  await expect(page.getByRole("alert")).toBeVisible();
  unavailable = false;
  await page.getByRole("button", { name: "Reconnect to local API" }).click();
  await expect(page.getByText("API connected", { exact: true })).toBeVisible();
  await expect(page.locator("#workspace-title")).toHaveText("MVS-DEMO-001");
  expect(writes).toBe(0);
});

test("revision conflict requires a refresh and preserves the unsaved review", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("API connected", { exact: true })).toBeVisible();
  let submissions = 0;
  await page.route("**/api/cases/*/disposition", async (route) => {
    submissions += 1;
    await route.fulfill({ status: 409, json: { error: {
      code: "REVISION_MISMATCH", message: "The case evidence revision changed.", details: {},
    } } });
  });
  await page.getByLabel("Reviewer", { exact: true }).fill("Reviewer draft");
  await page.getByLabel("Decision note").fill("Keep this draft after refreshing the case.");
  await page.getByRole("button", { name: "Record disposition" }).click();
  await expect(page.getByRole("alert")).toContainText("REVISION_MISMATCH");
  await expect(page.getByRole("button", { name: "Record disposition" })).toBeDisabled();
  await page.getByRole("button", { name: "Refresh case", exact: true }).click();
  await expect(page.getByLabel("Reviewer", { exact: true })).toHaveValue("Reviewer draft");
  await expect(page.getByLabel("Decision note")).toHaveValue("Keep this draft after refreshing the case.");
  await expect(page.getByRole("button", { name: "Record disposition" })).toBeEnabled();
  expect(submissions).toBe(1);
});

test("review histories remain bound to the selected image", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("API connected", { exact: true })).toBeVisible();
  const evidence = page.getByRole("region", { name: "Evidence integrity" });
  const history = page.getByRole("region", { name: "Analysis and review history" });
  await page.getByRole("button", { name: /Select inspection image 1:/ }).click();
  await expect(evidence.getByText("accept", { exact: true })).toBeVisible();
  await expect(history.locator(".history-decision")).toHaveText(["accept"]);
  await page.getByRole("button", { name: /Select inspection image 2:/ }).click();
  await expect(evidence.getByText("reject", { exact: true })).toBeVisible();
  await page.getByRole("radio", { name: "Needs review" }).click();
  await page.getByLabel("Reviewer", { exact: true }).fill("History reviewer");
  await page.getByLabel("Decision note").fill("Second opinion on this image only.");
  await page.getByRole("button", { name: "Record disposition" }).click();
  await expect(evidence.getByText("needs_review", { exact: true })).toBeVisible();
  await expect(history.locator(".history-decision")).toHaveText(["reject", "needs_review"]);
  await page.getByRole("button", { name: /Select inspection image 1:/ }).click();
  await expect(history.locator(".history-decision")).toHaveText(["accept"]);
  await expect(history).not.toContainText("Second opinion on this image only.");
});

test("export hash mismatch never offers a verified download", async ({ page }) => {
  await page.route("**/api/cases/*/export", async (route) => {
    const response = await route.fetch();
    const document = await response.json();
    await route.fulfill({ response, json: { ...document, bundle_sha256: "0".repeat(64) } });
  });
  await page.goto("/");
  await expect(page.getByText("API connected", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Export verified bundle", exact: true }).click();
  await expect(page.getByRole("alert")).toContainText("Export identity or hash mismatch");
  await expect(page.getByRole("link", { name: "Download verified ZIP" })).toHaveCount(0);
});
