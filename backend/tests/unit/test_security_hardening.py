from io import BytesIO
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest
from fastapi import FastAPI, UploadFile
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.database import engine
from app.core.exceptions import ValidationException
from app.core.middleware import RequestLoggingMiddleware, SecurityHeadersMiddleware, generic_exception_handler, settings
from app.core.web_session import ACCESS_COOKIE
from app.application.schemas.organization import OrganizationResponse
from app.infrastructure.storage import uploads

TEST_ORG_TAX_KEY = "MDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDAwMDA="


def test_database_engine_hides_bound_parameters_from_logs():
    assert engine.sync_engine.hide_parameters is True


def test_organization_response_schema_never_serializes_tax_identifier():
    organization = SimpleNamespace(
        id=uuid4(), name="Example", tax_number="12345678901",
        created_at=datetime.now(timezone.utc), updated_at=datetime.now(timezone.utc),
        deleted_at=None,
    )

    response = OrganizationResponse.model_validate(organization, from_attributes=True)

    assert "tax_number" not in response.model_dump()


async def test_readiness_response_does_not_disclose_database_component():
    from alembic.script import ScriptDirectory
    from fastapi import Request
    from app.routers.health import ready

    repo_root = Path(__file__).resolve().parents[2]
    migration_head = ScriptDirectory(str(repo_root / "alembic")).get_current_head()

    class Result:
        def scalars(self):
            return [migration_head]

    class Session:
        async def execute(self, _query):
            return Result()

    request = Request({"type": "http", "method": "GET", "path": "/api/ready", "headers": []})
    response = await ready(request, Session())

    assert response["success"] is True
    assert response["data"] == {"status": "ready"}


def test_production_rejects_placeholder_jwt_secret():
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="replace-with-a-long-random-secret",
            _env_file=None,
        )


def test_production_accepts_strong_jwt_secret():
    settings = Settings(
        APP_ENV="production",
        DATABASE_URL="postgresql+asyncpg://scs360:fixture-only@db/school_management",
        JWT_SECRET_KEY="a-unique-production-secret-with-more-than-32-characters",
        ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
        CORS_ORIGINS="https://school.example",
        PASSWORD_RESET_URL="https://school.example/reset-password",
        RATE_LIMIT_STORAGE_URI="rediss://:a-unique-rate-limit-secret-with-more-than-32-characters@redis.example:6379/0",
        _env_file=None,
    )

    assert settings.APP_ENV == "production"
    assert settings.api_docs_enabled is False


def test_production_allows_plain_redis_only_for_private_compose_service():
    settings = Settings(
        APP_ENV="production",
        DATABASE_URL="postgresql+asyncpg://scs360:fixture-only@db/school_management",
        JWT_SECRET_KEY="a-unique-production-secret-with-more-than-32-characters",
        ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
        CORS_ORIGINS="https://school.example",
        PASSWORD_RESET_URL="https://school.example/reset-password",
        RATE_LIMIT_STORAGE_URI="redis://:a-unique-rate-limit-secret-with-more-than-32-characters@rate-limit-store:6379/0",
        _env_file=None,
    )

    assert settings.RATE_LIMIT_STORAGE_URI.startswith("redis://")


@pytest.mark.parametrize("storage_uri", [
    "memory://",
    "redis://rate-limit-store:6379/0",
    "redis://:a-unique-rate-limit-secret-with-more-than-32-characters@redis.example:6379/0",
    "rediss://:REPLACE_WITH_32_PLUS_URL_SAFE_RANDOM_CHARACTERS@redis.example:6379/0",
    "rediss://:a-unique-rate-limit-secret-with-more-than-32-characters@localhost:6379/0",
    "redis://:short@rate-limit-store:6379/0",
    "http://user:password@rate-limit-store:6379/0",
])
def test_production_requires_authenticated_shared_rate_limit_storage(storage_uri):
    with pytest.raises(ValidationError, match="TLS Redis or the private Compose rate-limit store"):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="a-unique-production-secret-with-more-than-32-characters",
            ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
            CORS_ORIGINS="https://school.example",
            PASSWORD_RESET_URL="https://school.example/reset-password",
            RATE_LIMIT_STORAGE_URI=storage_uri,
            _env_file=None,
        )


