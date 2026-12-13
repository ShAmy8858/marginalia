import { POLICY_PDF, ask, expect, makePdf, test, waitForAnswer } from "./helpers";

test("answers from an uploaded PDF and deletes it on request", async ({ page }) => {
  await page.goto("/file");
  await page.locator('input[type="file"]').setInputFiles({
    name: "remote-policy.pdf",
    mimeType: "application/pdf",
    buffer: makePdf(POLICY_PDF),
  });

  const file = page.getByRole("region", { name: "Your file" });
  await expect(file).toContainText("remote-policy.pdf");
  await expect(file).toContainText(/2 pages, \d+ passages?\./, { timeout: 30_000 });
  await expect(file).toContainText(/Deleted at .+, in (5\d|60) minutes\./);

  const answer = await ask(page, "How many days a week can employees work remotely?", "Ask about remote-policy.pdf");
  await waitForAnswer(answer);
  await answer.getByRole("button", { name: /^Source 1\b/ }).first().click();
  const source = page.getByRole("dialog");
  await expect(source).toContainText("From your file");
  await expect(source.locator("mark").first()).toBeVisible();
  await page.keyboard.press("Escape");

  // The tab keeps the file across a reload, and only this tab knows its key.
  await page.reload();
  await expect(file).toContainText("remote-policy.pdf");

  await file.getByRole("button", { name: "Delete my file now" }).click();
  await expect(page.getByText("Deleted. Nothing from your file is kept.")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("button", { name: "Upload PDF" })).toBeVisible();
});

test("refuses files over 10 MB and files that are not PDFs before sending them", async ({ page }) => {
  let uploads = 0;
  page.on("request", (request) => {
    if (request.url().endsWith("/v1/sessions") && request.method() === "POST") uploads += 1;
  });
  await page.goto("/file");
  const input = page.locator('input[type="file"]');

  await input.setInputFiles({ name: "big.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(10.5 * 1024 * 1024) });
  await expect(page.getByRole("main").getByRole("alert")).toContainText("The limit is 10 MB.");

  await input.setInputFiles({ name: "notes.txt", mimeType: "text/plain", buffer: Buffer.from("hello") });
  await expect(page.getByRole("main").getByRole("alert")).toContainText("notes.txt is not a PDF.");
  expect(uploads).toBe(0);
});

test("says plainly when a PDF has no text to read", async ({ page }) => {
  await page.goto("/file");
  await page.locator('input[type="file"]').setInputFiles({
    name: "scan.pdf",
    mimeType: "application/pdf",
    buffer: makePdf([[""], [""]]),
  });
  await expect(page.getByRole("main").getByRole("alert")).toContainText("looks scanned", { timeout: 30_000 });
  await page.getByRole("button", { name: "Upload a different file" }).click();
  await expect(page.getByRole("button", { name: "Upload PDF" })).toBeVisible();
});
