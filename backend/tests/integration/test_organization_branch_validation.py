from uuid import UUID, uuid4
from datetime import UTC, datetime
from types import SimpleNamespace

from cryptography.fernet import Fernet
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from test_saas_platform import platform_client  # noqa: F401
from test_material_files import materials_client, headers  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from app.core.security import hash_password
from app.infrastructure.models.models import AuditAction, AuditLog, Branch, Organization, Permission, Role, Student, User


def scoped(data):
    return {**headers(data["root"]), "X-SCS360-Organization-Id": str(data["org"].id)}


async def test_organization_mandatory_fields_and_storage_limits_reject_invalid_writes_without_changing_rows(platform_client):
    client, sessions, data = platform_client; auth = scoped(data); path = f'/api/organizations/{data["org"].id}'
    for field, value in [("name", None), ("name", " "), ("name", "x" * 256), ("is_active", None),
            ("country", None), ("country", " "), ("country", "x" * 101), ("tax_office", "x" * 101), ("legal_name", "x" * 256), ("tax_number", "x" * 51), ("phone", "x" * 21), ("email", "x" * 256), ("city", "x" * 101)]:
        response = await client.put(path, headers=auth, json={field: value})
        assert response.status_code == 422, (field, response.text)
    result = await client.get(path, headers=auth)
    assert result.status_code == 200 and result.json()["data"]["name"] == "Acceptance"
    assert result.json()["data"]["is_active"] is True
    assert (await client.put(path, headers=auth, json={"phone": "05320000000"})).status_code == 200
    cleared = await client.put(path, headers=auth, json={"phone": "  "})
    assert cleared.status_code == 200 and cleared.json()["data"]["phone"] is None


async def test_branch_uuid_required_fields_and_storage_limits_are_validated(platform_client):
    client, sessions, data = platform_client; auth = scoped(data); path = f'/api/branches/{data["branch"].id}'
    for field, value in [("name", None), ("name", " "), ("name", "x" * 256), ("is_active", None), ("capacity", None),
            ("capacity", -1), ("capacity", 2147483648), ("code", "x" * 51), ("phone", "x" * 21), ("email", "x" * 256), ("city", "x" * 101)]:
        response = await client.put(path, headers=auth, json={field: value})
        assert response.status_code == 422, (field, response.text)
    response = await client.post("/api/branches", headers=auth, json={"organization_id": "not-uuid", "name": "Invalid branch"})
    assert response.status_code == 422, response.text
    assert (await client.get(path, headers=auth)).json()["data"]["name"] == "School"
    valid = await client.put(path, headers=auth, json={"code": "  ", "phone": None, "capacity": 0, "is_active": False})
    assert valid.status_code == 200 and valid.json()["data"]["code"] is None and valid.json()["data"]["is_active"] is False


async def test_duplicate_names_codes_and_unknown_organization_have_controlled_responses(platform_client):
    client, sessions, data = platform_client; auth = scoped(data)
    organization = await client.post("/api/organizations", headers=headers(data["root"]), json={"name": "Acceptance"})
    assert organization.status_code == 409, organization.text
    repeated = await client.post("/api/branches", headers=auth, json={"organization_id": str(data["org"].id), "name": "School"})
    assert repeated.status_code == 409, repeated.text
    created = await client.post("/api/branches", headers=auth, json={"organization_id": str(data["org"].id), "name": "Another branch", "code": "UNIQUE"})
    assert created.status_code == 200, created.text
    collision = await client.put(f'/api/branches/{data["branch"].id}', headers=auth, json={"code": "UNIQUE"})
    assert collision.status_code == 409, collision.text
    unknown_id = str(uuid4())
    unknown = await client.post("/api/branches", headers={**headers(data["root"]), "X-SCS360-Organization-Id": unknown_id},
        json={"organization_id": unknown_id, "name": "Orphan branch"})
    assert unknown.status_code == 404, unknown.text
    async with sessions() as db:
        assert (await db.get(Branch, data["branch"].id)).code is None
        assert (await db.execute(select(Branch.id).where(Branch.name == "Orphan branch"))).first() is None


