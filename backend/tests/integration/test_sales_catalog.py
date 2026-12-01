from datetime import datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.application.services.platform_service import add_months
from app.domain.entities.saas import SubscriptionPlan
from scripts.install_sales_catalog import SalesCatalogConflict, install_sales_catalog, sales_catalog
from test_material_files import materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from test_saas_platform import platform_client  # noqa: F401


async def test_sales_catalog_import_is_repeatable_and_annual_invoice_uses_the_total(platform_client):
    client, sessions, _ = platform_client
    async with sessions.begin() as db:
        db.add(SubscriptionPlan(
            code="EXISTING", name="Existing plan", branch_limit=1, student_limit=12,
            user_limit=25, price=Decimal("750.00"), currency="TRY", period_months=1, is_active=True,
        ))
    async with sessions() as db:
        assert await install_sales_catalog(db) == {"created": 6, "unchanged": 0}
        assert await install_sales_catalog(db) == {"created": 0, "unchanged": 6}

    response = await client.get("/api/public/plans")
    assert response.status_code == 200
    plans = {plan["code"]: plan for plan in response.json()["data"]}
    assert set(plans) == {plan.code for plan in sales_catalog()} | {"EXISTING"}
    assert Decimal(plans["EXISTING"]["price"]) == Decimal("750.00")
    for expected in sales_catalog():
        plan = plans[expected.code]
        assert Decimal(plan["price"]) == expected.price
        assert plan["period_months"] == expected.period_months
        assert plan["currency"] == expected.currency
        assert (plan["branch_limit"], plan["student_limit"], plan["user_limit"]) == (
            expected.branch_limit, expected.student_limit, expected.user_limit
        )

    annual = plans["SCS360-KAMPUS-ANNUAL"]
    signup = await client.post("/api/public/signup", json={
        "name": "Isolated sales catalog school",
        "owner_email": "catalog-owner@example.com",
        "owner_password": "CatalogAcceptanceOnly!",
        "owner_first_name": "Catalog",
        "owner_last_name": "Acceptance",
        "plan_id": annual["id"],
        "request_id": str(uuid4()),
    })
    assert signup.status_code == 200, signup.text
    login = await client.post("/api/auth/login", json={
        "email": "catalog-owner@example.com", "password": "CatalogAcceptanceOnly!",
    })
    assert login.status_code == 200, login.text
    assert login.json()["data"]["user"]["organization_access"]["status"] == "PENDING_PAYMENT"
    auth = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    response = await client.post("/api/subscription/invoices", headers=auth, json={
        "plan_id": annual["id"], "request_id": str(uuid4()),
    })
    assert response.status_code == 200, response.text
    invoice = response.json()["data"]
    assert Decimal(invoice["amount"]) == Decimal("39900.00")
    assert invoice["currency"] == "TRY"
    assert datetime.fromisoformat(invoice["period_end"]) == add_months(
        datetime.fromisoformat(invoice["period_start"]), 12
    )


async def test_sales_catalog_import_preserves_a_conflicting_existing_code(platform_client):
    _, sessions, _ = platform_client
    conflicting = sales_catalog()[-1].model_dump()
    conflicting.update(price=Decimal("12500.00"), is_active=False)
    async with sessions.begin() as db:
        db.add(SubscriptionPlan(**conflicting))

    async with sessions() as db:
        with pytest.raises(SalesCatalogConflict, match=conflicting["code"]):
            await install_sales_catalog(db)
        plans = (await db.scalars(select(SubscriptionPlan))).all()
        assert [(plan.code, plan.price, plan.is_active) for plan in plans] == [
            (conflicting["code"], Decimal("12500.00"), False),
        ]
