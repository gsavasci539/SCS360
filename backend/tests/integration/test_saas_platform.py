import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from test_material_files import materials_client, headers  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from app.infrastructure.models.models import Organization, User


@pytest.fixture
async def platform_client(materials_client):
    client, sessions, data = materials_client
    async with sessions() as db:
        root = User(email="platform@test.invalid", password_hash="unused", first_name="Platform", last_name="Owner", is_super_admin=True)
        db.add(root); await db.commit()
    return client, sessions, {**data, "root": root}


async def plan_and_tenant(client, data, **limits):
    plan = await client.post("/api/platform/plans", headers=headers(data["root"]), json={
        "code": "PKG" + uuid4().hex[:8], "name": "Acceptance package", "branch_limit": 1,
        "student_limit": 1, "user_limit": 2, "price": "100.00", **limits})
    assert plan.status_code == 200, plan.text
    body = {"name": "New school", "owner_email": "new-owner@example.com", "owner_password": "AcceptancePass1!",
        "owner_first_name": "School", "owner_last_name": "Owner", "plan_id": plan.json()["data"]["id"], "request_id": str(uuid4())}
    created = await client.post("/api/platform/tenants", headers=headers(data["root"]), json=body)
    assert created.status_code == 200, created.text
    return plan.json()["data"], created.json()["data"], body


