"""Persistent, tenant-scoped appointments for web and mobile clients."""
from datetime import UTC, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.responses import paginate
from app.core.student_access import accessible_student_ids, require_student_access, require_teacher_for_student, uses_relationship_scope
from app.core.teaching import teacher_class_condition
from app.core.tenant import TEACHER_ROLE_SLUGS
from app.core.tenant_guard import scope_filters
from app.infrastructure.models.models import Appointment, Branch, ClassRoom, ClassroomAssignment, ClassTeacher, Role, Student, StudentTeacherAssignment, User
from app.infrastructure.repositories.base import BaseRepository
from app.application.services.operations_service import identifier


def school_time(value):
    return (value.replace(tzinfo=UTC) if value.tzinfo is None else value).astimezone(ZoneInfo("Europe/Istanbul"))


async def require_appointment_branch(db, tenant, branch_id):
    branches, _, _, _ = scope_filters(tenant, db.info.get("accessible_student_ids"))
    if await db.scalar(branches.where(Branch.__table__.c.id == branch_id)) is None:
        raise NotFoundException()


def teacher_assignment(student, teacher_id):
    individual = select(StudentTeacherAssignment.id).where(
        StudentTeacherAssignment.student_id == student.id,
        StudentTeacherAssignment.teacher_id == teacher_id,
    )
    classroom = select(ClassRoom.id).where(
        ClassRoom.id == student.class_id,
        ClassRoom.organization_id == student.organization_id,
        ClassRoom.branch_id == student.branch_id,
        ClassRoom.deleted_at.is_(None),
        teacher_class_condition(ClassRoom, teacher_id),
    )
    return or_(individual.exists(), classroom.exists())


async def availability_teacher(db, tenant, teacher_id):
    teacher = await BaseRepository(db, tenant).get_by_id(teacher_id, User)
    if uses_relationship_scope(tenant) and "parent" in tenant.role_slugs:
        student_ids = await accessible_student_ids(db, tenant)
        linked = select(Student.id).where(
            Student.id.in_(student_ids or set()),
            Student.organization_id == teacher.organization_id,
            Student.deleted_at.is_(None),
            teacher_assignment(Student, teacher.id),
        ).limit(1)
        if teacher.status != "ACTIVE" or await db.scalar(linked) is None:
            raise NotFoundException()
    return teacher


def teacher_bookings(teacher, start, end):
    # Conflict checks need occupancy only. Appointment notes stay on the role-scoped ORM paths.
    bookings = Appointment.__table__
    return select(bookings.c.slot_datetime, bookings.c.duration_minutes).where(
        bookings.c.organization_id == teacher.organization_id,
        bookings.c.teacher_id == teacher.id,
        bookings.c.deleted_at.is_(None),
        bookings.c.slot_datetime < end,
        # Ordinary bookings last up to 60 minutes. Retain any longer legacy records in the check.
        or_(bookings.c.slot_datetime >= start - timedelta(hours=1), bookings.c.duration_minutes > 60),
    )


async def records(db, tenant, status=None, mine=False, branch_id=None):
    repo = BaseRepository(db, tenant)
    query = select(Appointment, Student, User).join(Student, Student.id == Appointment.student_id).join(User, User.id == Appointment.teacher_id)
    query = repo._branch_filter(repo._org_filter(query, Appointment), Student)
    query = query.where(Appointment.deleted_at.is_(None))
    if branch_id is not None:
        await require_appointment_branch(db, tenant, branch_id)
        query = query.where(Student.branch_id == branch_id)
    if status:
        query = query.where(Appointment.status == status.upper())
    if "parent" in tenant.role_slugs or mine:
        query = query.where((Appointment.parent_id == tenant.user_id) | (Appointment.teacher_id == tenant.user_id))
    elif tenant.has_teacher_role:
        query = query.where(Appointment.teacher_id == tenant.user_id)
    rows = (await db.execute(query.order_by(Appointment.slot_datetime.desc()))).all()
    return [{
        "id": str(appointment.id), "teacher_id": str(teacher.id),
        "teacher_name": f"{teacher.first_name} {teacher.last_name}",
        "student_id": str(student.id), "student_name": f"{student.first_name} {student.last_name}",
        "parent_id": str(appointment.parent_id), "slot_datetime": appointment.slot_datetime.isoformat(),
        "appointment_date": school_time(appointment.slot_datetime).date().isoformat(),
        "appointment_time": school_time(appointment.slot_datetime).strftime("%H:%M"),
        "status": appointment.status, "duration_minutes": appointment.duration_minutes,
        "notes": appointment.parent_note, "feedback_notes": appointment.teacher_note,
        "created_at": appointment.created_at.isoformat(),
    } for appointment, student, teacher in rows]


