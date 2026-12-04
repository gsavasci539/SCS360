import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/Toast";
import { StudentFilesPage } from "../features/students/StudentFilesPage";
import { api } from "../lib/api";
import { useAuthStore } from "../stores/auth";
import type { AuthUser } from "../types/api";

vi.mock("../lib/api", () => ({ api: { get: vi.fn(), post: vi.fn() }, apiMessage: () => "İstek tamamlanamadı" }));

afterEach(() => {
  cleanup();
  useAuthStore.getState().clearSession();
  vi.resetAllMocks();
});

it("sağlık belgesini yalnız yetki varken gösterir ve yetki kalkınca seçili belgeyi başka kategoriyle göndermez", async () => {
  const clinician: AuthUser = {
    id: "staff", organization_id: "school", first_name: "Test", last_name: "Staff",
    email: "staff@example.invalid", is_super_admin: false, roles: [],
    permissions: ["students.write", "health.write"], branch_ids: [],
  };
  useAuthStore.getState().setCookieSession(clinician, "test-csrf");
  vi.mocked(api.get).mockResolvedValue({ data: { data: [
    { id: "report", original_name: "synthetic-report.pdf", category: "HEALTH_REPORT" },
  ] } });
  render(<ToastProvider><MemoryRouter initialEntries={["/students/student/files"]}><Routes>
    <Route path="/students/:id/files" element={<StudentFilesPage />} />
  </Routes></MemoryRouter></ToastProvider>);

  await screen.findByText("synthetic-report.pdf");
  const category = screen.getByRole("combobox", { name: "Dosya kategorisi" });
  fireEvent.change(category, { target: { value: "HEALTH_REPORT" } });
  fireEvent.change(screen.getByLabelText("Yüklenecek dosya"), {
    target: { files: [new File(["synthetic"], "report.pdf", { type: "application/pdf" })] },
  });

  act(() => useAuthStore.getState().setUser({ ...clinician, permissions: ["students.write", "health.read"] }));
  expect(screen.queryByText("synthetic-report.pdf")).not.toBeInTheDocument();
  expect(screen.queryByRole("option", { name: "Sağlık raporu" })).not.toBeInTheDocument();
  expect(category).toHaveValue("");
  const upload = screen.getByRole("button", { name: "Yükle" });
  expect(upload).toBeDisabled();
  fireEvent.click(upload);
  expect(api.post).not.toHaveBeenCalled();
});
