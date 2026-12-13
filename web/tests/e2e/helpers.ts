import { test as base, expect, type Locator, type Page } from "@playwright/test";

export const E2E_DESK = { username: "owner", password: "e2e-desk-password" };

/** From the fixture pages (api/tests/fixtures/handbook): Modern Health's session allowance. */
export const ANSWERABLE = "How many therapy sessions does Modern Health include each year?";
/** Nothing in the fixture pages comes close. */
export const OFF_TOPIC = "What is the capital of Mongolia?";

/**
 * Every test fails if the page logs an error or throws: a CSP violation, a hydration
 * mismatch or an unhandled promise shows up here even when the screen looks right.
 */
export const test = base.extend<{ consoleErrors: string[] }>({
  consoleErrors: [
    async ({ page }, use) => {
      const errors: string[] = [];
      page.on("console", (message) => {
        if (message.type() === "error") errors.push(message.text());
      });
      page.on("pageerror", (error) => errors.push(error.message));
      await use(errors);
      expect(errors, "console errors").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/** Type a question into the field with this label and send it with Enter. */
export async function ask(page: Page, question: string, label: string | RegExp = "Ask the handbook"): Promise<Locator> {
  const field = page.getByLabel(label);
  await field.fill(question);
  await field.press("Enter");
  return page.getByRole("article", { name: question });
}

/** The answer has finished revealing when its first citation can be opened. */
export async function waitForAnswer(answer: Locator): Promise<void> {
  await expect(answer.getByRole("button", { name: /^Source 1\b/ }).first()).toBeVisible();
}

/**
 * Wait until the answer has finished arriving: no word still being revealed and no note still
 * fading in. Colours measured mid-fade read as low contrast, which is a timing artefact, not the page.
 */
export async function waitForSettled(page: Page, answer: Locator): Promise<void> {
  await waitForAnswer(answer);
  await expect
    .poll(
      async () => {
        const before = await answer.innerText();
        await page.waitForTimeout(400);
        const idle = await page.evaluate(() =>
          document.getAnimations().every((animation) => animation.playState !== "running"),
        );
        return idle && before === (await answer.innerText());
      },
      { timeout: 20_000 },
    )
    .toBe(true);
}

function pdfString(text: string): string {
  return text.replace(/\\/g, "\\\\").replace(/\(/g, "\\(").replace(/\)/g, "\\)");
}

/** A small valid PDF with a real text layer, one list of lines per page (as in the API tests). */
export function makePdf(pages: string[][]): Buffer {
  const objects: string[] = [];
  const pageIds = pages.map((_, index) => 4 + index * 2);
  objects.push("<< /Type /Catalog /Pages 2 0 R >>");
  objects.push(`<< /Type /Pages /Kids [${pageIds.map((id) => `${id} 0 R`).join(" ")}] /Count ${pages.length} >>`);
  objects.push("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>");
  pages.forEach((lines, index) => {
    const contentId = pageIds[index]! + 1;
    objects.push(
      `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents ${contentId} 0 R >>`,
    );
    const stream = `BT /F1 11 Tf 14 TL 72 720 Td ${lines.map((line) => `(${pdfString(line)}) Tj T*`).join(" ")} ET`;
    objects.push(`<< /Length ${Buffer.byteLength(stream, "latin1")} >>\nstream\n${stream}\nendstream`);
  });
  let out = "%PDF-1.7\n";
  const offsets: number[] = [];
  objects.forEach((body, index) => {
    offsets.push(Buffer.byteLength(out, "latin1"));
    out += `${index + 1} 0 obj\n${body}\nendobj\n`;
  });
  const xref = Buffer.byteLength(out, "latin1");
  out += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets) out += `${String(offset).padStart(10, "0")} 00000 n \n`;
  out += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return Buffer.from(out, "latin1");
}

export const POLICY_PDF = [
  [
    "Northwind Remote Work Policy",
    "Employees may work remotely up to three days each week.",
    "Remote days must be agreed with your manager one week in advance.",
    "The company pays a home office stipend of 400 euros once a year.",
  ],
  [
    "Equipment",
    "Laptops are replaced every four years by the IT service desk.",
    "Lost equipment must be reported to security within 24 hours.",
  ],
];