async def test_owner_edits_institution_details_but_only_platform_controls_account_lifecycle(platform_client):
    client, sessions, data = platform_client
    async with sessions() as db:
        permissions = []
        for code in ("org.read", "org.write"):
            permissions.append(Permission(code=code, name=code, module="org"))
        role = Role(organization_id=data["org"].id, slug="owner", name="Owner", permissions=permissions)
        user = User(organization_id=data["org"].id, email="org-owner@test.invalid", first_name="Owner", last_name="Test", password_hash="unused", roles=[role])
        db.add(user); await db.commit()
    path = f'/api/organizations/{data["org"].id}'
    assert (await client.put(path, headers=headers(user), json={"phone": "05320000000"})).status_code == 200
    assert (await client.put(path, headers=headers(user), json={"is_active": False})).status_code == 403
    assert (await client.delete(path, headers=headers(user))).status_code == 403
    closed = await client.delete(path, headers=scoped(data))
    assert closed.status_code == 200, closed.text
    async with sessions() as db:
        row = await db.get(Organization, data["org"].id)
        assert row.deleted_at is None and row.is_active is False
    reopened = await client.put(path, headers=scoped(data), json={"is_active": True})
    assert reopened.status_code == 200, reopened.text


async def test_country_and_tax_office_persist_and_optional_field_clears(platform_client):
    client, sessions, data = platform_client
    path = f'/api/organizations/{data["org"].id}'
    saved = await client.put(path, headers=scoped(data), json={"country": "Türkiye", "tax_office": "Kadıköy"})
    assert saved.status_code == 200 and saved.json()["data"]["tax_office"] == "Kadıköy", saved.text
    read = (await client.get(path, headers=scoped(data))).json()["data"]
    assert read["country"] == "Türkiye" and read["tax_office"] == "Kadıköy"
    cleared = await client.put(path, headers=scoped(data), json={"tax_office": " "})
    assert cleared.status_code == 200 and cleared.json()["data"]["tax_office"] is None


