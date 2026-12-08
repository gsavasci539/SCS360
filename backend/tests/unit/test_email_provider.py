from email import message_from_string
from email.policy import default

import pytest

from app.infrastructure.notifications import email_provider
from app.infrastructure.notifications.email_provider import SmtpEmailProvider


class CapturingSMTP:
    instances = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.tls_context = None
        self.credentials = None
        self.message = None
        self.__class__.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def starttls(self, context):
        self.tls_context = context

    def login(self, username, password):
        self.credentials = (username, password)

    def send_message(self, message):
        self.message = message.as_string()
        return {}


class CapturingSMTPSSL(CapturingSMTP):
    def __init__(self, host, port, timeout, context):
        super().__init__(host, port, timeout)
        self.ssl_context = context


@pytest.mark.asyncio
async def test_smtp_provider_builds_tls_email_without_network(monkeypatch):
    CapturingSMTP.instances.clear()
    monkeypatch.setattr(email_provider.smtplib, "SMTP", CapturingSMTP)
    monkeypatch.setattr(email_provider.settings, "NOTIFICATION_DELIVERY_ENABLED", True)
    monkeypatch.setattr(email_provider.settings, "SMTP_HOST", "smtp.test.invalid")
    monkeypatch.setattr(email_provider.settings, "SMTP_PORT", 587)
    monkeypatch.setattr(email_provider.settings, "SMTP_FROM_EMAIL", "noreply@test.invalid")
    monkeypatch.setattr(email_provider.settings, "SMTP_FROM_NAME", "SCS360 Test")
    monkeypatch.setattr(email_provider.settings, "SMTP_USER", "test-user")
    monkeypatch.setattr(email_provider.settings, "SMTP_PASSWORD", "test-only-password")

    result = await SmtpEmailProvider().send(
        "recipient@test.invalid", "İzole deneme", "Bu ileti yalnız test taşıyıcısında tutuldu."
    )

    assert result.success is True
    assert len(CapturingSMTP.instances) == 1
    smtp = CapturingSMTP.instances[0]
    assert (smtp.host, smtp.port) == ("smtp.test.invalid", 587)
    assert smtp.tls_context is not None
    assert smtp.credentials == ("test-user", "test-only-password")
    message = message_from_string(smtp.message, policy=default)
    assert message["To"] == "recipient@test.invalid"
    assert message["From"] == "SCS360 Test <noreply@test.invalid>"
    assert message["Subject"] == "İzole deneme"
    assert "yalnız test taşıyıcısında" in message.get_body().get_content()
    assert "SCS<span" in message.get_body("html").get_content()
    assert "E-POSTA BİLDİRİMİ" in message.get_body("html").get_content()


def test_html_email_escapes_subject_and_body_as_text():
    message = email_provider.build_email_message("SCS360", "noreply@test.invalid",
        "recipient@test.invalid", "<script>başlık</script>", "<img src=x onerror=alert(1)>")
    html_body = message.get_body("html").get_content()
    assert "&lt;script&gt;başlık&lt;/script&gt;" in html_body
    assert "&lt;img src=x onerror=alert(1)&gt;" in html_body
    assert "<script>" not in html_body and "<img src=x" not in html_body


@pytest.mark.asyncio
async def test_smtp_provider_does_not_connect_when_delivery_is_disabled(monkeypatch):
    CapturingSMTP.instances.clear()
    monkeypatch.setattr(email_provider.smtplib, "SMTP", CapturingSMTP)
    monkeypatch.setattr(email_provider.settings, "NOTIFICATION_DELIVERY_ENABLED", False)

    result = await SmtpEmailProvider().send("recipient@test.invalid", "Test", "Body")

    assert result.success is False
    assert CapturingSMTP.instances == []


@pytest.mark.asyncio
async def test_smtp_provider_uses_implicit_tls_on_port_465(monkeypatch):
    CapturingSMTP.instances.clear()
    monkeypatch.setattr(email_provider.smtplib, "SMTP_SSL", CapturingSMTPSSL)
    monkeypatch.setattr(email_provider.settings, "NOTIFICATION_DELIVERY_ENABLED", True)
    monkeypatch.setattr(email_provider.settings, "SMTP_HOST", "scs360.com.tr")
    monkeypatch.setattr(email_provider.settings, "SMTP_PORT", 465)
    monkeypatch.setattr(email_provider.settings, "SMTP_FROM_EMAIL", "noreply@scs360.com.tr")
    monkeypatch.setattr(email_provider.settings, "SMTP_USER", "noreply@scs360.com.tr")
    monkeypatch.setattr(email_provider.settings, "SMTP_PASSWORD", "test-only-password")

    result = await SmtpEmailProvider().send("recipient@test.invalid", "TLS test", "No network")

    assert result.success is True
    smtp = CapturingSMTP.instances[0]
    assert (smtp.host, smtp.port) == ("scs360.com.tr", 465)
    assert smtp.ssl_context is not None
    assert smtp.tls_context is None
    assert smtp.credentials == ("noreply@scs360.com.tr", "test-only-password")


@pytest.mark.asyncio
async def test_smtp_provider_hides_transport_errors(monkeypatch):
    class FailingSMTP(CapturingSMTP):
        def __init__(self, *args, **kwargs):
            raise RuntimeError("private SMTP password leaked")

    monkeypatch.setattr(email_provider.smtplib, "SMTP", FailingSMTP)
    monkeypatch.setattr(email_provider.settings, "NOTIFICATION_DELIVERY_ENABLED", True)
    monkeypatch.setattr(email_provider.settings, "SMTP_HOST", "smtp.test.invalid")
    monkeypatch.setattr(email_provider.settings, "SMTP_FROM_EMAIL", "noreply@test.invalid")

    result = await SmtpEmailProvider().send("recipient@test.invalid", "Test", "Body")

    assert result.success is False
    assert "private SMTP password" not in result.message
