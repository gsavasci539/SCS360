import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { AccountSecurityPage } from "../features/auth/AccountSecurityPage";
import { api } from "../lib/api";

vi.mock("../lib/api", () => ({
  api: { get: vi.fn(), post: vi.fn() },
  apiMessage: () => "Güvenlik ayarı kaydedilemedi",
  unwrap: (response: { data: { data: unknown } }) => response.data.data,
}));

beforeEach(() => {
  vi.mocked(api.get).mockResolvedValue({ data: { data: { email_enabled: false, authenticator_enabled: false } } } as never);
  vi.mocked(api.post).mockResolvedValue({
    data: { data: { secret: "JBSWY3DPEHPK3PXP", otpauth_uri: "otpauth://totp/SCS360%3Atest%40example.com?secret=JBSWY3DPEHPK3PXP&issuer=SCS360&algorithm=SHA1&digits=6&period=30", expires_in: 600 } },
  } as never);
});

afterEach(() => { cleanup(); vi.resetAllMocks(); });

it("Authenticator kurulum sırrını dış kaynağa göndermeden taranabilir SVG QR olarak gösterir", async () => {
  const { container } = render(<MemoryRouter><AccountSecurityPage /></MemoryRouter>);
  await screen.findByRole("button", { name: "Authenticator kurulumu başlat" });
  fireEvent.change(screen.getAllByLabelText("Mevcut şifreniz").at(-1)!, { target: { value: "synthetic-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Authenticator kurulumu başlat" }));

  const qr = await screen.findByRole("img", { name: "Authenticator QR kodu" });
  expect(qr.tagName.toLowerCase()).toBe("svg");
  expect(qr.querySelector("path")).toBeTruthy();
  expect(container.querySelector("img[src^='http']")).toBeNull();
  expect(api.post).toHaveBeenCalledWith("/auth/mfa/authenticator/setup", { current_password: "synthetic-password" });
  await waitFor(() => expect(screen.getByText(/kurulum anahtarını kimseyle paylaşmayın/)).toBeInTheDocument());
});
