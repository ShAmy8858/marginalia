import AxeBuilder from "@axe-core/playwright";

import { ANSWERABLE, ask, expect, test, waitForSettled } from "./helpers";

const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

for (const path of ["/", "/file", "/evaluation", "/privacy"]) {
  test(`${path} has no detectable accessibility violations`, async ({ page }) => {
    await page.goto(path);
    const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    expect(results.violations).toEqual([]);
  });
}

test("an answer and its open source have no detectable accessibility violations", async ({ page }) => {
  await page.goto("/");
  const answer = await ask(page, ANSWERABLE);
  await waitForSettled(page, answer);
  expect((await new AxeBuilder({ page }).withTags(TAGS).analyze()).violations).toEqual([]);

  await answer.getByRole("button", { name: /^Source 1\b/ }).first().click();
  await expect(page.getByRole("dialog").locator("mark").first()).toBeVisible();
  // Measure colours once the drawer has finished sliding and fading in.
  await page.waitForFunction(() => document.getAnimations().every((animation) => animation.playState !== "running"));
  // The page behind the modal is inert and dimmed, and was checked above; check the dialog.
  const dialog = await new AxeBuilder({ page }).withTags(TAGS).include('[role="dialog"]').analyze();
  expect(dialog.violations).toEqual([]);
});