async def options(db, tenant, student_id, branch_id, page, page_size):
    repo = BaseRepository(db, tenant)
    if branch_id is not None:
        await require_appointment_branch(db, tenant, branch_id)
    if student_id is None:
        query = repo._branch_filter(repo._org_filter(select(Student), Student), Student)
        query = query.where(Student.deleted_at.is_(None))
        allowed = await accessible_student_ids(db, tenant)
        if allowed is not None:
            query = query.where(Student.id.in_(allowed))
        if branch_id is not None:
            query = query.where(Student.branch_id == branch_id)
        model = Student
    else:
        student = await repo.require_related(student_id, Student)
        await require_student_access(db, tenant, student.id)
        if branch_id is not None and student.branch_id != branch_id:
            raise ForbiddenException("Öğrenci seçilen şubede değil")
        query = select(User).where(
            User.organization_id == student.organization_id, User.deleted_at.is_(None),
            User.status == "ACTIVE", User.is_super_admin.is_(False),
        )
        if "parent" in tenant.role_slugs:
            direct = select(StudentTeacherAssignment.id).where(
                StudentTeacherAssignment.student_id == student.id,
                StudentTeacherAssignment.teacher_id == User.id,
            ).exists()
            classroom = select(ClassRoom.id).where(
                ClassRoom.id == student.class_id, ClassRoom.organization_id == student.organization_id,
                ClassRoom.branch_id == student.branch_id, ClassRoom.deleted_at.is_(None),
            )
            primary = classroom.where(ClassRoom.teacher_id == User.id).exists()
            linked = select(ClassTeacher.class_id).where(
                ClassTeacher.class_id.in_(classroom), ClassTeacher.user_id == User.id,
            ).exists()
            assigned = select(ClassroomAssignment.class_id).where(
                ClassroomAssignment.class_id.in_(classroom), ClassroomAssignment.teacher_id == User.id,
            ).exists()
            query = query.where(or_(direct, primary, linked, assigned))
        else:
            query = query.where(User.roles.any(Role.slug.in_(TEACHER_ROLE_SLUGS) & Role.deleted_at.is_(None)
                & ((Role.organization_id == student.organization_id) | Role.organization_id.is_(None))))
        if uses_relationship_scope(tenant) and tenant.has_teacher_role:
            query = query.where(User.id == tenant.user_id)
        model = User
    rows, total = await repo.paginate(query.order_by(model.first_name, model.last_name, model.id), page, page_size)
    return paginate([{"id": str(row.id), "name": f"{row.first_name} {row.last_name}".strip()} for row in rows],
        total, page, page_size)


