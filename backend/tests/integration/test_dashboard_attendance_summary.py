from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import selectinload
from test_material_files import headers, materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401
from test_saas_platform import platform_client  # noqa: F401

from app.core.dates import school_today
from app.infrastructure.models.models import (
    AttendanceRecord,
    AttendanceStatus,
    Branch,
    ClassRoom,
    Permission,
    Role,
    Student,
)

PATH = "/api/dashboard/summary"


async def test_dashboard_attendance_counts_only_visible_active_rows_from_today(platform_client):
    client, sessions, data = platform_client
    today = school_today()
    org_id = data["org"].id
    home = data["branch"]
    foreign = data["other_branch"]

    async with sessions() as db:
        teacher_role = await db.scalar(
            select(Role).options(selectinload(Role.permissions)).where(Role.organization_id == org_id, Role.slug == "teacher")
        )
        teacher_role.permissions.append(Permission(code="dashboard.read", name="Dashboard", module="dashboard"))
        peer = Branch(organization_id=org_id, name="Peer branch")
        db.add(peer)
        await db.flush()
        peer_class = ClassRoom(organization_id=org_id, branch_id=peer.id, name="Peer class")
        foreign_class = ClassRoom(organization_id=foreign.organization_id, branch_id=foreign.id, name="Foreign class")
        db.add_all([peer_class, foreign_class])
        await db.flush()

        async def add_record(branch, classroom, status, day=today, deleted_at=None):
            student = Student(organization_id=branch.organization_id, branch_id=branch.id, class_id=classroom.id,
                              first_name="Dashboard", last_name="Synthetic")
            db.add(student)
            await db.flush()
            db.add(AttendanceRecord(organization_id=branch.organization_id, branch_id=branch.id, class_id=classroom.id,
                                    student_id=student.id, attendance_date=day, status=status,
                                    recorded_by=data["teacher"].id, deleted_at=deleted_at))

        for status in AttendanceStatus:
            await add_record(home, data["classroom"], status)
        await add_record(home, data["classroom"], AttendanceStatus.ABSENT, deleted_at=datetime.now(UTC))
        await add_record(home, data["classroom"], AttendanceStatus.ABSENT, day=today - timedelta(days=1))
        await add_record(peer, peer_class, AttendanceStatus.PRESENT)
        await add_record(foreign, foreign_class, AttendanceStatus.ABSENT)
        await db.commit()

    root = {**headers(data["root"]), "X-SCS360-Organization-Id": str(org_id)}
    teacher = headers(data["teacher"])
    expected_home = {f"{status.value.lower()}_today": 1 for status in AttendanceStatus}

    async def counts(auth, expected, branch=None):
        reply = await client.get(PATH, headers=auth, params={"branch_id": str(branch.id)} if branch else {})
        assert reply.status_code == 200, reply.text
        summary = reply.json()["data"]
        assert {key: summary[key] for key in expected} == expected
        assert summary["attendance_total_today"] == sum(expected.values())

    await counts(root, {**expected_home, "present_today": 2})
    await counts(root, expected_home, home)
    await counts(teacher, expected_home)
    await counts(root, {**dict.fromkeys(expected_home, 0), "present_today": 1}, peer)
    assert (await client.get(PATH, headers=root, params={"branch_id": str(foreign.id)})).status_code == 404
    assert (await client.get(PATH, headers=teacher, params={"branch_id": str(peer.id)})).status_code == 404
