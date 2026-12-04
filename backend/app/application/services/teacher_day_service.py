"""Teacher portal reads backed by actual class, schedule and student records."""
from collections import Counter
from uuid import UUID

from sqlalchemy import String, case, cast, func, or_, select

from app.application.services.parent_day_service import weekday_matches
from app.application.services.recorded_attendance import measurement
from app.core.dates import school_today
from app.core.exceptions import ForbiddenException, ValidationException
from app.core.teaching import teacher_classes_query
from app.core.tenant_guard import scope_filters
from app.infrastructure.models.models import (
    AttendanceRecord,
    ClassRoom,
    ClassroomAssignment,
    DailyDevelopmentReport,
    OperationalRecord,
    Student,
    StudentStatus,
    StudentTeacherAssignment,
    Timetable,
    TimetableSlot,
)


def assigned_classrooms(db, tenant):
    if tenant.organization_id is None:
        raise ForbiddenException("Önce kurum çalışma alanını seçin")
    branches, _, _, _ = scope_filters(tenant, db.info.get("accessible_student_ids"))
    return teacher_classes_query(tenant.user_id).where(
        ClassRoom.organization_id == tenant.organization_id,
        ClassRoom.branch_id.in_(branches),
    )


def active_students_in(class_ids):
    return select(Student.id, Student.class_id).join(ClassRoom, ClassRoom.id == Student.class_id).where(
        Student.class_id.in_(class_ids), Student.organization_id == ClassRoom.organization_id,
        Student.branch_id == ClassRoom.branch_id,
        Student.deleted_at.is_(None), Student.status == StudentStatus.ACTIVE,
    )


async def dashboard_summary(db, tenant):
    today = school_today()
    classrooms = assigned_classrooms(db, tenant).where(ClassRoom.is_active.is_(True)).with_only_columns(ClassRoom.id)
    branches, _, _, _ = scope_filters(tenant, None)
    classroom_assignment = classrooms.where(
        ClassRoom.id == Student.class_id, ClassRoom.branch_id == Student.branch_id,
    ).exists()
    assignments = StudentTeacherAssignment.__table__
    direct_assignment = select(assignments.c.id).where(
        assignments.c.student_id == Student.id, assignments.c.teacher_id == tenant.user_id,
    ).exists()
    students = select(Student.id).where(
        Student.organization_id == tenant.organization_id,
        Student.branch_id.in_(branches), Student.deleted_at.is_(None),
        or_(classroom_assignment, direct_assignment),
    )
    total, active = (await db.execute(students.with_only_columns(
        func.count(Student.id), func.count(case((Student.status == StudentStatus.ACTIVE, Student.id))),
    ))).one()
    total_classes = await db.scalar(select(func.count()).select_from(classrooms.subquery()))
    attendance = None
    if tenant.has_any_permission(["attendance.read", "teacher.view_attendance"]):
        active_students = students.where(
            Student.status == StudentStatus.ACTIVE, Student.branch_id == AttendanceRecord.branch_id,
        ).correlate(AttendanceRecord)
        statuses = (await db.execute(select(cast(AttendanceRecord.status, String)).where(
                AttendanceRecord.organization_id == tenant.organization_id,
                AttendanceRecord.attendance_date == today, AttendanceRecord.deleted_at.is_(None),
                AttendanceRecord.student_id.in_(active_students),
            ))).scalars()
        counts = Counter(statuses)
        attendance = {
            "recorded_students": counts.total(),
            "absent_students": counts["ABSENT"],
            "participation_rate": measurement(counts)[0],
        }

    return {"date": today.isoformat(), "total_students": total, "active_students": active,
        "total_classes": total_classes, "attendance": attendance}


async def classes(db, tenant):
    rows = (await db.execute(assigned_classrooms(db, tenant).order_by(ClassRoom.name, ClassRoom.id))).scalars().all()
    if not rows:
        return []
    counts = dict((await db.execute(active_students_in([row.id for row in rows])
        .with_only_columns(Student.class_id, func.count(Student.id)).group_by(Student.class_id))).all())
    return [{"id": str(row.id), "name": row.name, "student_count": counts.get(row.id, 0)} for row in rows]


