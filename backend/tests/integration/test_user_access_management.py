from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from test_saas_platform import platform_client, plan_and_tenant  # noqa: F401
from test_material_files import materials_client, headers  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from app.infrastructure.models.models import Branch, Permission, Role, User, UserRole, UserBranch


async def test_owner_assigns_roles_and_branches_atomically_without_cross_tenant_access(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data)
    async with sessions() as db:
        owner = (await db.execute(select(User).options(selectinload(User.branches))
            .where(User.email == body["owner_email"]))).scalar_one()
    auth = headers(owner)
    branch = await client.post("/api/branches", headers=auth, json={"organization_id": tenant["organization_id"], "name": "Owner Branch"})
    assert branch.status_code == 200, branch.text
    options = await client.get("/api/users/options", headers=auth)
    assert options.status_code == 200, options.text
    choices = options.json()["data"]
    assert [row["id"] for row in choices["organizations"]] == [tenant["organization_id"]]
    assert [row["id"] for row in choices["branches"]] == [branch.json()["data"]["id"]]
    assert (await client.get("/api/users/options", headers=auth, params={"organization_id": str(data["org"].id)})).status_code == 403
    created = await client.post("/api/users", headers=auth, json={"email": "new-staff@example.com", "password": "AcceptancePass1!", "first_name": "New", "last_name": "Staff"})
    assert created.status_code == 200, created.text
    identifier = created.json()["data"]["id"]; role = choices["roles"][0]["id"]; branch_id = choices["branches"][0]["id"]
    rejected = await client.put(f"/api/users/{identifier}/access", headers=auth, json={"role_ids": [role], "branch_ids": [str(data["other_branch"].id)]})
    assert rejected.status_code in {403, 404}, rejected.text
    async with sessions() as db:
        assert (await db.execute(select(UserRole).where(UserRole.user_id == UUID(identifier)))).scalars().all() == []
    accepted = await client.put(f"/api/users/{identifier}/access", headers=auth, json={"role_ids": [role, role], "branch_ids": [branch_id, branch_id]})
    assert accepted.status_code == 200, accepted.text
    assert (await client.put(f"/api/users/{identifier}/access", headers=auth, json={"role_ids": [role], "branch_ids": [branch_id]})).status_code == 200
    async with sessions() as db:
        assert len((await db.execute(select(UserRole).where(UserRole.user_id == UUID(identifier)))).scalars().all()) == 1
        assert len((await db.execute(select(UserBranch).where(UserBranch.user_id == UUID(identifier)))).scalars().all()) == 1
    assert (await client.post(f"/api/users/{identifier}/roles", headers=auth, json={"role_ids": ["invalid"]})).status_code == 422
    login = await client.post("/api/auth/login", json={"email": "new-staff@example.com", "password": "AcceptancePass1!"})
    assert login.status_code == 200 and login.json()["data"]["user"]["branch_ids"] == [branch_id], login.text


async def test_owner_with_one_assigned_branch_can_open_every_branch_in_own_institution(platform_client):
    client, sessions, data = platform_client
    plan, tenant, body = await plan_and_tenant(client, data, branch_limit=3)
    async with sessions() as db:
        owner = (await db.execute(select(User).where(User.email == body["owner_email"]))).scalar_one()
    auth = headers(owner); org_id = tenant["organization_id"]
    created = await client.post("/api/branches", headers=auth,
        json={"organization_id": org_id, "name": "Owner scope API branch"})
    assert created.status_code == 200, created.text
    branch_ids = {created.json()["data"]["id"]}
    async with sessions() as db:
        owner = (await db.execute(select(User).options(selectinload(User.branches))
            .where(User.id == owner.id))).scalar_one()
        assigned = next(iter(branch_ids))
        branch = (await db.execute(select(Branch).where(Branch.id == UUID(assigned)))).scalar_one()
        owner.branches = [branch]
        other_branch = Branch(name="Owner scope unassigned branch", organization_id=UUID(org_id))
        db.add(other_branch)
        await db.commit()
        branch_ids.add(str(other_branch.id))
    rows = await client.get("/api/branches", headers=headers(owner), params={"organization_id": org_id})
    assert rows.status_code == 200, rows.text
    actual_ids = {row["id"] for row in rows.json()["data"]["items"]}
    assert actual_ids == branch_ids, {"actual": actual_ids, "expected": branch_ids, "rows": rows.json()}
    foreign = await client.get(f'/api/branches/{data["branch"].id}', headers=headers(owner))
    assert foreign.status_code == 404, foreign.text


