from starlette.requests import HTTPConnection

from app.core.config import get_settings, normalize_ip_address


settings = get_settings()


def get_peer_ip(request: HTTPConnection) -> str | None:
    return normalize_ip_address(request.client.host) if request.client else None


def trusted_proxy_header(request: HTTPConnection, peer: str | None, name: str) -> str | None:
    if peer not in settings.trusted_proxy_ips:
        return None
    values = request.headers.getlist(name)
    return values[0] if len(values) == 1 else None
