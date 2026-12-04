from asyncio import gather
from datetime import UTC, date, datetime, time
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from test_material_files import materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401

from app.core.security import create_access_token
from app.core.tenant import TEACHER_ROLE_SLUGS
from app.infrastructure.models.models import Appointment, NotificationJob, Parent, Permission, Role, StudentParent, TimeSlot, User


async def test_parent_appointment_options_creation_replay_and_cancellation(materials_client):
    client, sessions, fixture = materials_client
    parent, child, teacher = fixture["user"], fixture["children"][0], fixture["teacher"]
    async with sessions() as db:
        role = await db.scalar(select(Role).where(Role.slug == "parent", Role.organization_id == fixture["org"].id))
        await db.refresh(role, ["permissions"])
        for code in ("appointments.read", "appointments.write"):
            role.permissions.append(Permission(code=code, name=code, module="appointments"))
        db.add(TimeSlot(teacher_id=teacher.id, date=date(2027, 1, 4), start_time=time(14), end_time=time(14, 30)))
        await db.commit()
    auth = {"Authorization": "Bearer " + create_access_token(parent.id)}
    route = "/api/appointments"
    options = await client.get(route + "/options", headers=auth, params={"page_size": 1})
    assert options.status_code == 200, options.text
    assert options.json()["data"]["total"] == 2
    second = await client.get(route + "/options", headers=auth, params={"page": 2, "page_size": 1})
    assert {options.json()["data"]["items"][0]["id"], second.json()["data"]["items"][0]["id"]} == {
        str(row.id) for row in fixture["children"]}
    assert (await client.get(route + "/options", headers=auth,
        params={"student_id": str(fixture["stranger"].id)})).status_code == 404
    teachers = await client.get(route + "/options", headers=auth, params={"student_id": str(child.id)})
    assert teachers.status_code == 200 and [row["id"] for row in teachers.json()["data"]["items"]] == [str(teacher.id)]
    slots = await client.get(route + "/teacher-slots/" + str(teacher.id), headers=auth, params={"date": "2027-01-04"})
    assert slots.status_code == 200 and slots.json()["data"][0]["start_time"] == "14:00"
    key = str(uuid4())
    payload = dict(teacher_id=str(teacher.id), student_id=str(child.id), slot_datetime="2027-01-04T14:00",
        parent_note="Görüşme notu", duration_minutes=30, request_id=key)
    created = await client.post(route + "/request", headers=auth, json=payload)
    assert created.status_code == 200, created.text
    assert created.json()["data"]["id"] == key and created.json()["data"]["status"] == "PENDING"
    replay = await client.post(route + "/request", headers=auth, json=payload)
    assert replay.status_code == 200 and replay.json()["data"] == created.json()["data"]
    assert (await client.post(route + "/request", headers=auth, json={**payload, "parent_note": "Different"})).status_code == 409
    branch = {"branch_id": str(fixture["branch"].id)}
    response = await client.get(route, headers=auth, params=branch)
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    rows = rows["items"] if isinstance(rows, dict) else rows
    assert len(rows) == 1 and rows[0]["id"] == key and rows[0]["appointment_time"] == "14:00"
    scoped_options = await client.get(route + "/options", headers=auth, params=branch)
    assert scoped_options.status_code == 200 and scoped_options.json()["data"]["total"] == 2
    for path in (route, route + "/options"):
        outside = await client.get(path, headers=auth, params={"branch_id": str(fixture["other_branch"].id)})
        assert outside.status_code == 404
    assert (await client.patch(f"{route}/{key}/status", headers=auth, json={"status": "APPROVED"})).status_code == 403
    assert (await client.delete(f"{route}/{key}", headers=auth)).status_code == 403
    cancelled = await client.patch(f"{route}/{key}/status", headers=auth, json={"status": "CANCELLED"})
    assert cancelled.status_code == 200 and cancelled.json()["data"]["status"] == "CANCELLED"
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Appointment)) == 1
        assert await db.scalar(select(func.count()).select_from(NotificationJob)) == 0


