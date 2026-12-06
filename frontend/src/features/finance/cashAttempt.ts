import type { AuthUser } from "../../types/api";
import type { PlatformWorkspace } from "../../stores/platformWorkspace";

export type CashReceipt = { payment_id?: string; receipt_id: string; receipt_number: string; remaining_debt: string };
export type CashRequest = { debt_id: string; amount: string; payment_method: string; notes: string | null; request_id: string };
export type CashAttempt = { version: 2; request_id: string };
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function cashAttemptKey(user: AuthUser | null, workspace: PlatformWorkspace | null): string | null {
  if (!user) return null;
  const organization = user.is_super_admin ? workspace?.operatorId === user.id ? workspace.id : null : user.organization_id;
  // Keep the v1 key so the next authorized page load can compact legacy payloads in place.
  return organization ? `scs360-cash-attempt:v1:${JSON.stringify([user.id, organization, [...user.branch_ids].sort()])}` : null;
}

export function readCashAttempt(key: string | null): { attempt: CashAttempt | null; error: string; needsCompaction?: boolean } {
  if (!key) return { attempt: null, error: "Tahsilat için kurum çalışma alanını açın." };
  try {
    const raw = sessionStorage.getItem(key);
    if (!raw) return { attempt: null, error: "" };
    const row = JSON.parse(raw) as { version?: unknown; request_id?: unknown; request?: { request_id?: unknown };
      receipt?: unknown; acknowledged?: unknown } | null;
    const id = row?.request_id ?? row?.request?.request_id;
    if (typeof id !== "string" || !uuid.test(id)) throw new Error("invalid recovery record");
    const compact = { version: 2 as const, request_id: id };
    return { attempt: compact, error: "", needsCompaction: row?.version !== 2 || Object.keys(row).length !== 2 };
  } catch {
    return { attempt: null, error: "Önceki tahsilat kimliği okunamadı. Yeni işlem açmadan önce tahsilat geçmişini yetkili personelle kontrol edin." };
  }
}

export function writeCashAttempt(key: string | null, requestId: string): void {
  if (!key || !uuid.test(requestId)) throw new Error("Tahsilat işlem kimliği doğrulanamadı.");
  try {
    const compact = JSON.stringify({ version: 2, request_id: requestId });
    sessionStorage.setItem(key, compact);
    if (sessionStorage.getItem(key) !== compact) throw new Error("storage mismatch");
  } catch {
    throw new Error("İşlem kimliği bu tarayıcıda saklanamadı. Yeni tahsilat gönderilmedi.");
  }
}

export function clearCashAttempt(key: string | null): void {
  try {
    if (!key) throw new Error("missing scope");
    sessionStorage.removeItem(key);
    if (sessionStorage.getItem(key) !== null) throw new Error("storage mismatch");
  } catch { throw new Error("Önceki işlem bilgisi temizlenemedi. Yeni tahsilat açılmadı."); }
}

export function verifyCashAttemptStatus(value: unknown, requestId: string): { receipt: CashReceipt | null; cancelled: boolean; incomplete: boolean } {
  const row = value as { found?: unknown; cancelled?: unknown; incomplete?: unknown; receipt?: unknown } | null;
  if (!row || typeof row.found !== "boolean") throw new Error("Sunucu tahsilat sonucunu doğrulayamadı.");
  if (!row.found) return { receipt: null, cancelled: false, incomplete: false };
  if (row.incomplete === true) return { receipt: null, cancelled: false, incomplete: true };
  if (row.cancelled === true) return { receipt: null, cancelled: true, incomplete: false };
  const receipt = row.receipt as CashReceipt | undefined;
  if (!receipt || (receipt.payment_id && receipt.payment_id !== requestId) ||
      typeof receipt.receipt_id !== "string" || !receipt.receipt_id || typeof receipt.receipt_number !== "string" || !receipt.receipt_number ||
      typeof receipt.remaining_debt !== "string" || !Number.isFinite(Number(receipt.remaining_debt)) || Number(receipt.remaining_debt) < 0)
    throw new Error("Sunucu tahsilat yanıtı işlem kimliğiyle eşleşmedi.");
  return { receipt, cancelled: false, incomplete: false };
}
