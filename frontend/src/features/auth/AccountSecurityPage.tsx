import { useEffect, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import { Link } from "react-router-dom";
import { Field, PageHeader } from "../../components/ui";
import { api, apiMessage, unwrap } from "../../lib/api";
import type { ApiResponse } from "../../types/api";

type MfaStatus = { email_enabled: boolean; authenticator_enabled: boolean };
type SetupResult = { verification_sent?: boolean; secret?: string; otpauth_uri?: string; expires_in: number };

export function AccountSecurityContent() {
  const [status, setStatus] = useState<MfaStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [emailStarted, setEmailStarted] = useState(false);
  const [emailDisableStarted, setEmailDisableStarted] = useState(false);
  const [authenticator, setAuthenticator] = useState<SetupResult | null>(null);

  const refresh = async () => {
    setLoading(true); setError("");
    try { setStatus(unwrap(await api.get<ApiResponse<MfaStatus>>("/auth/mfa"))); }
    catch (reason) { setError(apiMessage(reason)); }
    finally { setLoading(false); }
  };
  useEffect(() => { void refresh(); }, []);

  const run = async (action: () => Promise<unknown>, done?: (value: unknown) => void) => {
    setBusy(true); setError("");
    try { const value = await action(); done?.(value); setPassword(""); setCode(""); await refresh(); }
    catch (reason) { setError(apiMessage(reason)); }
    finally { setBusy(false); }
  };
  const confirmEmail = () => run(async () => unwrap(await api.post<ApiResponse<MfaStatus>>("/auth/mfa/email/confirm", { code })), (value) => setStatus(value as MfaStatus));
  const confirmAuthenticator = () => run(async () => unwrap(await api.post<ApiResponse<MfaStatus>>("/auth/mfa/authenticator/confirm", { code })), (value) => { setStatus(value as MfaStatus); setAuthenticator(null); });
  const disable = (method: "email" | "authenticator") => run(async () => unwrap(await api.post<ApiResponse<MfaStatus>>("/auth/mfa/disable", { current_password: password, method, code })), (value) => { setStatus(value as MfaStatus); setEmailDisableStarted(false); });

  if (loading) return <p role="status">Güvenlik ayarları yükleniyor…</p>;
  return <section className="card card-pad" aria-label="İki aşamalı doğrulama ayarları" style={{ display: "grid", gap: 22 }}>
      {error && <div className="field-error" role="alert">{error}</div>}
      {!status?.email_enabled && <section><h2>E-posta kodu</h2><p>Hesabınızın kayıtlı e-posta adresine gönderilen tek kullanımlık kodla doğrulayın.</p><Field label="Mevcut şifreniz"><input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></Field>{!emailStarted ? <button className="btn btn-secondary" disabled={busy || !password} onClick={() => run(async () => unwrap(await api.post<ApiResponse<SetupResult>>("/auth/mfa/email/setup", { current_password: password })), () => setEmailStarted(true))}>E-posta yöntemini doğrula</button> : <><Field label="E-posta doğrulama kodu"><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))} /></Field><button className="btn btn-primary" disabled={busy || code.length !== 6} onClick={confirmEmail}>E-posta doğrulamasını etkinleştir</button></>}</section>}
      {status?.email_enabled && <section><h2>E-posta kodu etkin</h2><p>Girişte e-posta kodu seçilebilir.</p><Field label="Mevcut şifreniz"><input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></Field>{!emailDisableStarted ? <button className="btn btn-secondary" disabled={busy || !password} onClick={() => run(async () => unwrap(await api.post<ApiResponse<SetupResult>>("/auth/mfa/email/disable/send", { current_password: password })), () => setEmailDisableStarted(true))}>E-posta yöntemini kapatmak için kod gönder</button> : <><Field label="E-posta kodu"><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))} /></Field><button className="btn btn-secondary" disabled={busy || !password || code.length !== 6} onClick={() => disable("email")}>E-posta yöntemini kapat</button></>}</section>}
      {!status?.authenticator_enabled && <section><h2>Authenticator uygulaması</h2><p>Authenticator veya TOTP destekleyen başka bir uygulamada SCS360 hesabı ekleyin. QR kodunu yalnız güvendiğiniz Authenticator uygulamasıyla okutun; kurulum anahtarını kimseyle paylaşmayın.</p>{!authenticator ? <><Field label="Mevcut şifreniz"><input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></Field><button className="btn btn-secondary" disabled={busy || !password} onClick={() => run(async () => unwrap(await api.post<ApiResponse<SetupResult>>("/auth/mfa/authenticator/setup", { current_password: password })), (value) => setAuthenticator(value as SetupResult))}>Authenticator kurulumu başlat</button></> : <><p>Authenticator uygulamasında bu QR kodunu okutun:</p><div style={{ display: "flex", justifyContent: "center", width: "fit-content", maxWidth: "100%", margin: "12px auto", padding: 12, background: "#fff", borderRadius: 12 }}><QRCodeSVG value={authenticator.otpauth_uri ?? ""} size={240} level="M" marginSize={4} role="img" aria-label="Authenticator QR kodu" style={{ display: "block", width: "min(240px, 100%)", height: "auto" }} /></div><details><summary>QR okutulamıyorsa kurulum anahtarını göster</summary><code style={{ display: "block", overflowWrap: "anywhere", padding: 12 }}>{authenticator.secret}</code></details><p><a className="text-link" href={authenticator.otpauth_uri}>Authenticator uygulamasında aç</a></p><Field label="Uygulamadaki 6 haneli kod"><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))} /></Field><button className="btn btn-primary" disabled={busy || code.length !== 6} onClick={confirmAuthenticator}>Authenticator'ı doğrula ve etkinleştir</button><button className="btn btn-ghost" disabled={busy} onClick={() => { setAuthenticator(null); setCode(""); }}>Kurulumu iptal et</button></>}</section>}
      {status?.authenticator_enabled && <section><h2>Authenticator etkin</h2><p>Authenticator kodu giriş yöntemi olarak kullanılabilir.</p><Field label="Mevcut şifreniz"><input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} /></Field><Field label="Authenticator kodu"><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(event) => setCode(event.target.value.replace(/\D/g, "").slice(0, 6))} /></Field><button className="btn btn-secondary" disabled={busy || !password || code.length !== 6} onClick={() => disable("authenticator")}>Authenticator yöntemini kapat</button></section>}
      {!status?.email_enabled && !status?.authenticator_enabled && <p role="note">Henüz ikinci doğrulama yöntemi etkin değil. Kurulumdan sonra girişte istediğiniz yöntemi seçebilirsiniz.</p>}
      {status?.email_enabled && status.authenticator_enabled && <p role="status">Girişte e-posta kodu ve Authenticator arasında seçim yapabilirsiniz.</p>}
  </section>;
}

export function AccountSecurityPage() {
  return <main className="page-stack">
    <PageHeader eyebrow="Hesap güvenliği" title="İki aşamalı doğrulama" description="Şifrenizden sonra girişte e-posta kodunu veya Authenticator uygulamasının süreli kodunu kullanın." />
    <AccountSecurityContent />
    <Link className="text-link" to="/app">Çalışma alanına dön</Link>
  </main>;
}
