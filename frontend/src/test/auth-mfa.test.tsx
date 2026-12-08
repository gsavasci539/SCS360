import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/Toast";
import { LoginPage } from "../features/auth/AuthPages";
import { api } from "../lib/api";
import { useAuthStore } from "../stores/auth";

vi.mock("../lib/api", () => ({
  api: { get: vi.fn(), post: vi.fn() },
  apiMessage: () => "Giriş doğrulanamadı",
  unwrap: (response: { data: { data: unknown } }) => response.data.data,
}));

beforeEach(() => {
  useAuthStore.getState().clearSession();
  vi.mocked(api.get).mockResolvedValue({ data: { data: { csrf_token: "csrf-test" } } } as never);
});
afterEach(() => { cleanup(); useAuthStore.getState().clearSession(); vi.resetAllMocks(); });

it("doğrulama seçeneğini sunar ve web oturumunu yalnız faktör doğrulanınca açar", async () => {
  vi.mocked(api.post).mockImplementation(async (path) => {
    if (path === "/auth/web/login") return { data: { data: { mfa_required: true, challenge_token: "challenge-test", methods: ["email", "authenticator"] } } } as never;
    if (path === "/auth/web/mfa/login/verify") return { data: { data: { csrf_token: "csrf-session", user: { id: "user-test", email: "owner@example.com", first_name: "Test", last_name: "User", is_super_admin: false, organization_id: "org-test", roles: [], permissions: [], branch_ids: [] } } } } as never;
    return { data: { data: { code_sent: true } } } as never;
  });
  render(<MemoryRouter><ToastProvider><LoginPage /></ToastProvider></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("E-posta adresi"), { target: { value: "owner@example.com" } });
  fireEvent.change(screen.getByLabelText("Şifre"), { target: { value: "synthetic-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
  expect(await screen.findByText("Doğrulama yöntemi")).toBeInTheDocument();
  expect(useAuthStore.getState().authenticated).toBe(false);
  fireEvent.click(screen.getByLabelText("Authenticator uygulaması"));
  fireEvent.change(screen.getByLabelText(/Authenticator kodu/), { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Girişi tamamla" }));
  await waitFor(() => expect(useAuthStore.getState().authenticated).toBe(true));
  expect(api.post).toHaveBeenCalledWith("/auth/web/mfa/login/verify", {
    challenge_token: "challenge-test", method: "authenticator", code: "123456",
  }, { headers: { "X-CSRF-Token": "csrf-test" } });
});

it("e-posta yolunda kodu göndermeden doğrulama ve oturum açmayı kabul etmez", async () => {
  vi.mocked(api.post).mockImplementation(async (path) => {
    if (path === "/auth/web/login") return { data: { data: { mfa_required: true, challenge_token: "email-challenge", methods: ["email"] } } } as never;
    if (path === "/auth/web/mfa/login/email") return { data: { data: { code_sent: true } } } as never;
    return { data: { data: { csrf_token: "csrf-session", user: { id: "user-test", email: "owner@example.com", first_name: "Test", last_name: "User", is_super_admin: false, organization_id: "org-test", roles: [], permissions: [], branch_ids: [] } } } } as never;
  });
  render(<MemoryRouter><ToastProvider><LoginPage /></ToastProvider></MemoryRouter>);
  fireEvent.change(screen.getByLabelText("E-posta adresi"), { target: { value: "owner@example.com" } });
  fireEvent.change(screen.getByLabelText("Şifre"), { target: { value: "synthetic-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Giriş yap" }));
  expect(await screen.findByRole("button", { name: "E-posta kodu gönder" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "Girişi tamamla" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "E-posta kodu gönder" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/auth/web/mfa/login/email", {
    challenge_token: "email-challenge",
  }, { headers: { "X-CSRF-Token": "csrf-test" } }));
  fireEvent.change(screen.getAllByRole("textbox").at(-1)!, { target: { value: "123456" } });
  fireEvent.click(screen.getByRole("button", { name: "Girişi tamamla" }));
  await waitFor(() => expect(useAuthStore.getState().authenticated).toBe(true));
  expect(api.post).toHaveBeenCalledWith("/auth/web/mfa/login/verify", {
    challenge_token: "email-challenge", method: "email", code: "123456",
  }, { headers: { "X-CSRF-Token": "csrf-test" } });
});
