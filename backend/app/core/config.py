from functools import lru_cache
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/school_management"
    JWT_SECRET_KEY: str = "development-only-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30

    SMTP_HOST: str = "smtp.example.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM_EMAIL: str = "noreply@example.com"
    SMTP_FROM_NAME: str = "SCS360"
    NOTIFICATION_DELIVERY_ENABLED: bool = False
    NOTIFICATION_TIMEOUT_SECONDS: float = 20.0
    NOTIFICATION_WEBHOOK_SECRET: str = ""
    IYZICO_API_KEY: str = ""
    IYZICO_SECRET_KEY: str = ""
    IYZICO_BASE_URL: str = "https://sandbox-api.iyzipay.com"
    IYZICO_CALLBACK_URL: str = ""
    IYZICO_PAYMENT_ENABLED: bool = False
    IYZICO_ORGANIZATION_ID: str = ""
    # Independent key for school merchant snapshots; never the SaaS/JWT secret.
    SCHOOL_PAYMENT_ENCRYPTION_KEY: str = ""
    # Dedicated Fernet key for organization TCKN/VKN values stored at rest.
    ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY: str = ""
    SCHOOL_PAYMENT_CALLBACK_URL: str = ""
    SCHOOL_PAYMENT_PORTAL_URL: str = ""
    # Platform subscriptions must not charge through a school's tuition account.
    SAAS_IYZICO_API_KEY: str = ""
    SAAS_IYZICO_SECRET_KEY: str = ""
    SAAS_IYZICO_BASE_URL: str = "https://sandbox-api.iyzipay.com"
    SAAS_IYZICO_CALLBACK_URL: str = ""
    SAAS_PORTAL_URL: str = ""
    SAAS_CHECKOUT_ENCRYPTION_KEY: str = ""
    SAAS_PAYMENT_ENABLED: bool = False
    SAAS_PAYMENT_INSTRUCTIONS: str = ""
    SAAS_SUPPORT_EMAIL: str = ""
    PASSWORD_RESET_URL: str = "http://localhost:5173/reset-password"

    SMS_PROVIDER: str = "netgsm"
    SMS_API_URL: str = ""
    SMS_USERNAME: str = ""
    SMS_PASSWORD: str = ""
    SMS_HEADER: str = ""

    WHATSAPP_PROVIDER: str = "meta"
    WHATSAPP_API_URL: str = "https://graph.facebook.com/v18.0"
    WHATSAPP_ACCESS_TOKEN: str = ""
    WHATSAPP_PHONE_NUMBER_ID: str = ""
    WHATSAPP_BUSINESS_ACCOUNT_ID: str = ""

    UPLOAD_DIR: str = "uploads"
    PRIVATE_UPLOAD_DIR: str = "private_uploads"
    MAX_UPLOAD_SIZE_MB: int = 10
    ALLOWED_FILE_TYPES: str = "pdf,jpg,jpeg,png,docx"

    APP_ENV: str = "development"
    BUSINESS_TIMEZONE: str = "Europe/Istanbul"
    CORS_ORIGINS: str = "http://localhost:3000,http://localhost:5173,http://localhost"
    RATE_LIMIT_STORAGE_URI: str = "memory://"

    # LLM Configuration for Chatbot
    # Default: Ollama (free local LLM)
    CHATBOT_LLM_PROVIDER: str = "ollama"  # "ollama", "openai", or "mock"
    OLLAMA_MODEL: str = "llama3.2"
    OLLAMA_BASE_URL: str = "http://localhost:11434/v1"
    # Intent detection falls back to local keyword matching after this limit.
    CHATBOT_LLM_TIMEOUT_SECONDS: float = 12.0
    
    # OpenAI (optional, requires API key)
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"
    OPENAI_BASE_URL: str | None = None

    @model_validator(mode="after")
    def validate_security_settings(self) -> "Settings":
        environment = self.APP_ENV.strip().lower()
        if environment not in {"development", "test", "staging", "production"}:
            raise ValueError("APP_ENV must be development, test, staging or production")
        try:
            ZoneInfo(self.BUSINESS_TIMEZONE)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("BUSINESS_TIMEZONE must be a valid IANA timezone") from exc
        if self.CHATBOT_LLM_PROVIDER not in {"ollama", "openai", "mock"}:
            raise ValueError("CHATBOT_LLM_PROVIDER must be ollama, openai or mock")
        if not 0 < self.CHATBOT_LLM_TIMEOUT_SECONDS <= 30:
            raise ValueError("CHATBOT_LLM_TIMEOUT_SECONDS must be between 0 and 30")
        if self.CHATBOT_LLM_PROVIDER == "openai" and not self.OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY is required for the OpenAI provider")
        if self.JWT_ALGORITHM not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be an HMAC SHA-2 algorithm")
        if environment in {"production", "staging"}:
            if self.CHATBOT_LLM_PROVIDER == "mock":
                raise ValueError("Mock chatbot provider is not allowed in production or staging")
            insecure_secrets = {
                "change_me",
                "development-only-change-me",
                "replace-with-a-long-random-secret",
            }
            if len(self.JWT_SECRET_KEY) < 32 or self.JWT_SECRET_KEY in insecure_secrets:
                raise ValueError("JWT_SECRET_KEY must be a unique secret of at least 32 characters")
            try:
                from cryptography.fernet import Fernet

                Fernet(self.ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY.encode("ascii"))
            except (UnicodeEncodeError, ValueError):
                raise ValueError(
                    "ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY must be a dedicated valid Fernet key"
                ) from None
            if self.ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY in {
                self.JWT_SECRET_KEY,
                self.SCHOOL_PAYMENT_ENCRYPTION_KEY,
                self.SAAS_CHECKOUT_ENCRYPTION_KEY,
            }:
                raise ValueError("Organization tax identifier key must not be reused")
            if "*" in self.cors_origins_list:
                raise ValueError("Wildcard CORS origins are not allowed outside development")
            if not self.cors_origins_list:
                raise ValueError("At least one HTTPS CORS origin is required in production or staging")
            for origin in self.cors_origins_list:
                parsed = urlsplit(origin)
                host = (parsed.hostname or "").lower()
                if (
                    parsed.scheme != "https"
                    or not host
                    or parsed.username is not None
                    or parsed.password is not None
                    or parsed.path
                    or parsed.query
                    or parsed.fragment
                    or any(character.isspace() for character in origin)
                    or parsed.netloc != parsed.netloc.lower()
                    or host == "localhost"
                    or host.endswith(".localhost")
                ):
                    raise ValueError("Production and staging CORS origins must be exact HTTPS origins")
            rate_limit_storage = urlsplit(self.RATE_LIMIT_STORAGE_URI)
            rate_limit_host = (rate_limit_storage.hostname or "").lower()
            if (
                rate_limit_storage.scheme not in {"redis", "rediss"}
                or not rate_limit_storage.hostname
                or (rate_limit_storage.scheme == "redis" and rate_limit_host != "rate-limit-store")
                or rate_limit_host == "localhost"
                or rate_limit_host.endswith(".localhost")
                or rate_limit_storage.hostname in {"127.0.0.1", "::1"}
                or rate_limit_storage.password is None
                or len(rate_limit_storage.password) < 32
                or "replace" in rate_limit_storage.password.lower()
            ):
                raise ValueError(
                    "Production and staging require TLS Redis or the private Compose rate-limit store"
                )
            if rate_limit_storage.scheme == "rediss":
                tls_options = parse_qs(rate_limit_storage.query, keep_blank_values=True)
                if (
                    any(value != "required" for value in tls_options.get("ssl_cert_reqs", []))
                    or any(value.lower() not in {"1", "true", "yes", "on"}
                           for value in tls_options.get("ssl_check_hostname", []))
                ):
                    raise ValueError("TLS Redis requires certificate and hostname verification")
            reset_url = urlsplit(self.PASSWORD_RESET_URL)
            if reset_url.scheme != "https" or not reset_url.hostname:
                raise ValueError("PASSWORD_RESET_URL must use HTTPS in production or staging")
            if self.IYZICO_PAYMENT_ENABLED:
                callback = urlsplit(self.SCHOOL_PAYMENT_CALLBACK_URL)
                if callback.scheme != "https" or not callback.hostname:
                    raise ValueError("School payment callback URL must use HTTPS when payments are enabled")
            if self.SAAS_PAYMENT_ENABLED:
                callback = urlsplit(self.SAAS_IYZICO_CALLBACK_URL)
                if callback.scheme != "https" or not callback.hostname:
                    raise ValueError("SaaS payment callback URL must use HTTPS when payments are enabled")
            database = urlsplit(self.DATABASE_URL)
            if database.scheme != "postgresql+asyncpg" or not database.path.strip("/"):
                raise ValueError("DATABASE_URL must use PostgreSQL with asyncpg in production or staging")
            if database.username == "postgres" and database.password == "postgres":
                raise ValueError("DATABASE_URL must not use the default PostgreSQL credentials")
        return self

    @property
    def api_docs_enabled(self) -> bool:
        return self.APP_ENV.strip().lower() not in {"production", "staging"}

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def allowed_file_types_list(self) -> list[str]:
        return [ft.strip().lower() for ft in self.ALLOWED_FILE_TYPES.split(",") if ft.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
