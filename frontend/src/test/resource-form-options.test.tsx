import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ResourceFormPage } from "../features/resources/ResourcePages";
import { ToastProvider } from "../components/Toast";
import { useAuthStore } from "../stores/auth";
import { usePlatformWorkspace } from "../stores/platformWorkspace";
import { api } from "../lib/api";

vi.mock("../lib/api", () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() }, apiMessage: () => "İstek tamamlanamadı" }));
afterEach(() => { cleanup(); useAuthStore.getState().clearSession(); vi.resetAllMocks(); });
const record = { id: "student", organization_id: "school", branch_id: "branch", class_id: "class", first_name: "Test", last_name: "Student", enrollment_date: "2026-01-02", status: "ACTIVE" };
function setup(edit: boolean, writeOnly = false) {
  useAuthStore.getState().setSession({ access_token: "token", refresh_token: "refresh", token_type: "bearer", user: { id: "root", is_super_admin: !writeOnly, organization_id: writeOnly ? "school" : "original-org", first_name: "Root", last_name: "Test", email: "root@example.com", roles: [], permissions: writeOnly ? ["students.write"] : [], branch_ids: [] } });
  usePlatformWorkspace.getState().select({ id: "school", name: "Seçili okul", operatorId: "root" });
  let finish!: (value: unknown) => void;
  vi.mocked(api.get).mockImplementation(async (path) => {
    if (path === (edit ? "/students/branch-options" : "/students/organization-options")) return await new Promise((resolve) => { finish = resolve; });
    if (String(path).endsWith("/form")) return { data: { data: record } };
    const items = String(path).includes("branch-options") ? [{ id: "branch", name: "Şube" }, { id: "branch2", name: "İkinci şube" }] : String(path).includes("class-options") ? [{ id: "class", name: "Sınıf" }] : [{ id: "school", name: "Seçili okul" }];
    return { data: { data: { items, total_pages: 1 } } };
  });
  vi.mocked(api.post).mockResolvedValue({ data: { data: record } });
  const view = render(<MemoryRouter initialEntries={[edit ? "/students/student/edit" : "/students/new"]}><ToastProvider><Routes><Route path="/students/new" element={<ResourceFormPage resourceKey="students" />} /><Route path="/students/:id/edit" element={<ResourceFormPage resourceKey="students" />} /><Route path="/students" element={<p>Liste</p>} /></Routes></ToastProvider></MemoryRouter>);
  return { ...view, ready: async () => { await waitFor(() => expect(finish).toBeDefined()); finish({ data: { data: { items: edit ? [{ id: "branch", name: "Şube" }, { id: "branch2", name: "İkinci şube" }] : [{ id: "school", name: "Seçili okul" }], total_pages: 1 } } }); } };
}

it("geç gelen seçenekler Root'un seçtiği kurumu kaybetmez ve kurum UUID'sini şube/sınıfa yazmaz", async () => {
  const view = setup(false); await view.ready();
  const organization = await screen.findByRole("combobox", { name: /^Kurum/ }); await waitFor(() => expect(organization).toBeEnabled()); expect(organization).toHaveValue("school");
  expect(screen.getByRole("combobox", { name: /^Şube/ })).toHaveValue(""); expect(screen.getByRole("combobox", { name: "Sınıf" })).toHaveValue("");
  await waitFor(() => expect(screen.getByRole("combobox", { name: /^Şube/ })).toBeEnabled());
  fireEvent.change(screen.getByRole("combobox", { name: /^Şube/ }), { target: { value: "branch" } });
  for (const [label, value] of [["Ad *", "Test"], ["Soyad *", "Student"], ["Kayıt tarihi *", "2026-01-02"]]) fireEvent.change(screen.getByLabelText(new RegExp("^" + label.replace(" *", "\\s*\\*?") + "$")), { target: { value } });
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/students", expect.objectContaining({ organization_id: "school", branch_id: "branch" })));
  expect(vi.mocked(api.post).mock.calls[0][1]).not.toHaveProperty("class_id");
});

it("kayıt seçeneklerden önce gelirse mevcut şube ve sınıfını korur", async () => {
  const view = setup(true); await view.ready();
  await screen.findByRole("combobox", { name: /^Şube/ });
  expect(screen.queryByRole("combobox", { name: /^Kurum/ })).not.toBeInTheDocument();
  expect(screen.getByRole("combobox", { name: /^Şube/ })).toHaveValue("branch"); expect(screen.getByRole("combobox", { name: "Sınıf" })).toHaveValue("class");
});


it("şube değiştirilince eski şubenin sınıfını yeni şubeye göndermez", async () => {
  const view = setup(true); await view.ready();
  const branch = await screen.findByRole("combobox", { name: /^Şube/ }); await waitFor(() => expect(branch).toBeEnabled());
  expect(screen.getByRole("combobox", { name: "Sınıf" })).toHaveValue("class");
  fireEvent.change(branch, { target: { value: "branch2" } });
  await waitFor(() => expect(screen.getByRole("combobox", { name: "Sınıf" })).toHaveValue(""));
  vi.mocked(api.put).mockResolvedValue({ data: { data: record } });
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() => expect(api.put).toHaveBeenCalledWith("/students/student", expect.objectContaining({ branch_id: "branch2", class_id: null })));
});

