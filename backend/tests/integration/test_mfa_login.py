import re
import time

import pytest
from httpx import ASGITransport, AsyncClient
from cryptography.fernet import Fernet

pytest_plugins = ("test_parent_homework_outbox",)

from test_material_files import materials_client  # noqa: F401
from app.core.config import get_settings
from app.core.security import hash_password
from app.core.web_session import CSRF_HEADER, settings as web_session_settings
from app.core.middleware import settings as middleware_settings
from app.infrastructure.models.models import User, UserMfaSetting
from app.infrastructure.notifications.base import ProviderResult
from app.infrastructure.notifications.email_provider import SmtpEmailProvider
from app.main import app
from app.application.services.mfa_crypto import encrypt_secret, new_totp_secret, totp_at_step


async def _enable_factors(sessions, actor, *, email=True, authenticator=True):
    secret = new_totp_secret()
    async with sessions() as db:
        user = await db.get(User, actor.id)
        user.email = "mfa-user@example.com"
        user.password_hash = hash_password("Mfa-Test-Password-2026!")
        db.add(UserMfaSetting(
            user_id=user.id,
            email_enabled=email,
            authenticator_secret_encrypted=encrypt_secret(secret) if authenticator else None,
            last_authenticator_step=0,
        ))
        await db.commit()
    return secret


