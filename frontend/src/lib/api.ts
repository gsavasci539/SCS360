import axios, { AxiosError, CanceledError, type InternalAxiosRequestConfig } from "axios";
import { useAuthStore } from "../stores/auth";
import type { ApiResponse, AuthUser, WebSessionPayload } from "../types/api";
import { subscriptionAccessFromError } from "./subscription";
import { isWorkspaceRequest, usePlatformWorkspace } from "../stores/platformWorkspace";

// Same-origin API traffic avoids CORS and is proxied to the backend container
// on port 5006 by Vite (development) or Nginx (production).
const configuredUrl = String(import.meta.env.VITE_API_BASE_URL || "/api");
export const API_BASE_URL = configuredUrl.replace(/\/$/, "");

export const api = axios.create({ baseURL: API_BASE_URL, timeout: 60000, withCredentials: true });

type SessionRequest = InternalAxiosRequestConfig & { _retry?: boolean; _scsSession?: number; _scsWorkspace?: string | null; _scsOperator?: string; _scsWorkspaceVersion?: number };
function currentRequest(config: SessionRequest) {
  const account = useAuthStore.getState();
  if (config._scsSession !== account.sessionVersion) return false;
  if (config._scsWorkspaceVersion === undefined) return true;
  const { selectionVersion } = usePlatformWorkspace.getState();
  return Boolean(account.user?.is_super_admin && account.user.id === config._scsOperator &&
    selectionVersion === config._scsWorkspaceVersion);
}

api.interceptors.request.use((config) => {
  const path = config.url?.split("?", 1)[0] ?? "";
  if (config.baseURL !== API_BASE_URL || !path.startsWith("/") || path.startsWith("//") ||
      /[\\\u0000-\u0020\u007f#]|%2f|%5c/i.test(path) || /(?:^|\/)(?:\.|%2e){1,2}(?:\/|$)/i.test(path)) {
    throw new CanceledError("Uygulama yalnızca yapılandırılan API yoluna istek gönderebilir.");
  }
  const scoped = config as SessionRequest;
  scoped._scsSession ??= useAuthStore.getState().sessionVersion;
  if (!currentRequest(scoped)) throw new CanceledError("Oturum veya kurum yetkisi değişti", config);
  const token = useAuthStore.getState().accessToken;
  const { authMode, csrfToken } = useAuthStore.getState();
  config.withCredentials = true;
  if (authMode === "bearer" && token) config.headers.Authorization = `Bearer ${token}`;
  else config.headers.delete("Authorization");
  if (authMode === "cookie" && !["GET", "HEAD", "OPTIONS"].includes((config.method || "get").toUpperCase()) && csrfToken) {
    config.headers.set("X-CSRF-Token", csrfToken);
  }
  const account = useAuthStore.getState().user;
  if (account?.is_super_admin && isWorkspaceRequest(config.url || "")) {
    const { workspace, selectionVersion } = usePlatformWorkspace.getState();
    scoped._scsWorkspaceVersion ??= selectionVersion;
    scoped._scsOperator ??= account.id;
    if (scoped._scsWorkspace === undefined) scoped._scsWorkspace = workspace?.operatorId === account.id ? workspace.id : null;
  }
  if (scoped._scsWorkspace && scoped._scsWorkspaceVersion !== undefined) config.headers.set("X-SCS360-Organization-Id", scoped._scsWorkspace);
  else config.headers.delete("X-SCS360-Organization-Id");
  if (config.data instanceof FormData) config.headers.delete("Content-Type");
  return config;
});

let refreshing: { version: number; promise: Promise<string | null> } | null = null;

async function refreshAccessToken() {
  const { authMode, csrfToken, refreshToken, sessionVersion, user: operator } = useAuthStore.getState();
  if (authMode === "cookie") {
    if (!csrfToken) throw new Error("Web oturum doğrulaması başlatılmamış");
    const response = await axios.post<ApiResponse<WebSessionPayload>>(
      `${API_BASE_URL}/auth/web/refresh`, {},
      { timeout: 20000, withCredentials: true, headers: { "X-CSRF-Token": csrfToken } },
    );
    const current = useAuthStore.getState();
    const session = response.data.data;
    if (current.sessionVersion !== sessionVersion || (operator && session.user.id !== operator.id)) throw new CanceledError("Oturum değişti");
    current.setCookieSession(session.user, session.csrf_token, false);
    return null;
  }
  if (!refreshToken) throw new Error("Oturum bulunamadı");
  const response = await axios.post<ApiResponse<{ access_token: string; refresh_token: string; user?: AuthUser }>>(
    `${API_BASE_URL}/auth/refresh`,
    { refresh_token: refreshToken },
    { timeout: 20000, withCredentials: true },
  );
  const { access_token, refresh_token, user } = response.data.data;
  const current = useAuthStore.getState();
  if (current.sessionVersion !== sessionVersion || current.refreshToken !== refreshToken || (user && user.id !== operator?.id)) throw new CanceledError("Oturum değişti");
  useAuthStore.getState().setTokens(access_token, refresh_token, user);
  return access_token;
}

api.interceptors.response.use(
  (response) => {
    if (!currentRequest(response.config as SessionRequest)) throw new CanceledError("Oturum veya kurum yetkisi değişti", response.config);
    return response;
  },
  async (error: AxiosError) => {
    const original = error.config as SessionRequest | undefined;
    if (original && !currentRequest(original)) return Promise.reject(new CanceledError("Oturum veya kurum yetkisi değişti", original));
    if (error.response?.status === 402) {
      const access = subscriptionAccessFromError(error.response.data);
      const account = useAuthStore.getState().user;
      if (access && account && !account.is_super_admin) useAuthStore.getState().setUser({ ...account, organization_access: access });
    }
    
    // Handle 401 from server
    if (error.response?.status === 401 && original && !original._retry && !original.url?.includes("/auth/")) {
      original._retry = true;
      try {
        if (!refreshing || refreshing.version !== original._scsSession) {
          const flight = { version: useAuthStore.getState().sessionVersion, promise: refreshAccessToken() };
          refreshing = flight;
          void flight.promise.finally(() => { if (refreshing === flight) refreshing = null; }).catch(() => {});
        }
        const refreshedToken = await refreshing.promise;
        if (!currentRequest(original)) throw new CanceledError("Oturum veya kurum yetkisi değişti", original);
        if (refreshedToken) original.headers.Authorization = `Bearer ${refreshedToken}`;
        return api(original);
      } catch (reason) {
        if (axios.isCancel(reason) || !currentRequest(original)) return Promise.reject(reason);
        useAuthStore.getState().clearSession();
        if (!window.location.pathname.startsWith("/login")) {
          const next = `${window.location.pathname}${window.location.search}${window.location.hash}`;
          window.location.assign(`/login?next=${encodeURIComponent(next)}`);
        }
      }
    }
    return Promise.reject(error);
  },
);

export function apiMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    if (error.response?.status === 429) return "Çok fazla deneme yapıldı. Bir süre bekleyip tekrar deneyin.";
    const data = error.response?.data as { message?: string; detail?: string | Array<{ msg?: string }> } | undefined;
    if (typeof data?.detail === "string") return data.detail;
    if (Array.isArray(data?.detail)) return data.detail.map((item) => item.msg).filter(Boolean).join(", ");
    return data?.message || (error.code === "ECONNABORTED" ? "Sunucu yanıt vermedi. Lütfen tekrar deneyin." : "Sunucuya ulaşılamadı.");
  }
  return error instanceof Error ? error.message : "Beklenmeyen bir hata oluştu.";
}