async def test_only_platform_can_provision_and_retries_do_not_duplicate_school_or_owner(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    denied = await client.get("/api/platform/plans", headers=headers(data["teacher"]))
    assert denied.status_code == 403, denied.text
    retries = await asyncio.gather(*[client.post("/api/platform/tenants", headers=headers(data["root"]), json=body) for _ in range(2)])
    assert all(row.status_code == 200 and row.json()["data"] == tenant for row in retries), [row.text for row in retries]
    assert (await client.post("/api/platform/tenants", headers=headers(data["root"]), json={**body, "name": "Changed"})).status_code == 409
    async with sessions() as db:
        owner = (await db.execute(select(User).where(User.email == body["owner_email"])) ).scalar_one()
        assert owner.organization_id == UUID(tenant["organization_id"]) and owner.is_super_admin is False
        assert (await db.execute(select(func.count(Organization.id)).where(Organization.name == "New school"))).scalar() == 1
    assert (await client.post("/api/platform/plans", headers=headers(owner), json={"name": "Forged"})).status_code == 403
    login = await client.post("/api/auth/login", json={"email": body["owner_email"], "password": body["owner_password"]})
    assert login.status_code == 200 and login.json()["data"]["user"]["organization_access"]["status"] == "ACTIVE", login.text


async def test_unverified_owner_web_login_starts_email_verification(platform_client, monkeypatch):
    from app.core.middleware import settings as middleware_settings
    from app.core.web_session import settings as web_session_settings
    from app.infrastructure.notifications.base import ProviderResult
    from app.infrastructure.notifications.email_provider import SmtpEmailProvider

    client, _, data = platform_client
    _, _, body = await plan_and_tenant(client, data)
    delivered = []

    async def fake_send(self, recipient, subject, message):
        delivered.append((recipient, subject, message))
        return ProviderResult(success=True, message="isolated provider accepted")

    monkeypatch.setattr(SmtpEmailProvider, "send_security_code", fake_send)
    monkeypatch.setattr(web_session_settings, "CORS_ORIGINS", "http://test")
    monkeypatch.setattr(middleware_settings, "CORS_ORIGINS", "http://test")
    login = await client.post("/api/auth/web/login", headers={"Origin": "http://test"}, json={
        "email": body["owner_email"], "password": body["owner_password"],
    })

    assert login.status_code == 200, login.text
    response_data = login.json()["data"]
    assert response_data["email_verification_required"] is True
    assert response_data["code_sent"] is True
    assert "access_token" not in response_data and "refresh_token" not in response_data
    assert not any(value.startswith("scs360_access=") or value.startswith("scs360_refresh=")
                   for value in login.headers.get_list("set-cookie"))
    assert delivered and delivered[0][0] == body["owner_email"]


async def test_platform_tenant_delete_requires_exact_name_and_revokes_access(platform_client):
    from app.domain.entities.saas import OrganizationSubscription
    from app.infrastructure.models.models import RefreshToken, UserStatus

    client, sessions, data = platform_client
    _, tenant, body = await plan_and_tenant(client, data)
    async with sessions() as db:
        owner = await db.scalar(select(User).where(User.email == body["owner_email"]))
        db.add(RefreshToken(user_id=owner.id, token_hash="isolated-refresh-token-hash",
            expires_at=datetime.now(UTC) + timedelta(days=1)))
        await db.commit()

    endpoint = f"/api/platform/tenants/{tenant['organization_id']}"
    root_headers = headers(data["root"])
    wrong_name = await client.request("DELETE", endpoint, headers=root_headers,
        json={"confirmation_name": "Different name", "confirm": True})
    assert wrong_name.status_code == 422, wrong_name.text

    deleted = await client.request("DELETE", endpoint, headers=root_headers,
        json={"confirmation_name": body["name"], "confirm": True})
    assert deleted.status_code == 200, deleted.text
    result = deleted.json()["data"]
    assert result["organization_id"] == tenant["organization_id"]
    assert result["status"] == "DELETED" and result["school_records_retained"] is True
    assert (await client.get("/api/platform/tenants", headers=root_headers,
        params={"record_id": tenant["organization_id"], "limit": 1})).json()["data"] == []
    async with sessions() as db:
        organization = await db.get(Organization, UUID(tenant["organization_id"]))
        owner = await db.scalar(select(User).where(User.email == body["owner_email"]))
        membership = await db.get(OrganizationSubscription, UUID(tenant["organization_id"]))
        session = await db.scalar(select(RefreshToken).where(RefreshToken.user_id == owner.id))
        assert organization.deleted_at is not None and organization.is_active is False
        assert owner.status == UserStatus.PASSIVE
        assert membership.admin_status == "SUSPENDED"
        assert session.revoked_at is not None


async def test_platform_summary_and_billing_delegate_are_tenant_scoped(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    root = headers(data["root"]); org = tenant["organization_id"]
    response = await client.get("/api/platform/summary", headers=root)
    assert response.status_code == 200 and response.json()["data"]["active_memberships"] == 1, response.text
    users = await client.get(f"/api/platform/tenants/{org}/users", headers=root)
    assert users.status_code == 200 and [row["email"] for row in users.json()["data"]] == [body["owner_email"]], users.text
    async with sessions() as db:
        member_owner = (await db.execute(select(User).where(User.email == body["owner_email"]))).scalar_one()
        delegate = User(organization_id=UUID(org), email="billing@example.com", password_hash="unused", first_name="Billing", last_name="Delegate", roles=[], branches=[])
        db.add(delegate); await db.commit()
    now = datetime.now(UTC)
    request = {"plan_id": plan["id"], "period_start": now.isoformat(), "period_end": (now + timedelta(days=30)).isoformat()}
    invalid = await client.put(f"/api/platform/tenants/{org}/subscription", headers=root, json={**request, "owner_user_id": str(data["teacher"].id)})
    assert invalid.status_code == 422, invalid.text
    valid = await client.put(f"/api/platform/tenants/{org}/subscription", headers=root, json={**request, "owner_user_id": str(delegate.id)})
    assert valid.status_code == 200, valid.text
    assert valid.json()["data"]["owner_user_id"] == str(delegate.id)
    assert valid.json()["data"]["plan_id"] == plan["id"]
    lookup = {"record_id": org, "limit": 1}
    listing = await client.get("/api/platform/tenants", headers=root, params=lookup)
    assert listing.status_code == 200, listing.text
    [saved] = listing.json()["data"]
    assert (saved["id"], saved["owner_user_id"], saved["admin_status"]) == (org, str(delegate.id), "ACTIVE")
    assert saved["period_end"] == request["period_end"]
    assert (await client.get("/api/platform/tenants", headers=root, params={**lookup, "record_id": str(uuid4())})).json()["data"] == []
    auth = headers(delegate)
    assert (await client.get("/api/subscription/access", headers=auth)).json()["data"]["can_manage"] is True
    assert (await client.get("/api/subscription/plans", headers=auth)).status_code == 200
    assert (await client.get("/api/platform/summary", headers=auth)).status_code == 403
    assert (await client.get("/api/platform/tenants", headers=auth, params=lookup)).status_code == 403
    assert (await client.get(f"/api/platform/tenants/{org}/users", headers=headers(member_owner))).status_code == 403


async def test_package_quotas_are_atomic_for_branch_student_and_login_accounts(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    async with sessions() as db:
        owner = (await db.execute(select(User).where(User.email == body["owner_email"]))).scalar_one()
    auth = headers(owner); org = tenant["organization_id"]
    branches = await asyncio.gather(*[client.post("/api/branches", headers=auth, json={"organization_id": org, "name": f"Branch {i}"}) for i in range(2)])
    assert sorted(row.status_code for row in branches) == [200, 409], [row.text for row in branches]
    branch = next(row.json()["data"]["id"] for row in branches if row.status_code == 200)
    students = await asyncio.gather(*[client.post("/api/students", headers=auth, json={"organization_id": org, "branch_id": branch,
        "first_name": f"Child{i}", "last_name": "Quota"}) for i in range(2)])
    assert sorted(row.status_code for row in students) == [200, 409], [row.text for row in students]
    accounts = await asyncio.gather(*[client.post("/api/users", headers=auth, json={"email": f"quota{i}@test.invalid", "password": "AcceptancePass1!",
        "first_name": "Account", "last_name": str(i)}) for i in range(2)])
    assert sorted(row.status_code for row in accounts) == [200, 409], [row.text for row in accounts]


async def test_owner_account_crud_loads_roles_and_cannot_modify_the_platform_identity(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    async with sessions() as db:
        owner = (await db.execute(select(User).where(User.email == body["owner_email"]))).scalar_one()
        # Existing installations may keep a platform administrator in a school organization.
        root = await db.get(User, data["root"].id); root.organization_id = owner.organization_id; await db.commit()
    auth = headers(owner)
    created = await client.post("/api/users", headers=auth, json={"email": "staff@example.com", "password": "AcceptancePass1!", "first_name": "Staff", "last_name": "Account"})
    assert created.status_code == 200, created.text
    identifier = created.json()["data"]["id"]
    detail = await client.get(f"/api/users/{identifier}", headers=auth)
    assert detail.status_code == 200 and detail.json()["data"]["roles"] == [], detail.text
    changed = await client.put(f"/api/users/{identifier}", headers=auth, json={"first_name": "Updated", "status": "PASSIVE"})
    assert changed.status_code == 200 and changed.json()["data"]["first_name"] == "Updated", changed.text
    invalid = await client.put(f"/api/users/{identifier}", headers=auth, json={"status": "INVALID"})
    assert invalid.status_code == 422, invalid.text
    denied = await client.put(f'/api/users/{data["root"].id}', headers=auth, json={"password": "ForgedPlatformPassword1!"})
    assert denied.status_code in {403, 404}, denied.text
    assert (await client.delete(f'/api/users/{data["root"].id}', headers=auth)).status_code in {403, 404}
    scoped_root = {**headers(data["root"]), "X-SCS360-Organization-Id": str(owner.organization_id)}
    # A school workspace cannot edit platform identities, including its operator.
    assert (await client.put(f'/api/users/{data["root"].id}', headers=scoped_root, json={"status": "PASSIVE"})).status_code == 403
    async with sessions() as db:
        assert (await db.get(User, data["root"].id)).status.value == "ACTIVE"


@pytest.mark.parametrize("change", ["password", "email", "status", "delete"])
async def test_admin_account_changes_invalidate_web_and_native_tokens(platform_client, monkeypatch, change):
    from httpx import ASGITransport, AsyncClient

    from app.core.security import hash_token
    from app.core.web_session import CSRF_HEADER, REFRESH_COOKIE, settings as web_session_settings
    from app.infrastructure.models.models import PasswordResetToken, RefreshToken
    from app.main import app

    native, sessions, data = platform_client
    _, _, school = await plan_and_tenant(native, data)
    async with sessions() as db:
        owner = await db.scalar(select(User).where(User.email == school["owner_email"]))
    owner_auth = headers(owner)
    credentials = {"email": "session-staff@example.com", "password": "Old-Acceptance-2026!"}
    staff = await native.post("/api/users", headers=owner_auth, json={
        **credentials, "first_name": "Session", "last_name": "Staff",
    })
    assert staff.status_code == 200, staff.text
    user_id = staff.json()["data"]["id"]
    user_url = f"/api/users/{user_id}"
    recovery = str(uuid4())
    async with sessions() as db:
        db.add(PasswordResetToken(user_id=UUID(user_id), token_hash=hash_token(recovery),
            expires_at=datetime.now(UTC) + timedelta(hours=1)))
        await db.commit()

    origin = "https://test"
    monkeypatch.setattr(web_session_settings, "CORS_ORIGINS", origin)
    monkeypatch.setattr(web_session_settings, "APP_ENV", "staging")
    origin_headers = {"Origin": origin}
    async with AsyncClient(transport=ASGITransport(app=app), base_url=origin) as web:
        native_login = await native.post("/api/auth/login", json=credentials)
        web_login = await web.post("/api/auth/web/login", headers=origin_headers, json=credentials)
        assert native_login.status_code == web_login.status_code == 200
        native_session = native_login.json()["data"]
        native_access = {"Authorization": "Bearer " + native_session["access_token"]}
        native_refresh = {"refresh_token": native_session["refresh_token"]}
        web_refresh = {**origin_headers, CSRF_HEADER: web_login.json()["data"]["csrf_token"]}
        session_hashes = {hash_token(native_refresh["refresh_token"]), hash_token(web.cookies[REFRESH_COOKIE])}

        updated_credentials = credentials.copy()
        if change == "password":
            updated_credentials["password"] = "New-Acceptance-2026!"
            changed = await native.put(user_url, headers=owner_auth, json={"password": updated_credentials["password"]})
        elif change == "email":
            updated_credentials["email"] = "updated-session-staff@example.com"
            changed = await native.put(user_url, headers=owner_auth, json={"email": updated_credentials["email"]})
        elif change == "status":
            disabled = await native.put(user_url, headers=owner_auth, json={"status": "PASSIVE"})
            assert disabled.status_code == 200, disabled.text
            assert (await web.get("/api/auth/me")).status_code == 403
            changed = await native.put(user_url, headers=owner_auth, json={"status": "ACTIVE"})
        else:
            changed = await native.delete(user_url, headers=owner_auth)
        assert changed.status_code == 200, changed.text

        async with sessions() as db:
            revoked_at = (await db.scalars(select(RefreshToken.revoked_at).where(
                RefreshToken.token_hash.in_(session_hashes),
            ))).all()
            assert len(revoked_at) == 2
            assert all((timestamp is None) == (change == "email") for timestamp in revoked_at)
            assert await db.scalar(select(PasswordResetToken.used_at).where(
                PasswordResetToken.token_hash == hash_token(recovery),
            )) is not None

        expected_refresh_status = 200 if change == "email" else 401
        assert (await native.get("/api/auth/me", headers=native_access)).status_code == expected_refresh_status
        assert (await web.get("/api/auth/me")).status_code == expected_refresh_status
        assert (await native.post("/api/auth/refresh", json=native_refresh)).status_code == expected_refresh_status
        assert (await web.post("/api/auth/web/refresh", headers=web_refresh)).status_code == expected_refresh_status
        rejected_recovery = await native.post("/api/auth/reset-password",
            json={"token": recovery, "new_password": "Unused-Acceptance-2026!"})
        assert rejected_recovery.status_code == 422, rejected_recovery.text

        expected_login_status = 401 if change == "delete" else 200
        new_native = await native.post("/api/auth/login", json=updated_credentials)
        new_web = await web.post("/api/auth/web/login", headers=origin_headers, json=updated_credentials)
        assert new_native.status_code == new_web.status_code == expected_login_status
        if change != "delete":
            native_access = {"Authorization": "Bearer " + new_native.json()["data"]["access_token"]}
            assert (await native.get("/api/auth/me", headers=native_access)).json()["data"]["id"] == user_id
            assert (await web.get("/api/auth/me")).json()["data"]["id"] == user_id


async def test_expired_or_closed_school_cannot_use_old_token_but_can_open_billing(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    async with sessions() as db:
        owner = (await db.execute(select(User).where(User.email == body["owner_email"]))).scalar_one()
    auth = headers(owner); root = headers(data["root"]); org = tenant["organization_id"]
    now = datetime.now(UTC)
    membership = {"plan_id": plan["id"], "period_start": (now - timedelta(days=40)).isoformat(), "period_end": (now - timedelta(days=11)).isoformat()}
    changed = await client.put(f"/api/platform/tenants/{org}/subscription", headers=root, json=membership)
    assert changed.status_code == 200, changed.text
    denied = await client.get("/api/users", headers=auth)
    assert denied.status_code == 402, denied.text
    access = await client.get("/api/subscription/access", headers=auth)
    assert access.status_code == 200 and access.json()["data"]["access"]["status"] == "PAST_DUE", access.text
    me = await client.get("/api/auth/me", headers=auth)
    assert me.status_code == 200 and me.json()["data"]["organization_access"]["restricted"] is True, me.text
    closed = await client.patch(f"/api/platform/tenants/{org}/status", headers=root, json={"is_active": False})
    assert closed.status_code == 200, closed.text
    membership["period_end"] = (now + timedelta(days=30)).isoformat()
    assert (await client.put(f"/api/platform/tenants/{org}/subscription", headers=root, json=membership)).status_code == 200
    assert (await client.get("/api/subscription/access", headers=auth)).json()["data"]["access"]["status"] == "SUSPENDED"
    assert (await client.patch(f"/api/platform/tenants/{org}/status", headers=root, json={"is_active": True})).status_code == 200
    assert (await client.get("/api/users", headers=auth)).status_code == 200


async def test_import_cannot_bypass_student_capacity_or_create_unmanaged_new_schools(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    async with sessions() as db:
        owner = (await db.execute(select(User).where(User.email == body["owner_email"]))).scalar_one()
    auth = headers(owner)
    created = await client.post("/api/branches", headers=auth, json={"organization_id": tenant["organization_id"], "name": "Import branch"})
    assert created.status_code == 200, created.text
    branch = created.json()["data"]["id"]
    csv = f"first_name,last_name,branch_id\nFirst,Import,{branch}\nSecond,Import,{branch}\n".encode()
    imported = await client.post("/api/import/students", headers=auth, files={"file": ("students.csv", csv, "text/csv")})
    assert imported.status_code == 200, imported.text
    assert imported.json()["data"]["imported"] == 1 and len(imported.json()["data"]["errors"]) == 1
    from app.domain.entities.saas import OrganizationSubscription
    created = await client.post("/api/organizations", headers=headers(data["root"]), json={"name": "Needs package"})
    assert created.status_code == 200, created.text
    async with sessions() as db:
        sub = await db.get(OrganizationSubscription, UUID(created.json()["data"]["id"]))
        assert sub is not None and sub.package_snapshot is None


async def test_catalog_changes_do_not_reprice_existing_membership_and_school_cannot_edit_catalog(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    async with sessions() as db:
        owner = (await db.execute(select(User).where(User.email == body["owner_email"]))).scalar_one()
    values = {key: value for key, value in plan.items() if key != "id"}
    values.update(price="200.00", student_limit=5)
    assert (await client.put(f'/api/platform/plans/{plan["id"]}', headers=headers(owner), json=values)).status_code == 403
    updated = await client.put(f'/api/platform/plans/{plan["id"]}', headers=headers(data["root"]), json=values)
    assert updated.status_code == 200, updated.text
    access = await client.get("/api/subscription/access", headers=headers(owner), params={"organization_id": str(data["org"].id)})
    assert access.status_code == 200 and access.json()["data"]["organization_id"] == tenant["organization_id"], access.text
    snapshot = access.json()["data"]["package"]
    assert snapshot["price"] == "100.00" and snapshot["student_limit"] == 1


async def test_branch_scoped_org_admin_cannot_change_owner_account_access(platform_client):
    from app.infrastructure.models.models import Branch, Role, UserBranch, UserRole

    client, sessions, data = platform_client
    _, tenant, body = await plan_and_tenant(client, data, branch_limit=2, user_limit=3)
    org_id = UUID(tenant["organization_id"])
    async with sessions() as db:
        owner = await db.scalar(select(User).where(User.email == body["owner_email"]))
        org_admin_role = await db.scalar(select(Role).where(Role.organization_id == org_id, Role.slug == "org_admin"))
        owner_role = await db.scalar(select(Role).where(Role.organization_id == org_id, Role.slug == "owner"))
        branch = Branch(name="Main campus", organization_id=org_id)
        other_branch = Branch(name="Second campus", organization_id=org_id)
        admin = User(email="org-admin@test.invalid", password_hash="unused", first_name="School", last_name="Admin", organization_id=org_id)
        staff = User(email="ordinary-staff@test.invalid", password_hash="unused", first_name="School", last_name="Staff", organization_id=org_id)
        db.add_all([branch, other_branch, admin, staff])
        await db.flush()
        db.add_all([
            UserRole(user_id=admin.id, role_id=org_admin_role.id),
            UserBranch(user_id=owner.id, branch_id=branch.id),
            UserBranch(user_id=admin.id, branch_id=branch.id),
            UserBranch(user_id=admin.id, branch_id=other_branch.id),
            UserBranch(user_id=staff.id, branch_id=branch.id),
        ])
        await db.commit()

    auth = headers(admin)
    owner_path = f"/api/users/{owner.id}"
    staff_update = await client.put(f"/api/users/{staff.id}", headers=auth, json={
        "first_name": "Updated Staff", "status": "PASSIVE",
    })
    assert staff_update.status_code == 200, staff_update.text
    assert staff_update.json()["data"]["first_name"] == "Updated Staff"
    assert staff_update.json()["data"]["status"] == "PASSIVE"

    owner_update = await client.put(owner_path, headers=auth, json={
        "first_name": "Updated Owner", "email": owner.email, "status": "ACTIVE", "password": None,
    })
    assert owner_update.status_code == 200, owner_update.text
    assert owner_update.json()["data"]["first_name"] == "Updated Owner"
    for mutation in (
        {"email": "different-owner@test.invalid"},
        {"password": "SyntheticPassword123!"},
        {"status": "PASSIVE"},
    ):
        result = await client.put(owner_path, headers=auth, json=mutation)
        assert result.status_code == 403, result.text
    assert (await client.delete(owner_path, headers=auth)).status_code == 403

    branch_payload = {"branch_ids": [str(other_branch.id)]}
    assert (await client.post(f"{owner_path}/branches", headers=auth, json=branch_payload)).status_code == 403
    assert (await client.put(f"{owner_path}/access", headers=auth, json={
        **branch_payload, "role_ids": [str(owner_role.id)],
    })).status_code == 403

    async with sessions() as db:
        saved = await db.get(User, owner.id)
        assert (saved.email, saved.password_hash, saved.status.value, saved.deleted_at) == (
            owner.email, owner.password_hash, "ACTIVE", None,
        )
        assert list(await db.scalars(select(UserBranch.branch_id).where(UserBranch.user_id == owner.id))) == [branch.id]

    authorized = await client.put(owner_path, headers=headers(owner), json={"email": "authorized-owner@test.invalid"})
    assert authorized.status_code == 200, authorized.text
    root_auth = {**headers(data["root"]), "X-SCS360-Organization-Id": str(org_id)}
    assigned = await client.post(f"{owner_path}/branches", headers=root_auth, json=branch_payload)
    assert assigned.status_code == 200, assigned.text
