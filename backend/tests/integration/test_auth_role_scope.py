import asyncio
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from test_material_files import materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from app.application.services.auth_service import AuthService
from app.core.exceptions import UnauthorizedException
from app.core.rate_limit import settings as limiter_settings
from app.core.security import create_access_token, hash_password, hash_token, verify_access_token
from app.core.web_session import ACCESS_COOKIE, CSRF_HEADER, REFRESH_COOKIE, settings as web_session_settings
from app.infrastructure.models.models import Branch, PasswordResetToken, Permission, RefreshToken, Role, User, UserBranch, UserRole
from app.main import app


async def test_web_cookie_and_native_bearer_sessions_keep_the_same_school_scope(materials_client, monkeypatch):
    _, sessions, data = materials_client
    origin = "https://test"
    proxy = "192.0.2.10"
    monkeypatch.setattr(limiter_settings, "TRUSTED_PROXY_IPS", proxy)
    monkeypatch.setattr(web_session_settings, "CORS_ORIGINS", origin)
    monkeypatch.setattr(web_session_settings, "APP_ENV", "staging")
    login_data = {"email": "teacher@auth.example.com", "password": "CrossClient-Test-2026!"}
    async with sessions() as db:
        teacher = await db.get(User, data["teacher"].id)
        teacher.email = login_data["email"]
        teacher.password_hash = hash_password(login_data["password"])
        db.add(UserBranch(user_id=teacher.id, branch_id=data["branch"].id))
        await db.commit()

    origin_header = {"Origin": origin}
    client_options = {
        "base_url": origin,
        "headers": {"X-Forwarded-For": "198.51.100.24"},
    }
    async with (
        AsyncClient(transport=ASGITransport(app=app, client=(proxy, 12345)), **client_options) as web,
        AsyncClient(transport=ASGITransport(app=app, client=(proxy, 12346)), **client_options) as mobile,
    ):
        browser_login = await web.post("/api/auth/web/login", headers=origin_header, json=login_data)
        assert browser_login.status_code == 200
        browser_session = browser_login.json()["data"]
        assert set(browser_session) == {"user", "csrf_token"}
        for cookie in (ACCESS_COOKIE, REFRESH_COOKIE):
            header = next(value for value in browser_login.headers.get_list("set-cookie") if value.startswith(f"{cookie}="))
            assert "HttpOnly" in header and "Secure" in header

        native_login = await mobile.post("/api/auth/login", json=login_data)
        assert native_login.status_code == 200
        native_session = native_login.json()["data"]
        assert not native_login.headers.get_list("set-cookie")
        native_headers = {"Authorization": f"Bearer {native_session['access_token']}"}

        for channel, headers in ((web, {}), (mobile, native_headers)):
            me = await channel.get("/api/auth/me", headers=headers)
            assert me.status_code == 200
            identity = me.json()["data"]
            assert identity["organization_id"] == str(data["org"].id)
            assert identity["branch_ids"] == [str(data["branch"].id)]
            own = await channel.get(f"/api/students/{data['children'][0].id}", headers=headers)
            assert own.status_code == 200
            foreign = await channel.get(f"/api/students/{data['stranger'].id}", headers=headers)
            assert foreign.status_code in (403, 404)

        profile = {"first_name": "Synthetic", "last_name": "Teacher", "email": login_data["email"]}
        assert (await web.put("/api/auth/me", headers=origin_header, json=profile)).status_code == 403
        browser_headers = {**origin_header, CSRF_HEADER: browser_session["csrf_token"]}
        assert (await web.put("/api/auth/me", headers=browser_headers, json=profile)).status_code == 200
        assert (await mobile.put("/api/auth/me", headers=native_headers, json=profile)).status_code == 200
        refreshed_web = await web.post("/api/auth/web/refresh", headers=browser_headers)
        assert refreshed_web.status_code == 200
        assert set(refreshed_web.json()["data"]) == {"user", "csrf_token"}
        browser_headers[CSRF_HEADER] = refreshed_web.json()["data"]["csrf_token"]
        assert (await web.post("/api/auth/web/logout", headers=browser_headers)).status_code == 200
        assert (await web.get("/api/auth/me")).status_code == 401

        refreshed_mobile = await mobile.post("/api/auth/refresh", json={"refresh_token": native_session["refresh_token"]})
        assert refreshed_mobile.status_code == 200
        rotated = refreshed_mobile.json()["data"]
        rotated_headers = {"Authorization": f"Bearer {rotated['access_token']}"}
        assert (await mobile.get("/api/auth/me", headers=rotated_headers)).status_code == 200
        assert (await mobile.post("/api/auth/logout", headers=rotated_headers)).status_code == 200
        assert (await mobile.get("/api/auth/me", headers=rotated_headers)).status_code == 401
        assert (await mobile.post("/api/auth/refresh", json={"refresh_token": rotated["refresh_token"]})).status_code == 401


