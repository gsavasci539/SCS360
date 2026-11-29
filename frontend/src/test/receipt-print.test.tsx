import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ReceiptPrintPage } from "../features/finance/ReceiptPrintPage";
import { PaymentReceipt } from "../features/finance/PaymentReceipt";
import { GenericReceipt } from "../components/GenericReceipt";
import { api } from "../lib/api";

vi.mock("../lib/api", () => ({ api: { get: vi.fn() }, apiMessage: () => "İstek tamamlanamadı" }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("iptal durumunu API'den alır ve iki makbuz kopyasını açıkça işaretler", async () => {
  vi.mocked(api.get).mockResolvedValue({ data: { data: { id: "receipt-1", receipt_number: "RCP-TEST", status: "CANCELLED",
    student_name: "Çağrı Şahin", student_id: "student-1", student_number: "00042", branch_name: "Merkez",
    organization_name: "Örnek Kurum", organization_tax_number: "PRIVATE-IDENTIFIER", amount: "10.01" } } });
  render(<MemoryRouter initialEntries={["/receipts/receipt-1/print"]}><Routes><Route path="/receipts/:id/print" element={<ReceiptPrintPage />} /></Routes></MemoryRouter>);
  expect(await screen.findAllByRole("heading", { name: "İPTAL EDİLMİŞ MAKBUZ" })).toHaveLength(2);
  expect(screen.queryByRole("heading", { name: "TAHSİLAT MAKBUZU" })).not.toBeInTheDocument();
  expect(screen.getAllByText("Çağrı Şahin")).toHaveLength(2);
  expect(screen.queryByText(/PRIVATE-IDENTIFIER/)).not.toBeInTheDocument();
  expect(api.get).toHaveBeenCalledWith("/receipts/receipt-1", { signal: expect.any(AbortSignal) });
  expect(api.get).toHaveBeenCalledTimes(1);
});

it("genel ödeme makbuzları beklenmeyen kurum kimlik alanını yazdırmaz", () => {
  const payment = {
    id: "payment-1", payment_number: "TEST-01", payment_date: "2026-11-29", payment_time: "09:00",
    amount: 10, payment_method: "CASH", payment_type: "Ödeme", student_name: "Sentetik Öğrenci",
    branch_name: "Merkez", organization_name: "Test Kurumu", organization_tax_number: "PRIVATE-IDENTIFIER",
  };
  const receipt = {
    id: "receipt-1", receipt_number: "TEST-02", receipt_date: "2026-11-29", receipt_time: "09:00",
    title: "Makbuz", items: [], total_amount: 10, payment_method: "CASH",
    entity_info: { name: "Test Kurumu", tax_number: "PRIVATE-IDENTIFIER" },
  };
  render(<><PaymentReceipt payment={payment} /><GenericReceipt receipt={receipt} /></>);
  expect(screen.getAllByText("Test Kurumu")).toHaveLength(2);
  expect(screen.queryByText(/PRIVATE-IDENTIFIER/)).not.toBeInTheDocument();
});
