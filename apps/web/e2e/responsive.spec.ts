import { expect, test } from "@playwright/test";
import { signIn } from "./helpers";

test("mobile: studio stacks, navigation opens from the menu button", async ({ page }) => {
  await signIn(page);
  await expect(page.getByTestId("start-call")).toBeVisible();
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await page.getByRole("button", { name: "Open navigation" }).click();
  await expect(page.getByRole("navigation").getByRole("link", { name: "Audit Explorer" })).toBeVisible();
});
