import { expect, test } from "@playwright/test";
import { BROKER, login, resetDemo } from "./helpers";

/** Regression: a session the backend rejects must end on the login page, not in a redirect loop. */
test("invalid session cookie lands on the login page", async ({ page, context, baseURL }) => {
  const b64 = (o: object) => Buffer.from(JSON.stringify(o)).toString("base64url");
  // Well-formed but wrongly signed token: the proxy can read it, the backend rejects it.
  const forged = `${b64({ alg: "HS256", typ: "JWT" })}.${b64({ sub: "00000000-0000-0000-0000-000000000000", role: "broker", exp: 4102444800 })}.invalid`;
  await context.addCookies([{ name: "pd_session", value: forged, url: baseURL! }]);
  await page.goto("/broker");
  await page.waitForURL(/\/login/);
  await expect(page.getByRole("heading", { name: "Welcome back" })).toBeVisible();
});

test("a demo reset keeps an open broker session working", async ({ page }) => {
  await login(page, BROKER);
  await resetDemo();
  await page.reload();
  await expect(page.getByText("Policies requiring attention")).toBeVisible();
});
