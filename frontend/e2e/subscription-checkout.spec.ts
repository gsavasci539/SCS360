import { expect, test } from "./fixtures";

const periods = [
  { name: "Başlangıç", title: "aylık", code: "SCS360-BASLANGIC-MONTHLY", months: 1, amount: 1990, formatted: "₺1.990,00", viewport: { width: 1440, height: 950 } },
  { name: "Başlangıç", title: "yıllık", code: "SCS360-BASLANGIC-ANNUAL", months: 12, amount: 19900, formatted: "₺19.900,00", viewport: { width: 390, height: 844 } },
  { name: "Kampüs", title: "aylık", code: "SCS360-KAMPUS-MONTHLY", months: 1, amount: 3990, formatted: "₺3.990,00", viewport: { width: 1440, height: 950 } },
  { name: "Kampüs", title: "yıllık", code: "SCS360-KAMPUS-ANNUAL", months: 12, amount: 39900, formatted: "₺39.900,00", viewport: { width: 390, height: 844 } },
  { name: "Kurumsal", title: "aylık", code: "SCS360-KURUMSAL-MONTHLY", months: 1, amount: 7990, formatted: "₺7.990,00", viewport: { width: 1440, height: 950 } },
  { name: "Kurumsal", title: "yıllık", code: "SCS360-KURUMSAL-ANNUAL", months: 12, amount: 79900, formatted: "₺79.900,00", viewport: { width: 390, height: 844 } },
] as const;
const hostedOrigin = "https://sandbox-api.iyzipay.com";

function addCalendarMonths(value: string, count: number) {
  const date = new Date(value);
  const day = date.getUTCDate();
  date.setUTCDate(1);
  date.setUTCMonth(date.getUTCMonth() + count);
  const last = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 0)).getUTCDate();
  date.setUTCDate(Math.min(day, last));
  return date.toISOString();
}

