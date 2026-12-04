from datetime import UTC, datetime, time

from sqlalchemy import select
from sqlalchemy.orm import selectinload
from test_material_files import headers, materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from test_saas_platform import platform_client  # noqa: F401

from app.core.dates import school_today
from app.infrastructure.models.models import Debt, Payment, Permission, Role


async def test_dashboard_finance_requires_finance_permission_in_addition_to_panel_access(platform_client):
    client, sessions, data = platform_client
    teacher = headers(data["teacher"])
    routes = ("summary", "overview", "charts")
    for route in routes:
        assert (await client.get(f"/api/dashboard/{route}", headers=teacher)).status_code == 403

    today = school_today()
    async with sessions() as db:
        role = await db.scalar(select(Role).options(selectinload(Role.permissions)).where(
            Role.organization_id == data["org"].id, Role.slug == "teacher"
        ))
        role.permissions.append(Permission(code="dashboard.read", name="Dashboard", module="dashboard"))
        account = {
            "organization_id": data["org"].id, "branch_id": data["branch"].id,
            "student_id": data["children"][0].id,
        }
        debt = Debt(**account, debt_type="EDUCATION", due_date=today, amount=75, paid_amount=25)
        db.add(debt)
        await db.flush()
        db.add(Payment(**account, debt_id=debt.id, amount=25, payment_method="CASH",
                       payment_date=datetime.combine(today, time.min, tzinfo=UTC),
                       received_by=data["teacher"].id))
        await db.commit()

    finance_keys = {"monthly_payments", "pending_debt", "overdue_debt", "total_debt", "total_payments"}
    for route in ("summary", "overview"):
        response = await client.get(f"/api/dashboard/{route}", headers=teacher)
        assert response.status_code == 200
        assert not finance_keys.intersection(response.json()["data"])
    chart = await client.get("/api/dashboard/charts", headers=teacher)
    assert chart.status_code == 200
    assert chart.json()["data"] == {"monthly_income": []}

    root = {**headers(data["root"]), "X-SCS360-Organization-Id": str(data["org"].id)}
    summary = (await client.get("/api/dashboard/summary", headers=root)).json()["data"]
    assert summary["monthly_payments"] == 25 and summary["pending_debt"] == 50
    overview = (await client.get("/api/dashboard/overview", headers=root)).json()["data"]
    assert overview["total_payments"] == 25 and overview["total_debt"] == 50
    chart = (await client.get("/api/dashboard/charts", headers=root)).json()["data"]["monthly_income"]
    assert len(chart) == 6 and chart[-1]["amount"] == 25