@pytest.mark.asyncio
async def test_native_mfa_login_supports_email_or_totp_and_is_single_use(materials_client, monkeypatch):
    _, sessions, data = materials_client
    monkeypatch.setattr(get_settings(), "AUTHENTICATOR_ENCRYPTION_KEY", Fernet.generate_key().decode("ascii"))
    secret = await _enable_factors(sessions, data["teacher"])
    delivered = []

    async def fake_send(self, recipient, subject, body):
        delivered.append((recipient, subject, body))
        return ProviderResult(success=True, message="isolated provider accepted")

    monkeypatch.setattr(SmtpEmailProvider, "send_security_code", fake_send)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        credentials = {"email": "mfa-user@example.com", "password": "Mfa-Test-Password-2026!"}
        first = await client.post("/api/auth/login", json=credentials)
        assert first.status_code == 200
        challenge = first.json()["data"]
        assert challenge["mfa_required"] is True
        assert set(challenge["methods"]) == {"email", "authenticator"}
        assert "access_token" not in challenge and "refresh_token" not in challenge

        sent = await client.post("/api/auth/mfa/login/email", json={"challenge_token": challenge["challenge_token"]})
        assert sent.status_code == 200 and sent.json()["data"]["code_sent"] is True
        assert delivered[0][0] == credentials["email"]
        code = re.search(r"Doğrulama kodunuz: ([0-9]{6})", delivered[0][2]).group(1)
        verified = await client.post("/api/auth/mfa/login/verify", json={
            "challenge_token": challenge["challenge_token"], "method": "email", "code": code,
        })
        assert verified.status_code == 200 and verified.json()["data"]["token_type"] == "bearer"
        replay = await client.post("/api/auth/mfa/login/verify", json={
            "challenge_token": challenge["challenge_token"], "method": "email", "code": code,
        })
        assert replay.status_code == 401

        totp_challenge = (await client.post("/api/auth/login", json=credentials)).json()["data"]
        code = totp_at_step(secret, int(time.time()) // 30)
        totp_session = await client.post("/api/auth/mfa/login/verify", json={
            "challenge_token": totp_challenge["challenge_token"], "method": "authenticator", "code": code,
        })
        assert totp_session.status_code == 200
        repeated_step = (await client.post("/api/auth/login", json=credentials)).json()["data"]
        replayed_totp = await client.post("/api/auth/mfa/login/verify", json={
            "challenge_token": repeated_step["challenge_token"], "method": "authenticator", "code": code,
        })
        assert replayed_totp.status_code == 401


@pytest.mark.asyncio
async def test_web_mfa_does_not_issue_cookie_before_factor_and_preserves_remember(materials_client, monkeypatch):
    _, sessions, data = materials_client
    await _enable_factors(sessions, data["teacher"], email=True, authenticator=False)
    delivered = []

    async def fake_send(self, recipient, subject, body):
        delivered.append(body)
        return ProviderResult(success=True, message="isolated provider accepted")

    monkeypatch.setattr(SmtpEmailProvider, "send_security_code", fake_send)
    origin = "https://test"
    monkeypatch.setattr(web_session_settings, "CORS_ORIGINS", origin)
    monkeypatch.setattr(middleware_settings, "CORS_ORIGINS", origin)
    async with AsyncClient(transport=ASGITransport(app=app), base_url=origin) as client:
        csrf_response = await client.get("/api/auth/web/csrf")
        csrf = csrf_response.json()["data"]["csrf_token"]
        headers = {"Origin": origin, CSRF_HEADER: csrf}
        credentials = {"email": "mfa-user@example.com", "password": "Mfa-Test-Password-2026!", "remember": True}
        challenge_response = await client.post("/api/auth/web/login", headers={"Origin": origin}, json=credentials)
        assert challenge_response.status_code == 200, challenge_response.text
        challenge = challenge_response.json()["data"]
        assert challenge["mfa_required"] is True
        assert not any(value.startswith("scs360_access=") or value.startswith("scs360_refresh=")
                       for value in challenge_response.headers.get_list("set-cookie"))
        sent = await client.post("/api/auth/web/mfa/login/email", headers=headers,
                                 json={"challenge_token": challenge["challenge_token"]})
        assert sent.status_code == 200
        code = re.search(r"Doğrulama kodunuz: ([0-9]{6})", delivered[0]).group(1)
        verified = await client.post("/api/auth/web/mfa/login/verify", headers=headers, json={
            "challenge_token": challenge["challenge_token"], "method": "email", "code": code,
        })
        assert verified.status_code == 200
        cookies = "\n".join(verified.headers.get_list("set-cookie"))
        assert "scs360_access=" in cookies and "scs360_refresh=" in cookies and "scs360_remember=1" in cookies


@pytest.mark.asyncio
async def test_totp_enrollment_encrypts_secret_and_requires_confirmed_code(materials_client, monkeypatch):
    _, sessions, data = materials_client
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(get_settings(), "AUTHENTICATOR_ENCRYPTION_KEY", key)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        credentials = {"email": "teacher@example.com", "password": "Account-Test-Password-2026!"}
        async with sessions() as db:
            user = await db.get(User, data["teacher"].id)
            user.email = credentials["email"]
            user.password_hash = hash_password(credentials["password"])
            await db.commit()
        login = (await client.post("/api/auth/login", json=credentials)).json()["data"]
        headers = {"Authorization": f"Bearer {login['access_token']}"}
        setup = await client.post("/api/auth/mfa/authenticator/setup", headers=headers,
                                  json={"current_password": credentials["password"]})
        assert setup.status_code == 200
        secret = setup.json()["data"]["secret"]
        assert setup.json()["data"]["otpauth_uri"].startswith("otpauth://totp/")
        async with sessions() as db:
            row = await db.get(UserMfaSetting, data["teacher"].id)
            assert row.pending_authenticator_secret_encrypted != secret
            assert row.authenticator_secret_encrypted is None
        code = totp_at_step(secret, int(time.time()) // 30)
        confirmed = await client.post("/api/auth/mfa/authenticator/confirm", headers=headers, json={"code": code})
        assert confirmed.status_code == 200
        assert confirmed.json()["data"]["authenticator_enabled"] is True


@pytest.mark.asyncio
async def test_email_factor_requires_mailbox_confirmation_before_becoming_a_login_method(materials_client, monkeypatch):
    _, sessions, data = materials_client
    delivered = []

    async def fake_send(self, recipient, subject, body):
        delivered.append((recipient, body))
        return ProviderResult(success=True, message="isolated provider accepted")

    monkeypatch.setattr(SmtpEmailProvider, "send_security_code", fake_send)
    credentials = {"email": "email-mfa@example.com", "password": "Mfa-Email-Test-2026!"}
    async with sessions() as db:
        user = await db.get(User, data["teacher"].id)
        user.email = credentials["email"]
        user.password_hash = hash_password(credentials["password"])
        await db.commit()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        login = (await client.post("/api/auth/login", json=credentials)).json()["data"]
        headers = {"Authorization": f"Bearer {login['access_token']}"}
        started = await client.post("/api/auth/mfa/email/setup", headers=headers,
                                    json={"current_password": credentials["password"]})
        assert started.status_code == 200
        assert delivered[0][0] == credentials["email"]
        code = re.search(r"Doğrulama kodunuz: ([0-9]{6})", delivered[0][1]).group(1)
        enabled = await client.post("/api/auth/mfa/email/confirm", headers=headers, json={"code": code})
        assert enabled.status_code == 200 and enabled.json()["data"]["email_enabled"] is True
        challenge = (await client.post("/api/auth/login", json=credentials)).json()["data"]
        assert challenge["mfa_required"] is True and challenge["methods"] == ["email"]