async def test_tax_identifier_is_not_listed_and_detail_access_is_owner_scoped_and_audited(platform_client, monkeypatch):
    import app.infrastructure.models.models as model_module

    client, sessions, data = platform_client
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(model_module, "get_settings", lambda: SimpleNamespace(ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=key))
    sentinel = "TCKN-SENSITIVE-SENTINEL"
    path = f'/api/organizations/{data["org"].id}'
    saved = await client.put(path, headers=headers(data["root"]), json={"tax_number": sentinel})
    assert saved.status_code == 200 and saved.json()["data"]["tax_number"] is None
    assert saved.json()["data"]["tax_identifier_saved"] is True
    assert sentinel not in saved.text

    listed = await client.get("/api/organizations", headers=headers(data["root"]))
    assert listed.status_code == 200
    assert all(
        row["tax_number"] is None and "tax_identifier_saved" not in row
        for row in listed.json()["data"]["items"]
    )

    async with sessions() as db:
        read_permission = Permission(code="org.read", name="Organization read", module="org")
        write_permission = Permission(code="org.write", name="Organization write", module="org")
        reader_role = Role(organization_id=data["org"].id, slug="staff", name="Staff",
            permissions=[read_permission])
        reader = User(organization_id=data["org"].id, email="tax-reader@test.invalid", first_name="Tax",
            last_name="Reader", password_hash="unused", roles=[reader_role])
        owner_role = Role(organization_id=data["org"].id, slug="owner", name="Owner",
            permissions=[read_permission])
        owner = User(organization_id=data["org"].id, email="tax-owner@test.invalid", first_name="Tax",
            last_name="Owner", password_hash=hash_password("owner-current-password"), roles=[owner_role])
        writer_role = Role(organization_id=data["org"].id, slug="clerk", name="Clerk",
            permissions=[read_permission, write_permission])
        writer = User(organization_id=data["org"].id, email="tax-writer@test.invalid", first_name="Tax",
            last_name="Writer", password_hash="unused", roles=[writer_role])
        db.add_all([reader, owner, writer]); await db.commit()

    hidden = await client.get(path, headers=headers(reader))
    assert hidden.status_code == 200 and hidden.json()["data"]["tax_number"] is None
    denied_reveal = await client.post(f"{path}/tax-identifier/reveal", headers=headers(reader), json={"purpose": "TAX_FILING", "current_password": "irrelevant"})
    assert denied_reveal.status_code == 403
    invalid_purpose = await client.post(f"{path}/tax-identifier/reveal", headers=headers(owner), json={
        "purpose": "OTHER", "current_password": "owner-current-password",
    })
    assert invalid_purpose.status_code == 422
    extra_field = await client.post(f"{path}/tax-identifier/reveal", headers=headers(owner), json={
        "purpose": "TAX_FILING", "current_password": "owner-current-password", "tax_number": sentinel,
    })
    assert extra_field.status_code == 422
    owner_detail = await client.get(path, headers=headers(owner))
    assert owner_detail.status_code == 200 and owner_detail.json()["data"]["tax_number"] is None
    assert "tax_identifier_saved" not in owner_detail.json()["data"]
    wrong_password = await client.post(f"{path}/tax-identifier/reveal", headers=headers(owner), json={
        "purpose": "TAX_FILING", "current_password": "wrong-password",
    })
    assert wrong_password.status_code == 403 and sentinel not in wrong_password.text
    revealed = await client.post(f"{path}/tax-identifier/reveal", headers=headers(owner), json={
        "purpose": "TAX_FILING", "current_password": "owner-current-password",
    })
    assert revealed.status_code == 200 and revealed.json()["data"]["tax_number"] == sentinel
    updated_value = "TCKN-UPDATED-WRITE-SENTINEL"
    updated = await client.put(path, headers=headers(writer), json={"tax_number": updated_value})
    assert updated.status_code == 200 and updated.json()["data"]["tax_number"] is None
    assert updated.json()["data"]["tax_identifier_saved"] is True
    assert updated_value not in updated.text
    async with sessions() as db:
        org = await db.get(Organization, data["org"].id)
        assert org.tax_number == updated_value and org.tax_number_fingerprint
        events = (await db.execute(select(AuditLog).where(
            AuditLog.entity_type == "organization.tax_identifier.read",
            AuditLog.entity_id == data["org"].id,
        ))).scalars().all()
        assert len(events) == 1
        assert sentinel not in str(events[0].new_values)
        assert events[0].new_values == {"event": "ORGANIZATION_TAX_IDENTIFIER_REVEALED", "purpose": "TAX_FILING", "value_present": True}
        writes = (await db.execute(select(AuditLog).where(
            AuditLog.entity_type == "organization.tax_identifier",
            AuditLog.entity_id == data["org"].id,
        ))).scalars().all()
        assert len(writes) == 2
        assert all(sentinel not in str(event.new_values) and updated_value not in str(event.new_values) for event in writes)


async def test_tax_identifier_writes_do_not_echo_values_and_write_audit_is_value_free(platform_client, monkeypatch):
    import app.infrastructure.models.models as model_module

    client, sessions, data = platform_client
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(model_module, "get_settings", lambda: SimpleNamespace(ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=key))
    sentinel = "TCKN-WRITE-RESPONSE-SENTINEL"
    tax_number_property = Organization.tax_number

    def reject_identifier_read(_organization):
        raise AssertionError("Organization creation must not decrypt the tax identifier")

    monkeypatch.setattr(Organization, "tax_number", property(reject_identifier_read, tax_number_property.fset))
    created = await client.post("/api/organizations", headers=headers(data["root"]), json={
        "name": "Tax response acceptance", "tax_number": sentinel,
    })
    monkeypatch.setattr(Organization, "tax_number", tax_number_property)
    assert created.status_code == 200, created.text
    assert created.json()["data"]["tax_number"] is None
    org_id = UUID(created.json()["data"]["id"])

    async with sessions() as db:
        org = await db.get(Organization, org_id)
        assert org is not None and org.tax_number == sentinel
        events = (await db.execute(select(AuditLog).where(
            AuditLog.entity_type == "organization.tax_identifier", AuditLog.entity_id == org_id,
        ))).scalars().all()
        assert len(events) == 1 and events[0].action == AuditAction.CREATE
        assert events[0].new_values == {"event": "ORGANIZATION_TAX_IDENTIFIER_CREATED"}
        assert sentinel not in str(events[0].new_values)


