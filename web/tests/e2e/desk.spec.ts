import { E2E_DESK, OFF_TOPIC, ask, expect, test } from "./helpers";

test("the desk is closed without the owner's password", async ({ playwright, baseURL }) => {
  const anonymous = await playwright.request.newContext({ baseURL });
  const response = await anonymous.get("/desk");
  expect(response.status()).toBe(401);
  expect(response.headers()["www-authenticate"]).toContain("Basic");
  await anonymous.dispose();
});

test("an unanswered question reaches the owner's desk", async ({ page, browser, baseURL }) => {
  await page.goto("/");
  const answer = await ask(page, OFF_TOPIC);
  await expect(answer.getByRole("region", { name: "No answer" })).toBeVisible();

  const owner = await browser.newContext({ baseURL, httpCredentials: E2E_DESK });
  const desk = await owner.newPage();
  await desk.goto("/desk");
  const unanswered = desk.getByRole("region", { name: "Unanswered questions" });
  await expect(unanswered).toContainText(OFF_TOPIC);
  await expect(unanswered).toContainText("Nothing close enough");
  await owner.close();
});