@pytest.mark.parametrize("teacher_role", sorted(TEACHER_ROLE_SLUGS))
async def test_teacher_manages_only_own_slots_and_deletes_own_appointment(materials_client, teacher_role):
    client, sessions, fixture = materials_client
    parent, teacher, child = fixture["user"], fixture["teacher"], fixture["children"][0]
    async with sessions() as db:
        roles = (await db.scalars(select(Role).where(
            Role.organization_id == fixture["org"].id, Role.slug.in_(("parent", "teacher")),
        ))).all()
        permissions = [Permission(code=code, name=code, module="appointments")
                       for code in ("appointments.read", "appointments.write")]
        for role in roles:
            await db.refresh(role, ["permissions"])
            role.permissions.extend(permissions)
        role = next(role for role in roles if role.slug == "teacher")
        role.slug = teacher_role
        colleague = User(email="appointment-colleague@example.invalid", password_hash="unused",
            first_name="Synthetic", last_name="Teacher", organization_id=fixture["org"].id, roles=[role])
        db.add(colleague)
        await db.flush()
        other_booking = Appointment(organization_id=fixture["org"].id, teacher_id=colleague.id,
            student_id=child.id, parent_id=parent.id, slot_datetime=datetime(2027, 1, 4, 12, tzinfo=UTC),
            duration_minutes=30, status="CONFIRMED")
        db.add(other_booking)
        await db.commit()
    teacher_auth = {"Authorization": "Bearer " + create_access_token(teacher.id)}
    parent_auth = {"Authorization": "Bearer " + create_access_token(parent.id)}
    route = "/api/appointments"
    date_filter = {"date": "2027-01-04"}
    payload = {**date_filter, "teacher_id": str(teacher.id), "start_time": "14:00", "end_time": "14:30"}
    assert (await client.get(route + "/slots", headers=parent_auth, params=date_filter)).status_code == 403
    assert (await client.post(route + "/slots", headers=parent_auth, json=payload)).status_code == 403
    assert (await client.get(route + "/slots", headers=teacher_auth,
        params={**date_filter, "teacher_id": str(parent.id)})).status_code == 403
    created = await client.post(route + "/slots", headers=teacher_auth, json=payload)
    assert created.status_code == 200, created.text
    slot = created.json()["data"]
    replay = await client.post(route + "/slots", headers=teacher_auth, json=payload)
    assert replay.json()["data"] == slot
    assert (await client.post(route + "/slots", headers=teacher_auth,
        json={**payload, "start_time": "14:15"})).status_code == 409
    listed = await client.get(route + "/slots", headers=teacher_auth, params=date_filter)
    assert listed.json()["data"] == [slot]
    slot_url = f"{route}/slots/{slot['id']}"
    assert (await client.delete(slot_url, headers=parent_auth)).status_code == 403
    key = str(uuid4())
    booked = await client.post(route + "/request", headers=parent_auth, json={
        "teacher_id": str(teacher.id), "student_id": str(child.id),
        "slot_datetime": "2027-01-04T14:00", "duration_minutes": 30, "request_id": key,
    })
    assert booked.status_code == 200, booked.text
    assert (await client.get(route + "/slots", headers=teacher_auth, params=date_filter)).json()["data"] == [slot]
    appointments = await client.get(route, headers=teacher_auth)
    assert appointments.status_code == 200, appointments.text
    assert [item["id"] for item in appointments.json()["data"]] == [key]
    colleague_booking = f"{route}/{other_booking.id}"
    assert (await client.get(colleague_booking, headers=teacher_auth)).status_code == 404
    assert (await client.patch(f"{colleague_booking}/status", headers=teacher_auth,
        json={"status": "COMPLETED"})).status_code in (403, 404)
    assert (await client.delete(colleague_booking, headers=teacher_auth)).status_code in (403, 404)
    detail_url = f"{route}/{key}"
    status_url = detail_url + "/status"
    note = "Görüşme notu\nİkinci satır"
    assert (await client.patch(status_url, headers=teacher_auth, json={
        "status": "APPROVED", "feedback_notes": note,
    })).status_code == 200
    assert (await client.put(detail_url, headers=teacher_auth, json={"status": "confirmed"})).status_code == 200
    assert (await client.get(detail_url, headers=teacher_auth)).json()["data"]["feedback_notes"] == note
    assert (await client.patch(status_url, headers=parent_auth, json={
        "status": "CANCELLED", "feedback_notes": "Veli metni",
    })).status_code == 200
    assert (await client.get(detail_url, headers=teacher_auth)).json()["data"]["feedback_notes"] == note
    assert (await client.patch(status_url, headers=teacher_auth, json={"status": "COMPLETED"})).status_code == 200
    assert (await client.get(detail_url, headers=teacher_auth)).json()["data"]["feedback_notes"] == note
    assert (await client.put(status_url, headers=teacher_auth, json={
        "status": "completed", "teacher_note": None,
    })).status_code == 200
    assert (await client.get(detail_url, headers=teacher_auth)).json()["data"]["feedback_notes"] is None
    assert (await client.delete(f"{route}/{key}", headers=teacher_auth)).status_code == 200
    assert (await client.get(f"{route}/{key}", headers=teacher_auth)).status_code == 404
    assert (await client.delete(slot_url, headers=teacher_auth)).status_code == 200
    assert (await client.get(route + "/slots", headers=teacher_auth, params=date_filter)).json()["data"] == []


