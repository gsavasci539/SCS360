import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, Eye, EyeOff } from "lucide-react";
import { Brand } from "../../components/Brand";
import { useLayoutEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { api, apiMessage, unwrap } from "../../lib/api";
import { getHomePath } from "../../lib/home";
import { useAuthStore } from "../../stores/auth";
import type { ApiResponse, WebSessionPayload } from "../../types/api";
import { useToast } from "../../components/Toast";
import { Field } from "../../components/ui";

const loginSchema = z.object({ email: z.email("Geçerli bir e-posta yazın."), password: z.string().min(1, "Şifrenizi yazın."), remember: z.boolean().optional() });
type LoginForm = z.infer<typeof loginSchema>;

function AuthFrame({ children }: { children: React.ReactNode }) {
  return <div className="login-page"><section className="login-panel"><Link to="/" aria-label="SCS360 ana sayfa"><Brand className="login-brand" subtitle="Eğitim yönetimi" /></Link>{children}</section><aside className="login-visual" aria-hidden="true"><div className="visual-card one"><small>Finans kayıtları</small><strong>Bir arada</strong><div className="mini-bars"><i style={{ height: "42%" }} /><i style={{ height: "67%" }} /><i style={{ height: "54%" }} /><i style={{ height: "82%" }} /><i style={{ height: "100%" }} /></div></div><div className="visual-card two"><small>Günlük akış</small><strong>Aynı planda</strong><div className="progress" style={{ marginTop: 15, background: "rgba(255,255,255,.15)" }}><span style={{ width: "92%", background: "#f1b65f" }} /></div></div><div className="visual-copy"><p className="quote">Her öğrenciye daha fazla zaman, her karara daha net bir bakış.</p><p className="caption">Şubeler, sınıflar ve finans tek bir sakin çalışma alanında.</p></div></aside></div>;
}

export function LoginPage() {
  const [showPassword, setShowPassword] = useState(false);
  const [serverError, setServerError] = useState("");
  const [mfa, setMfa] = useState<{ challenge_token: string; methods: Array<"email" | "authenticator">; expires_in: number; csrf_token: string } | null>(null);
  const [mfaMethod, setMfaMethod] = useState<"email" | "authenticator">("email");
  const [mfaCode, setMfaCode] = useState("");
  const [emailCodeSent, setEmailCodeSent] = useState(false);
  const [mfaBusy, setMfaBusy] = useState(false);
  const [emailVerification, setEmailVerification] = useState<{ challenge_token: string; expires_in: number; csrf_token: string; code_sent: boolean } | null>(null);
  const [verificationCode, setVerificationCode] = useState("");
  const setCookieSession = useAuthStore((state) => state.setCookieSession);
  const authenticated = useAuthStore((state) => state.authenticated);
  const navigate = useNavigate();
  const { showToast } = useToast();
  const demoEnabled = import.meta.env.DEV && import.meta.env.VITE_ENABLE_DEMO_CREDENTIALS === "true";
  const demoEmail = demoEnabled ? import.meta.env.VITE_DEMO_EMAIL || "" : "";
  const demoPassword = demoEnabled ? import.meta.env.VITE_DEMO_PASSWORD || "" : "";
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<LoginForm>({ resolver: zodResolver(loginSchema), defaultValues: { email: demoEmail, password: demoPassword, remember: false } });
  const user = useAuthStore((state) => state.user);
  if (authenticated) return <Navigate to={getHomePath(user)} replace />;
  const submit = async (values: LoginForm) => {
    setServerError("");
    try {
      const payload = unwrap(await api.post<ApiResponse<WebSessionPayload & { mfa_required?: boolean; email_verification_required?: boolean; code_sent?: boolean; challenge_token?: string; methods?: Array<"email" | "authenticator">; expires_in?: number }>>("/auth/web/login", { email: values.email, password: values.password, remember: Boolean(values.remember) }));
      if (payload.email_verification_required && payload.challenge_token) {
        const csrf = unwrap(await api.get<ApiResponse<{ csrf_token: string }>>("/auth/web/csrf"));
        setEmailVerification({ challenge_token: payload.challenge_token, expires_in: payload.expires_in ?? 1800, csrf_token: csrf.csrf_token, code_sent: Boolean(payload.code_sent) });
        setVerificationCode("");
        return;
      }
      if (payload.mfa_required && payload.challenge_token && payload.methods?.length) {
        const csrf = unwrap(await api.get<ApiResponse<{ csrf_token: string }>>("/auth/web/csrf"));
        setMfa({ challenge_token: payload.challenge_token, methods: payload.methods, expires_in: payload.expires_in ?? 480, csrf_token: csrf.csrf_token });
        setMfaMethod(payload.methods.includes("email") ? "email" : "authenticator");
        return;
      }
      setCookieSession(payload.user, payload.csrf_token); showToast("Hoş geldiniz", `${payload.user.first_name}, çalışma alanınız hazır.`);
      // A fresh sign-in always starts in the role's own workspace. This avoids
      // returning a parent or teacher to an administrator-only URL saved in a
      // previous session or an external login link.
      navigate(getHomePath(payload.user), { replace: true });
    } catch (error) { setServerError(apiMessage(error)); }
  };
  const sendEmailCode = async () => {
    if (!mfa) return;
    setMfaBusy(true); setServerError("");
    try { unwrap(await api.post<ApiResponse<{ code_sent: boolean }>>("/auth/web/mfa/login/email", { challenge_token: mfa.challenge_token }, { headers: { "X-CSRF-Token": mfa.csrf_token } })); setEmailCodeSent(true); }
    catch (error) { setServerError(apiMessage(error)); }
    finally { setMfaBusy(false); }
  };
  const verifyMfa = async () => {
    if (!mfa || mfaCode.length !== 6) return;
    setMfaBusy(true); setServerError("");
    try {
      const payload = unwrap(await api.post<ApiResponse<WebSessionPayload>>("/auth/web/mfa/login/verify", { challenge_token: mfa.challenge_token, method: mfaMethod, code: mfaCode }, { headers: { "X-CSRF-Token": mfa.csrf_token } }));
      setCookieSession(payload.user, payload.csrf_token); showToast("Hoş geldiniz", `${payload.user.first_name}, çalışma alanınız hazır.`);
      navigate(getHomePath(payload.user), { replace: true });
    } catch (error) { setServerError(apiMessage(error)); }
    finally { setMfaBusy(false); }
  };
  const resendOwnerCode = async () => {
    if (!emailVerification) return;
    setMfaBusy(true); setServerError("");
    try {
      const response = unwrap(await api.post<ApiResponse<{ code_sent: boolean }>>("/auth/web/email-verification/resend", { challenge_token: emailVerification.challenge_token }, { headers: { "X-CSRF-Token": emailVerification.csrf_token } }));
      setEmailVerification({ ...emailVerification, code_sent: response.code_sent });
      showToast("Kod gönderim isteği işlendi", "Posta sunucusu kabulü, gelen kutusuna teslim edildiğini garanti etmez.");
    } catch (error) { setServerError(apiMessage(error)); }
    finally { setMfaBusy(false); }
  };
  const verifyOwnerEmail = async () => {
    if (!emailVerification || verificationCode.length !== 6) return;
    setMfaBusy(true); setServerError("");
    try {
      const payload = unwrap(await api.post<ApiResponse<WebSessionPayload>>("/auth/web/email-verification/verify", { challenge_token: emailVerification.challenge_token, code: verificationCode }, { headers: { "X-CSRF-Token": emailVerification.csrf_token } }));
      setCookieSession(payload.user, payload.csrf_token); showToast("E-posta doğrulandı", "Hesabınıza giriş yapıldı.");
      navigate(getHomePath(payload.user), { replace: true });
    } catch (error) { setServerError(apiMessage(error)); }
    finally { setMfaBusy(false); }
  };
  return <AuthFrame><div className="eyebrow">Güvenli giriş</div><h1>{emailVerification ? "E-posta adresinizi doğrulayın." : mfa ? "Girişinizi doğrulayın." : <>Günün akışına<br />kaldığınız yerden devam edin.</>}</h1><p className="login-lead">{emailVerification ? "Kurum sahibi hesabınızın ilk oturumundan önce e-posta adresinizi doğrulayın. Kodun süresi dolarsa yeni kod isteyebilirsiniz." : mfa ? "Şifreniz doğrulandı. Etkin yöntemlerden biriyle devam edin." : "Kurumunuzdaki öğrenci, sınıf, yoklama ve finans süreçlerine tek noktadan ulaşın."}</p>{emailVerification ? <section className="login-form" aria-label="Kurum sahibi e-posta doğrulaması"><p>{emailVerification.code_sent ? "Doğrulama kodu e-posta adresinize gönderildi." : "Kod gönderilemedi. Biraz bekleyip yeniden isteyin."}</p><button type="button" className="btn btn-secondary" disabled={mfaBusy} onClick={resendOwnerCode}>{mfaBusy ? "İşleniyor…" : emailVerification.code_sent ? "Yeni doğrulama kodu iste" : "Doğrulama kodunu yeniden gönder"}</button><Field label="Doğrulama kodu" required><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} pattern="[0-9]{6}" value={verificationCode} onChange={(event) => setVerificationCode(event.target.value.replace(/\D/g, "").slice(0, 6))} /></Field>{serverError && <div className="field-error" role="alert">{serverError}</div>}<button type="button" className="btn btn-primary login-submit" disabled={mfaBusy || !emailVerification.code_sent || verificationCode.length !== 6} onClick={verifyOwnerEmail}>{mfaBusy ? "Doğrulanıyor…" : "E-postayı doğrula ve giriş yap"}</button><button type="button" className="btn btn-ghost" disabled={mfaBusy} onClick={() => { setEmailVerification(null); setVerificationCode(""); setServerError(""); }}>Girişe dön</button></section> : mfa ? <section className="login-form" aria-label="İkinci doğrulama"><fieldset style={{ border: 0, padding: 0, margin: 0 }}><legend style={{ marginBottom: 10, fontWeight: 700 }}>Doğrulama yöntemi</legend>{mfa.methods.map((method) => <label key={method} className="checkbox-line" style={{ display: "flex", margin: "10px 0" }}><input type="radio" name="mfa-method" value={method} checked={mfaMethod === method} onChange={() => { setMfaMethod(method); setEmailCodeSent(false); setMfaCode(""); }} />{method === "email" ? "E-posta kodu" : "Authenticator uygulaması"}</label>)}</fieldset>{mfaMethod === "email" && <button type="button" className="btn btn-secondary" disabled={mfaBusy} onClick={sendEmailCode}>{mfaBusy ? "İşleniyor…" : emailCodeSent ? "Yeni e-posta kodu iste" : "E-posta kodu gönder"}</button>}<Field label={mfaMethod === "email" ? "E-posta kodu" : "Authenticator kodu"} required><input inputMode="numeric" autoComplete="one-time-code" maxLength={6} pattern="[0-9]{6}" value={mfaCode} onChange={(event) => setMfaCode(event.target.value.replace(/\D/g, "").slice(0, 6))} /></Field>{serverError && <div className="field-error" role="alert">{serverError}</div>}<button type="button" className="btn btn-primary login-submit" disabled={mfaBusy || mfaCode.length !== 6 || (mfaMethod === "email" && !emailCodeSent)} onClick={verifyMfa}>{mfaBusy ? "Doğrulanıyor…" : "Girişi tamamla"}</button><button type="button" className="btn btn-ghost" disabled={mfaBusy} onClick={() => { setMfa(null); setMfaCode(""); setEmailCodeSent(false); setServerError(""); }}>Girişe dön</button></section> : <form className="login-form" onSubmit={handleSubmit(submit)} noValidate><Field label="E-posta adresi" required error={errors.email?.message}><input aria-label="E-posta adresi" autoComplete="email" placeholder="ornek@kurum.com" {...register("email")} /></Field><Field label="Şifre" required error={errors.password?.message}><div className="password-wrap"><input aria-label="Şifre" type={showPassword ? "text" : "password"} autoComplete="current-password" placeholder="Şifreniz" {...register("password")} /><button type="button" className="password-toggle" onClick={() => setShowPassword((value) => !value)} aria-label={showPassword ? "Şifreyi gizle" : "Şifreyi göster"}>{showPassword ? <EyeOff size={17} /> : <Eye size={17} />}</button></div></Field>{serverError && <div className="field-error" role="alert" style={{ padding: "10px 12px", borderRadius: 10, background: "#fff0ef" }}>{serverError}</div>}<div className="login-extra"><label className="checkbox-line"><input type="checkbox" {...register("remember")} />Beni hatırla</label><Link to="/forgot-password" className="text-link">Şifremi unuttum</Link></div><button className="btn btn-primary login-submit" disabled={isSubmitting}>{isSubmitting ? "Giriş yapılıyor…" : "Giriş yap"}</button></form>}{demoEnabled && <div className="demo-box"><strong>Demo hesap</strong><br />{demoEmail} · {demoPassword}</div>}</AuthFrame>;
}

