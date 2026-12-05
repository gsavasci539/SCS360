from asyncio import gather
from datetime import time
from uuid import uuid4

import pytest
from sqlalchemy import select
from test_parent_homework_outbox import portal_db  # noqa: F401

from app.core.exceptions import ForbiddenException, NotFoundException
from app.core.tenant import TenantContext
from app.domain.entities.timetable import ClassroomAssignment, Timetable, TimetableSlot
from app.infrastructure.models.models import ClassRoom
from app.routers.timetable import (
    BulkTimetableSave,
    TimetableCreate,
    bulk_save_timetable,
    get_class_timetable,
    get_classroom_assignments,
    get_timetable_slots,
    require_slot_catalog_admin,
)


async def test_legacy_timetable_preserves_catalog_and_only_shows_teachers_assigned_classes(portal_db):
    sessions, data = portal_db
    teacher = TenantContext(
        user_id=data["teacher"].id, organization_id=data["org"].id, role_slugs={"teacher2"},
        branch_ids=[data["branch"].id],
    )
    async with sessions() as db:
        slot = TimetableSlot(day="MONDAY", start_time=time(9), end_time=time(9, 40))
        other_class = ClassRoom(
            name="Excluded test class", organization_id=data["other_branch"].organization_id,
            branch_id=data["other_branch"].id,
        )
        db.add_all([slot, other_class])
        await db.flush()
        assignment = ClassroomAssignment(
            class_id=data["classroom"].id, teacher_id=teacher.user_id, subject_id=uuid4(),
        )
        db.add_all([assignment, ClassroomAssignment(class_id=other_class.id)])
        await db.flush()
        db.add(Timetable(
            class_id=data["classroom"].id, slot_id=slot.id, classroom_assignment_id=assignment.id,
            academic_year="2026-2027", semester="FALL",
        ))
        await db.commit()
        catalog = await get_timetable_slots(day=None, db=db, tenant=teacher)
        assert [item["id"] for item in catalog["data"]] == [str(slot.id)]
        assignments = await get_classroom_assignments(class_id=None, teacher_id=None, db=db, tenant=teacher)
        assert [item["id"] for item in assignments["data"]] == [str(assignment.id)]
        timetable = await get_class_timetable(
            class_id=data["classroom"].id, academic_year="2026-2027", semester="FALL", db=db, tenant=teacher,
        )
        assert [item["subject_id"] for item in timetable["data"]] == [str(assignment.subject_id)]
        with pytest.raises(NotFoundException):
            await get_class_timetable(
                class_id=data["other_class"].id, academic_year="2026-2027", semester="FALL", db=db, tenant=teacher,
            )
        with pytest.raises(ForbiddenException):
            require_slot_catalog_admin(teacher)


async def test_legacy_batch_validates_assignments_before_writing(portal_db):
    sessions, data = portal_db
    operator = TenantContext(
        user_id=data["teacher"].id, organization_id=data["org"].id, role_slugs={"owner"},
    )
    async with sessions() as db:
        slot = TimetableSlot(day="TUESDAY", start_time=time(11), end_time=time(11, 40))
        unrelated_assignment = ClassroomAssignment(class_id=data["other_class"].id)
        db.add_all([slot, unrelated_assignment])
        await db.flush()
        valid_entry = TimetableCreate(class_id=data["classroom"].id, slot_id=slot.id, academic_year="2026-2027")
        invalid_entry = TimetableCreate(
            class_id=data["classroom"].id, slot_id=slot.id, classroom_assignment_id=unrelated_assignment.id,
            academic_year="2026-2027",
        )
        batch = BulkTimetableSave(academic_year="2026-2027", entries=[valid_entry, invalid_entry])
        with pytest.raises(NotFoundException):
            await bulk_save_timetable(batch, db=db, tenant=operator)
        assert await db.scalar(select(Timetable.id)) is None
        accepted = await bulk_save_timetable(
            BulkTimetableSave(academic_year="2026-2027", entries=[valid_entry]), db=db, tenant=operator,
        )
        assert accepted["data"]["has_conflicts"] is False


async def test_legacy_batch_resaves_active_lesson_in_place(portal_db):
    sessions, data = portal_db
    operator = TenantContext(user_id=data["teacher"].id, organization_id=data["org"].id, role_slugs={"owner"})
    async with sessions(autoflush=False) as db:
        slot = TimetableSlot(day="WEDNESDAY", start_time=time(10), end_time=time(10, 40))
        assignments = [
            ClassroomAssignment(class_id=data["classroom"].id, teacher_id=operator.user_id, subject_id=uuid4())
            for _ in range(2)
        ]
        db.add_all([slot, *assignments])
        await db.commit()
        entry = TimetableCreate(
            class_id=data["classroom"].id, slot_id=slot.id, classroom_assignment_id=assignments[0].id,
            academic_year="2026-2027",
        )
        batch = BulkTimetableSave(academic_year=entry.academic_year, entries=[entry])

        assert (await bulk_save_timetable(batch, db=db, tenant=operator))["data"]["has_conflicts"] is False
        saved_id = await db.scalar(select(Timetable.id))
        assert (await bulk_save_timetable(batch, db=db, tenant=operator))["data"]["has_conflicts"] is False

        entry.classroom_assignment_id = assignments[1].id
        assert (await bulk_save_timetable(batch, db=db, tenant=operator))["data"]["has_conflicts"] is False
        saved = (await db.scalars(select(Timetable))).one()
        assert saved.id == saved_id
        assert saved.classroom_assignment_id == assignments[1].id


@pytest.mark.parametrize("separate_requests", [False, True])
async def test_legacy_batch_preserves_teacher_conflicts_with_autoflush_disabled(portal_db, separate_requests):
    sessions, data = portal_db
    operator = TenantContext(user_id=data["teacher"].id, organization_id=data["org"].id, role_slugs={"owner"})
    async with sessions(autoflush=False) as db:
        slot = TimetableSlot(day="THURSDAY", start_time=time(10), end_time=time(10, 40))
        assignments = [
            ClassroomAssignment(class_id=data[key].id, teacher_id=operator.user_id, subject_id=uuid4())
            for key in ("classroom", "other_class")
        ]
        db.add_all([slot, *assignments])
        await db.commit()
        entries = [
            TimetableCreate(
                class_id=assignment.class_id, slot_id=slot.id, classroom_assignment_id=assignment.id,
                academic_year="2026-2027",
            )
            for assignment in assignments
        ]

    async def save(batch_entries):
        async with sessions(autoflush=False) as db:
            batch = BulkTimetableSave(academic_year="2026-2027", entries=batch_entries)
            return (await bulk_save_timetable(batch, db=db, tenant=operator))["data"]

    results = await gather(*(save([entry]) for entry in entries)) if separate_requests else [await save(entries)]
    conflicts = [item["conflict"]["type"] for result in results for item in result["conflicts"]]
    assert conflicts == ["TEACHER_CONFLICT"]
    async with sessions() as db:
        assert len((await db.scalars(select(Timetable.id))).all()) == 1