async def create(db, tenant, body):
    repo = BaseRepository(db, tenant)
    if not body.student_id:
        raise ValidationException("Öğrenci seçin")
    student = await repo.get_by_id(identifier(body.student_id), Student)
    teacher = await repo.get_by_id(identifier(body.teacher_id), User, for_update=True)
    if student.organization_id != teacher.organization_id:
        raise ValidationException("Öğretmen ve öğrenci aynı kuruma ait olmalı")
    if uses_relationship_scope(tenant) and tenant.has_teacher_role and teacher.id != tenant.user_id:
        raise ForbiddenException("Yalnızca kendi randevunuzu oluşturabilirsiniz")
    await require_student_access(db, tenant, student.id)
    if "parent" in tenant.role_slugs:
        await require_teacher_for_student(db, student, teacher.id)
    if db.bind.dialect.name == "sqlite":
        users = User.__table__
        await db.execute(users.update().where(users.c.id == teacher.id, users.c.organization_id == teacher.organization_id)
            .values(updated_at=users.c.updated_at))
    slot = body.slot_datetime
    if slot is None:
        try:
            slot = datetime.fromisoformat(f"{body.appointment_date or body.date}T{body.appointment_time or body.time_slot}")
        except (ValueError, TypeError) as exc:
            raise ValidationException("Geçerli randevu tarihi ve saati girin") from exc
    # Naive values are the existing web contract's school local time.
    if slot.tzinfo is None:
        from zoneinfo import ZoneInfo
        slot = slot.replace(tzinfo=ZoneInfo("Europe/Istanbul"))
    slot = slot.astimezone(UTC)
    parent_note = body.parent_note or body.notes
    if body.request_id is not None:
        prior = (await db.execute(repo._org_filter(select(Appointment), Appointment)
            .where(Appointment.id == body.request_id))).scalar_one_or_none()
        if prior is not None:
            stored_slot = prior.slot_datetime
            if stored_slot.tzinfo is None:
                stored_slot = stored_slot.replace(tzinfo=UTC)
            if (prior.deleted_at is not None or prior.parent_id != tenant.user_id or prior.teacher_id != teacher.id
                    or prior.student_id != student.id or stored_slot != slot
                    or prior.duration_minutes != body.duration_minutes or prior.parent_note != parent_note):
                raise ConflictException("Randevu istek kimliği başka bir kayıtla çakışıyor")
            return {"id": str(prior.id), "status": prior.status, "slot_datetime": slot.isoformat()}
    status = Appointment.__table__.c.status
    query = teacher_bookings(teacher, slot, slot + timedelta(minutes=body.duration_minutes))
    bookings = await db.execute(query.where(status.not_in(["CANCELLED", "REJECTED"])))
    for booked_at, duration in bookings:
        start = booked_at.replace(tzinfo=UTC) if booked_at.tzinfo is None else booked_at
        if start + timedelta(minutes=duration) > slot:
            raise ConflictException("Bu saat dolu; başka bir saat seçin")
    appointment = Appointment(organization_id=student.organization_id, teacher_id=teacher.id,
        student_id=student.id, parent_id=tenant.user_id, slot_datetime=slot,
        duration_minutes=body.duration_minutes, parent_note=parent_note,
        status="PENDING" if "parent" in tenant.role_slugs else "CONFIRMED")
    if body.request_id is not None:
        appointment.id = body.request_id
    db.add(appointment)
    await db.flush()
    return {"id": str(appointment.id), "status": appointment.status, "slot_datetime": slot.isoformat()}


async def update_status(db, tenant, appointment_id, body):
    appointment = await get(db, tenant, appointment_id)
    parent = uses_relationship_scope(tenant) and "parent" in tenant.role_slugs
    if parent and body.status != "CANCELLED":
        raise ForbiddenException("Veli yalnızca kendi randevusunu iptal edebilir")
    if body.status not in {"PENDING", "CONFIRMED", "APPROVED", "REJECTED", "CANCELLED", "COMPLETED"}:
        raise ValidationException("Geçersiz randevu durumu")
    appointment.status = body.status
    if not parent and "feedback_notes" in body.model_fields_set:
        appointment.teacher_note = body.feedback_notes
    return {"id": str(appointment.id), "status": appointment.status}


async def delete(db, tenant, appointment_id):
    appointment = await get(db, tenant, appointment_id)
    if uses_relationship_scope(tenant) and "parent" in tenant.role_slugs:
        raise ForbiddenException("Veli randevuyu yalnızca iptal edebilir")
    appointment.deleted_at = datetime.now(UTC)


async def get(db, tenant, appointment_id):
    appointment = await BaseRepository(db, tenant).get_by_id(identifier(appointment_id), Appointment)
    await BaseRepository(db, tenant).get_by_id(appointment.student_id, Student)
    if uses_relationship_scope(tenant):
        if "parent" in tenant.role_slugs and appointment.parent_id != tenant.user_id:
            raise ForbiddenException("Bu randevuya erişiminiz yok")
        if tenant.has_teacher_role and appointment.teacher_id != tenant.user_id:
            raise ForbiddenException("Bu randevuya erişiminiz yok")
    return appointment
