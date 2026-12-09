import logging
import re
import time
import traceback
import uuid

import structlog
from fastapi import Request, Response
from fastapi.encoders import jsonable_encoder
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.core.proxy import get_peer_ip, trusted_proxy_header
from app.core.responses import error_response
from app.core.web_session import ACCESS_COOKIE, require_csrf

settings = get_settings()
_TCKN_PATTERN = re.compile(r"(?<!\d)(?:\d[\s.-]?){10}\d(?!\d)")
_API_CONTENT_SECURITY_POLICY = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'"


def redact_tckn(value):
    if isinstance(value, str):
        return _TCKN_PATTERN.sub("[gizlendi]", value)
    if isinstance(value, dict):
        return {redact_tckn(key): redact_tckn(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_tckn(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_tckn(item) for item in value)
    return value


def _log_route(request: Request) -> str:
    # A path can contain identifiers or other user-supplied values. Keep the
    # registered route pattern so logs can identify the operation safely.
    return getattr(request.scope.get("route"), "path", None) or "[unmatched]"


class _ASGIExceptionLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # Starlette re-raises request exceptions after returning the safe 500.
        # Uvicorn's second log must not serialize request or database details.
        if record.msg == "Exception in ASGI application\n":
            record.msg = "ASGI request failed; see application diagnostics"
            record.args = ()
            record.exc_info = None
            record.exc_text = None
            record.stack_info = None
        return True


_asgi_exception_log_filter = _ASGIExceptionLogFilter()


def setup_logging() -> None:
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )
    logging.basicConfig(format="%(message)s", level=logging.INFO)
    logging.getLogger("uvicorn.error").addFilter(_asgi_exception_log_filter)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id
        start = time.time()
        response = await call_next(request)
        duration = round((time.time() - start) * 1000, 2)
        logger = structlog.get_logger()
        logger.info(
            "request_completed",
            request_id=request_id,
            method=request.method,
            path=_log_route(request),
            status=response.status_code,
            duration_ms=duration,
        )
        response.headers["X-Request-ID"] = request_id
        return response


class TrustedProxySchemeMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        proto = trusted_proxy_header(request, get_peer_ip(request), "x-forwarded-proto")
        if proto in ("http", "https"):
            request.scope["scheme"] = proto
        return await call_next(request)


def _apply_security_headers(request: Request, response: Response) -> Response:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith("/api/"):
        response.headers["Content-Security-Policy"] = _API_CONTENT_SECURITY_POLICY
        cache_control = response.headers.get("Cache-Control", "")
        directives = {part.split("=", 1)[0].strip().casefold() for part in cache_control.split(",")}
        if "no-store" not in directives:
            response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


def _apply_allowed_origin(request: Request, response: Response) -> None:
    origin = request.headers.get("origin")
    if origin and origin in settings.cors_origins_list:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers.add_vary_header("Origin")


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Apply response protections centrally, including API errors and preflights."""

    async def dispatch(self, request: Request, call_next) -> Response:
        if (
            request.cookies.get(ACCESS_COOKIE)
            and request.method.upper() not in {"GET", "HEAD", "OPTIONS"}
            and request.url.path != "/api/auth/web/login"
        ):
            try:
                require_csrf(request)
            except AppException as exc:
                from fastapi.responses import JSONResponse

                response = JSONResponse(status_code=exc.status_code, content=error_response(exc.message, exc.errors))
                _apply_allowed_origin(request, response)
                return _apply_security_headers(request, response)
        return _apply_security_headers(request, await call_next(request))


async def app_exception_handler(request: Request, exc: AppException) -> Response:
    from fastapi.responses import JSONResponse

    return JSONResponse(
        status_code=exc.status_code,
        content={**error_response(redact_tckn(exc.message), redact_tckn(exc.errors)), "request_id": getattr(request.state, "request_id", None)},
        headers={"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None,
    )


async def http_exception_handler(request: Request, exc) -> Response:
    from fastapi.responses import JSONResponse
    message = redact_tckn(exc.detail) if isinstance(exc.detail, str) else "İstek tamamlanamadı"
    # Framework/custom HTTPException details may be structured provider or
    # validation payloads. Never serialize those objects back to the caller.
    safe_detail = message if isinstance(exc.detail, str) else "İstek tamamlanamadı"
    return JSONResponse(status_code=exc.status_code, headers=exc.headers,
        content=jsonable_encoder({**error_response(message), "detail": safe_detail,
            "request_id": getattr(request.state, "request_id", None)}))


async def request_validation_handler(request: Request, exc) -> Response:
    from fastapi.responses import JSONResponse
    errors = []
    for error in exc.errors():
        location = list(error["loc"])
        if error["type"] == "extra_forbidden":
            location = location[:-1]
        errors.append({"loc": redact_tckn(location), "msg": redact_tckn(error["msg"]), "type": error["type"]})
    return JSONResponse(status_code=422, content={
        **error_response("Gönderilen bilgileri kontrol edin", errors), "detail": errors,
        "request_id": getattr(request.state, "request_id", None),
    })


async def generic_exception_handler(request: Request, exc: Exception) -> Response:
    from fastapi.responses import JSONResponse
    from sqlalchemy.exc import MultipleResultsFound

    logger = structlog.get_logger()
    request_id = getattr(request.state, "request_id", None)
    if isinstance(exc, MultipleResultsFound):
        logger.warning("ambiguous_database_record", path=_log_route(request), request_id=request_id)
        return JSONResponse(status_code=409, content={
            **error_response("Birden fazla eski kayıt aynı kimlikle eşleşiyor; veri eşleştirmesi gerekli"), "request_id": request_id,
        }, headers={"X-Request-ID": request_id} if request_id else None)
    # Never log exception text, locals, SQL parameters, or provider payloads.
    # Basename/function/line frames give operators a safe path to the failing
    # code while keeping identity and credential data out of production logs.
    frames = traceback.extract_tb(exc.__traceback__)[-10:] if exc.__traceback__ else []
    safe_frames = [
        {
            "file": frame.filename.replace("\\", "/").rsplit("/", 1)[-1][:120],
            "line": frame.lineno,
            "function": frame.name[:100],
        }
        for frame in frames
    ]
    logger.error("unhandled_exception", error_type=type(exc).__name__, exception_frames=safe_frames,
        path=_log_route(request), request_id=request_id)
    response = JSONResponse(status_code=500, content={
        **error_response("Beklenmeyen bir hata oluştu"), "request_id": request_id,
    }, headers={"X-Request-ID": request_id} if request_id else None)
    # The server error handler runs outside the regular response middleware.
    _apply_allowed_origin(request, response)
    return _apply_security_headers(request, response)