@pytest.mark.parametrize("tls_option", ["ssl_cert_reqs=none", "ssl_cert_reqs=optional", "ssl_check_hostname=false"])
def test_production_redis_requires_certificate_and_hostname_verification(tls_option):
    with pytest.raises(ValidationError, match="certificate and hostname verification") as error:
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="synthetic-configuration-value-for-redaction-check",
            ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
            CORS_ORIGINS="https://school.example",
            PASSWORD_RESET_URL="https://school.example/reset-password",
            RATE_LIMIT_STORAGE_URI=f"rediss://:synthetic-redis-password-with-more-than-32-characters@redis.example/0?{tls_option}",
            _env_file=None,
        )
    assert "synthetic-configuration-value-for-redaction-check" not in str(error.value)
    assert "synthetic-redis-password" not in str(error.value)


@pytest.mark.parametrize("database_url", [
    "sqlite+aiosqlite:///:memory:",
    "postgresql+asyncpg://postgres:postgres@db/school_management",
    "postgresql+asyncpg://postgres:%70ostgres@db/school_management",
    "postgresql+asyncpg://fixture:fixture-only@db/school_management?user=postgres&password=postgres",
    "postgresql+asyncpg://fixture:synthetic-config-password@db:not-a-port/school_management",
])
def test_production_rejects_development_database(database_url):
    with pytest.raises(ValidationError, match="DATABASE_URL") as error:
        Settings(
            APP_ENV="production",
            DATABASE_URL=database_url,
            JWT_SECRET_KEY="synthetic-configuration-value-for-redaction-check",
            ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
            CORS_ORIGINS="https://school.example",
            PASSWORD_RESET_URL="https://school.example/reset-password",
            RATE_LIMIT_STORAGE_URI="rediss://:synthetic-redis-password-with-more-than-32-characters@redis.example/0",
            _env_file=None,
        )
    assert database_url not in str(error.value)
    assert "synthetic-config-password" not in str(error.value)


@pytest.mark.parametrize("redis_url, error_text", [
    ("rediss://:synthetic-config-password@[invalid", "RATE_LIMIT_STORAGE_URI must be a valid URL"),
    ("rediss://:" + "%61" * 12 + "@redis.example/0", "require TLS Redis"),
    ("rediss://:synthetic-config-password-with-more-than-32-characters@redis.example/0?password=other",
     "credentials must be provided in the authority"),
])
def test_production_redis_validates_effective_credentials_without_echoing_input(redis_url, error_text):
    with pytest.raises(ValidationError, match=error_text) as error:
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="synthetic-configuration-value-for-redaction-check",
            ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
            CORS_ORIGINS="https://school.example",
            PASSWORD_RESET_URL="https://school.example/reset-password",
            RATE_LIMIT_STORAGE_URI=redis_url,
            _env_file=None,
        )
    assert redis_url not in str(error.value)
    assert "synthetic-config-password" not in str(error.value)


@pytest.mark.parametrize("origin", [
    "http://school.example",
    "https://localhost:5173",
    "https://school.example/path",
    "https://user:password@school.example",
])
def test_production_rejects_non_exact_or_insecure_cors_origins(origin):
    with pytest.raises(ValidationError):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="a-unique-production-secret-with-more-than-32-characters",
            ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
            CORS_ORIGINS=origin,
            PASSWORD_RESET_URL="https://school.example/reset-password",
            _env_file=None,
        )


def test_production_requires_https_password_reset_url_even_without_mail_delivery():
    with pytest.raises(ValidationError, match="PASSWORD_RESET_URL"):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="a-unique-production-secret-with-more-than-32-characters",
            ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
            CORS_ORIGINS="https://school.example",
            PASSWORD_RESET_URL="http://school.example/reset-password",
            RATE_LIMIT_STORAGE_URI="rediss://:a-unique-rate-limit-secret-with-more-than-32-characters@redis.example:6379/0",
            NOTIFICATION_DELIVERY_ENABLED=False,
            _env_file=None,
        )


