import { expect, test } from "@playwright/test";
import { BROKER, login, payWithSimulatedProvider, resetDemo } from "./helpers";

/** Broker onboards a brand-new customer; the customer pays the premium and a mid-term add-on. */
test.beforeAll(resetDemo);

test("create customer, issue policy, pay, add coverage, pay again", async ({ page }) => {
  const suffix = Date.now().toString().slice(-6);
  const customerEmail = `owner${suffix}@tidewater.example`;
  const password = "Tidewater-Demo-1";

  await login(page, BROKER);
  await page.goto("/broker/customers");
  await page.getByRole("button", { name: "New customer" }).click();
  await page.fill("#c-legal_name", `Tidewater Kayak Rentals ${suffix} LLC`);
  await page.fill("#c-industry", "Recreation");
  await page.fill("#c-contact_name", "Rosa Alvarez");
  await page.fill("#c-email", customerEmail);
  await page.fill("#c-city", "Portland");
  await page.fill("#c-state", "ME");
  await page.fill("#c-postal_code", "04101");
  await page.getByRole("button", { name: "Create customer" }).click();
  await page.waitForURL(/\/broker\/customers\/[0-9a-f-]{36}$/);

  await page.getByRole("button", { name: "Portal login" }).click();
  await page.fill("#a-password", password);
  await page.getByRole("button", { name: "Create login" }).click();
  await expect(page.getByText(customerEmail).first()).toBeVisible();

  await page.getByRole("link", { name: "Issue policy" }).first().click();
  await page.waitForURL(/\/broker\/policies\/new/);
  await page.fill("#start", "2026-12-01");
  await expect(page.getByText("365 days").first()).toBeVisible();
  await page.getByRole("button", { name: "Issue policy" }).click();
  await page.waitForURL(/\/broker\/policies\/[0-9a-f-]{36}$/);
  await expect(page.getByTestId("policy-balance")).toHaveText("$3,650.00");
  const policyUrl = page.url();

  await login(page, { email: customerEmail, password });
  await expect(page.getByTestId("portal-outstanding")).toHaveText("$3,650.00");
  await page.goto("/portal/policies");
  await page.getByRole("row", { name: /PD-2026-/ }).getByRole("link").first().click();
  await payWithSimulatedProvider(page, "pay-policy");

  // Broker adds equipment breakdown ($365/yr) for the last 335 days → $335.00.
  await login(page, BROKER);
  await page.goto(policyUrl);
  await expect(page.getByTestId("policy-balance")).toHaveText("$0.00");
  await page.getByRole("button", { name: "Add coverage" }).click();
  await page.locator("#cov-code").click();
  await page.getByRole("option", { name: /Equipment Breakdown/ }).click();
  await page.fill("#cov-date", "2026-12-31");
  await page.fill("#cov-annual", "365.00");
  await page.getByRole("button", { name: "Add and charge $335.00" }).click();
  await expect(page.getByTestId("policy-balance")).toHaveText("$335.00");

  await login(page, { email: customerEmail, password });
  await page.goto("/portal/policies");
  await page.getByRole("row", { name: /PD-2026-/ }).getByRole("link").first().click();
  await payWithSimulatedProvider(page, "pay-policy");
  await page.goto("/portal");
  await expect(page.getByText("You're all paid up")).toBeVisible();
});
