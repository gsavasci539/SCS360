from sqlalchemy import select
from sqlalchemy.orm import selectinload
from test_material_files import headers, materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from test_saas_platform import platform_client  # noqa: F401

from app.core.dates import school_today
from app.infrastructure.models.models import AuditLog, Branch, Debt, Permission, Role, UserBranch


async def test_dashboard_restricts_audit_details_and_payment_reminders(platform_client):
    client, sessions, data = platform_client
    org_id = data["org"].id
    branch_id = data["branch"].id
    user_id = data["teacher"].id
    teacher = headers(data["teacher"])
    recent = "/api/dashboard/recent-activity"
    upcoming = "/api/dashboard/upcoming-events"
    async with sessions() as db:
        role = await db.scalar(select(Role).options(selectinload(Role.permissions)).where(
            Role.organization_id == org_id, Role.slug == "teacher"))
        role.permissions.append(Permission(code="dashboard.read", name="Dashboard", module="dashboard"))
        db.add(UserBranch(user_id=user_id, branch_id=branch_id))
        peer = Branch(name="Other Branch", organization_id=org_id)
        db.add(peer)
        await db.flush()
        for scope in (branch_id, peer.id, None):
            db.add(AuditLog(organization_id=org_id, branch_id=scope, user_id=user_id,
                            entity_type="student", action="UPDATE", old_values={"sensitive": "synthetic-before"},
                            new_values={"sensitive": "synthetic-after"}, ip_address="192.0.2.8",
                            user_agent="synthetic-client"))
        db.add(Debt(organization_id=org_id, branch_id=branch_id, student_id=data["children"][0].id,
                    debt_type="EDUCATION", due_date=school_today(), amount=100))
        await db.commit()

    assert (await client.get(recent, headers=teacher)).status_code == 403
    response = await client.get(upcoming, headers=teacher)
    assert response.status_code == 200 and response.json()["data"]["upcoming_payments"] == []

    root = {**headers(data["root"]), "X-SCS360-Organization-Id": str(org_id)}
    response = await client.get(upcoming, headers=root)
    [debt] = response.json()["data"]["upcoming_payments"]
    assert float(debt["amount"]) == 100 and debt["branch_id"] == str(branch_id)

    async with sessions() as db:
        role = await db.scalar(select(Role).options(selectinload(Role.permissions)).where(
            Role.organization_id == org_id, Role.slug == "teacher"))
        role.permissions.append(Permission(code="audit.read", name="Audit", module="security"))
        await db.commit()
    response = await client.get(recent, headers=teacher)
    assert response.status_code == 200
    [entry] = response.json()["data"]
    assert entry["branch_id"] == str(branch_id)
    assert set(entry) == {"id", "action", "entity_type", "branch_id", "created_at"}