for (const period of periods) {
  test(`${period.name} ${period.title} satış paketi kayıt ve izole kart ödemesiyle bir kez etkinleşir`, async ({ page, context, request, baseURL }) => {
    test.skip(process.env.SCS360_ACCEPTANCE_SAAS_GATEWAY !== "1", "Requires a disposable local payment provider");
    const origin = new URL(baseURL!).origin;
    const callback = new URL("/api/subscription/iyzico/callback", origin).href;
    let providerToken = "";
    await context.route("**/*", async (route) => {
      const url = new URL(route.request().url());
      if (url.origin === origin) return route.continue();
      const allowedPath = providerToken && url.pathname === `/checkoutform/${providerToken}`;
      if (url.origin === hostedOrigin && allowedPath && !url.search && route.request().method() === "GET") {
        await route.fulfill({
          contentType: "text/html; charset=utf-8",
          body: `<!doctype html><html lang="tr"><meta charset="utf-8"><h1>İzole ödeme testi</h1>
          <form method="post" action="${callback}"><input name="token" type="hidden" value="${providerToken}"><button>Test sonucunu gönder</button></form></html>`,
        });
        return;
      }
      await route.abort();
    });

    const catalog = await request.get("/api/public/plans");
    expect(catalog.ok()).toBe(true);
    const plan = (await catalog.json()).data.find((row: { code: string }) => row.code === period.code);
    expect(plan).toBeDefined();
    expect(Number(plan.price)).toBe(period.amount);
    expect(plan.period_months).toBe(period.months);

    await page.setViewportSize(period.viewport);
    await page.goto("/fiyatlandirma");
    if (period.months === 12) await page.getByRole("button", { name: "Yıllık", exact: true }).click();
    const offer = page.getByRole("article").filter({ has: page.getByRole("heading", { name: period.name, exact: true }) });
    await expect(offer).toContainText(period.formatted);
    await expect(offer.getByRole("link", { name: "Paketi seç", exact: true })).toHaveAttribute("href", `/kayit?paket=${plan.id}`);
    await offer.getByRole("link", { name: "Paketi seç", exact: true }).click();

    const signup = page.getByRole("form", { name: "Kurum üyeliği oluştur", exact: true });
    const suffix = crypto.randomUUID();
    const owner = `sales-${suffix}@acceptance.example.com`;
    const password = crypto.randomUUID();
    await expect(page.getByRole("complementary")).toContainText(period.formatted);
    for (const [label, value] of [
      ["Kurum adı", `İzole kayıt ${suffix}`], ["Adınız", "Kabul"], ["Soyadınız", "Testi"],
      ["E-posta adresiniz", owner], ["Parola", password], ["Parola tekrarı", password],
    ]) await signup.getByLabel(label, { exact: true }).fill(value);

    const submitted = page.waitForResponse(r => new URL(r.url()).pathname === "/api/public/signup" && r.request().method() === "POST");
    const signedIn = page.waitForResponse(r => new URL(r.url()).pathname === "/api/auth/web/login" && r.request().method() === "POST");
    await signup.getByRole("button", { name: "Hesabı oluştur ve ödeme adımına geç", exact: true }).click();
    const signupResult = await submitted;
    expect(signupResult.ok()).toBe(true);
    expect(signupResult.request().postDataJSON()).toMatchObject({ plan_id: plan.id });
    expect(signupResult.request().postDataJSON()).not.toHaveProperty("price");
    const organizationId = (await signupResult.json()).data.organization_id;
    const login = await signedIn;
    expect(login.ok()).toBe(true);
    const session = (await login.json()).data;
    expect(session).not.toHaveProperty("access_token");
    expect(session.user.organization_id).toBe(organizationId);
    await expect(page).toHaveURL(new URL(`/subscription?paket=${plan.id}`, origin).href);
    await expect(page.getByRole("combobox", { name: "Üyelik paketi", exact: true })).toHaveValue(plan.id);

    const access = async () => {
      const reply = await page.request.get("/api/subscription/access");
      expect(reply.ok()).toBe(true);
      return (await reply.json()).data;
    };
    const pending = await access();
    expect(pending.access).toMatchObject({ status: "PENDING_PAYMENT", restricted: true });
    expect(pending.online_payment_available).toBe(true);
    expect((await page.request.get("/api/dashboard/summary")).status()).toBe(402);

    const requested = page.waitForResponse(r => new URL(r.url()).pathname === "/api/subscription/invoices" && r.request().method() === "POST");
    await page.getByRole("button", { name: "Ödeme talebi oluştur", exact: true }).click();
    const invoiceResponse = await requested;
    expect(invoiceResponse.ok()).toBe(true);
    expect(invoiceResponse.request().postDataJSON()).not.toHaveProperty("amount");
    const invoice = (await invoiceResponse.json()).data;
    expect(invoice).toMatchObject({ plan_id: plan.id, organization_id: organizationId, currency: "TRY", status: "PENDING" });
    expect(Number(invoice.amount)).toBe(period.amount);
    expect(new Date(invoice.period_end).toISOString()).toBe(addCalendarMonths(invoice.period_start, period.months));

    const history = page.getByRole("region", { name: "Üyelik ödeme geçmişi", exact: true });
    await expect(history).toContainText(period.formatted);
    await history.getByRole("button", { name: "Kartla öde", exact: true }).click();
    const payment = page.getByRole("form", { name: "Üyelik ödeme bilgileri", exact: true });
    for (const [label, value] of [
      ["Kimlik veya vergi numarası", "0000000000"], ["Telefon", "+905000000000"],
      ["Fatura adresi", "İzole test fatura adresi"], ["Şehir", "İstanbul"], ["Ülke", "Türkiye"],
    ]) await payment.getByLabel(label, { exact: true }).fill(value);
    const initialized = page.waitForResponse(r => new URL(r.url()).pathname === `/api/subscription/invoices/${invoice.id}/checkout` && r.request().method() === "POST");
    await payment.getByRole("button", { name: "Ödeme sayfasını hazırla", exact: true }).click();
    const init = await initialized;
    expect(init.ok()).toBe(true);
    const checkout = (await init.json()).data;
    expect(checkout.invoice.id).toBe(invoice.id);
    const providerUrl = new URL(checkout.checkout_url);
    expect(providerUrl.origin).toBe(hostedOrigin);
    const token = providerUrl.pathname.split("/").at(-1);
    expect(token).toMatch(/^browser-acceptance-[0-9a-f-]+$/);
    providerToken = token!;

    await page.getByRole("link", { name: "Güvenli ödeme sayfasını aç", exact: true }).click();
    await expect(page.getByRole("heading", { name: "İzole ödeme testi" })).toBeVisible();
    const notified = page.waitForResponse(r => r.url() === callback && r.request().method() === "POST");
    await page.getByRole("button", { name: "Test sonucunu gönder", exact: true }).click();
    expect((await notified).status()).toBe(303);
    await expect(page).toHaveURL(new URL("/subscription", origin).href);
    await expect(history).toContainText("Ödeme inceleniyor");
    await expect(page.getByRole("heading", { name: "Üyeliğinizi başlatın", exact: true })).toBeVisible();
    await expect(history.getByRole("button", { name: "Talebi iptal et", exact: true })).toHaveCount(0);
    expect((await access()).access).toMatchObject({ status: "PENDING_PAYMENT", restricted: true });
    expect((await page.request.get("/api/dashboard/summary")).status()).toBe(402);

    await history.getByRole("button", { name: "Ödeme sonucunu kontrol et", exact: true }).click();
    await expect(history).toContainText("Ödendi");
    await expect(page.getByRole("heading", { name: "Üyelik etkin", exact: true })).toBeVisible();
    const active = await access();
    expect(active.access).toMatchObject({ status: "ACTIVE", restricted: false, period_end: invoice.period_end });
    expect(active.package.period_months).toBe(period.months);
    expect((await page.request.get("/api/dashboard/summary")).ok()).toBe(true);

    const replay = await request.post(callback, { form: { token: providerToken }, maxRedirects: 0 });
    expect(replay.status()).toBe(303);
    const recheck = await page.request.post(`/api/subscription/invoices/${invoice.id}/payment-status`, {
      headers: { Origin: origin, "X-CSRF-Token": session.csrf_token },
    });
    expect(recheck.ok()).toBe(true);
    const paidHistory = await page.request.get("/api/subscription/invoices");
    expect(paidHistory.ok()).toBe(true);
    const rows = (await paidHistory.json()).data;
    expect(rows).toHaveLength(1);
    expect(rows[0]).toMatchObject({ id: invoice.id, status: "PAID", period_end: invoice.period_end });
    expect(Number(rows[0].amount)).toBe(period.amount);
    expect((await access()).access.period_end).toBe(invoice.period_end);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}
