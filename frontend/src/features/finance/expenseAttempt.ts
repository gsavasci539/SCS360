import type { AuthUser } from "../../types/api";
import type { PlatformWorkspace } from "../../stores/platformWorkspace";

export type ExpenseRequest = { request_id: string; branch_id: string | null; description: string; category: string; amount: string; expense_date: string; notes: string | null };
type PendingExpenseAttempt = { version: 2; request_id: string; acknowledged: false };
type ExpenseAcknowledgement = { version: 2; request_id: string; acknowledged: true };
export type ExpenseAttempt = PendingExpenseAttempt | ExpenseAcknowledgement;
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const changedAttempt = "Önceki gider işlemi değişti. Önce sunucudaki sonucunu kontrol edin.";
export function expenseScope(user: AuthUser | null, workspace: PlatformWorkspace | null) {
  const organization = user?.is_super_admin ? workspace?.operatorId === user.id ? workspace.id : null : user?.organization_id;
  return user && organization ? { actor: user.id, organization,
    // Keep the v1 key to migrate old payloads in place after permission is checked.
    key: `scs360-expense:v1:${JSON.stringify([user.id, organization, [...user.branch_ids].sort()])}` } : null;
}
export function expenseAmount(value: unknown): string | null {
  const raw = String(value);
  return /^(?:0|[1-9]\d{0,9})(?:\.\d{1,2})?$/.test(raw) && Number(raw) > 0 ? Number(raw).toFixed(2) : null;
}
export function expenseDate(value: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const parsed = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(parsed.getTime()) && parsed.toISOString().slice(0, 10) === value ? `${value}T00:00:00+03:00` : null;
}
function requestId(value: unknown): string | null {
  if (!value || typeof value !== "object") return null;
  const row = value as { request_id?: unknown; request?: { request_id?: unknown } };
  const id = row.request_id ?? row.request?.request_id;
  return typeof id === "string" && uuid.test(id) ? id : null;
}
export function readExpenseAttempt(key: string | null): { attempt: ExpenseAttempt | null; error: string; needsCompaction?: boolean } {
  if (!key) return { attempt: null, error: "Gider için kurum çalışma alanını açın." };
  try {
    const raw = sessionStorage.getItem(key);
    if (raw === null) return { attempt: null, error: "" };
    const row = JSON.parse(raw) as Record<string, unknown> | null;
    const id = requestId(row);
    if (!id) throw new Error("invalid recovery record");
    const acknowledged = row?.acknowledged === true;
    return { attempt: { version: 2, request_id: id, acknowledged }, error: "",
      needsCompaction: row?.version !== 2 || Object.keys(row).length !== 3 };
  } catch { return { attempt: null, error: "Önceki gider kimliği okunamadı. Yeni kayıt açmadan önce gider geçmişini kontrol edin." }; }
}
function writeExpenseAttempt(key: string, attempt: ExpenseAttempt) {
  const serialized = JSON.stringify(attempt);
  sessionStorage.setItem(key, serialized);
  if (sessionStorage.getItem(key) !== serialized) throw new Error("storage mismatch");
}
export function saveExpenseAttempt(key: string | null, attempt: PendingExpenseAttempt) {
  if (!key || !uuid.test(attempt.request_id)) throw new Error("Gider işlem kimliği doğrulanamadı.");
  const current = readExpenseAttempt(key);
  if (current.error || current.attempt && (current.attempt.acknowledged || current.attempt.request_id !== attempt.request_id)) throw new Error(changedAttempt);
  try { writeExpenseAttempt(key, attempt); }
  catch { throw new Error("Gider işlem kimliği saklanamadı. Tarayıcı depolamasını kontrol edin; yeni kayıt gönderilmedi."); }
}
export function acknowledgeExpenseAttempt(key: string | null, requestId: string): ExpenseAcknowledgement {
  const current = readExpenseAttempt(key);
  if (!key || current.error || !current.attempt || current.attempt.request_id !== requestId) throw new Error(changedAttempt);
  const acknowledged = { version: 2, acknowledged: true, request_id: requestId } as const;
  try { writeExpenseAttempt(key, acknowledged); } catch { throw new Error("Gider sonucu saklanamadı. Aynı işlem kimliğiyle tekrar doğrulayın."); }
  return acknowledged;
}
export function compactExpenseAttempt(key: string, id: string, acknowledged: boolean) {
  const current = readExpenseAttempt(key);
  if (current.error || current.attempt?.request_id !== id) throw new Error(changedAttempt);
  if (current.needsCompaction) {
    if (current.attempt.acknowledged !== acknowledged) throw new Error(changedAttempt);
    writeExpenseAttempt(key, { version: 2, request_id: id, acknowledged });
  }
}
export function compactExpenseAcknowledgement(key: string | null, id: string) {
  const current = readExpenseAttempt(key);
  if (key && current.needsCompaction && current.attempt?.acknowledged && current.attempt.request_id === id) {
    try { writeExpenseAttempt(key, current.attempt); } catch { throw new Error("Önceki gider bilgileri tarayıcıdan temizlenemedi."); }
  }
}
export function finishExpenseAttempt(key: string | null, id: string) {
  const current = readExpenseAttempt(key);
  if (!key || current.error || !current.attempt?.acknowledged || current.attempt.request_id !== id)
    throw new Error("Gider sonucu saklanamadı veya işlem değişti. Yeni kayıt açmadan sonucu kontrol edin.");
  sessionStorage.removeItem(key);
  if (sessionStorage.getItem(key) !== null) throw new Error("İşlem bilgisi temizlenemedi.");
}
export function discardDeletedExpenseAttempt(key: string | null, id: string) {
  const current = readExpenseAttempt(key);
  if (!key || current.error || current.attempt?.request_id !== id || current.attempt.acknowledged)
    throw new Error("Gider kimliği değişti. Yeni kayıt açmadan önce sonucu kontrol edin.");
  sessionStorage.removeItem(key);
  if (sessionStorage.getItem(key) !== null) throw new Error("Eski gider kimliği temizlenemedi.");
}
export function verifyExpenseAck(value: unknown, request: ExpenseRequest, scope: { actor: string; organization: string }) {
  const row = value as Record<string, unknown> | null;
  if (!row || row.id !== request.request_id || row.organization_id !== scope.organization || row.created_by !== scope.actor ||
      row.branch_id !== request.branch_id || row.description !== request.description || row.category !== request.category ||
      expenseAmount(row.amount) !== request.amount || row.notes !== request.notes ||
      typeof row.expense_date !== "string" || new Date(row.expense_date.endsWith("Z") || /[+-]\d\d:\d\d$/.test(row.expense_date) ? row.expense_date : `${row.expense_date}Z`).getTime() !== new Date(request.expense_date).getTime())
    throw new Error("Sunucu yanıtı gönderilen giderle eşleşmedi. Aynı işlem kimliğiyle tekrar doğrulayın.");
}
export function verifyExpenseAttemptStatus(value: unknown, id: string, scope: { actor: string; organization: string }) {
  const row = value as Record<string, unknown> | null;
  if (!row || typeof row.found !== "boolean") throw new Error("Sunucu gider sonucunu doğrulayamadı.");
  if (!row.found) return false;
  if (row.id !== id || row.organization_id !== scope.organization || row.created_by !== scope.actor ||
      !(row.branch_id === null || typeof row.branch_id === "string"))
    throw new Error("Sunucu gider yanıtı işlem kimliğiyle eşleşmedi.");
  return row.deleted === true ? "deleted" as const : true;
}
