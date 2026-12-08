"""Small RFC 6238 implementation and encryption helpers for account MFA."""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


def authenticator_key() -> Fernet:
    value = get_settings().AUTHENTICATOR_ENCRYPTION_KEY
    if not value:
        raise ValueError("Authenticator enrollment is not configured")
    try:
        return Fernet(value.encode("ascii"))
    except (UnicodeEncodeError, ValueError):
        raise ValueError("Authenticator encryption key is invalid") from None


def encrypt_secret(secret: str) -> str:
    return authenticator_key().encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_secret(encrypted: str) -> str:
    try:
        return authenticator_key().decrypt(encrypted.encode("ascii")).decode("ascii")
    except (InvalidToken, UnicodeEncodeError, ValueError):
        raise ValueError("Authenticator secret cannot be decrypted") from None


def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_at_step(secret: str, step: int) -> str:
    padded = secret.upper() + "=" * ((8 - len(secret) % 8) % 8)
    key = base64.b32decode(padded, casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def verify_totp(secret: str, code: str, now: int | None = None) -> int | None:
    current_step = (int(time.time()) if now is None else now) // 30
    for step in range(current_step - 1, current_step + 2):
        if hmac.compare_digest(totp_at_step(secret, step), code):
            return step
    return None


def authenticator_uri(email: str, secret: str) -> str:
    label = quote(f"SCS360:{email}", safe="")
    return f"otpauth://totp/{label}?secret={secret}&issuer=SCS360&algorithm=SHA1&digits=6&period=30"


def new_email_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def code_digest(challenge_id: str, purpose: str, code: str) -> str:
    # HMAC peppering prevents offline enumeration of six-digit codes from a DB dump.
    from app.core.config import get_settings

    payload = f"scs360-mfa:{purpose}:{challenge_id}:{code}".encode("utf-8")
    return hmac.new(get_settings().JWT_SECRET_KEY.encode("utf-8"), payload, hashlib.sha256).hexdigest()