export async function closeCurrentSession() {
  const { authMode, refreshToken, sessionVersion } = useAuthStore.getState();
  if (!authMode) return "signed-out";

  const controller = new AbortController();
  const unsubscribe = useAuthStore.subscribe((state) => {
    if (state.sessionVersion !== sessionVersion) controller.abort();
  });
  const config = { signal: controller.signal, _scsSession: sessionVersion };
  let confirmed = false;
  try {
    const response = await api.post<ApiResponse<unknown>>(
      authMode === "cookie" ? "/auth/web/logout" : "/auth/logout",
      authMode === "bearer" && refreshToken ? { refresh_token: refreshToken } : undefined,
      config,
    );
    confirmed = response.data?.success === true;
  } catch {
    // A network failure leaves a browser session cookie eligible for restoration.
  } finally {
    unsubscribe();
  }

  const current = useAuthStore.getState();
  if (current.sessionVersion !== sessionVersion) return "superseded";
  if (!confirmed && authMode === "cookie") return "unconfirmed";
  current.clearSession();
  return confirmed ? "confirmed" : "local-only";
}

let restoringWebSession: Promise<void> | null = null;

export function restoreWebSession() {
  if (restoringWebSession) return restoringWebSession;
  const { sessionVersion } = useAuthStore.getState();
  const isCurrent = () => useAuthStore.getState().sessionVersion === sessionVersion;
  const controller = new AbortController();
  const unsubscribe = useAuthStore.subscribe(() => { if (!isCurrent()) controller.abort(); });
  const config = { timeout: 20000, withCredentials: true, signal: controller.signal };
  restoringWebSession = (async () => {
    try {
      const csrfResponse = await axios.get<ApiResponse<{ csrf_token: string }>>(`${API_BASE_URL}/auth/web/csrf`, config);
      if (!isCurrent()) return;
      const csrfToken = csrfResponse.data.data.csrf_token;
      const response = await axios.post<ApiResponse<WebSessionPayload>>(`${API_BASE_URL}/auth/web/refresh`, {}, {
        ...config, headers: { "X-CSRF-Token": csrfToken },
      });
      if (isCurrent()) useAuthStore.getState().setCookieSession(response.data.data.user, response.data.data.csrf_token);
    } catch {
      if (isCurrent()) useAuthStore.getState().clearSession();
    } finally {
      unsubscribe();
      restoringWebSession = null;
    }
  })();
  return restoringWebSession;
}

export const unwrap = <T,>(response: { data: ApiResponse<T> }) => response.data.data;