def test_production_requires_https_payment_callbacks_when_enabled():
    with pytest.raises(ValidationError, match="School payment callback"):
        Settings(
            APP_ENV="production",
            JWT_SECRET_KEY="a-unique-production-secret-with-more-than-32-characters",
            ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=TEST_ORG_TAX_KEY,
            CORS_ORIGINS="https://school.example",
            PASSWORD_RESET_URL="https://school.example/reset-password",
            RATE_LIMIT_STORAGE_URI="rediss://:a-unique-rate-limit-secret-with-more-than-32-characters@redis.example:6379/0",
            IYZICO_PAYMENT_ENABLED=True,
            SCHOOL_PAYMENT_CALLBACK_URL="http://school.example/callback",
            _env_file=None,
        )


def test_security_headers_protect_api_responses_from_caching_and_sniffing():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/private")
    def private_data():
        return {"ok": True}

    response = TestClient(app).get("/api/private")

    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"] == "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'"


def test_csrf_rejection_keeps_api_security_headers():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.post("/api/private")
    def private_write():
        return {"ok": True}

    client = TestClient(app)
    client.cookies.set(ACCESS_COOKIE, "session")
    response = client.post("/api/private")

    assert response.status_code == 403
    assert response.headers["permissions-policy"] == "camera=(), microphone=(), geolocation=()"
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["content-security-policy"] == "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'"


@pytest.mark.parametrize("origin", ["https://school.example", "https://other.example", None])
def test_unhandled_api_errors_keep_security_headers_and_only_allow_trusted_origins(monkeypatch, origin):
    monkeypatch.setattr(settings, "CORS_ORIGINS", "https://school.example")
    app = FastAPI()
    app.add_exception_handler(Exception, generic_exception_handler)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/api/private")
    def fail():
        raise RuntimeError("Synthetic server diagnostic")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/private", headers={"Origin": origin} if origin else {})

    assert response.status_code == 500
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["x-request-id"] == response.json()["request_id"]
    assert "Synthetic server diagnostic" not in response.text
    if origin == "https://school.example":
        assert response.headers["access-control-allow-origin"] == origin
        assert response.headers["access-control-allow-credentials"] == "true"
        assert response.headers["vary"] == "Origin"
    else:
        assert "access-control-allow-origin" not in response.headers