@pytest.mark.parametrize("path", ["/api/auth/login", "/api/auth/web/login"])
async def test_login_budget_is_shared_by_direct_and_verified_forwarded_address(path, materials_client, monkeypatch):
    _, sessions, data = materials_client
    origin = "https://test"
    proxy = "192.0.2.10"
    client_ip = "198.51.100.17"
    monkeypatch.setattr(limiter_settings, "TRUSTED_PROXY_IPS", proxy)
    monkeypatch.setattr(web_session_settings, "CORS_ORIGINS", origin)
    headers = {"Origin": origin}
    credentials = {"email": "rate-limit-account@example.com", "password": "Test-Limit-Session-2026!"}
    async with sessions() as db:
        teacher = await db.get(User, data["teacher"].id)
        teacher.email = credentials["email"]
        teacher.password_hash = hash_password(credentials["password"])
        await db.commit()

    rejected = {**credentials, "password": "Incorrect-Test-Password!"}
    async with AsyncClient(transport=ASGITransport(app=app, client=(client_ip, 12345)), base_url=origin) as direct:
        for _ in range(5):
            assert (await direct.post(path, headers=headers, json=rejected)).status_code == 401
        forwarded_headers = {
            **headers,
            "X-Real-IP": "203.0.113.23",
            "Forwarded": "for=203.0.113.24",
            "X-Forwarded-For": "203.0.113.25",
        }
        assert (await direct.post(path, headers=forwarded_headers, json=credentials)).status_code == 429

    async with AsyncClient(transport=ASGITransport(app=app, client=(proxy, 12345)), base_url=origin) as edge:
        same_address = {**headers, "X-Forwarded-For": f"::ffff:{client_ip}"}
        assert (await edge.post(path, headers=same_address, json=credentials)).status_code == 429
        other_address = {**headers, "X-Forwarded-For": "198.51.100.18"}
        assert (await edge.post(path, headers=other_address, json=credentials)).status_code == 200


async def test_logout_revokes_only_its_session_family_and_legacy_tokens_keep_expiry(materials_client, monkeypatch):
    native, sessions, data = materials_client
    actor = data["teacher"]
    credentials = {"email": "session-family@example.com", "password": "Session-Family-Test-2026!"}
    async with sessions() as db:
        teacher = await db.get(User, actor.id)
        teacher.email = credentials["email"]
        teacher.password_hash = hash_password(credentials["password"])
        await db.commit()

    origin = "https://test"
    monkeypatch.setattr(web_session_settings, "CORS_ORIGINS", origin)
    monkeypatch.setattr(web_session_settings, "APP_ENV", "staging")
    origin_headers = {"Origin": origin}
    async with AsyncClient(transport=ASGITransport(app=app), base_url=origin) as web:
        native_login = await native.post("/api/auth/login", json=credentials)
        browser_login = await web.post("/api/auth/web/login", headers=origin_headers, json=credentials)
        assert native_login.status_code == browser_login.status_code == 200
        initial = native_login.json()["data"]
        original_access = {"Authorization": f"Bearer {initial['access_token']}"}
        original_refresh = {"refresh_token": initial["refresh_token"]}

        rotated = await native.post("/api/auth/refresh", json=original_refresh)
        assert rotated.status_code == 200
        replacement = rotated.json()["data"]
        rotated_access = {"Authorization": f"Bearer {replacement['access_token']}"}
        for headers in (original_access, rotated_access):
            assert (await native.get("/api/auth/me", headers=headers)).status_code == 200

        # A client that still holds the prior refresh token may close the rotated family.
        closed = await native.post("/api/auth/logout", headers=rotated_access, json=original_refresh)
        assert closed.status_code == 200
        for headers in (original_access, rotated_access):
            assert (await native.get("/api/auth/me", headers=headers)).status_code == 401
        assert (await native.post("/api/auth/refresh", json={"refresh_token": replacement["refresh_token"]})).status_code == 401

        assert (await web.get("/api/auth/me")).status_code == 200
        browser_access = web.cookies[ACCESS_COOKIE]
        browser_headers = {**origin_headers, CSRF_HEADER: browser_login.json()["data"]["csrf_token"]}
        assert (await web.post("/api/auth/web/logout", headers=browser_headers)).status_code == 200
        assert ACCESS_COOKIE not in web.cookies and REFRESH_COOKIE not in web.cookies
        closed_web = await web.get("/api/auth/me", headers={"Cookie": f"{ACCESS_COOKIE}={browser_access}"})
        assert closed_web.status_code == 401

    legacy = {"Authorization": f"Bearer {create_access_token(actor.id)}"}
    assert (await native.get("/api/auth/me", headers=legacy)).status_code == 200