async def test_shared_teacher_slot_stays_single_and_hides_other_guardian_booking(materials_client):
    client, sessions, fixture = materials_client
    first, second = fixture["children"]
    teacher = fixture["teacher"]
    async with sessions() as db:
        role = await db.scalar(select(Role).where(Role.slug == "parent", Role.organization_id == fixture["org"].id))
        await db.refresh(role, ["permissions"])
        role.permissions.extend(Permission(code=code, name=code, module="appointments")
                                for code in ("appointments.read", "appointments.write"))
        guardian = User(organization_id=fixture["org"].id, email="slot-guardian@example.invalid",
            password_hash="unused", first_name="Synthetic", last_name="Guardian", roles=[role])
        unrelated = User(organization_id=fixture["org"].id, email="unassigned-slot@example.invalid",
            password_hash="unused", first_name="Synthetic", last_name="Teacher")
        db.add_all([guardian, unrelated])
        await db.flush()
        original = await db.scalar(select(Parent).where(Parent.user_id == fixture["user"].id))
        link = await db.scalar(select(StudentParent).where(StudentParent.parent_id == original.id, StudentParent.student_id == second.id))
        await db.delete(link)
        contact = Parent(user_id=guardian.id, organization_id=fixture["org"].id, first_name="Synthetic", last_name="Guardian")
        db.add(contact)
        await db.flush()
        db.add(StudentParent(parent_id=contact.id, student_id=second.id))
        db.add(TimeSlot(teacher_id=teacher.id, date=date(2027, 1, 4), start_time=time(14), end_time=time(14, 30)))
        await db.commit()

    route = "/api/appointments"
    actors = [(fixture["user"], first), (guardian, second)]
    auth = [{"Authorization": "Bearer " + create_access_token(actor.id)} for actor, _ in actors]
    date_filter = {"date": "2027-01-04"}
    slot_path = f"{route}/teacher-slots/{teacher.id}"
    for headers in auth:
        available = await client.get(slot_path, headers=headers, params=date_filter)
        assert available.status_code == 200 and len(available.json()["data"]) == 1, available.text
        not_assigned = await client.get(f"{route}/teacher-slots/{unrelated.id}", headers=headers, params=date_filter)
        assert not_assigned.status_code == 404

    responses = await gather(*(client.post(route + "/request", headers=headers, json={
        "teacher_id": str(teacher.id), "student_id": str(child.id),
        "slot_datetime": "2027-01-04T14:00", "request_id": str(uuid4()),
    }) for headers, (_, child) in zip(auth, actors, strict=True)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    for response, headers in zip(responses, auth, strict=True):
        remaining = await client.get(slot_path, headers=headers, params=date_filter)
        assert remaining.status_code == 200 and remaining.json()["data"] == [], remaining.text
        own = await client.get(route, headers=headers)
        assert own.status_code == 200 and len(own.json()["data"]) == int(response.status_code == 200)
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Appointment)) == 1
        assert await db.scalar(select(func.count()).select_from(NotificationJob)) == 0
