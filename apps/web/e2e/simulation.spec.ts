import { expect, test } from "@playwright/test";
import { collectErrors, signIn } from "./helpers";

test.describe("Live Call Studio — simulation", () => {
  test("runs a scenario end to end with live transcript, extraction, audit and report", async ({ page }) => {
    const errors = collectErrors(page);
    await signIn(page);
    await expect(page.getByTestId("app-mode")).toHaveText(/simulation/i);
    await expect(page.getByText("SIMULATION MODE", { exact: false }).first()).toBeVisible();

    await page.getByLabel("Scenario").selectOption("S08");
    await page.getByLabel("Speed").selectOption("0");
    await page.getByTestId("start-call").click();

    // live transcript and audit stream populate while the call runs
    await expect(page.getByTestId("transcript")).toContainText("VAANI (AI)", { ignoreCase: true });
    await expect(page.getByTestId("audit-console")).toContainText("CALL_CONNECTED");
    await expect(page.getByTestId("audit-console")).toContainText("AI_DISCLOSURE_DELIVERED");

    // the customer's correction is reflected in source-linked extraction
    await expect(page.getByTestId("call-ended")).toBeVisible({ timeout: 120_000 });
    await expect(page.getByTestId("field-loan_amount")).toContainText("15,00,000");
    await expect(page.getByTestId("field-loan_amount")).toContainText("corrected from");

    // open the call record: report, verified audit chain, downloads
    await page.getByTestId("call-ended").getByRole("link").click();
    await expect(page.getByTestId("report-summary")).toContainText("SIMULATED");
    await expect(page.getByTestId("report-summary")).toContainText("not a lender approval");
    await expect(page.getByTestId("audit-chain")).toContainText("Valid");
    const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "PDF" }).click()]);
    expect(download.suggestedFilename()).toMatch(/\.pdf$/);

    expect(errors).toEqual([]);
  });

  test("opt-out scenario ends the call politely and is recorded", async ({ page }) => {
    await signIn(page);
    await page.getByLabel("Scenario").selectOption("S09");
    await page.getByLabel("Speed").selectOption("0");
    await page.getByTestId("start-call").click();
    await expect(page.getByTestId("call-ended")).toBeVisible({ timeout: 120_000 });
    await expect(page.getByTestId("call-ended")).toContainText(/opted out/i);
    await expect(page.getByTestId("audit-console")).toContainText("CUSTOMER_OPTED_OUT");
  });
});

test.describe("Console modules", () => {
  test("all 18 navigation items render without errors", async ({ page }) => {
    const errors = collectErrors(page);
    await signIn(page);
    const items = ["Executive Overview", "Live Call Studio", "Active Calls", "Campaigns", "Leads", "Customers",
      "Call History", "Conversation Intelligence", "Voice Playground", "Loan Products", "AI Agent Configuration",
      "Knowledge Base", "Compliance Centre", "Audit Explorer", "Cost Analytics", "Reports", "Integrations",
      "Administration"];
    const nav = page.getByRole("navigation");
    for (const name of items) {
      await nav.getByRole("link", { name, exact: true }).click();
      await expect(page.locator(".wv-topbar h1")).toBeVisible();
      await page.waitForLoadState("networkidle");
    }
    expect(errors).toEqual([]);
  });

  test("integrations show honest provider status (no keys => not configured)", async ({ page }) => {
    await signIn(page);
    await page.goto("/integrations");
    await expect(page.getByTestId("provider-table")).toContainText(/not configured|not_configured/i);
    await expect(page.getByTestId("provider-table")).toContainText(/unimplemented/i);
  });

  test("voice playground refuses to fake audio without a TTS key", async ({ page }) => {
    await signIn(page);
    await page.goto("/playground");
    await page.getByTestId("preview-tts").first().click();
    await expect(page.getByTestId("tts-error")).toBeVisible();
  });

  test("viewer role cannot start calls", async ({ page }) => {
    await signIn(page, "viewer@winfin.demo");
    await page.getByLabel("Scenario").selectOption("S01");
    await page.getByTestId("start-call").click();
    await expect(page.getByTestId("call-error")).toContainText(/permission|forbidden|403/i);
  });
});