const forgotSchema = z.object({ email: z.email("Geçerli bir e-posta yazın.") });
export function ForgotPasswordPage() {
  const [sent, setSent] = useState(false); const { showToast } = useToast();
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<{ email: string }>({ resolver: zodResolver(forgotSchema) });
  const submit = async (values: { email: string }) => { try { await api.post("/auth/forgot-password", values); setSent(true); showToast("Bağlantı gönderildi", "E-posta kutunuzu kontrol edin."); } catch (error) { showToast("İşlem tamamlanamadı", apiMessage(error), "error"); } };
  return <AuthFrame><Link className="text-link inline" style={{ gap: 7, marginBottom: 25 }} to="/login"><ArrowLeft size={15} />Girişe dön</Link><div className="eyebrow">Hesap kurtarma</div><h1>Şifrenizi yenileyin.</h1><p className="login-lead">Kayıtlı e-posta adresinizi girin; sıfırlama bağlantısını gönderelim.</p>{sent ? <div className="demo-box" style={{ fontSize: 13 }}>İsteğiniz alındı. Hesap varsa sıfırlama bağlantısı e-posta adresine gönderildi.</div> : <form className="login-form" onSubmit={handleSubmit(submit)}><Field label="E-posta adresi" required error={errors.email?.message}><input autoFocus placeholder="ornek@kurum.com" {...register("email")} /></Field><button className="btn btn-primary login-submit" disabled={isSubmitting}>{isSubmitting ? "Gönderiliyor…" : "Bağlantı gönder"}</button></form>}</AuthFrame>;
}

