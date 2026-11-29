import pytest
from sqlalchemy import select

from app.infrastructure.models.models import Branch, CardNumber, Permission, RfidCard, Role, User
from app.repositories.card_number_repository import CardNumberRepository
from app.repositories.rfid_card_repository import RfidCardRepository
from test_material_files import headers, materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401


@pytest.mark.parametrize(("route", "model", "repository"), [
    ("rfid-cards", RfidCard, RfidCardRepository),
    ("card-numbers", CardNumber, CardNumberRepository),
])
async def test_card_import_errors_are_private_and_preserve_later_rows(materials_client, monkeypatch, route, model, repository):
    client, sessions, data = materials_client
    organization_id, branch_id = data["org"].id, data["branch"].id
    known_duplicate, concurrent_duplicate = "synthetic-duplicate", "synthetic-concurrent-duplicate"
    holder_id = str(data["children"][0].id)
    holder = {"holder_id": holder_id, "holder_name": "Synthetic student", "card_type": "STUDENT"} if model is RfidCard else {}
    async with sessions() as db:
        role = Role(name="Test card importer", slug="staff", organization_id=organization_id, permissions=[
            Permission(code="settings.write", name="Import cards", module="settings"),
        ])
        user = User(first_name="Card", last_name="Importer", email="card-import@test.invalid", password_hash="unused",
            organization_id=organization_id, branches=[await db.get(Branch, branch_id)], roles=[role])
        db.add(user)
        for number in (known_duplicate, concurrent_duplicate):
            await repository(db).create(number, organization_id=str(organization_id), branch_id=str(branch_id), **holder)
        await db.commit()

    check_exists = repository.card_number_exists

    async def exists_before_concurrent_insert(self, card_number, **kwargs):
        if card_number == concurrent_duplicate:
            return False
        return await check_exists(self, card_number, **kwargs)

    monkeypatch.setattr(repository, "card_number_exists", exists_before_concurrent_insert)
    column_suffix = ",holder_id,card_type" if holder else ""
    row_suffix = f",{holder_id},STUDENT" if holder else ""
    valid = "synthetic-valid-card"
    csv = "\n".join(["card_number" + column_suffix, *(number + row_suffix for number in (known_duplicate, concurrent_duplicate, valid))])
    response = await client.post(f"/api/import/{route}", headers=headers(user),
        files={"file": ("cards.csv", csv.encode(), "text/csv")})
    assert response.status_code == 200
    result = response.json()["data"]
    assert result["errors"] == ["Satır 1: Kart numarası zaten kullanımda", "Satır 2: Kart kaydı doğrulanamadı veya işlenemedi"]
    assert result["imported"] == 1
    assert [item["card_number"] for item in result["data"]] == [valid]
    async with sessions() as db:
        cards = (await db.scalars(select(model.card_number))).all()
    assert set(cards) == {known_duplicate, concurrent_duplicate, valid}