def test_frontend_nginx_keeps_security_headers_on_immutable_assets():
    repo_root = Path(__file__).resolve().parents[3]
    config = (repo_root / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    assets = config.split("location /assets/ {", 1)[1].split("\n  }", 1)[0]

    assert "server_tokens off;" in config
    assert 'Strict-Transport-Security "max-age=31536000; includeSubDomains" always;' in config
    assert "proxy_hide_header Server;" in config
    assert "proxy_hide_header X-Powered-By;" in config
    for header in (
        "Strict-Transport-Security",
        "Content-Security-Policy",
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Referrer-Policy",
        "Permissions-Policy",
    ):
        assert f"add_header {header} " in assets


def test_frontend_nginx_does_not_serve_spa_fallback_as_security_txt():
    repo_root = Path(__file__).resolve().parents[3]
    config = (repo_root / "frontend" / "nginx.conf").read_text(encoding="utf-8")
    security_txt = config.split("location = /.well-known/security.txt {", 1)[1].split("}", 1)[0]

    assert "default_type text/plain;" in security_txt
    assert "try_files $uri =404;" in security_txt
    assert "/index.html" not in security_txt


@pytest.mark.parametrize(("path", "name", "servers"), [
    ("nginx/default.conf", "scs_edge_access", 2),
    ("frontend/nginx.conf", "scs_web_access", 1),
])
def test_nginx_access_log_does_not_record_urls_or_referrers(path, name, servers):
    import re

    config = (Path(__file__).resolve().parents[3] / path).read_text(encoding="utf-8")
    log_format = config.split(f"log_format {name} escape=json", 1)[1].split(";", 1)[0]
    assert set(re.findall(r"\$[a-z_][a-z0-9_]*", log_format)) == {
        "$time_iso8601", "$request_id", "$remote_addr", "$request_method", "$status", "$request_time",
    }
    assert config.count(f"access_log /var/log/nginx/access.log {name};") == servers


def test_public_nginx_emits_a_single_authoritative_security_header_set():
    repo_root = Path(__file__).resolve().parents[3]
    config = (repo_root / "nginx" / "default.conf").read_text(encoding="utf-8")

    for header in (
        "Server",
        "X-Powered-By",
        "Strict-Transport-Security",
        "Content-Security-Policy",
        "X-Content-Type-Options",
        "X-Frame-Options",
        "Referrer-Policy",
        "Permissions-Policy",
    ):
        assert config.count(f"proxy_hide_header {header};") == 1


@pytest.mark.parametrize(
    ("path", "api_routes"),
    [
        ("nginx/default.conf", ("~^/api(?:/|$)", "/health", "/ready")),
        ("frontend/nginx.conf", ("~^/api(?:/|$)",)),
    ],
)
def test_nginx_applies_a_strict_content_security_policy_to_api_paths(path, api_routes):
    repo_root = Path(__file__).resolve().parents[3]
    config = (repo_root / path).read_text(encoding="utf-8")
    policy_map = config.split("map $uri $scs_content_security_policy {", 1)[1].split("}", 1)[0]
    api_policy = (
        "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
        "form-action 'none'; object-src 'none'"
    )

    for route in api_routes:
        assert f'{route} "{api_policy}";' in policy_map
    assert 'default "default-src \'self\';' in policy_map
    assert "add_header Content-Security-Policy $scs_content_security_policy always;" in config
    assert config.count("proxy_hide_header Content-Security-Policy;") == 1


def test_public_nginx_rejects_unknown_host_headers():
    repo_root = Path(__file__).resolve().parents[3]
    config = (repo_root / "nginx" / "default.conf").read_text(encoding="utf-8")

    assert "listen 80 default_server;" in config
    default_server = config.split("listen 80 default_server;", 1)[1].split("}", 1)[0]
    assert "server_name _;" in default_server
    assert "return 444;" in default_server
    assert "server_name scs360.com.tr scs.bytebridge.com.tr;" in config


async def test_upload_rejects_extension_content_mismatch():
    upload = UploadFile(file=BytesIO(b"not a pdf"), filename="record.pdf")

    with pytest.raises(ValidationException, match="içeriği"):
        await uploads.read_upload(upload)


@pytest.mark.parametrize(("extension", "document"), [
    ("docx", "word/document.xml"),
    ("pptx", "ppt/presentation.xml"),
])
async def test_upload_accepts_office_structure(extension, document):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr(document, "<document />")
    content = buffer.getvalue()
    name = f"record.{extension}"
    upload = UploadFile(file=BytesIO(content), filename=name)

    assert await uploads.read_upload(upload, {extension}) == (name, content)


@pytest.mark.parametrize("limit", ["MAX_OFFICE_ARCHIVE_MEMBERS", "MAX_OFFICE_EXPANDED_BYTES"])
async def test_upload_enforces_office_archive_budget(monkeypatch, limit):
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("word/document.xml", "<document />")
    upload = UploadFile(file=BytesIO(buffer.getvalue()), filename="record.docx")
    monkeypatch.setattr(uploads, limit, 1)

    with pytest.raises(ValidationException, match="Office arşivi işleme sınırını aşıyor"):
        await uploads.read_upload(upload)


async def test_upload_rejects_duplicate_office_members():
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types />")
        archive.writestr("word/document.xml", "<document />")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("word/document.xml", "<document />")
    upload = UploadFile(file=BytesIO(buffer.getvalue()), filename="record.docx")

    with pytest.raises(ValidationException, match="Geçersiz Office belgesi"):
        await uploads.read_upload(upload)
