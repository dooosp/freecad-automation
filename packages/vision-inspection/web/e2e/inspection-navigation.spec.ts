import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";

async function png(page: Page, color: string): Promise<Buffer> {
  const data = await page.evaluate((fill) => {
    const canvas = document.createElement("canvas");
    canvas.width = 32;
    canvas.height = 24;
    const context = canvas.getContext("2d");
    if (!context) throw new Error("Canvas unavailable");
    context.fillStyle = fill;
    context.fillRect(0, 0, 32, 24);
    return canvas.toDataURL("image/png");
  }, color);
  return Buffer.from(data.split(",")[1], "base64");
}

test.beforeEach(async ({ request }) => {
  const reset = await request.post("http://127.0.0.1:8000/api/demo/reset");
  expect(reset.ok(), await reset.text()).toBeTruthy();
});

test("image selection shows the selected evidence and keeps comparison transforms synchronized", async ({ page }) => {
  const consoleErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  await page.goto("/");
  await expect(page.getByText("API connected", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "New case" }).click();
  await page.getByLabel("Part ID").fill("PART-VIEWER");
  await page.getByLabel("Revision").fill("REV-A");
  await page.getByRole("button", { name: "Create case" }).click();
  await expect(page.locator("#workspace-title")).toHaveText("PART-VIEWER");
  await page.getByLabel("Upload reference").setInputFiles({
    name: "reference.png", mimeType: "image/png", buffer: await png(page, "#304050"),
  });
  await expect(page.locator(".case-id")).toContainText("State rev 2");
  await page.getByLabel("Upload inspection").setInputFiles({
    name: "first.png", mimeType: "image/png", buffer: await png(page, "#304050"),
  });
  await expect(page.locator(".case-id")).toContainText("State rev 3");
  await page.getByLabel("Upload inspection").setInputFiles({
    name: "second.png", mimeType: "image/png", buffer: await png(page, "#ff5030"),
  });
  await expect(page.locator(".case-id")).toContainText("State rev 4");
  await page.getByRole("button", { name: "Run baseline inspection" }).click();
  await expect(page.getByRole("button", { name: "Run again" })).toBeEnabled();
  await expect(page.locator(".image-comparison figure").nth(1).locator("figcaption")).toContainText("second.png");

  const zoom = page.getByRole("slider", { name: "Zoom" });
  await zoom.focus();
  await page.keyboard.press("End");
  await page.getByRole("slider", { name: "Horizontal pan" }).focus();
  await page.keyboard.press("End");
  await page.getByRole("slider", { name: "Vertical pan" }).focus();
  await page.keyboard.press("Home");
  const transforms = await page.locator(".viewer-image-layer").evaluateAll((layers) =>
    layers.map((layer) => (layer as HTMLElement).style.transform));
  expect(transforms).toEqual(["translate(50%, -50%) scale(4)", "translate(50%, -50%) scale(4)"]);
  await expect(page.locator(".mask-image-overlay")).toBeVisible();
  await page.getByRole("slider", { name: "Overlay opacity" }).focus();
  await page.keyboard.press("End");
  await expect(page.locator(".mask-image-overlay")).toHaveCSS("opacity", "1");

  await page.getByRole("button", { name: "Select inspection image 1: first.png" }).click();
  await expect(page.getByRole("button", { name: "Select inspection image 1: first.png" })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".image-comparison figure").nth(1).locator("figcaption")).toContainText("first.png");
  await expect(page.locator(".mask-image-overlay")).toHaveCount(0);
  await expect(page.getByRole("checkbox", { name: "Anomaly overlay" })).toBeDisabled();

  await page.getByRole("button", { name: "Reset view" }).click();
  await expect(zoom).toHaveValue("1");
  await page.getByRole("button", { name: "한국어" }).click();
  await expect(page.getByRole("slider", { name: "확대" })).toBeVisible();
  expect(consoleErrors).toEqual([]);
});

test("failed images and masks expose retry and never display a fabricated overlay", async ({ page }) => {
  let imageFailure = true;
  let maskFailure = true;
  await page.route("**/api/images/*", async (route) => {
    if (imageFailure) await route.abort();
    else await route.continue();
  });
  // Seeded analyses are immutable and reruns reuse their IDs. Intercept the
  // initial mask request before image recovery can load it into the viewer.
  await page.route("**/api/analyses/*/mask", async (route) => {
    if (maskFailure) await route.abort();
    else await route.continue();
  });
  await page.goto("/");
  const inspection = page.locator(".image-comparison figure").nth(1);
  await expect(inspection.getByRole("alert")).toContainText("Image could not be loaded");
  await expect(page.locator(".mask-image-overlay")).toHaveCount(0);
  imageFailure = false;
  await inspection.getByRole("button", { name: "Retry image" }).click();
  await expect(inspection.locator(".viewer-source-image")).toBeVisible();
  await expect(inspection.getByRole("alert")).toContainText("Mask could not be loaded");
  await expect(page.locator(".mask-image-overlay")).toHaveCount(0);
  maskFailure = false;
  await inspection.getByRole("button", { name: "Retry mask" }).click();
  await expect(page.locator(".mask-image-overlay")).toBeVisible();
  await expect(inspection.getByRole("alert")).toHaveCount(0);
});

test("a successfully decoded mask with different dimensions is blocked", async ({ page }) => {
  // A 1x1 valid PNG is intentionally incompatible with the demo inspection.
  const incompatibleMask = Buffer.from(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGP4DwABAQEAsTj2FAAAAABJRU5ErkJggg==",
    "base64",
  );
  await page.route("**/api/analyses/*/mask", (route) => route.fulfill({
    status: 200, contentType: "image/png", body: incompatibleMask,
  }));
  await page.goto("/");
  await expect(page.locator(".image-comparison figure").nth(1).getByRole("alert"))
    .toContainText("Mask dimensions do not match the image");
  await expect(page.locator(".mask-image-overlay")).toHaveCount(0);
});