async def test_tax_identifier_clear_removes_both_fields_and_records_one_value_free_event(platform_client, monkeypatch):
    from app.infrastructure.models import models as model_module

    client, sessions, data = platform_client
    auth, org_id = scoped(data), data["org"].id
    path = f"/api/organizations/{org_id}"
    key = Fernet.generate_key().decode("ascii")
    monkeypatch.setattr(model_module, "get_settings", lambda: SimpleNamespace(ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY=key))
    original_tax_number = Organization.tax_number

    def reject_read(_):
        raise AssertionError("Removing the tax identifier does not require decryption")

    monkeypatch.setattr(Organization, "tax_number", property(reject_read, original_tax_number.fset))
    async with sessions() as db:
        org = await db.get(Organization, org_id)
        org.tax_number = "SYNTHETIC-TAX-ID"
        await db.commit()

    update = await client.put(path, headers=auth, json={"phone": "02000000000"})
    assert update.status_code == 200
    assert "tax_identifier_saved" not in update.json()["data"]
    async with sessions() as db:
        before = await db.get(Organization, org_id)
        assert before.tax_number_ciphertext and before.tax_number_fingerprint

    for _ in range(2):
        cleared = await client.put(path, headers=auth, json={"tax_number": None})
        assert cleared.status_code == 200
        assert cleared.json()["data"]["tax_number"] is None
        assert cleared.json()["data"]["tax_identifier_saved"] is True
    async with sessions() as db:
        org = await db.get(Organization, org_id)
        assert org.tax_number_ciphertext is None and org.tax_number_fingerprint is None
        events = (await db.scalars(select(AuditLog).where(
            AuditLog.entity_type == "organization.tax_identifier", AuditLog.entity_id == org_id,
        ))).all()
        assert len(events) == 1
        event = events[0]
        assert event.action == AuditAction.DELETE and event.user_id == data["root"].id
        assert event.created_at is not None and event.old_values is None
        assert event.new_values == {"event": "ORGANIZATION_TAX_IDENTIFIER_CLEARED"}


async def test_branch_counts_real_roster_excludes_deleted_and_corrupt_cross_school_links(platform_client):
    client, sessions, data = platform_client; auth = scoped(data)
    path = f'/api/branches/{data["branch"].id}'
    read = await client.get(path, headers=auth)
    assert read.status_code == 200 and read.json()["data"]["student_count"] == 2, read.text
    async with sessions() as db:
        await db.execute(update(Student.__table__).where(Student.__table__.c.id == data["children"][0].id).values(deleted_at=datetime.now(UTC)))
        await db.execute(update(Student.__table__).where(Student.__table__.c.id == data["stranger"].id).values(branch_id=data["branch"].id))
        await db.commit()
    for response in [await client.get(path, headers=auth), await client.put(path, headers=auth, json={"phone": "05320000000"})]:
        assert response.status_code == 200 and response.json()["data"]["student_count"] == 1, response.text
    listed = await client.get("/api/branches", headers=auth)
    assert listed.status_code == 200 and listed.json()["data"]["items"][0]["student_count"] == 1, listed.text
    created = await client.post("/api/branches", headers=auth, json={"organization_id": str(data["org"].id), "name": "Empty branch"})
    assert created.status_code == 200 and created.json()["data"]["student_count"] == 0, created.text
