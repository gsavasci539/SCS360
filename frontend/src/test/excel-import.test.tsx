import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ExcelImport } from "../components/ExcelImport";
import { ToastProvider } from "../components/Toast";
import { api } from "../lib/api";

vi.mock("../lib/api", () => ({ api: { post: vi.fn() }, apiMessage: () => "İstek tamamlanamadı" }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

function openImport() {
  const onClose = vi.fn();
  const onSuccess = vi.fn();
  render(<ToastProvider><ExcelImport open onClose={onClose} onSuccess={onSuccess}
    endpoint="/import/students" title="Öğrenci içe aktar" description="Sınıf listesi"
    templateColumns={[{ key: "first_name", label: "Ad", required: true }]} /></ToastProvider>);
  const file = new File(["first_name\nTest"], "roster.CSV", { type: "text/csv" });
  fireEvent.change(screen.getByLabelText("İçe aktarılacak dosya"), { target: { files: [file] } });
  fireEvent.click(screen.getByRole("button", { name: "İçe Aktar" }));
  return { file, onClose, onSuccess };
}

it.each([0, 2])("bildirilen kayıt ve hata sayısını gösterir (%s kayıt)", async (imported) => {
  vi.mocked(api.post).mockResolvedValue({ data: { success: true, data: { imported, errors: ["Synthetic private data"] } } });
  const { file, onClose, onSuccess } = openImport();

  expect(await screen.findByText(`${imported} kayıt içe aktarıldı. 1 satır içe aktarılamadı.`)).toBeInTheDocument();
  expect(screen.queryByText("Synthetic private data")).not.toBeInTheDocument();
  expect(onClose).not.toHaveBeenCalled();
  expect(onSuccess).toHaveBeenCalledTimes(imported ? 1 : 0);
  expect(screen.getByRole("button", { name: "İçe Aktar" })).toBeDisabled();
  expect(api.post).toHaveBeenCalledWith("/import/students", expect.any(FormData));
  expect(vi.mocked(api.post).mock.calls[0][1]).toBeInstanceOf(FormData);
  expect((vi.mocked(api.post).mock.calls[0][1] as FormData).get("file")).toBe(file);
});

it("hatasız ve pozitif API sonucunda listeyi yeniler ve pencereyi kapatır", async () => {
  vi.mocked(api.post).mockResolvedValue({ data: { success: true, data: { imported: 1, errors: [] } } });
  const { onClose, onSuccess } = openImport();
  expect(await screen.findByText("İçe aktarma tamamlandı")).toBeInTheDocument();
  expect(onClose).toHaveBeenCalledOnce();
  expect(onSuccess).toHaveBeenCalledOnce();
});