async def test_delegated_account_management_requires_role_and_branch_scope(materials_client):
    client, sessions, data = materials_client
    org, branch = data["org"], data["branch"]
    async with sessions() as db:
        read = Permission(code="users.read", name="Accounts read", module="users")
        write = Permission(code="users.write", name="Accounts write", module="users")
        roles_write = Permission(code="role.write", name="Roles write", module="role")
        finance = Permission(code="finance.read", name="Finance read", module="finance")
        delegate_role = Role(name="Account delegate", slug="account_delegate", organization_id=org.id,
            permissions=[read, write, roles_write])
        regular_role = Role(name="Regular staff", slug="account_regular", organization_id=org.id,
            permissions=[read])
        finance_role = Role(name="Finance staff", slug="account_finance", organization_id=org.id,
            permissions=[finance])
        legacy_role = Role(name="Legacy administrator", slug="principal", organization_id=org.id)
        sibling = Branch(name="Second delegated branch", organization_id=org.id)
        db.add_all([delegate_role, regular_role, finance_role, legacy_role, sibling])
        await db.flush()

        def account(name, role, branches):
            return User(email=f"{name}@test.invalid", password_hash="unchanged",
                first_name="Account", last_name="Test", organization_id=org.id, roles=[role], branches=branches)

        delegate = account("account-delegate", delegate_role, [branch])
        regular = account("account-regular", regular_role, [branch])
        privileged = account("account-finance", finance_role, [branch])
        multi_branch = account("account-multibranch", regular_role, [branch, sibling])
        db.add_all([delegate, regular, privileged, multi_branch])
        await db.commit()

    auth = headers(delegate)
    for protected in (privileged, multi_branch):
        path = f"/api/users/{protected.id}"
        for changes in ({"email": "blocked@test.invalid"}, {"password": "SyntheticPassword123!"}, {"status": "PASSIVE"}):
            response = await client.put(path, headers=auth, json=changes)
            assert response.status_code == 403, response.text
        assert (await client.delete(path, headers=auth)).status_code == 403

    for slug in ("principal", "administrator", "school_admin", "manager"):
        created = await client.post("/api/roles", headers=auth, json={"name": "Reserved role", "slug": slug})
        assert created.status_code == 422, created.text
    response = await client.put(f"/api/roles/{legacy_role.id}/permissions", headers=auth,
        json={"permission_ids": [str(read.id)]})
    assert response.status_code == 403, response.text
    response = await client.post(f"/api/users/{regular.id}/roles", headers=auth,
        json={"role_ids": [str(legacy_role.id)]})
    assert response.status_code == 403, response.text

    regular_update = await client.put(f"/api/users/{regular.id}", headers=auth,
        json={"password": "AllowedSynthetic123!", "email": "renamed-regular@test.invalid", "status": "PASSIVE"})
    assert regular_update.status_code == 200, regular_update.text
    assert regular_update.json()["data"]["status"] == "PASSIVE"
    async with sessions() as db:
        for protected in (privileged, multi_branch):
            row = await db.get(User, protected.id)
            assert (row.email, row.password_hash, row.status.value, row.deleted_at) == (
                protected.email, "unchanged", "ACTIVE", None,
            )
        assert set(await db.scalars(select(UserRole.role_id).where(UserRole.user_id == regular.id))) == {regular_role.id}
