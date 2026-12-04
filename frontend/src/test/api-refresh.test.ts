import axios, { AxiosError, type AxiosAdapter, type AxiosResponse } from "axios";
import { afterEach, expect, it, vi } from "vitest";
import { api, closeCurrentSession, restoreWebSession } from "../lib/api";
import { useAuthStore, hasPermission } from "../stores/auth";
import type { AuthUser } from "../types/api";
import { usePlatformWorkspace } from "../stores/platformWorkspace";

const user: AuthUser = { id: "user", first_name: "Test", last_name: "User", email: "test@example.com", is_super_admin: false,
  organization_id: "org", roles: [{ id: "role", name: "Kantin", slug: "canteen_staff" }], permissions: ["canteen.read", "canteen.write"], branch_ids: ["branch"] };
afterEach(() => { useAuthStore.getState().clearSession(); vi.restoreAllMocks(); });

it("API istekleri yalnız yapılandırılmış API yolu ve taban adresiyle gönderilir", async () => {
  useAuthStore.getState().setCookieSession(user, "csrf-test");
  const adapter = vi.fn<AxiosAdapter>(async (config) => ({ status: 200, statusText: "OK", config, headers: {}, data: {} }));
  await api.post("/students", {}, { adapter });
  expect(adapter.mock.calls[0][0].headers.get("X-CSRF-Token")).toBe("csrf-test");
  for (const url of ["https://other.example/api/ready", "//other.example/ready", "/outside/../ready"]) {
    await expect(api.post(url, {}, { adapter })).rejects.toThrow("yapılandırılan API yoluna");
  }
  await expect(api.get("/ready", { adapter, baseURL: "https://other.example" })).rejects.toThrow("yapılandırılan API yoluna");
  expect(adapter).toHaveBeenCalledOnce();
});

it.each([true, false])("geç web oturumu yükleme sonucu yeni hesabı değiştirmez (%s)", async (successful) => {
  vi.spyOn(axios, "get").mockResolvedValueOnce({ data: { data: { csrf_token: "csrf-old" } } });
  let complete!: () => void;
  const refresh = vi.spyOn(axios, "post").mockImplementation(() => new Promise((resolve, reject) => {
    complete = () => successful ? resolve({ data: { data: { user, csrf_token: "csrf-old" } } }) : reject(new Error("expired"));
  }));
  const restoring = restoreWebSession();
  await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  const next = { ...user, id: "next-user" };
  useAuthStore.getState().setCookieSession(next, "csrf-next");
  expect(refresh.mock.calls[0][2]?.signal?.aborted).toBe(true);
  complete();

  await restoring;
  expect(useAuthStore.getState().user?.id).toBe(next.id);
  expect(useAuthStore.getState().csrfToken).toBe("csrf-next");
});

it("web açılışında mevcut çerez oturumu tekrar kullanılabilir", async () => {
  useAuthStore.getState().setHydrated(false);
  vi.spyOn(axios, "get").mockResolvedValueOnce({ data: { data: { csrf_token: "csrf-old" } } });
  const reply = { data: { data: { user, csrf_token: "csrf-next" } } };
  vi.spyOn(axios, "post").mockResolvedValueOnce(reply);
  await restoreWebSession();
  expect(useAuthStore.getState()).toMatchObject({ hydrated: true, authenticated: true, csrfToken: "csrf-next" });
});

it("eski çıkış yanıtı yeni hesabın oturumuna dokunmaz", async () => {
  useAuthStore.getState().setCookieSession(user, "csrf-test");
  let complete!: (response: unknown) => void;
  const request = vi.spyOn(api, "post").mockImplementation(() => new Promise((resolve) => { complete = resolve; }));
  const closing = closeCurrentSession();
  const next = { ...user, id: "next-user" };
  useAuthStore.getState().setCookieSession(next, "csrf-next");
  expect(request.mock.calls[0][2]?.signal?.aborted).toBe(true);
  complete({ data: { success: true } });

  await expect(closing).resolves.toBe("superseded");
  expect(useAuthStore.getState().user?.id).toBe(next.id);
});

it("bearer çıkışı yenileme bilgisiyle sunucuyu denetler ve çevrimdışıyken belleği temizler", async () => {
  useAuthStore.getState().setSession({ access_token: "token", refresh_token: "refresh", token_type: "bearer", user });
  const request = vi.spyOn(api, "post").mockRejectedValueOnce(new Error("offline"));
  await expect(closeCurrentSession()).resolves.toBe("local-only");
  expect(request).toHaveBeenCalledWith("/auth/logout", { refresh_token: "refresh" }, expect.objectContaining({ signal: expect.any(AbortSignal) }));
  expect(useAuthStore.getState().accessToken).toBeNull();
  expect(useAuthStore.getState().refreshToken).toBeNull();
});

