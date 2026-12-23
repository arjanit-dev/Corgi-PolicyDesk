import { expect, test } from "@playwright/test";
import { BROKER, MAYA, login, payWithSimulatedProvider, resetDemo } from "./helpers";

/**
 * The exact interview scenario on the seeded Juniper Lane Bakery policy:
 * base $3,650 and Cyber add-on $200 already paid; the add-on really started 7 days earlier.
 * Then the customer pays the $14, and the broker cancels with a pro-rata refund.
 */
test.beforeAll(resetDemo);

test("seven-day correction, customer payment, cancellation and refund", async ({ page }) => {
  // --- Broker corrects the effective date -------------------------------------------
  await login(page, BROKER);
  await page.goto("/broker/policies");
  await page.getByRole("link", { name: "PD-2026-001001" }).click();
  await expect(page.getByTestId("policy-balance")).toHaveText("$0.00");

  await page.getByTestId("correct-cyber_liability").click();
  await page.getByTestId("correction-date").fill("2026-09-16");
  await expect(page.getByTestId("correction-preview")).toBeVisible();
  await expect(page.getByTestId("revised-days")).toHaveText("107");
  await expect(page.getByTestId("revised-premium")).toHaveText("$214.00");
  await expect(page.getByTestId("adjustment")).toHaveText("+$14.00");
  await expect(page.getByTestId("balance-after")).toContainText("$14.00");

  // The preview recalculates for any other valid date (here: 3 days later = credit).
  await page.getByTestId("correction-date").fill("2026-09-26");
  await expect(page.getByTestId("revised-days")).toHaveText("97");
  await expect(page.getByTestId("adjustment")).toHaveText("−$6.00");
  await page.getByTestId("correction-date").fill("2026-09-16");
  await expect(page.getByTestId("adjustment")).toHaveText("+$14.00");

  await page.locator("#corr-reason").fill("Broker found the signed endorsement: coverage bound Sep 16");
  // Moving coverage earlier is retroactive: the broker must confirm the known-loss check first.
  await expect(page.getByTestId("confirm-correction")).toBeDisabled();
  await page.getByTestId("loss-acknowledgment").click();
  await page.getByTestId("confirm-correction").click();
  await expect(page.getByTestId("policy-balance")).toHaveText("$14.00");

  // Revision history shows the +$14.00 difference; the policy still reconciles.
  await page.getByTestId("coverage-cyber_liability").getByRole("button", { name: "Show revision history" }).click();
  await expect(page.getByTestId("revision-cyber_liability-2")).toContainText("+$14.00");
  await page.getByTestId("tab-reconciliation").click();
  await expect(page.getByTestId("reconciliation")).toContainText("Reconciled");
  await expect(page.getByTestId("reconciliation")).not.toContainText("Discrepancy detected");

  // The original $200 charge is preserved; the correction is a separate line.
  await page.getByRole("tab", { name: "Statement" }).click();
  await expect(page.getByTestId("ledger-row-charge")).toHaveCount(2);
  await expect(page.getByTestId("ledger-row-payment")).toHaveCount(2);
  await expect(page.getByTestId("ledger-row-debit_adjustment")).toHaveCount(1);
  await expect(page.getByTestId("ledger-row-debit_adjustment")).toContainText("+$14.00");
  await expect(page.getByTestId("statement-balance")).toContainText("$14.00");

  // --- Customer sees and pays the $14 ------------------------------------------------
  await login(page, MAYA);
  await expect(page.getByTestId("portal-outstanding")).toHaveText("$14.00");
  await page.goto("/portal/policies");
  await page.getByRole("row", { name: /PD-2026-001001/ }).getByRole("link").first().click();
  await expect(page.getByTestId("customer-correction")).toContainText("7 days earlier");
  await expect(page.getByTestId("customer-correction")).toContainText("$14.00");
  await payWithSimulatedProvider(page, "pay-policy");
  await page.goto("/portal");
  await expect(page.getByText("You're all paid up")).toBeVisible();

  // --- Broker cancels with a pro-rata refund ----------------------------------------
  await login(page, BROKER);
  await page.goto("/broker/policies");
  await page.getByRole("link", { name: "PD-2026-001001" }).click();
  await page.getByRole("button", { name: "Cancel policy" }).click();
  await page.locator("#cancel-date").fill("2026-12-01");
  // 31 unearned days: base $3,650 × 31/365 = $310.00, cyber $730 × 31/365 = $62.00.
  await expect(page.getByTestId("refund-due")).toHaveText("$372.00");
  // The preview shows which payments the refund goes back to (newest first).
  await expect(page.getByTestId("refund-allocation")).toContainText("$158.00");
  await page.locator("#cancel-reason").fill("Insured closed the second location");
  await page.getByTestId("confirm-cancel").click();
  await expect(page.getByText("Cancelled").first()).toBeVisible();
  await expect(page.getByTestId("policy-balance")).toHaveText("$0.00");

  await page.getByRole("tab", { name: "Statement" }).click();
  await expect(page.getByTestId("ledger-row-cancellation_credit")).toHaveCount(2);
  // $372 is refunded to the original payments, newest first: $14 + $200 + $158.
  const refunds = page.getByTestId("ledger-row-refund");
  await expect(refunds).toHaveCount(3);
  await expect(refunds.nth(0)).toContainText("+$14.00");
  await expect(refunds.nth(1)).toContainText("+$200.00");
  await expect(refunds.nth(2)).toContainText("+$158.00");
  await expect(page.getByTestId("statement-balance")).toContainText("$0.00");

  // Audit pages: the whole book reconciles and every provider call is in the integration log.
  await page.goto("/broker/reconciliation");
  await expect(page.getByRole("link", { name: "PD-2026-001001" })).toBeVisible();
  await expect(page.getByText("Discrepancy detected")).toHaveCount(0);
  await page.goto("/broker/integrations");
  await expect(page.getByTestId("integration-log")).toContainText("Create refund");
  await expect(page.getByTestId("integration-log")).toContainText("PD-2026-001001");
});