it("yalnız öğrenci yazma yetkisiyle kayıt sonrası yasak genel listeye yönlenmez", async () => {
  const view = setup(false, true); await view.ready();
  const branch = await screen.findByRole("combobox", { name: /^Şube/ }); await waitFor(() => expect(branch).toBeEnabled());
  fireEvent.change(branch, { target: { value: "branch" } });
  for (const [label, value] of [["Ad", "Test"], ["Soyad", "Student"], ["Kayıt tarihi", "2026-01-02"]]) {
    fireEvent.change(screen.getByLabelText(new RegExp("^" + label + "\\s*\\*?$")), { target: { value } });
  }
  fireEvent.submit(view.container.querySelector("form")!);
  await waitFor(() => expect(screen.getByRole("heading", { name: "Öğrenci düzenle" })).toBeInTheDocument());
  expect(screen.queryByText("Liste")).not.toBeInTheDocument();
  await waitFor(() => expect(api.get).toHaveBeenCalledWith("/students/student/form", expect.objectContaining({ signal: expect.any(AbortSignal) })));
});

const organization = {
  id: "school", name: "Kurum", country: "Türkiye", tax_number: null, legal_name: null,
  tax_office: null, phone: null, email: null, city: null, address: null,
};

function setupOrganization() {
  useAuthStore.getState().setSession({ access_token: "token", refresh_token: "refresh", token_type: "bearer", user: { id: "root", is_super_admin: true, organization_id: "school", first_name: "Root", last_name: "Test", email: "root@example.com", roles: [], permissions: [], branch_ids: [] } });
  vi.mocked(api.get).mockResolvedValue({ data: { success: true, data: organization } });
  render(<MemoryRouter initialEntries={["/organizations/school/edit"]}><ToastProvider><Routes><Route path="/organizations/:id/edit" element={<ResourceFormPage resourceKey="organizations" />} /><Route path="/organizations" element={<p>Liste</p>} /></Routes></ToastProvider></MemoryRouter>);
}

async function openTaxReveal() {
  fireEvent.click(await screen.findByRole("button", { name: "Parolayı doğrulayarak görüntüle" }));
  return screen.findByLabelText(/Mevcut parola/);
}

it("kurum kimlik numarasını yalnız açık, onaylı ve denetimli istekle kısa süre gösterir", async () => {
  setupOrganization();
  vi.mocked(api.post).mockResolvedValue({ data: { data: { tax_number: "12345678901" } } });
  const password = await openTaxReveal();
  fireEvent.change(password, { target: { value: "one-time-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Doğrula ve görüntüle" }));
  await waitFor(() => expect(api.post).toHaveBeenCalledWith("/organizations/school/tax-identifier/reveal", {
    purpose: "BUSINESS_RECORD", current_password: "one-time-password",
  }, expect.objectContaining({ signal: expect.any(AbortSignal) })));
  await waitFor(() => expect(password).toHaveValue(""));
  expect(await screen.findByText("12345678901")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Gizle" }));
  expect(screen.queryByText("12345678901")).not.toBeInTheDocument();
});

it("sekme gizlenince açık kurum kimlik numarasını hemen kaldırır", async () => {
  setupOrganization();
  vi.mocked(api.post).mockResolvedValue({ data: { data: { tax_number: "12345678901" } } });
  fireEvent.change(await openTaxReveal(), { target: { value: "one-time-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Doğrula ve görüntüle" }));
  expect(await screen.findByText("12345678901")).toBeInTheDocument();

  const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  try {
    fireEvent(document, new Event("visibilitychange"));
    expect(screen.queryByText("12345678901")).not.toBeInTheDocument();
  } finally {
    visibility.mockRestore();
  }
});

it("sayfadan ayrılırken kimlik isteğini iptal eder ve geç yanıtı yok sayar", async () => {
  setupOrganization();
  let resolveReveal!: (value: { data: { data: { tax_number: string } } }) => void;
  vi.mocked(api.post).mockImplementationOnce(() => new Promise((resolve) => { resolveReveal = resolve; }));
  const password = await openTaxReveal();
  fireEvent.change(password, { target: { value: "first-password" } });
  fireEvent.click(screen.getByRole("button", { name: "Doğrula ve görüntüle" }));
  const signal = vi.mocked(api.post).mock.calls[0][2]?.signal;
  fireEvent(window, new Event("pagehide"));
  expect(signal?.aborted).toBe(true);
  expect(password).toHaveValue("");

  const newPassword = await openTaxReveal();
  fireEvent.change(newPassword, { target: { value: "second-password" } });
  await act(async () => resolveReveal({ data: { data: { tax_number: "12345678901" } } }));
  expect(newPassword).toHaveValue("second-password");
  expect(screen.queryByText("12345678901")).not.toBeInTheDocument();
});

it.each([true, false])("maskeli kurum kimlik numarası kaydında API onayını denetler (%s)", async (saved) => {
  setupOrganization();
  vi.mocked(api.put).mockResolvedValue({ data: { success: true, data: { ...organization, tax_identifier_saved: saved } } });
  fireEvent.change(await screen.findByLabelText(/^Vergi numarası/), { target: { value: "12345678901" } });
  fireEvent.click(screen.getByRole("button", { name: /Kaydet/ }));
  await waitFor(() => expect(api.put).toHaveBeenCalledWith("/organizations/school", expect.objectContaining({ tax_number: "12345678901" })));

  if (saved) {
    expect(await screen.findByText("Liste")).toBeInTheDocument();
    expect(vi.mocked(api.get).mock.calls.filter(([path]) => path === "/organizations/school")).toHaveLength(2);
  } else {
    expect(await screen.findByText("İstek tamamlanamadı")).toBeInTheDocument();
    expect(screen.queryByText("Liste")).not.toBeInTheDocument();
    expect(vi.mocked(api.get).mock.calls.filter(([path]) => path === "/organizations/school")).toHaveLength(1);
  }
});
