from test_material_files import headers, materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401

from app.infrastructure.models.models import Permission, Role, User, UserBranch, UserRole


async def test_student_documents_follow_category_permissions_within_the_student_scope(materials_client):
    client, sessions, data = materials_client
    organization_id, branch_id = data["org"].id, data["branch"].id
    role_permissions = {
        "owner": (),
        "roster_reader": ("student.read",),
        "registry_editor": ("student.read", "student.write"),
        "general_health_reader": ("student.read", "health.read"),
        "clinical_reader": ("student.read", "health.write"),
        "clinical_editor": ("student.read", "student.write", "health.read", "health.write"),
        "finance_reader": ("student.read", "finance.read"),
    }
    async with sessions() as db:
        permissions = {code: Permission(code=code, name=code, module=code.split(".")[0])
            for code in sorted({code for codes in role_permissions.values() for code in codes})}
        users = {}
        for slug, codes in role_permissions.items():
            role = Role(name=slug, slug=slug, organization_id=organization_id,
                permissions=[permissions[code] for code in codes])
            user = User(email=f"{slug}@test.invalid", password_hash="unused",
                first_name="Document", last_name="Test", organization_id=organization_id)
            db.add_all([role, user])
            await db.flush()
            db.add_all([UserRole(user_id=user.id, role_id=role.id), UserBranch(user_id=user.id, branch_id=branch_id)])
            users[slug] = user
        await db.commit()

    path = f'/api/students/{data["children"][0].id}/files'
    fixture_document = b"%PDF-1.4 synthetic student file"
    fixture_photo = b"\x89PNG\r\n\x1a\nSynthetic photo"

    async def upload(role, category):
        name, contents, media_type = (
            ("synthetic-photo.png", fixture_photo, "image/png")
            if category == "PHOTO" else ("synthetic-file.pdf", fixture_document, "application/pdf")
        )
        return await client.post(path, headers=headers(users[role]),
            data={"category": category} if category is not None else {},
            files={"file": (name, contents, media_type)})

    assert (await upload("registry_editor", "HEALTH_REPORT")).status_code == 403
    assert (await upload("owner", "UNRECOGNIZED_CATEGORY")).status_code == 422
    document_ids = {}
    for category, actor in (
        ("PHOTO", "registry_editor"),
        ("IDENTITY", "registry_editor"),
        ("HEALTH_REPORT", "clinical_editor"),
        ("REGISTRATION_CONTRACT", "registry_editor"),
        ("PAYMENT_CONTRACT", "registry_editor"),
        (None, "registry_editor"),
    ):
        created = await upload(actor, category)
        assert created.status_code == 200, created.text
        document_ids[category or "OTHER"] = created.json()["data"]["id"]

    cases = (
        ("owner", set(document_ids)),
        ("roster_reader", {"PHOTO"}),
        ("registry_editor", {"PHOTO", "IDENTITY", "REGISTRATION_CONTRACT", "PAYMENT_CONTRACT", "OTHER"}),
        ("general_health_reader", {"PHOTO"}),
        ("clinical_reader", {"PHOTO", "HEALTH_REPORT"}),
        ("finance_reader", {"PHOTO", "PAYMENT_CONTRACT"}),
    )
    for role, allowed in cases:
        auth = headers(users[role])
        listing = await client.get(path, headers=auth)
        assert listing.status_code == 200, listing.text
        assert {row["category"]: row["id"] for row in listing.json()["data"]} == {
            category: document_ids[category] for category in allowed
        }
        for category, identifier in document_ids.items():
            response = await client.get(f"{path}/{identifier}/download", headers=auth)
            if category in allowed:
                assert response.status_code == 200
                assert response.content == (fixture_photo if category == "PHOTO" else fixture_document)
                assert response.headers["cache-control"] == "private, no-store"
            else:
                assert response.status_code == 404

    health_path = f'{path}/{document_ids["HEALTH_REPORT"]}'
    assert (await client.delete(health_path, headers=headers(users["registry_editor"]))).status_code == 404
    assert (await client.delete(health_path, headers=headers(users["clinical_editor"]))).status_code == 200
    assert (await client.get(health_path + "/download", headers=headers(users["owner"]))).status_code == 404
