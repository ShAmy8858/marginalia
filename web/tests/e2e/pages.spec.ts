import { expect, test } from "./helpers";

test("the evaluation page shows every question, and the chart reads out by keyboard", async ({ page }) => {
  await page.goto("/evaluation");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await expect(page.getByRole("table").locator("tbody tr")).toHaveCount(50);
  await expect(page.getByText("Right page among the six passages given to the model")).toBeVisible();

  const chart = page.getByRole("group", { name: /Score of the closest passage/ });
  await chart.focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.locator("[aria-live=polite]").filter({ hasText: "Score" })).toContainText(/Score 0\.\d{3}/);
});

test("privacy, robots and sitemap are served", async ({ page, request }) => {
  await page.goto("/privacy");
  await expect(page.getByRole("heading", { name: "Privacy" })).toBeVisible();
  await expect(page.getByText("No cookies, no analytics")).toBeVisible();

  const robots = await request.get("/robots.txt");
  expect(robots.ok()).toBe(true);
  // Only the production deployment may be indexed.
  expect(await robots.text()).toContain("Disallow: /");

  const sitemap = await request.get("/sitemap.xml");
  expect(await sitemap.text()).toContain("/evaluation");
});

test("an unknown address gets a real 404 page", async ({ page, consoleErrors }) => {
  const response = await page.goto("/no-such-page");
  expect(response?.status()).toBe(404);
  // The browser reports the 404 response itself; that one is expected here.
  const expected = consoleErrors.filter((text) => /status of 404/.test(text));
  expect(expected.length).toBeLessThanOrEqual(1);
  consoleErrors.splice(0, consoleErrors.length, ...consoleErrors.filter((text) => !expected.includes(text)));
  await expect(page.getByRole("heading", { name: "There is no page here" })).toBeVisible();
});

test("pages send the security headers", async ({ request }) => {
  const response = await request.get("/");
  const headers = response.headers();
  expect(headers["content-security-policy"]).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["x-content-type-options"]).toBe("nosniff");
});
