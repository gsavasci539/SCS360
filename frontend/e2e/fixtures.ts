import { test as base, expect, type Page } from "@playwright/test";
export type { Page } from "@playwright/test";
export { expect };
export const test = base.extend<{ independentLoginWindow: void }>({
  independentLoginWindow: [async ({ request }, use) => {
    const response = await request.post("/api/__acceptance/reset-limits");
    expect(response.ok()).toBe(true);
    await use();
  }, { auto: true }],
});

export async function webCsrfHeaders(page: Page) {
  const response = await page.request.get("/api/auth/web/csrf");
  expect(response.ok()).toBe(true);
  const { csrf_token: token } = (await response.json()).data;
  expect(typeof token).toBe("string");
  expect(token.length).toBeGreaterThan(0);
  return { Origin: new URL(page.url()).origin, "X-CSRF-Token": token };
}
