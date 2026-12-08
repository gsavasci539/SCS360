import asyncio
import smtplib
import ssl
from email.message import EmailMessage
from html import escape

from app.core.config import get_settings
from app.infrastructure.notifications.base import NotificationProvider, ProviderResult

settings = get_settings()


def build_email_message(sender_name: str, sender_address: str, recipient: str,
                        subject: str | None, body: str, footer: str =
                        "Bu ileti SCS360 e-posta tasarım/gönderim testidir. Yanıtlamanız gerekmez.") -> EmailMessage:
    """Build a responsive branded email while treating all supplied content as text."""
    message = EmailMessage()
    message["From"] = f"{sender_name} <{sender_address}>"
    message["To"] = recipient
    message["Subject"] = subject or "SCS360 Bildirimi"
    message.set_content(body)

    safe_subject = escape(subject or "SCS360 Bildirimi")
    safe_footer = escape(footer)
    safe_body = escape(body).replace("\r\n", "\n").replace("\r", "\n").replace("\n", "<br>")
    html_body = f"""<!doctype html>
<html lang="tr">
  <head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="color-scheme" content="light"></head>
  <body style="margin:0;padding:24px 12px;background:#f1f5f9;color:#172b4d;font-family:Arial,Helvetica,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #e2e8f0;border-radius:16px;overflow:hidden;">
      <tr><td style="padding:22px 28px;background:#102a43;color:#fff;">
        <div style="font-size:22px;font-weight:700;letter-spacing:.3px;">SCS<span style="color:#35d0ba;">360</span></div>
        <div style="padding-top:5px;color:#d9e7f2;font-size:13px;">Okul yönetim platformu</div>
      </td></tr>
      <tr><td style="padding:30px 28px 22px;">
        <div style="display:inline-block;padding:6px 10px;border-radius:999px;background:#e6fffb;color:#087f73;font-size:12px;font-weight:700;">E-POSTA BİLDİRİMİ</div>
        <h1 style="margin:18px 0 10px;font-size:23px;line-height:1.3;color:#102a43;">{safe_subject}</h1>
        <div style="font-size:15px;line-height:1.75;color:#334e68;">{safe_body}</div>
      </td></tr>
      <tr><td style="padding:18px 28px;border-top:1px solid #e2e8f0;color:#627d98;font-size:12px;line-height:1.6;">
        {safe_footer}
      </td></tr>
    </table>
  </body>
</html>"""
    message.add_alternative(html_body, subtype="html")
    return message


class SmtpEmailProvider(NotificationProvider):
    def _deliver(self, msg: EmailMessage) -> None:
        context = ssl.create_default_context()
        if settings.SMTP_PORT == 465:
            server_context = smtplib.SMTP_SSL(
                settings.SMTP_HOST, settings.SMTP_PORT,
                timeout=settings.NOTIFICATION_TIMEOUT_SECONDS, context=context
            )
        else:
            server_context = smtplib.SMTP(
                settings.SMTP_HOST, settings.SMTP_PORT,
                timeout=settings.NOTIFICATION_TIMEOUT_SECONDS
            )
        with server_context as server:
            if settings.SMTP_PORT != 465:
                server.starttls(context=context)
            if settings.SMTP_USER:
                if not settings.SMTP_PASSWORD:
                    raise ValueError("SMTP password is required when authentication is enabled")
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(msg)

    async def _send_message(self, msg: EmailMessage) -> ProviderResult:
        try:
            if not settings.NOTIFICATION_DELIVERY_ENABLED:
                return ProviderResult(success=False, message="Bildirim gönderimi yapılandırmada kapalı")
            if not settings.SMTP_HOST or settings.SMTP_HOST == "smtp.example.com" or not settings.SMTP_FROM_EMAIL:
                return ProviderResult(success=False, message="SMTP sunucusu yapılandırılmamış")
            await asyncio.to_thread(self._deliver, msg)
            return ProviderResult(success=True, message="Email sent")
        except Exception:
            return ProviderResult(success=False, message="E-posta sağlayıcısı gönderimi tamamlayamadı")

    async def send(self, recipient: str, subject: str | None, body: str) -> ProviderResult:
        msg = build_email_message(settings.SMTP_FROM_NAME, settings.SMTP_FROM_EMAIL,
                                  recipient, subject, body)
        return await self._send_message(msg)

    async def send_security_code(self, recipient: str, subject: str, body: str) -> ProviderResult:
        msg = build_email_message(
            settings.SMTP_FROM_NAME, settings.SMTP_FROM_EMAIL, recipient, subject, body,
            "Bu otomatik tek kullanımlık güvenlik kodunu kimseyle paylaşmayın. Siz istemediyseniz SCS360 hesabınızın şifresini değiştirin.",
        )
        return await self._send_message(msg)
