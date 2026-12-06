import { useEffect, useRef, useState } from "react";
import { isAxiosError } from "axios";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { ArrowLeft, Save } from "lucide-react";
import { Field, PageHeader } from "../../components/ui";
import { useToast } from "../../components/Toast";
import { ResourceChoice } from "../resources/ResourceChoice";
import { api, apiMessage } from "../../lib/api";
import { money } from "../../lib/format";
import { useAuthStore } from "../../stores/auth";
import { usePlatformWorkspace } from "../../stores/platformWorkspace";
import type { ApiResponse } from "../../types/api";
import { cashAttemptKey, clearCashAttempt, readCashAttempt, verifyCashAttemptStatus, writeCashAttempt, type CashAttempt, type CashReceipt, type CashRequest } from "./cashAttempt";

type Values = Record<string, string | number | boolean>;
export function CashCollectionPage() {
  const user = useAuthStore((state) => state.user), workspace = usePlatformWorkspace((state) => state.workspace);
  const storageKey = cashAttemptKey(user, workspace);
  return <CashCollectionForm key={storageKey || "unavailable"} storageKey={storageKey} />;
}

function CashCollectionForm({ storageKey }: { storageKey: string | null }) {
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const can = useAuthStore((state) => state.can), navigate = useNavigate(), { showToast } = useToast();
  const [stored] = useState(() => readCashAttempt(storageKey));
  const [requestId, setRequestId] = useState(() => stored.attempt?.request_id || crypto.randomUUID());
  const [resolving, setResolving] = useState(Boolean(stored.attempt));
  const [recoveryBlocked, setRecoveryBlocked] = useState(false);
  const [cancelledAttempt, setCancelledAttempt] = useState(false);
  const [lookupNonce, setLookupNonce] = useState(0);
  const [recoveryError, setRecoveryError] = useState("");
  useEffect(() => {
    const current = readCashAttempt(storageKey);
    if (!current.attempt) return;
    let active = true;
    try { writeCashAttempt(storageKey, current.attempt.request_id); }
    catch { setRecoveryError("Önceki tahsilat kimliği güvenli biçimde kaydedilemedi; yeniden gönderim durduruldu."); setResolving(false); return; }
    void api.get<ApiResponse<unknown>>(`/payments/attempts/${current.attempt.request_id}`).then(({ data }) => {
      const result = verifyCashAttemptStatus(data.data, current.attempt!.request_id);
      if (!active) return;
      setReceipt(result.receipt);
      setRecoveryBlocked(result.cancelled || result.incomplete);
      setCancelledAttempt(result.cancelled);
      setRecoveryError(result.incomplete ? "Önceki tahsilat kaydı sunucuda bulundu ancak makbuzu eksik. Tekrar gönderim durduruldu; finans sorumlusuyla kontrol edin." :
        result.cancelled ? "Önceki tahsilat iptal edilmiş. Yeni işlem açmadan önce yetkili personelle kontrol edin." :
        result.receipt ? "" : "Sunucuda bu kimlikle tamamlanmış tahsilat bulunmadı. Formu yeniden girip aynı güvenli işlem kimliğiyle deneyebilirsiniz.");
      setResolving(false);
    }).catch((reason) => {
      if (active) { setRecoveryBlocked(true); setCancelledAttempt(false); setRecoveryError(`${apiMessage(reason)} Önceki tahsilatın sonucu doğrulanamadı; yeniden gönderim durduruldu.`); setResolving(false); }
    });
    return () => { active = false; };
  }, [storageKey, lookupNonce]);
  const [attempt, setAttempt] = useState<CashAttempt | null>(stored.attempt);
  const [error, setError] = useState(""), [receipt, setReceipt] = useState<CashReceipt | null>(null);
  const { register, control, handleSubmit, reset, formState: { errors, isSubmitting } } = useForm<Values>({
    defaultValues: { debt_id: "", amount: "", payment_method: "", notes: "" },
  });
  async function submit(values: Values) {
    if (receipt || stored.error || resolving || recoveryBlocked) return; setError("");
    const body: CashRequest = { debt_id: String(values.debt_id), amount: String(values.amount),
      payment_method: String(values.payment_method), notes: String(values.notes).trim() || null, request_id: requestId };
    try { writeCashAttempt(storageKey, requestId); } catch (reason) { setError(apiMessage(reason)); return; }
    setAttempt({ version: 2, request_id: requestId });
    try {
      const response = await api.post<ApiResponse<CashReceipt>>("/payments", body);
      if (!mounted.current) return;
      setReceipt(response.data.data); showToast("Tahsilat tamamlandı", "Makbuz otomatik olarak oluşturuldu.");
      if (can("receipt.read") && response.data.data.receipt_id) navigate(`/finance/receipts/${response.data.data.receipt_id}`);
    } catch (reason) {
      if (!mounted.current) return;
      if (isAxiosError(reason) && reason.response?.status === 422) {
        // Validation errors roll back before the HTTP response; editing is safe.
        try { clearCashAttempt(storageKey); setAttempt(null); setRequestId(crypto.randomUUID()); setRecoveryError(""); setCancelledAttempt(false); setRecoveryBlocked(false); } catch (failure) { setError(apiMessage(failure)); return; }
      }
      setError(apiMessage(reason));
    }
  }
  function newPayment() {
    try { clearCashAttempt(storageKey); } catch (reason) { setError(apiMessage(reason)); return; }
    setReceipt(null); setAttempt(null); setRequestId(crypto.randomUUID()); setError(""); setRecoveryError(""); setCancelledAttempt(false); setRecoveryBlocked(false);
    reset({ debt_id: "", amount: "", payment_method: "", notes: "" });
  }
  return <>
    <PageHeader eyebrow="Finans" title="Yeni tahsilat" description="Borcu seçip kayıtlı kalan tutarı aşmadan tahsilat oluşturun.">
      {can("finance.read") && <Link className="btn btn-secondary" to="/finance/payments"><ArrowLeft size={16} />Listeye dön</Link>}
    </PageHeader>
    {stored.error && <p role="alert">{stored.error}</p>}
    {receipt ? <section className="card card-pad" aria-label="Tahsilat sonucu">
      <h2>Tahsilat tamamlandı</h2><p>Makbuz: <strong>{receipt.receipt_number}</strong></p><p>İşlem anındaki kalan toplam borç: {money(receipt.remaining_debt)}</p>
      {error && <p role="alert">{error}</p>}
      <button className="btn btn-primary" onClick={newPayment}>Yeni tahsilat</button>
    </section> : <form className="card form-card" onSubmit={(event) => { void handleSubmit(submit)(event); }}>
      <div className="form-section"><h2>Ödeme bilgileri</h2><p>Bağlantı kesilirse aynı formdan tekrar deneyebilirsiniz. Yeni bir tahsilat açmadan önce önceki işlemin sonucunu kontrol edin.</p>
        {error && <p role="alert">{error}</p>}{recoveryError && <p role={resolving ? "status" : "alert"}>{resolving ? "Önceki tahsilat sunucuda kontrol ediliyor…" : recoveryError}</p>}
        {recoveryBlocked && <button type="button" className="btn btn-secondary" onClick={() => { setRecoveryError(""); setResolving(true); setLookupNonce((n) => n + 1); }}>Sonucu tekrar kontrol et</button>}
        {cancelledAttempt && <button type="button" className="btn btn-secondary" onClick={newPayment}>Yeni işlem kimliğiyle yeni tahsilat aç</button>}
        {attempt && !resolving && !receipt && !recoveryError.includes("durduruldu") && <p>Önceki işlem kimliği korunuyor. Hassas form bilgileri tarayıcıda saklanmıyor; sonucu doğrulanmadıkça yeni işlem kimliği oluşturulmaz.</p>}
        <fieldset disabled={isSubmitting || resolving || Boolean(stored.error) || recoveryBlocked || Boolean(receipt)} style={{ border: 0, padding: 0, minWidth: 0 }}><div className="form-grid">
          <ResourceChoice field={{ name: "debt_id", label: "Borç kaydı", required: true, type: "select", searchable: true, optionSource: "/payments/debt-options" }} control={control} />
          <Field label="Ödeme tutarı" required error={errors.amount?.message}>
            <input type="number" min="0.01" max="9999999999.99" step="0.01" required {...register("amount", { required: "Tutar zorunludur.", min: { value: 0.01, message: "Tutar sıfırdan büyük olmalı." } })} />
          </Field>
          <Field label="Ödeme yöntemi" required error={errors.payment_method?.message}><select required {...register("payment_method", { required: "Yöntem seçin." })}>
            <option value="">Seçiniz</option><option value="CASH">Nakit</option><option value="CREDIT_CARD">Kredi kartı</option>
            <option value="BANK_TRANSFER">Banka havalesi</option><option value="EFT">EFT</option><option value="OTHER">Diğer</option>
          </select></Field>
          <Field label="Açıklama" full><textarea {...register("notes")} maxLength={2000} /></Field>
        </div></fieldset>
      </div>
      <div className="form-actions">{can("finance.read") && <Link className="btn btn-secondary" to="/finance/payments">Vazgeç</Link>}
        <button className="btn btn-primary" disabled={isSubmitting || resolving || Boolean(stored.error) || recoveryBlocked}><Save size={16} />{isSubmitting ? "Kaydediliyor…" : attempt ? "Aynı kimlikle sonucu tekrar dene" : "Tahsilatı tamamla"}</button></div>
    </form>}
  </>;
}
