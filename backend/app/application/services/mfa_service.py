"""MFA enrollment and password-plus-second-factor login orchestration."""

import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import UnauthorizedException, ValidationException
from app.core.security import hash_token, verify_password
from app.infrastructure.models.models import User, UserMfaChallenge, UserMfaSetting, UserStatus
from app.infrastructure.notifications.email_provider import SmtpEmailProvider

from .mfa_crypto import (
    authenticator_uri,
    code_digest,
    decrypt_secret,
    encrypt_secret,
    new_email_code,
    new_totp_secret,
    verify_totp,
)


CHALLENGE_TTL = timedelta(minutes=8)
OWNER_EMAIL_LOGIN_TTL = timedelta(minutes=30)
EMAIL_RESEND_DELAY = timedelta(seconds=45)
MAX_ATTEMPTS = 5


class MfaService:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def status(self, user_id) -> dict:
        setting = await self.db.get(UserMfaSetting, user_id)
        return {
            "email_enabled": bool(setting and setting.email_enabled),
            "authenticator_enabled": bool(setting and setting.authenticator_secret_encrypted),
        }

    async def _user_with_password(self, user_id, password: str) -> User:
        user = await self.db.get(User, user_id)
        if not user or not verify_password(password, user.password_hash):
            raise UnauthorizedException("Şifre doğrulanamadı")
        return user

    async def _new_challenge(self, user_id, purpose: str, ttl: timedelta = CHALLENGE_TTL, remember: bool = False):
        await self.db.execute(
            update(UserMfaChallenge)
            .where(
                UserMfaChallenge.user_id == user_id,
                UserMfaChallenge.purpose == purpose,
                UserMfaChallenge.consumed_at.is_(None),
            )
            .values(consumed_at=datetime.now(UTC))
        )
        raw_token = secrets.token_urlsafe(48)
        row = UserMfaChallenge(
            user_id=user_id,
            token_hash=hash_token(raw_token),
            purpose=purpose,
            expires_at=datetime.now(UTC) + ttl,
            remember=remember,
        )
        self.db.add(row)
        await self.db.flush()
        return row, raw_token

    async def start_login(self, user: User, remember: bool = False) -> dict | None:
        setting = await self.db.get(UserMfaSetting, user.id)
        methods = []
        if setting and setting.email_enabled:
            methods.append("email")
        if setting and setting.authenticator_secret_encrypted:
            methods.append("authenticator")
        if not methods:
            return None
        challenge, token = await self._new_challenge(user.id, "login", remember=remember)
        return {"mfa_required": True, "challenge_token": token, "methods": methods, "expires_in": int(CHALLENGE_TTL.total_seconds())}

    async def _send_code(self, user: User, challenge: UserMfaChallenge, purpose: str) -> None:
        now = datetime.now(UTC)
        sent_at = challenge.email_sent_at
        if sent_at and sent_at.replace(tzinfo=sent_at.tzinfo or UTC) + EMAIL_RESEND_DELAY > now:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Yeni kod istemeden önce biraz bekleyin")
        code = new_email_code()
        challenge.code_digest = code_digest(str(challenge.id), purpose, code)
        challenge.email_sent_at = now
        await self.db.commit()
        subject = {
            "login": "SCS360 giriş doğrulama kodu",
            "owner_email_code": "SCS360 kurum hesabı e-posta doğrulama kodu",
        }.get(purpose, "SCS360 güvenlik ayarı doğrulama kodu")
        instruction = "Kurum sahibi hesabınızı doğrulamak" if purpose == "owner_email_code" else "Girişinizi doğrulamak" if purpose == "login" else "Güvenlik ayarınızı doğrulamak"
        result = await SmtpEmailProvider().send_security_code(
            user.email,
            subject,
            f"{instruction} için kodunuz: {code}\n\nBu kod 8 dakika içinde kullanılabilir ve tek kullanımlıktır. Siz istemediyseniz bu iletiyi yok sayın.",
        )
        if not result.success:
            challenge.consumed_at = datetime.now(UTC)
            await self.db.commit()
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="E-posta doğrulama kodu gönderilemedi")

    async def send_owner_email_verification(self, user: User) -> None:
        if user.email_verified:
            return
        challenge, _ = await self._new_challenge(user.id, "owner_email_code", CHALLENGE_TTL)
        await self._send_code(user, challenge, "owner_email_code")

    async def start_owner_email_verification(self, user: User, remember: bool = False) -> dict:
        challenge, token = await self._new_challenge(
            user.id, "owner_email_login", OWNER_EMAIL_LOGIN_TTL, remember=remember
        )
        await self.db.commit()
        active_code = await self.db.scalar(
            select(UserMfaChallenge)
            .where(
                UserMfaChallenge.user_id == user.id,
                UserMfaChallenge.purpose == "owner_email_code",
                UserMfaChallenge.consumed_at.is_(None),
                UserMfaChallenge.expires_at > datetime.now(UTC),
                UserMfaChallenge.attempts < MAX_ATTEMPTS,
            )
            .order_by(UserMfaChallenge.created_at.desc())
        )
        code_sent = active_code is not None
        if not code_sent:
            try:
                await self.send_owner_email_verification(user)
                code_sent = True
            except HTTPException:
                code_sent = False
        return {
            "email_verification_required": True,
            "challenge_token": token,
            "expires_in": int(OWNER_EMAIL_LOGIN_TTL.total_seconds()),
            "code_sent": code_sent,
        }

    async def resend_owner_email_verification(self, token: str) -> dict:
        challenge = await self._owner_email_login_challenge(token)
        user = await self.db.get(User, challenge.user_id)
        if not user or user.email_verified or user.status != UserStatus.ACTIVE:
            raise UnauthorizedException("E-posta doğrulama oturumu geçersiz")
        latest = await self.db.scalar(
            select(UserMfaChallenge)
            .where(UserMfaChallenge.user_id == user.id, UserMfaChallenge.purpose == "owner_email_code")
            .order_by(UserMfaChallenge.created_at.desc())
        )
        now = datetime.now(UTC)
        if latest and latest.email_sent_at:
            sent_at = latest.email_sent_at.replace(tzinfo=latest.email_sent_at.tzinfo or UTC)
            if sent_at + EMAIL_RESEND_DELAY > now:
                raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Yeni kod istemeden önce biraz bekleyin")
        await self.send_owner_email_verification(user)
        return {"code_sent": True, "expires_in": int(CHALLENGE_TTL.total_seconds())}

    async def verify_owner_email(self, token: str, code: str, ip: str | None, user_agent: str | None) -> dict:
        login_challenge = await self._owner_email_login_challenge(token)
        code_challenge = await self.db.scalar(
            select(UserMfaChallenge)
            .where(
                UserMfaChallenge.user_id == login_challenge.user_id,
                UserMfaChallenge.purpose == "owner_email_code",
                UserMfaChallenge.consumed_at.is_(None),
            )
            .order_by(UserMfaChallenge.created_at.desc())
        )
        now = datetime.now(UTC)
        if not code_challenge or self._expired(code_challenge.expires_at) or code_challenge.attempts >= MAX_ATTEMPTS:
            raise UnauthorizedException("Kodun süresi doldu. Yeni kod isteyin")
        expected = code_digest(str(code_challenge.id), "owner_email_code", code)
        if not code_challenge.code_digest or not secrets.compare_digest(code_challenge.code_digest, expected):
            await self.db.execute(
                update(UserMfaChallenge)
                .where(UserMfaChallenge.id == code_challenge.id, UserMfaChallenge.consumed_at.is_(None))
                .values(attempts=UserMfaChallenge.attempts + 1)
            )
            await self.db.execute(
                update(UserMfaChallenge)
                .where(UserMfaChallenge.id == login_challenge.id, UserMfaChallenge.consumed_at.is_(None))
                .values(attempts=UserMfaChallenge.attempts + 1)
            )
            await self.db.commit()
            raise UnauthorizedException("Doğrulama kodu geçersiz")

        claimed_login = await self.db.execute(
            update(UserMfaChallenge)
            .where(
                UserMfaChallenge.id == login_challenge.id,
                UserMfaChallenge.consumed_at.is_(None),
                UserMfaChallenge.expires_at > now,
                UserMfaChallenge.attempts < MAX_ATTEMPTS,
            )
            .values(consumed_at=now)
        )
        claimed_code = await self.db.execute(
            update(UserMfaChallenge)
            .where(
                UserMfaChallenge.id == code_challenge.id,
                UserMfaChallenge.consumed_at.is_(None),
                UserMfaChallenge.expires_at > now,
                UserMfaChallenge.attempts < MAX_ATTEMPTS,
            )
            .values(consumed_at=now)
        )
        if claimed_login.rowcount != 1 or claimed_code.rowcount != 1:
            await self.db.commit()
            raise UnauthorizedException("Kod geçersiz, süresi dolmuş veya daha önce kullanıldı")
        user = await self.db.get(User, login_challenge.user_id)
        if not user or user.email_verified or user.status != UserStatus.ACTIVE:
            await self.db.commit()
            raise UnauthorizedException("Hesap doğrulanamıyor")
        user.email_verified = True
        self.db.add(user)
        from app.application.services.auth_service import AuthService

        data = await AuthService(self.db).issue_session(user, ip, user_agent)
        data["remember"] = login_challenge.remember
        return data

    async def _owner_email_login_challenge(self, token: str) -> UserMfaChallenge:
        challenge = await self.db.scalar(
            select(UserMfaChallenge).where(
                UserMfaChallenge.token_hash == hash_token(token),
                UserMfaChallenge.purpose == "owner_email_login",
                UserMfaChallenge.consumed_at.is_(None),
            )
        )
        if not challenge or self._expired(challenge.expires_at) or challenge.attempts >= MAX_ATTEMPTS:
            raise UnauthorizedException("E-posta doğrulama oturumu geçersiz veya süresi dolmuş. Girişe dönüp tekrar deneyin")
        return challenge

    async def send_login_email(self, token: str) -> dict:
        challenge = await self.db.scalar(
            select(UserMfaChallenge).where(
                UserMfaChallenge.token_hash == hash_token(token),
                UserMfaChallenge.purpose == "login",
                UserMfaChallenge.consumed_at.is_(None),
            )
        )
        if not challenge or self._expired(challenge.expires_at) or challenge.attempts >= MAX_ATTEMPTS:
            raise UnauthorizedException("Doğrulama oturumu geçersiz veya süresi dolmuş")
        setting = await self.db.get(UserMfaSetting, challenge.user_id)
        user = await self.db.get(User, challenge.user_id)
        if not setting or not setting.email_enabled or not user:
            raise UnauthorizedException("E-posta doğrulaması kullanılamıyor")
        await self._send_code(user, challenge, "login")
        return {"code_sent": True, "expires_in": int(CHALLENGE_TTL.total_seconds())}

    async def verify_login(self, token: str, method: str, code: str, ip: str | None, user_agent: str | None) -> dict:
        challenge = await self.db.scalar(
            select(UserMfaChallenge).where(
                UserMfaChallenge.token_hash == hash_token(token),
                UserMfaChallenge.purpose == "login",
                UserMfaChallenge.consumed_at.is_(None),
            )
        )
        if not challenge or self._expired(challenge.expires_at) or challenge.attempts >= MAX_ATTEMPTS:
            raise UnauthorizedException("Doğrulama oturumu geçersiz veya süresi dolmuş")
        setting = await self.db.get(UserMfaSetting, challenge.user_id)
        if not setting:
            raise UnauthorizedException("İkinci doğrulama yapılandırması bulunamadı")
        accepted = False
        matched_step = None
        if method == "email" and setting.email_enabled and challenge.code_digest:
            accepted = secrets.compare_digest(challenge.code_digest, code_digest(str(challenge.id), "login", code))
        elif method == "authenticator" and setting.authenticator_secret_encrypted:
            try:
                secret = decrypt_secret(setting.authenticator_secret_encrypted)
            except ValueError:
                raise HTTPException(status_code=503, detail="Authenticator doğrulaması sunucuda yapılandırılamadı") from None
            matched_step = verify_totp(secret, code)
            accepted = matched_step is not None and matched_step > setting.last_authenticator_step
        if not accepted:
            await self.db.execute(
                update(UserMfaChallenge).where(
                    UserMfaChallenge.id == challenge.id,
                    UserMfaChallenge.consumed_at.is_(None),
                ).values(attempts=UserMfaChallenge.attempts + 1)
            )
            await self.db.commit()
            raise UnauthorizedException("Doğrulama kodu geçersiz")

        claimed = await self.db.execute(
            update(UserMfaChallenge).where(
                UserMfaChallenge.id == challenge.id,
                UserMfaChallenge.consumed_at.is_(None),
                UserMfaChallenge.attempts < MAX_ATTEMPTS,
            ).values(consumed_at=datetime.now(UTC))
        )
        if claimed.rowcount != 1:
            raise UnauthorizedException("Doğrulama kodu daha önce kullanıldı")
        if method == "authenticator" and matched_step is not None:
            advanced = await self.db.execute(
                update(UserMfaSetting).where(
                    UserMfaSetting.user_id == challenge.user_id,
                    UserMfaSetting.last_authenticator_step < matched_step,
                ).values(last_authenticator_step=matched_step)
            )
            if advanced.rowcount != 1:
                await self.db.commit()
                raise UnauthorizedException("Authenticator kodu daha önce kullanıldı")
        user = await self.db.get(User, challenge.user_id)
        if not user:
            raise UnauthorizedException("Hesap bulunamadı")
        from app.application.services.auth_service import AuthService

        data = await AuthService(self.db).issue_session(user, ip, user_agent)
        data["remember"] = challenge.remember
        return data

    async def begin_email_setup(self, user_id, password: str) -> dict:
        user = await self._user_with_password(user_id, password)
        challenge, _ = await self._new_challenge(user.id, "email_setup", timedelta(minutes=8))
        await self.db.flush()
        await self._send_code(user, challenge, "email_setup")
        return {"verification_sent": True, "expires_in": 480}

    async def confirm_email_setup(self, user_id, code: str) -> dict:
        challenge = await self._latest_challenge(user_id, "email_setup")
        await self._check_email_code(challenge, code, "email_setup")
        await self._consume(challenge)
        setting = await self.db.get(UserMfaSetting, user_id)
        if not setting:
            setting = UserMfaSetting(user_id=user_id, email_enabled=True)
            self.db.add(setting)
        else:
            setting.email_enabled = True
        await self.db.commit()
        return await self.status(user_id)

    async def begin_authenticator_setup(self, user_id, password: str) -> dict:
        user = await self._user_with_password(user_id, password)
        try:
            secret = new_totp_secret()
            encrypted = encrypt_secret(secret)
        except ValueError:
            raise HTTPException(status_code=503, detail="Authenticator şifreleme anahtarı yapılandırılmamış") from None
        setting = await self.db.get(UserMfaSetting, user_id)
        if not setting:
            setting = UserMfaSetting(user_id=user_id, email_enabled=False)
            self.db.add(setting)
        setting.pending_authenticator_secret_encrypted = encrypted
        setting.pending_authenticator_expires_at = datetime.now(UTC) + timedelta(minutes=10)
        await self.db.commit()
        return {"secret": secret, "otpauth_uri": authenticator_uri(user.email, secret), "expires_in": 600}

    async def confirm_authenticator_setup(self, user_id, code: str) -> dict:
        setting = await self.db.get(UserMfaSetting, user_id)
        expiry = setting.pending_authenticator_expires_at if setting else None
        if not setting or not setting.pending_authenticator_secret_encrypted or not expiry or self._expired(expiry):
            raise UnauthorizedException("Authenticator kurulumu bulunamadı veya süresi doldu")
        try:
            secret = decrypt_secret(setting.pending_authenticator_secret_encrypted)
        except ValueError:
            raise HTTPException(status_code=503, detail="Authenticator şifreleme anahtarı yapılandırılmamış") from None
        step = verify_totp(secret, code)
        if step is None:
            raise UnauthorizedException("Authenticator kodu geçersiz")
        setting.authenticator_secret_encrypted = setting.pending_authenticator_secret_encrypted
        setting.pending_authenticator_secret_encrypted = None
        setting.pending_authenticator_expires_at = None
        setting.last_authenticator_step = step
        await self.db.commit()
        return await self.status(user_id)

    async def send_email_disable_code(self, user_id, password: str) -> dict:
        user = await self._user_with_password(user_id, password)
        setting = await self.db.get(UserMfaSetting, user_id)
        if not setting or not setting.email_enabled:
            raise ValidationException("E-posta doğrulaması etkin değil")
        challenge, _ = await self._new_challenge(user.id, "disable_email", timedelta(minutes=8))
        await self._send_code(user, challenge, "disable_email")
        return {"verification_sent": True, "expires_in": 480}

    async def disable(self, user_id, password: str, method: str, code: str) -> dict:
        await self._user_with_password(user_id, password)
        setting = await self.db.get(UserMfaSetting, user_id)
        if not setting:
            raise ValidationException("İki aşamalı doğrulama etkin değil")
        if method == "email" and setting.email_enabled:
            challenge = await self._latest_challenge(user_id, "disable_email")
            await self._check_email_code(challenge, code, "disable_email")
            await self._consume(challenge)
            setting.email_enabled = False
        elif method == "authenticator" and setting.authenticator_secret_encrypted:
            try:
                secret = decrypt_secret(setting.authenticator_secret_encrypted)
            except ValueError:
                raise HTTPException(status_code=503, detail="Authenticator şifreleme anahtarı yapılandırılamadı") from None
            step = verify_totp(secret, code)
            if step is None or step <= setting.last_authenticator_step:
                raise UnauthorizedException("Authenticator kodu geçersiz veya daha önce kullanıldı")
            setting.authenticator_secret_encrypted = None
            setting.last_authenticator_step = step
        else:
            raise ValidationException("Seçilen doğrulama yöntemi etkin değil")
        if not setting.email_enabled and not setting.authenticator_secret_encrypted:
            await self.db.delete(setting)
        await self.db.commit()
        return await self.status(user_id)

    async def _latest_challenge(self, user_id, purpose: str) -> UserMfaChallenge:
        challenge = await self.db.scalar(
            select(UserMfaChallenge)
            .where(
                UserMfaChallenge.user_id == user_id,
                UserMfaChallenge.purpose == purpose,
                UserMfaChallenge.consumed_at.is_(None),
            )
            .order_by(UserMfaChallenge.created_at.desc())
        )
        if not challenge or self._expired(challenge.expires_at) or challenge.attempts >= MAX_ATTEMPTS:
            raise UnauthorizedException("Doğrulama kodu geçersiz veya süresi dolmuş")
        return challenge

    async def _check_email_code(self, challenge: UserMfaChallenge, code: str, purpose: str) -> None:
        expected = code_digest(str(challenge.id), purpose, code)
        if not challenge.code_digest or not secrets.compare_digest(challenge.code_digest, expected):
            await self.db.execute(
                update(UserMfaChallenge).where(
                    UserMfaChallenge.id == challenge.id,
                    UserMfaChallenge.consumed_at.is_(None),
                ).values(attempts=UserMfaChallenge.attempts + 1)
            )
            await self.db.commit()
            raise UnauthorizedException("Doğrulama kodu geçersiz")

    async def _consume(self, challenge: UserMfaChallenge) -> None:
        result = await self.db.execute(
            update(UserMfaChallenge).where(
                UserMfaChallenge.id == challenge.id,
                UserMfaChallenge.consumed_at.is_(None),
                UserMfaChallenge.attempts < MAX_ATTEMPTS,
            ).values(consumed_at=datetime.now(UTC))
        )
        if result.rowcount != 1:
            await self.db.commit()
            raise UnauthorizedException("Doğrulama kodu kullanıldı")

    @staticmethod
    def _expired(value: datetime) -> bool:
        return value.replace(tzinfo=value.tzinfo or UTC) <= datetime.now(UTC)

