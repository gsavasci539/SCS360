from fastapi import Request
from slowapi import Limiter

from app.core.config import get_settings, normalize_ip_address
from app.core.proxy import get_peer_ip, trusted_proxy_header

settings = get_settings()


def get_client_ip(request: Request) -> str:
    peer = get_peer_ip(request)
    # The proxy replaces the header with a single address. Header chains are
    # rejected by the address parser.
    forwarded = trusted_proxy_header(request, peer, "x-forwarded-for")
    client_ip = normalize_ip_address(forwarded) if forwarded is not None else None
    return client_ip or peer or "unknown"


# Routes opt into their own budgets; there is no blanket default limit.
limiter = Limiter(key_func=get_client_ip, storage_uri=settings.RATE_LIMIT_STORAGE_URI, default_limits=[])