it("eşzamanlı 401 yanıtında bir kez yeniler ve kaldırılan yetkiyi arayüzden çıkarır", async () => {
  useAuthStore.getState().setSession({ access_token: "old", refresh_token: "refresh-old", token_type: "bearer", user }, true);
  const refreshedUser = { ...user, permissions: ["canteen.read"] };
  const refresh = vi.spyOn(axios, "post").mockResolvedValue({ data: { data: { access_token: "new", refresh_token: "refresh-new", user: refreshedUser } } });
  const adapter: AxiosAdapter = async (config) => {
    const response: AxiosResponse = { status: 200, statusText: "OK", config, headers: {}, data: { success: true } };
    if (config.headers.Authorization !== "Bearer new") {
      response.status = 401;
      throw new AxiosError("Expired", "ERR_BAD_REQUEST", config, undefined, response);
    }
    return response;
  };
  const results = await Promise.all([api.get("/private/first", { adapter }), api.get("/private/second", { adapter })]);
  expect(results.every((response) => response.status === 200)).toBe(true);
  expect(refresh).toHaveBeenCalledTimes(1);
  expect(useAuthStore.getState().can("canteen.read")).toBe(true);
  expect(useAuthStore.getState().can("canteen.write")).toBe(false);
  expect(useAuthStore.getState().user?.permissions).toEqual(["canteen.read"]);
  expect(localStorage.getItem("scs360-session")).toBeNull();
});

it("web 401 yanıtında HttpOnly cookie oturumunu CSRF ile yeniler ve bearer token üretmez", async () => {
  useAuthStore.getState().setCookieSession(user, "csrf-value");
  const refresh = vi.spyOn(axios, "post").mockResolvedValue({ data: { data: { csrf_token: "csrf-next", user: { ...user, permissions: ["canteen.read"] } } } });
  let attempts = 0;
  const adapter: AxiosAdapter = async (config) => {
    attempts += 1;
    const response: AxiosResponse = { status: 200, statusText: "OK", config, headers: {}, data: {} };
    if (attempts === 1) { response.status = 401; throw new AxiosError("Expired", "ERR_BAD_REQUEST", config, undefined, response); }
    return response;
  };
  await api.get("/private/cookie-session", { adapter });
  expect(refresh).toHaveBeenCalledWith(expect.stringContaining("/auth/web/refresh"), {}, expect.objectContaining({
    withCredentials: true, headers: { "X-CSRF-Token": "csrf-value" },
  }));
  expect(useAuthStore.getState().accessToken).toBeNull();
  expect(useAuthStore.getState().csrfToken).toBe("csrf-next");
});

it("rol adı tek başına yazma yetkisi vermez", () => {
  expect(hasPermission({ ...user, permissions: [] }, "canteen.write")).toBe(false);
  expect(hasPermission(user, "canteen.write")).toBe(true);
});

it("401 yenilemesi sırasında kurum değiştiğinde önceki istek tekrar gönderilmez", async () => {
  const root = { ...user, is_super_admin: true };
  useAuthStore.getState().setSession({ access_token: "old", refresh_token: "refresh", token_type: "bearer", user: root });
  usePlatformWorkspace.getState().select({ id: "school-a", name: "A", operatorId: root.id });
  vi.spyOn(axios, "post").mockImplementation(async () => {
    usePlatformWorkspace.getState().select({ id: "school-b", name: "B", operatorId: root.id });
    return { data: { data: { access_token: "new", refresh_token: "next", user: root } } };
  });
  const schools: unknown[] = [];
  const adapter: AxiosAdapter = async (config) => {
    schools.push(config.headers.get("X-SCS360-Organization-Id"));
    const response: AxiosResponse = { status: 200, statusText: "OK", config, headers: {}, data: {} };
    if (config.headers.Authorization !== "Bearer new") { response.status = 401; throw new AxiosError("Expired", "ERR_BAD_REQUEST", config, undefined, response); }
    return response;
  };
  await expect(api.get("/students", { adapter })).rejects.toMatchObject({ code: "ERR_CANCELED" });
  await api.get("/students", { adapter });
  expect(schools).toEqual(["school-a", "school-b"]);
  const control: unknown[] = []; await api.get("/platform/plans", { adapter: async (config) => { control.push(config.headers.get("X-SCS360-Organization-Id")); return { config, status: 200, statusText: "OK", headers: {}, data: {} }; } });
  expect(control).toEqual([undefined]);
});

it("kuruma dönülse bile önceki seçimin gecikmiş yanıtını kullanmaz", async () => {
  const root = { ...user, is_super_admin: true };
  useAuthStore.getState().setCookieSession(root, "csrf");
  const first = { id: "school-a", name: "A", operatorId: root.id };
  usePlatformWorkspace.getState().select(first);
  const adapter: AxiosAdapter = async (config) => {
    usePlatformWorkspace.getState().select({ id: "school-b", name: "B", operatorId: root.id });
    usePlatformWorkspace.getState().select(first);
    return { config, status: 200, statusText: "OK", headers: {}, data: {} };
  };
  await expect(api.get("/students", { adapter })).rejects.toMatchObject({ code: "ERR_CANCELED" });
});

