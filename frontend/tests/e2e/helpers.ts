import { expect, type Page } from "@playwright/test";

export const BACKEND = process.env.E2E_BACKEND_URL ?? "http://localhost:8100";
export const BROKER = { email: "broker@policydesk.example", password: "Broker!Demo2026" };
export const MAYA = { email: "maya.chen@juniperlane.example", password: "Customer!Demo2026" };

/** Restore the deterministic demo data through the (dev-only) reset endpoint. */
export async function resetDemo() {
  const login = await fetch(`${BACKEND}/api/auth/login`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(BROKER),
  });
  expect(login.ok).toBeTruthy();
  const { access_token } = await login.json();
  const res = await fetch(`${BACKEND}/api/broker/demo/reset`, {
    method: "POST",
    headers: { authorization: `Bearer ${access_token}` },
  });
  expect(res.ok, "demo reset must be enabled (ENABLE_DEMO_RESET=true)").toBeTruthy();
}

export async function login(page: Page, who: { email: string; password: string }) {
  await page.context().clearCookies();
  await page.goto("/login");
  await page.fill("#email", who.email);
  await page.fill("#password", who.password);
  await page.click("button[type=submit]");
  await page.waitForURL(/\/(broker|portal)$/);
}

/** Pay the full outstanding balance of the open policy page through the simulated provider. */
export async function payWithSimulatedProvider(page: Page, payButton: string) {
  await page.getByTestId(payButton).click();
  await page.getByRole("radio", { name: /simulated/i }).check();
  await page.getByTestId("start-payment").click();
  await page.waitForURL(/\/portal\/pay\/simulated\//);
  await page.getByTestId("simulate-approve").click();
  await expect(page.getByTestId("payment-success")).toBeVisible();
}