async def pending_tasks(db, tenant):
    today = school_today()
    classrooms = await classes(db, tenant)
    ids = [UUID(row["id"]) for row in classrooms]
    if not ids:
        return {"date": today.isoformat(), "tasks": []}
    active_ids = active_students_in(ids).with_only_columns(Student.id)
    categories = []
    if tenant.has_any_permission(["attendance.read", "teacher.view_attendance"]):
        attendance = dict((await db.execute(select(AttendanceRecord.class_id, func.count(func.distinct(AttendanceRecord.student_id)))
            .where(AttendanceRecord.class_id.in_(ids), AttendanceRecord.student_id.in_(active_ids),
                AttendanceRecord.attendance_date == today, AttendanceRecord.deleted_at.is_(None))
            .group_by(AttendanceRecord.class_id))).all())
        categories.append(("attendance", attendance, "high"))
    if tenant.has_any_permission(["daily_reports.read", "academic.read"]):
        reports = dict((await db.execute(select(DailyDevelopmentReport.class_id, func.count(func.distinct(DailyDevelopmentReport.student_id)))
            .where(DailyDevelopmentReport.class_id.in_(ids), DailyDevelopmentReport.student_id.in_(active_ids), DailyDevelopmentReport.date == today)
            .group_by(DailyDevelopmentReport.class_id))).all())
        categories.append(("daily_report", reports, "medium"))
    tasks = []
    for classroom in classrooms:
        identifier = UUID(classroom["id"])
        total = classroom["student_count"]
        for kind, counts, priority in categories:
            remaining = max(0, total - counts.get(identifier, 0))
            if remaining:
                tasks.append({"task_id": f"{kind}_{classroom['id']}", "task_type": kind, "class_id": classroom["id"],
                    "class_name": classroom["name"], "due_date": today.isoformat(), "priority": priority,
                    "student_count": total, "completed_count": total - remaining, "remaining_count": remaining})
    return {"date": today.isoformat(), "tasks": tasks}


async def today_schedule(db, tenant):
    today = school_today()
    classrooms = {row.id: row for row in (await db.execute(assigned_classrooms(db, tenant))).scalars()}
    if not classrooms:
        return []
    saved = (await db.execute(select(OperationalRecord).where(OperationalRecord.kind == "CLASS_SCHEDULE",
        OperationalRecord.class_id.in_(classrooms)))).scalars()
    schedules, overridden = [], set()
    for record in saved:
        overridden.add(record.class_id)
        if not isinstance(record.data, dict) or not isinstance(record.data.get("schedule", []), list):
            raise ValidationException("Kayıtlı sınıf programının gün listesi geçersiz; sınıf programını yeniden kaydedin")
        for day_index, day in enumerate(record.data.get("schedule", [])):
            if not isinstance(day, dict) or not weekday_matches(day.get("day"), today):
                continue
            if not isinstance(day.get("periods", []), list):
                raise ValidationException("Kayıtlı sınıf programının ders listesi geçersiz; sınıf programını yeniden kaydedin")
            for index, period in enumerate(day.get("periods", [])):
                if not isinstance(period, dict):
                    continue
                clock = str(period.get("time") or "").split(" - ", 1)
                schedules.append({"timetable_id": f"{record.id}:{day_index}:{index}", "day": day.get("day"),
                    "start_time": clock[0], "end_time": clock[-1] if len(clock) > 1 else "",
                    "class_id": str(record.class_id), "class_name": classrooms[record.class_id].name,
                    "room_number": period.get("room_number"), "subject_id": period.get("subject") or "Ders",
                    "subject": period.get("subject") or "Ders",
                    "teacher_name": period.get("teacher_name"), "source": "CLASS_SCHEDULE"})
    rows = (await db.execute(select(Timetable, TimetableSlot, ClassroomAssignment)
        .select_from(Timetable)
        .join(TimetableSlot, TimetableSlot.id == Timetable.slot_id)
        .outerjoin(ClassroomAssignment, ClassroomAssignment.id == Timetable.classroom_assignment_id)
        .where(Timetable.class_id.in_(classrooms), Timetable.is_active.is_(True),
            Timetable.class_id.not_in(overridden) if overridden else True)
        .order_by(TimetableSlot.start_time, Timetable.id))).all()
    for timetable, slot, assignment in rows:
        if not weekday_matches(slot.day, today):
            continue
        if assignment and assignment.class_id != timetable.class_id:
            continue
        schedules.append({"timetable_id": str(timetable.id), "day": slot.day, "start_time": slot.start_time.strftime("%H:%M"),
            "end_time": slot.end_time.strftime("%H:%M"), "class_id": str(timetable.class_id),
            "class_name": classrooms[timetable.class_id].name, "room_number": assignment.room_number if assignment else None,
            "subject_id": str(assignment.subject_id) if assignment and assignment.subject_id else None,
            "subject": "Teneffüs" if slot.is_break else "Ders",
            "source": "TIMETABLE"})
    return sorted(schedules, key=lambda row: (row["start_time"], row["class_name"], row["timetable_id"]))