it("eski token ile gelen üyelik engelini oturuma yansıtır ve token yenilemeye çalışmaz", async () => {
  useAuthStore.getState().setSession({ access_token: "old", refresh_token: "refresh-old", token_type: "bearer", user });
  const refresh = vi.spyOn(axios, "post");
  const access = { status: "PAST_DUE", restricted: true, billing_path: "/subscription", warning: "Üyelik ödemesi bekleniyor", period_end: null, grace_end: null, days_remaining: 0 };
  const adapter: AxiosAdapter = async (config) => {
    throw new AxiosError("Subscription required", "ERR_BAD_REQUEST", config, undefined, {
      config, status: 402, statusText: "Payment Required", headers: {}, data: { errors: [{ code: "SUBSCRIPTION_REQUIRED", access }] },
    });
  };
  await expect(api.get("/users", { adapter })).rejects.toBeInstanceOf(AxiosError);
  expect(useAuthStore.getState().user?.organization_access).toEqual(access);
  expect(useAuthStore.getState().accessToken).toBe("old");
  expect(refresh).not.toHaveBeenCalled();
});

it("geç dönen yenileme yeni giriş yapılan hesabı ezmez veya tekrar istek göndermez", async () => {
  useAuthStore.getState().setSession({ access_token: "old", refresh_token: "refresh-old", token_type: "bearer", user });
  let finish!: (value: unknown) => void;
  const refresh = vi.spyOn(axios, "post").mockImplementation(() => new Promise((resolve) => { finish = resolve; }));
  const adapter = vi.fn<AxiosAdapter>(async (config) => { throw new AxiosError("Expired", "ERR_BAD_REQUEST", config, undefined, { config, status: 401, statusText: "Unauthorized", headers: {}, data: {} }); });
  const pending = api.get("/students", { adapter }).catch((reason) => reason);
  await vi.waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  const next = { ...user, id: "next-user" };
  useAuthStore.getState().clearSession(); useAuthStore.getState().setSession({ access_token: "next", refresh_token: "next-refresh", token_type: "bearer", user: next });
  finish({ data: { data: { access_token: "old-refreshed", refresh_token: "old-rotated", user } } });
  expect(axios.isCancel(await pending)).toBe(true); expect(adapter).toHaveBeenCalledOnce();
  expect(useAuthStore.getState().user?.id).toBe("next-user"); expect(useAuthStore.getState().accessToken).toBe("next");
});

it("Root yetkisi yenilemede kaldırılırsa kapsam başlığını silerek global sorguya geçmez", async () => {
  useAuthStore.getState().setSession({ access_token: "old", refresh_token: "refresh", token_type: "bearer", user: { ...user, is_super_admin: true } });
  usePlatformWorkspace.getState().select({ id: "school-a", name: "A", operatorId: user.id });
  vi.spyOn(axios, "post").mockResolvedValue({ data: { data: { access_token: "new", refresh_token: "next", user } } });
  const adapter = vi.fn<AxiosAdapter>(async (config) => { throw new AxiosError("Expired", "ERR_BAD_REQUEST", config, undefined, { config, status: 401, statusText: "Unauthorized", headers: {}, data: {} }); });
  const reason = await api.get("/students", { adapter }).catch((error) => error);
  expect(axios.isCancel(reason)).toBe(true); expect(adapter).toHaveBeenCalledOnce();
  expect(useAuthStore.getState().accessToken).toBe("new"); expect(useAuthStore.getState().user?.is_super_admin).toBe(false);
});

it("önceki oturumun geç yanıtı ve üyelik engeli yeni hesaba uygulanmaz", async () => {
  useAuthStore.getState().setSession({ access_token: "old", refresh_token: "refresh", token_type: "bearer", user });
  let fail!: (reason: unknown) => void;
  const adapter: AxiosAdapter = (config) => new Promise((_resolve, reject) => { fail = () => reject(new AxiosError("Old subscription", "ERR_BAD_REQUEST", config, undefined, { config, status: 402, statusText: "Payment Required", headers: {}, data: { errors: [{ code: "SUBSCRIPTION_REQUIRED", access: { status: "PAST_DUE", restricted: true, billing_path: "/subscription", period_end: null, grace_end: null, days_remaining: 0, warning: "Old" } }] } })); });
  const pending = api.get("/students", { adapter }).catch((reason) => reason);
  await vi.waitFor(() => expect(fail).toBeDefined());
  useAuthStore.getState().setSession({ access_token: "next", refresh_token: "next-refresh", token_type: "bearer", user: { ...user, id: "next-user" } });
  fail(new Error()); expect(axios.isCancel(await pending)).toBe(true);
  expect(useAuthStore.getState().user?.organization_access).toBeUndefined();
});