async def test_native_bodyless_logout_revokes_only_the_authenticated_session(materials_client):
    client, sessions, data = materials_client
    actor = data["teacher"]
    credentials = {"email": "native-logout@example.com", "password": "Native-Logout-Test-2026!"}
    async with sessions() as db:
        teacher = await db.get(User, actor.id)
        teacher.email = credentials["email"]
        teacher.password_hash = hash_password(credentials["password"])
        await db.commit()

    first = await client.post("/api/auth/login", json=credentials)
    second = await client.post("/api/auth/login", json=credentials)
    assert first.status_code == second.status_code == 200
    session = first.json()["data"]
    original_auth = {"Authorization": f"Bearer {session['access_token']}"}
    separate_auth = {"Authorization": f"Bearer {second.json()['data']['access_token']}"}
    assert (await client.post("/api/auth/logout", headers=original_auth)).status_code == 200
    assert (await client.get("/api/auth/me", headers=original_auth)).status_code == 401
    assert (await client.post("/api/auth/refresh", json={"refresh_token": session["refresh_token"]})).status_code == 401
    assert (await client.get("/api/auth/me", headers=separate_auth)).status_code == 200

    legacy_auth = {"Authorization": f"Bearer {create_access_token(actor.id)}"}
    assert (await client.post("/api/auth/logout", headers=legacy_auth)).status_code == 401
    assert (await client.get("/api/auth/me", headers=separate_auth)).status_code == 200


