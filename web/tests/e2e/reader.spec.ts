import { ANSWERABLE, OFF_TOPIC, ask, expect, test, waitForAnswer } from "./helpers";

test("answers with cited sentences and opens the passage behind a citation", async ({ page, isMobile }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("every sentence cited in the margin");

  const answer = await ask(page, ANSWERABLE);
  await waitForAnswer(answer);

  // Every sentence shown carries at least one citation.
  const sentences = answer.locator(".sentence");
  const count = await sentences.count();
  expect(count).toBeGreaterThan(0);
  await expect(answer.locator("sup")).toHaveCount(count);

  if (isMobile) {
    await expect(page.getByRole("complementary", { name: "Sources for this answer" })).toHaveCount(0);
  } else {
    const margin = page.getByRole("complementary", { name: "Sources for this answer" });
    await expect(margin.getByRole("listitem").first()).toBeVisible();
    // The first note sits level with the sentence that first cites it.
    const sentenceTop = (await sentences.first().boundingBox())!.y;
    const noteTop = (await margin.getByRole("listitem").first().boundingBox())!.y;
    expect(Math.abs(noteTop - sentenceTop)).toBeLessThan(24);
  }

  await answer.getByRole("button", { name: /^Source 1\b/ }).first().click();
  const source = page.getByRole("dialog");
  await expect(source).toBeVisible();
  await expect(source.locator("mark").first()).toBeVisible();
  await expect(source.getByRole("link", { name: /Open the original page/ })).toHaveAttribute(
    "href",
    /^https:\/\/handbook\.gitlab\.com\/handbook\//,
  );
  await expect(source).toContainText("CC BY-SA 4.0");
  await page.keyboard.press("Escape");
  await expect(source).toBeHidden();
  // Focus goes back to the citation that opened the source.
  await expect(answer.getByRole("button", { name: /^Source 1\b/ }).first()).toBeFocused();

  const followUp = await ask(page, "And for family members?", "Ask a follow-up");
  await expect(followUp).toBeVisible();
  await expect(page.getByRole("article")).toHaveCount(2);
});

test("refuses with a reason and the nearest pages, and hands the question to a person", async ({ page }) => {
  await page.goto("/");
  const answer = await ask(page, OFF_TOPIC);
  const refusal = answer.getByRole("region", { name: "No answer" });
  await expect(refusal).toContainText("No passage came close enough");
  await expect(refusal.getByRole("heading", { name: "Nearest pages" })).toBeVisible();
  await expect(refusal.getByRole("listitem")).toHaveCount(3);
  await expect(answer.locator(".sentence")).toHaveCount(0);

  await refusal.getByLabel("Your email").fill("not-an-email");
  await refusal.getByRole("button", { name: "Send to a person" }).click();
  await expect(refusal.getByText("Enter an email address such as name@example.com.")).toBeVisible();

  await refusal.getByLabel("Your email").fill("reader@example.com");
  await refusal.getByRole("button", { name: "Send to a person" }).click();
  await expect(refusal.getByRole("status")).toContainText("Email is not set up on this demo");
});

test("starts over from a starter question", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Can I bring my dog to work on Fridays?" }).click();
  await expect(page.getByRole("article", { name: "Can I bring my dog to work on Fridays?" })).toBeVisible();
  await page.getByRole("button", { name: "Start over with a new question" }).click();
  await expect(page.getByRole("article")).toHaveCount(0);
  await expect(page.getByLabel("Ask the handbook")).toBeVisible();
});