const resetSchema = z.object({ password: z.string().min(8, "En az 8 karakter yazın."), confirm: z.string() }).refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Şifreler eşleşmiyor." });
export function ResetPasswordPage() {
  const [params] = useSearchParams(); const navigate = useNavigate(); const { showToast } = useToast();
  const [resetToken] = useState(() => {
    const fragmentParams = new URLSearchParams(window.location.hash.slice(1));
    return fragmentParams.get("token") ?? params.get("token");
  });
  useLayoutEffect(() => {
    const cleanUrl = new URL(window.location.href);
    const fragmentParams = new URLSearchParams(cleanUrl.hash.slice(1));
    const hasQueryToken = cleanUrl.searchParams.has("token");
    const hasFragmentToken = fragmentParams.has("token");
    if (!hasQueryToken && !hasFragmentToken) return;
    cleanUrl.searchParams.delete("token");
    if (hasFragmentToken) cleanUrl.hash = "";
    window.history.replaceState(window.history.state, "", `${cleanUrl.pathname}${cleanUrl.search}${cleanUrl.hash}`);
  }, []);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<{ password: string; confirm: string }>({ resolver: zodResolver(resetSchema) });
  const submit = async (values: { password: string }) => { const token = resetToken; if (!token) return showToast("Geçersiz bağlantı", "Sıfırlama anahtarı bulunamadı.", "error"); try { await api.post("/auth/reset-password", { token, new_password: values.password }); showToast("Şifre güncellendi", "Yeni şifrenizle giriş yapabilirsiniz."); navigate("/login"); } catch (error) { showToast("Şifre güncellenemedi", apiMessage(error), "error"); } };
  return <AuthFrame><div className="eyebrow">Yeni şifre</div><h1>Güçlü bir şifre belirleyin.</h1><p className="login-lead">En az 8 karakterli, yalnızca size ait bir şifre kullanın.</p><form className="login-form" onSubmit={handleSubmit(submit)}><Field label="Yeni şifre" required error={errors.password?.message}><input type="password" {...register("password")} /></Field><Field label="Şifre tekrarı" required error={errors.confirm?.message}><input type="password" {...register("confirm")} /></Field><button className="btn btn-primary login-submit" disabled={isSubmitting}>Şifreyi güncelle</button></form></AuthFrame>;
}
