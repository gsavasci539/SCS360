import pytest
from fastapi import Request
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.rate_limit import get_client_ip, settings
from app.main import app


def request_from(peer, headers=()):
    return Request({
        "type": "http",
        "client": (peer, 50000) if peer is not None else None,
        "headers": [(name.encode("ascii"), value.encode("ascii")) for name, value in headers],
    })


@pytest.mark.parametrize("trusted", ["", "192.0.2.10"])
def test_untrusted_peer_uses_its_connection_address(trusted, monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", trusted)
    request = request_from("::ffff:127.0.0.1", [
        ("x-forwarded-for", "203.0.113.2"),
        ("x-real-ip", "203.0.113.3"),
        ("forwarded", "for=203.0.113.4"),
    ])
    assert get_client_ip(request) == "127.0.0.1"


@pytest.mark.parametrize(("forwarded", "expected"), [
    ([], "192.0.2.10"),
    ([" 2001:DB8:0::21 "], "2001:db8::21"),
    (["::ffff:203.0.113.5"], "203.0.113.5"),
    (["203.0.113.5", "203.0.113.5"], "192.0.2.10"),
    (["203.0.113.5, 203.0.113.6"], "192.0.2.10"),
    (["203.0.113.5:3301"], "192.0.2.10"),
    (["[2001:db8::21]"], "192.0.2.10"),
    (["fe80::42%eth0"], "192.0.2.10"),
    (["0.0.0.0"], "192.0.2.10"),
    (["ff02::1"], "192.0.2.10"),
])
def test_trusted_peer_requires_one_valid_address(forwarded, expected, monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "192.0.2.10")
    headers = [("x-forwarded-for", value) for value in forwarded]
    headers.append(("x-real-ip", "203.0.113.9"))
    assert get_client_ip(request_from("::ffff:192.0.2.10", headers)) == expected


def test_missing_peer_uses_one_budget():
    assert get_client_ip(request_from(None, [("x-forwarded-for", "203.0.113.2")])) == "unknown"


@pytest.mark.parametrize("invalid", ["*", "0.0.0.0", "192.0.2.0/24", "proxy", "192.0.2.1,,192.0.2.2"])
def test_proxy_config_rejects_wildcard_ranges_and_non_addresses(invalid):
    with pytest.raises(ValidationError, match="TRUSTED_PROXY_IPS"):
        Settings.model_validate({"TRUSTED_PROXY_IPS": invalid})


def test_proxy_config_canonicalizes_and_deduplicates():
    config = Settings.model_validate({"TRUSTED_PROXY_IPS": "192.0.2.10, ::ffff:192.0.2.10, 2001:DB8::2"})
    assert config.trusted_proxy_ips == {"192.0.2.10", "2001:db8::2"}


@pytest.mark.parametrize(("peer", "headers", "expected_scheme"), [
    ("192.0.2.10", [("X-Forwarded-Proto", "https")], "https"),
    ("192.0.2.11", [("X-Forwarded-Proto", "https")], "http"),
    ("192.0.2.10", [("X-Forwarded-Proto", "https"), ("X-Forwarded-Proto", "http")], "http"),
])
async def test_api_redirect_uses_https_scheme_only_from_trusted_proxy(peer, headers, expected_scheme, monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "192.0.2.10")
    async with AsyncClient(transport=ASGITransport(app=app, client=(peer, 12345)), base_url="http://test") as client:
        redirect = await client.get("/api/auth/me/", headers=headers)
    assert redirect.status_code == 307
    assert redirect.headers["location"] == f"{expected_scheme}://test/api/auth/me"
