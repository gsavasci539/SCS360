import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { TimetablePage } from "../features/academic/TimetablePage";
import { api } from "../lib/api";

const permissions = vi.hoisted(() => ({ writable: true }));
vi.mock("../lib/workspaceUser", () => ({ useWorkspaceUser: () => ({ organization_id: "test-org" }) }));
vi.mock("../stores/auth", () => ({
  hasPermission: (_user: unknown, key: string) => key !== "class.write" || permissions.writable,
  useAuthStore: (select: (state: { sessionVersion: number }) => unknown) => select({ sessionVersion: 1 }),
}));
vi.mock("../lib/api", () => ({
  api: { get: vi.fn(), put: vi.fn() },
  apiMessage: (error: Error) => error.message,
}));

const schedule = [{ day: "Pazartesi", periods: [
  { subject: "Matematik", time: "09:00 - 09:40", room_number: "101", teacher_name: "Test Öğretmen" },
  { subject: "Türkçe", time: "10:00 - 10:40" },
] }];
let stored = schedule;
const path = "/classes/class-a/schedule";

beforeEach(() => {
  permissions.writable = true;
  stored = structuredClone(schedule);
  vi.mocked(api.get).mockImplementation(async (url) => ({ data: { success: true, data:
    url === "/classes" ? { items: [{ id: "class-a", name: "Test sınıfı" }], total_pages: 1 } : url === path ? stored : [],
  } }));
  vi.mocked(api.put).mockImplementation(async (_url, data) => {
    stored = (data as { schedule_data: typeof schedule }).schedule_data;
    return { data: { success: true, data: stored } };
  });
});
afterEach(() => { cleanup(); vi.resetAllMocks(); });

async function loadSchedule() {
  render(<TimetablePage />);
  await screen.findByRole("option", { name: "Test sınıfı" });
  fireEvent.change(screen.getByRole("combobox", { name: "Sınıf" }), { target: { value: "class-a" } });
  await screen.findByText("Matematik");
}

it("aynı dersi ve düzenlenen dersi yeniden kaydeder, diğer ders ve alanları korur", async () => {
  await loadSchedule();
  fireEvent.click(screen.getAllByRole("button", { name: "Düzenle" })[0]);
  fireEvent.click(screen.getByRole("button", { name: "Dersi kaydet" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Ders kaydedildi.");
  expect(api.put).toHaveBeenCalledWith(path, { schedule_data: schedule });

  fireEvent.click(screen.getAllByRole("button", { name: "Düzenle" })[0]);
  fireEvent.change(screen.getByRole("textbox", { name: /^Ders adı/ }), { target: { value: "Geometri" } });
  fireEvent.click(screen.getByRole("button", { name: "Dersi kaydet" }));
  expect(await screen.findByText("Geometri")).toBeInTheDocument();
  expect(stored[0].periods).toEqual([{ ...schedule[0].periods[0], subject: "Geometri" }, schedule[0].periods[1]]);
});

it("program değiştiğinde eski ekrandan kayıt göndermeden güncel programı gösterir", async () => {
  await loadSchedule();
  fireEvent.click(screen.getAllByRole("button", { name: "Düzenle" })[0]);
  stored = [{ ...schedule[0], periods: [{ ...schedule[0].periods[0], subject: "Fen Bilimleri" }] }];
  fireEvent.click(screen.getByRole("button", { name: "Dersi kaydet" }));
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Program değişti."));
  expect(screen.getByText("Fen Bilimleri")).toBeInTheDocument();
  expect(api.put).not.toHaveBeenCalled();
});

it("yazma yetkisi olmayan kullanıcıya düzenleme işlemi sunmaz", async () => {
  permissions.writable = false;
  await loadSchedule();
  expect(screen.queryByRole("button", { name: "Düzenle" })).not.toBeInTheDocument();
});