async def test_login_refresh_and_me_ignore_deleted_roles_and_foreign_branch_links(materials_client):
    client, sessions, data = materials_client
    async with sessions() as db:
        teacher = await db.get(User, data["teacher"].id)
        teacher.email, teacher.password_hash = "teacher@auth.example.com", hash_password("RoleScope-Test-2026!")
        foreign_branch = await db.get(Branch, data["other_branch"].id)
        deleted_branch = Branch(organization_id=data["org"].id, name="Deleted branch", deleted_at=datetime.now(UTC))
        removed = Role(organization_id=data["org"].id, name="Removed role", slug="removed-role", deleted_at=datetime.now(UTC),
            permissions=[Permission(code="settings.write", name="Removed permission", module="settings")])
        foreign = Role(organization_id=foreign_branch.organization_id, name="Foreign role", slug="foreign-role",
            permissions=[Permission(code="security.write", name="Foreign permission", module="security")])
        db.add_all([removed, foreign, deleted_branch])
        await db.flush()
        db.add_all([UserRole(user_id=teacher.id, role_id=row.id) for row in (removed, foreign)])
        db.add_all([UserBranch(user_id=teacher.id, branch_id=row.id) for row in (data["branch"], foreign_branch, deleted_branch)])
        await db.commit()
    response = await client.post("/api/auth/login", json={"email": "teacher@auth.example.com", "password": "RoleScope-Test-2026!"})
    assert response.status_code == 200, response.text
    session = response.json()["data"]
    assert {row["slug"] for row in session["user"]["roles"]} == {"teacher"}
    assert session["user"]["branch_ids"] == [str(data["branch"].id)]
    assert {"settings.write", "security.write"}.isdisjoint(session["user"]["permissions"])
    claims = verify_access_token(session["access_token"])
    assert {"settings.write", "security.write"}.isdisjoint(claims["permissions"])
    headers = {"Authorization": "Bearer " + session["access_token"]}
    me = await client.get("/api/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["data"]["roles"] == session["user"]["roles"]
    assert me.json()["data"]["branch_ids"] == session["user"]["branch_ids"]
    assert (await client.get("/api/hardware/devices", headers=headers)).status_code == 403
    refreshed = await client.post("/api/auth/refresh", json={"refresh_token": session["refresh_token"]})
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["data"]["user"]["branch_ids"] == session["user"]["branch_ids"]
    assert refreshed.json()["data"]["user"]["permissions"] == session["user"]["permissions"]
    assert {"settings.write", "security.write"}.isdisjoint(verify_access_token(refreshed.json()["data"]["access_token"])["permissions"])
    async with sessions() as db:
        teacher = (await db.execute(select(User).where(User.id == data["teacher"].id))).scalar_one()
        assert teacher.email == "teacher@auth.example.com"


async def test_own_profile_and_password_save_without_changing_scope(materials_client):
    from app.core.security import create_access_token, verify_password

    client, sessions, data = materials_client
    actor = data["teacher"]
    old_password, new_password = "temporary current", "temporary new"
    old_reset, new_reset, refresh = (str(uuid4()) for _ in range(3))
    canonical_email = "profile@auth.example.com"
    expires_at = datetime.now(UTC) + timedelta(hours=1)
    async with sessions() as db:
        user = await db.get(User, actor.id)
        user.password_hash = hash_password(old_password)
        db.add(UserBranch(user_id=actor.id, branch_id=data["branch"].id))
        db.add(PasswordResetToken(user_id=actor.id, token_hash=hash_token(old_reset), expires_at=expires_at))
        db.add(RefreshToken(user_id=actor.id, token_hash=hash_token(refresh), family_id=uuid4(), expires_at=expires_at))
        await db.commit()

    headers = {"Authorization": "Bearer " + create_access_token(actor.id)}
    before = (await client.get("/api/auth/me", headers=headers)).json()["data"]
    profile = {"first_name": " Sample ", "last_name": " Person ", "email": canonical_email.upper(), "phone": " "}
    assert (await client.put("/api/auth/me", headers=headers, json={**profile, "organization_id": str(uuid4())})).status_code == 422
    assert (await client.put("/api/auth/me", headers=headers, json=profile)).status_code == 422
    saved = await client.put("/api/auth/me", headers=headers, json={**profile, "current_password": old_password})
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"] == {"id": str(actor.id), "email": canonical_email}
    current = (await client.get("/api/auth/me", headers=headers)).json()["data"]
    assert (current["first_name"], current["last_name"], current["email"], current["phone"]) == ("Sample", "Person", canonical_email, None)
    for key in ("id", "organization_id", "branch_ids", "roles", "permissions"):
        assert current[key] == before[key]
    assert (await client.post("/api/auth/reset-password", json={"token": old_reset, "new_password": new_password})).status_code == 422

    async with sessions() as db:
        db.add(PasswordResetToken(user_id=actor.id, token_hash=hash_token(new_reset), expires_at=expires_at))
        await db.commit()
    assert (await client.post("/api/auth/change-password", headers=headers, json={
        "current_password": "incorrect", "new_password": new_password,
    })).status_code == 422
    changed = await client.post("/api/auth/change-password", headers=headers, json={
        "current_password": old_password, "new_password": new_password,
    })
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"] == {"id": str(actor.id)}
    assert (await client.post("/api/auth/reset-password", json={"token": new_reset, "new_password": old_password})).status_code == 422
    assert (await client.post("/api/auth/refresh", json={"refresh_token": refresh})).status_code == 401
    async with sessions() as db:
        user = await db.get(User, actor.id)
        assert verify_password(new_password, user.password_hash)
        assert not verify_password(old_password, user.password_hash)


async def test_parallel_refresh_does_not_fork_a_token_family(portal_db):
    sessions, data = portal_db
    secret, family = str(uuid4()), uuid4()
    async with sessions() as db:
        db.add(RefreshToken(user_id=data["teacher"].id, token_hash=hash_token(secret), family_id=family,
            expires_at=datetime.now(UTC) + timedelta(hours=1)))
        await db.commit()
    async def refresh():
        async with sessions() as db:
            try:
                result = await AuthService(db).refresh(secret, None, None)
                await db.commit()
                return result
            except UnauthorizedException:
                return None
    results = await asyncio.gather(refresh(), refresh())
    assert sum(row is not None for row in results) == 1
    async with sessions() as db:
        rows = (await db.execute(select(RefreshToken).where(RefreshToken.family_id == family))).scalars().all()
        assert len(rows) == 2
        assert all(row.revoked_at is not None for row in rows)


async def test_only_stale_branch_links_do_not_expand_access_to_the_whole_organization(materials_client):
    from app.core.security import create_access_token
    client, sessions, data = materials_client
    async with sessions() as db:
        db.add(UserBranch(user_id=data["teacher"].id, branch_id=data["other_branch"].id))
        await db.commit()
    headers = {"Authorization": "Bearer " + create_access_token(data["teacher"].id)}
    response = await client.get("/api/students", headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["items"] == []
    assert (await client.get(f'/api/students/{data["children"][0].id}', headers=headers)).status_code == 404
