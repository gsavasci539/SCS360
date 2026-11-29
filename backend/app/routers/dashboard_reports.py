from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from uuid import UUID

from app.core.dates import school_today
from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.schemas.common import AnnouncementCreate
from app.application.services.organization_preferences import PreferencesUpdate, read_preferences, save_preferences
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.exceptions import ConflictException, ForbiddenException, NotFoundException, ValidationException
from app.core.integration_config import IntegrationUpdate
from app.core.permissions import PermissionChecker
from app.core.rate_limit import limiter
from app.core.responses import success_response
from app.core.tenant import TenantContext
from app.infrastructure.notifications.base import safe_provider_error
from app.infrastructure.models.models import (
    Announcement,
    AnnouncementAudience,
    AnnouncementStatus,
    AppSetting,
    AttendanceRecord,
    AttendanceStatus,
    Branch,
    ClassRoom,
    Debt,
    DebtStatus,
    IntegrationSetting,
    MessageTemplate,
    NotificationChannel,
    NotificationJob,
    NotificationRecipient,
    NotificationStatus,
    Parent,
    Payment,
    Student,
    StudentParent,
    StudentStatus,
    User,
)
from app.infrastructure.repositories.base import BaseRepository

router = APIRouter(tags=["Dashboard & Reports"])


async def _allowed_branch_ids(db: AsyncSession, tenant: TenantContext) -> set[UUID] | None:
    if tenant.has_institution_wide_branch_access:
        return None
    from app.core.tenant_guard import scope_filters

    branches, _, _, _ = scope_filters(tenant, db.info.get("accessible_student_ids"))
    return set((await db.scalars(select(Branch.id).where(Branch.id.in_(branches)))).all())


async def _require_notification_branch_scope(db: AsyncSession, tenant: TenantContext, job: NotificationJob) -> None:
    allowed = await _allowed_branch_ids(db, tenant)
    if allowed is not None and (job.branch_id is None or job.branch_id not in allowed):
        # Hide branchless/foreign jobs because their recipient list may span branches.
        raise NotFoundException("Bildirim bulunamadı")


async def _require_announcement_branch_scope(db: AsyncSession, tenant: TenantContext, announcement: Announcement) -> None:
    allowed = await _allowed_branch_ids(db, tenant)
    if allowed is not None and (announcement.branch_id is None or announcement.branch_id not in allowed):
        raise NotFoundException("Duyuru bulunamadı")


def _notification_address_key(address: str, channel: NotificationChannel) -> str | None:
    if channel == NotificationChannel.EMAIL:
        normalized = address.strip().casefold()
        return f"EMAIL:{normalized}" if normalized else None
    digits = "".join(character for character in address if character.isdigit())
    if len(digits) == 12 and digits.startswith("90"):
        digits = f"0{digits[2:]}"
    elif len(digits) == 10 and digits.startswith("5"):
        digits = f"0{digits}"
    return f"PHONE:{digits}" if len(digits) >= 10 else None


async def _allowed_notification_recipients(db, tenant, organization_id, branch_id, channel):
    from app.core.tenant_guard import scope_filters, staff_scope

    allowed = {}

    def add_contact(address, first_name, last_name):
        if isinstance(address, str) and (key := _notification_address_key(address, channel)):
            allowed.setdefault(key, (address.strip(), f"{first_name} {last_name}".strip()))

    parent_query = select(Parent).join(StudentParent, StudentParent.parent_id == Parent.id).join(
        Student, Student.id == StudentParent.student_id).where(
            Parent.organization_id == organization_id,
            Student.organization_id == organization_id,
            Parent.deleted_at.is_(None), Student.deleted_at.is_(None),
            Parent.receive_notifications.is_(True))
    if branch_id:
        parent_query = parent_query.where(Student.branch_id == branch_id)
    for parent in (await db.execute(parent_query)).scalars().unique():
        address = (parent.email if channel == NotificationChannel.EMAIL else
            (parent.whatsapp_phone or parent.phone) if channel == NotificationChannel.WHATSAPP else
            (parent.sms_phone or parent.phone))
        add_contact(address, parent.first_name, parent.last_name)

    scoped_tenant = replace(tenant, branch_ids=[branch_id]) if branch_id else tenant
    branches, _, _, users = scope_filters(scoped_tenant, None)
    staff_ids = staff_scope(scoped_tenant, branches, users)
    staff_query = select(User).where(User.organization_id == organization_id,
        User.deleted_at.is_(None), User.id.in_(staff_ids))
    for staff_member in (await db.execute(staff_query)).scalars():
        address = staff_member.email if channel == NotificationChannel.EMAIL else staff_member.phone
        add_contact(address, staff_member.first_name, staff_member.last_name)
    return allowed


class NotificationCreate(BaseModel):
    """Payload used by the notification management screen."""

    title: str = Field(min_length=1, max_length=255)
    type: NotificationChannel
    target_audience: str = Field(pattern="^(ALL|PARENTS|STAFF|STUDENTS)$")
    content: str = Field(min_length=1, max_length=10000)
    scheduled_for: datetime | None = None
    branch_id: UUID | None = None


@router.get("/api/dashboard/summary")
async def dashboard_summary(
    tenant: TenantContext = Depends(PermissionChecker("dashboard.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    today = school_today()
    month_start = today.replace(day=1)

    student_q = select(func.count()).select_from(Student).where(Student.deleted_at.is_(None))
    active_student_q = student_q.where(Student.status == StudentStatus.ACTIVE)
    branch_q = (
        select(func.count())
        .select_from(Branch)
        .where(Branch.deleted_at.is_(None), Branch.is_active.is_(True))
    )
    class_q = (
        select(func.count())
        .select_from(ClassRoom)
        .where(ClassRoom.deleted_at.is_(None), ClassRoom.is_active.is_(True))
    )
    absent_q = (
        select(func.count())
        .select_from(AttendanceRecord)
        .where(
            AttendanceRecord.attendance_date == today,
            AttendanceRecord.status == AttendanceStatus.ABSENT,
            AttendanceRecord.deleted_at.is_(None),
        )
    )
    payment_q = select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.payment_date
        >= datetime.combine(month_start, datetime.min.time()).replace(tzinfo=UTC),
        Payment.cancelled_at.is_(None),
    )
    debt_q = select(func.coalesce(func.sum(Debt.amount - Debt.paid_amount), 0)).where(
        Debt.deleted_at.is_(None),
        Debt.status.in_([DebtStatus.UNPAID, DebtStatus.PARTIALLY_PAID, DebtStatus.OVERDUE]),
    )
    overdue_q = select(func.coalesce(func.sum(Debt.amount - Debt.paid_amount), 0)).where(
        Debt.status == DebtStatus.OVERDUE,
        Debt.deleted_at.is_(None),
    )

    if not tenant.is_super_admin and tenant.organization_id:
        student_q = student_q.where(Student.organization_id == tenant.organization_id)
        active_student_q = active_student_q.where(Student.organization_id == tenant.organization_id)
        branch_q = branch_q.where(Branch.organization_id == tenant.organization_id)
        class_q = class_q.where(ClassRoom.organization_id == tenant.organization_id)
        absent_q = absent_q.where(AttendanceRecord.organization_id == tenant.organization_id)
        payment_q = payment_q.where(Payment.organization_id == tenant.organization_id)
        debt_q = debt_q.where(Debt.organization_id == tenant.organization_id)
        overdue_q = overdue_q.where(Debt.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        student_q = student_q.where(Student.branch_id.in_(allowed_branches))
        active_student_q = active_student_q.where(Student.branch_id.in_(allowed_branches))
        branch_q = branch_q.where(Branch.id.in_(allowed_branches))
        class_q = class_q.where(ClassRoom.branch_id.in_(allowed_branches))
        absent_q = absent_q.where(AttendanceRecord.branch_id.in_(allowed_branches))
        payment_q = payment_q.where(Payment.branch_id.in_(allowed_branches))
        debt_q = debt_q.where(Debt.branch_id.in_(allowed_branches))
        overdue_q = overdue_q.where(Debt.branch_id.in_(allowed_branches))

    return success_response(
        {
            "total_students": (await db.execute(student_q)).scalar() or 0,
            "active_students": (await db.execute(active_student_q)).scalar() or 0,
            "total_branches": (await db.execute(branch_q)).scalar() or 0,
            "total_classes": (await db.execute(class_q)).scalar() or 0,
            "today_absent": (await db.execute(absent_q)).scalar() or 0,
            "monthly_collection": str((await db.execute(payment_q)).scalar() or 0),
            "pending_debt": str((await db.execute(debt_q)).scalar() or 0),
            "overdue_debt": str((await db.execute(overdue_q)).scalar() or 0),
        }
    )


@router.get("/api/dashboard/charts")
async def dashboard_charts(
    tenant: TenantContext = Depends(PermissionChecker("dashboard.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    repo = BaseRepository(db, tenant)
    classes_query = select(ClassRoom).where(ClassRoom.deleted_at.is_(None))
    classes_query = repo._org_filter(classes_query, ClassRoom)
    classes_query = repo._branch_filter(classes_query, ClassRoom)
    classes = (await db.execute(classes_query.limit(10))).scalars().all()
    occupancy = []
    for c in classes:
        count = (
            await db.execute(
                select(func.count())
                .select_from(Student)
                .where(Student.class_id == c.id, Student.deleted_at.is_(None))
            )
        ).scalar() or 0
        occupancy.append({"name": c.name, "count": count, "capacity": c.capacity})

    month_start = school_today().replace(day=1)
    collection_query = select(func.coalesce(func.sum(Payment.amount), 0)).where(
        Payment.payment_date
        >= datetime.combine(month_start, datetime.min.time()).replace(tzinfo=UTC),
        Payment.cancelled_at.is_(None),
    )
    collection_query = repo._org_filter(collection_query, Payment)
    collection_query = repo._branch_filter(collection_query, Payment)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        collection_query = collection_query.where(Payment.branch_id.in_(allowed_branches))
    collection = (await db.execute(collection_query)).scalar() or 0
    pending_query = select(func.coalesce(func.sum(Debt.amount - Debt.paid_amount), 0)).where(
        Debt.deleted_at.is_(None),
        Debt.status.in_([DebtStatus.UNPAID, DebtStatus.PARTIALLY_PAID, DebtStatus.OVERDUE]),
    )
    pending_query = repo._org_filter(pending_query, Debt)
    pending_query = repo._branch_filter(pending_query, Debt)
    if allowed_branches is not None:
        pending_query = pending_query.where(Debt.branch_id.in_(allowed_branches))
    pending = (await db.execute(pending_query)).scalar() or 0

    return success_response(
        {
            "class_occupancy": occupancy,
            "monthly_income": [
                {"month": school_today().strftime("%Y-%m"), "amount": str(collection)}
            ],
            "debt_vs_collection": {"debt": str(pending), "collection": str(collection)},
        }
    )


@router.get("/api/reports/monthly-payments")
async def monthly_payments_report(
    year: int = Query(...),
    month: int = Query(..., ge=1, le=12),
    branch_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    query = (
        select(
            Branch.id,
            Branch.name,
            func.coalesce(func.sum(Payment.amount), 0),
            func.count(Payment.id),
        )
        .join(Branch, Branch.id == Payment.branch_id)
        .where(
            func.date(Payment.payment_date) >= start,
            func.date(Payment.payment_date) < end,
            Payment.cancelled_at.is_(None),
        )
        .group_by(Branch.id, Branch.name)
    )
    if branch_id:
        query = query.where(Payment.branch_id == branch_id)
    if not tenant.is_super_admin and tenant.organization_id:
        query = query.where(Payment.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(Payment.branch_id.in_(allowed_branches))

    rows = (await db.execute(query)).all()
    return success_response(
        [
            {
                "month": f"{year}-{month:02d}",
                "year": str(year),
                "branch_id": str(row[0]),
                "branch_name": row[1],
                "total_amount": str(row[2]),
                "payment_count": row[3],
            }
            for row in rows
        ]
    )


@router.get("/api/reports/debts")
async def debts_report(
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: UUID | None = None,
    status: DebtStatus | None = None,
    type: str | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = (
        select(Debt, Student, Branch)
        .join(Student, Student.id == Debt.student_id)
        .join(Branch, Branch.id == Debt.branch_id)
        .where(Debt.deleted_at.is_(None), Student.deleted_at.is_(None))
        .order_by(Debt.due_date.desc())
    )
    if start_date:
        query = query.where(Debt.due_date >= start_date)
    if end_date:
        query = query.where(Debt.due_date <= end_date)
    if branch_id:
        query = query.where(Debt.branch_id == branch_id)
    if status:
        query = query.where(Debt.status == status)
    if type:
        query = query.where(Debt.debt_type == type.upper())
    if not tenant.is_super_admin and tenant.organization_id:
        query = query.where(Debt.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(Debt.branch_id.in_(allowed_branches))

    rows = (await db.execute(query)).all()
    return success_response(
        [
            {
                "id": str(debt.id),
                "student_id": str(student.id),
                "student_name": f"{student.first_name} {student.last_name}",
                "branch_name": branch.name,
                "debt_type": debt.debt_type.value,
                "type": debt.debt_type.value,
                "description": debt.description,
                "amount": str(debt.amount),
                "paid_amount": str(debt.paid_amount),
                "remaining_amount": str(debt.remaining_amount),
                "due_date": debt.due_date.isoformat(),
                "status": debt.status.value,
            }
            for debt, student, branch in rows
        ]
    )


@router.get("/api/reports/overdue-debts")
async def overdue_debts_report(
    days_overdue: int = Query(0, ge=0),
    branch_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    cutoff = school_today() - timedelta(days=days_overdue)
    query = (
        select(Debt, Student, Branch)
        .join(Student, Student.id == Debt.student_id)
        .join(Branch, Branch.id == Debt.branch_id)
        .where(
            Debt.due_date <= cutoff,
            Debt.status.in_([DebtStatus.UNPAID, DebtStatus.PARTIALLY_PAID, DebtStatus.OVERDUE]),
            Debt.deleted_at.is_(None),
            Student.deleted_at.is_(None),
        )
        .order_by(Debt.due_date)
    )
    if branch_id:
        query = query.where(Debt.branch_id == branch_id)
    if not tenant.is_super_admin and tenant.organization_id:
        query = query.where(Debt.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(Debt.branch_id.in_(allowed_branches))

    rows = (await db.execute(query)).all()
    data = []
    for debt, student, branch in rows:
        parent = (
            await db.execute(
                select(Parent)
                .join(StudentParent, StudentParent.parent_id == Parent.id)
                .where(StudentParent.student_id == student.id, Parent.deleted_at.is_(None))
                .order_by(StudentParent.is_primary.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        data.append(
            {
                "id": str(debt.id),
                "student_id": str(student.id),
                "student_name": f"{student.first_name} {student.last_name}",
                "branch_name": branch.name,
                "amount": str(debt.amount),
                "remaining_amount": str(debt.remaining_amount),
                "remaining": str(debt.remaining_amount),
                "due_date": debt.due_date.isoformat(),
                "days_overdue": (school_today() - debt.due_date).days,
                "parent_phone": (parent.sms_phone or parent.phone) if parent else None,
                "parent_email": parent.email if parent else None,
            }
        )
    return success_response(data)


@router.post("/api/reports/overdue-debts/remind")
@limiter.limit("5/minute")
async def remind_overdue_debts(
    request: Request,
    body: dict,
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    raw_ids = body.get("debt_ids", [])
    if not isinstance(raw_ids, list) or len(raw_ids) > 100:
        raise ValidationException("En fazla 100 borç seçilebilir")
    try:
        debt_ids = list(dict.fromkeys(UUID(str(value)) for value in raw_ids))
    except (TypeError, ValueError) as exc:
        raise ValidationException("Borç kimliği geçersiz") from exc
    if not debt_ids:
        return success_response(
            {"jobs_created": 0, "recipients": 0}, "Hatırlatılacak borç bulunamadı"
        )

    query = (
        select(Debt, Student, Parent)
        .join(Student, Student.id == Debt.student_id)
        .join(StudentParent, StudentParent.student_id == Student.id)
        .join(Parent, Parent.id == StudentParent.parent_id)
        .where(
            Debt.id.in_(debt_ids),
            Debt.deleted_at.is_(None),
            Parent.deleted_at.is_(None),
            Parent.receive_notifications.is_(True),
        )
        .order_by(StudentParent.is_primary.desc())
    )
    if not tenant.is_super_admin and tenant.organization_id:
        query = query.where(Debt.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(Debt.branch_id.in_(allowed_branches))

    rows = (await db.execute(query)).all()
    seen_debts: set[UUID] = set()
    jobs_created = 0
    for debt, student, parent in rows:
        if debt.id in seen_debts:
            continue
        address = parent.sms_phone or parent.phone
        if not address:
            continue
        seen_debts.add(debt.id)
        job = NotificationJob(
            organization_id=debt.organization_id,
            branch_id=debt.branch_id,
            channel=NotificationChannel.SMS,
            subject="Gecikmiş ödeme hatırlatması",
            body=(
                f"{student.first_name} {student.last_name} için "
                f"{debt.remaining_amount} TL tutarındaki ödemenin vadesi "
                f"{debt.due_date.isoformat()} tarihinde dolmuştur."
            ),
            reference_type="debt",
            reference_id=debt.id,
            created_by=user.id,
        )
        db.add(job)
        await db.flush()
        db.add(
            NotificationRecipient(
                notification_job_id=job.id,
                parent_id=parent.id,
                recipient_name=f"{parent.first_name} {parent.last_name}",
                recipient_address=address,
            )
        )
        jobs_created += 1

    return success_response(
        {"jobs_created": jobs_created, "recipients": jobs_created},
        "Borç hatırlatmaları kuyruğa alındı",
    )


@router.get("/api/reports/class-occupancy")
async def class_occupancy_report(
    branch_id: UUID | None = None,
    academic_year: str | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = (
        select(ClassRoom, Branch)
        .join(Branch, Branch.id == ClassRoom.branch_id)
        .where(ClassRoom.deleted_at.is_(None), Branch.deleted_at.is_(None))
    )
    if branch_id:
        query = query.where(ClassRoom.branch_id == branch_id)
    if academic_year:
        query = query.where(ClassRoom.academic_year == academic_year)
    if not tenant.is_super_admin and tenant.organization_id:
        query = query.where(ClassRoom.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(ClassRoom.branch_id.in_(allowed_branches))
    classes = (await db.execute(query)).all()
    data = []
    for c, branch in classes:
        count = (
            await db.execute(
                select(func.count())
                .select_from(Student)
                .where(Student.class_id == c.id, Student.deleted_at.is_(None))
            )
        ).scalar() or 0
        data.append(
            {
                "id": str(c.id),
                "class_name": c.name,
                "class_code": c.code,
                "branch_name": branch.name,
                "capacity": c.capacity,
                "count": count,
                "rate": round((count / c.capacity) * 100, 2) if c.capacity else 0,
                "student_count": count,
                "occupancy_rate": round((count / c.capacity) * 100, 2) if c.capacity else 0,
                "academic_year": c.academic_year,
            }
        )
    return success_response(data)


@router.get("/api/reports/branch-performance")
async def branch_performance_report(
    start_date: date | None = None,
    end_date: date | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = select(Branch).where(Branch.deleted_at.is_(None))
    if not tenant.is_super_admin and tenant.organization_id:
        query = query.where(Branch.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(Branch.id.in_(allowed_branches))
    branches = (await db.execute(query)).scalars().all()
    data = []
    for b in branches:
        students = (
            await db.execute(
                select(func.count())
                .select_from(Student)
                .where(Student.branch_id == b.id, Student.deleted_at.is_(None))
            )
        ).scalar() or 0
        payment_q = select(func.coalesce(func.sum(Payment.amount), 0)).where(
            Payment.branch_id == b.id, Payment.cancelled_at.is_(None)
        )
        new_students_q = (
            select(func.count())
            .select_from(Student)
            .where(Student.branch_id == b.id, Student.deleted_at.is_(None))
        )
        attendance_q = select(
            func.count().filter(AttendanceRecord.status == AttendanceStatus.PRESENT),
            func.count(AttendanceRecord.id),
        ).where(AttendanceRecord.branch_id == b.id, AttendanceRecord.deleted_at.is_(None))
        if start_date:
            payment_q = payment_q.where(func.date(Payment.payment_date) >= start_date)
            new_students_q = new_students_q.where(Student.enrollment_date >= start_date)
            attendance_q = attendance_q.where(AttendanceRecord.attendance_date >= start_date)
        if end_date:
            payment_q = payment_q.where(func.date(Payment.payment_date) <= end_date)
            new_students_q = new_students_q.where(Student.enrollment_date <= end_date)
            attendance_q = attendance_q.where(AttendanceRecord.attendance_date <= end_date)
        collection = (await db.execute(payment_q)).scalar() or 0
        new_students = (await db.execute(new_students_q)).scalar() or 0
        present, attendance_total = (await db.execute(attendance_q)).one()
        attendance_rate = round((present / attendance_total) * 100, 2) if attendance_total else 0
        data.append(
            {
                "branch_id": str(b.id),
                "branch_name": b.name,
                "branch": b.name,
                "total_students": students,
                "students": students,
                "new_students": new_students,
                "total_revenue": str(collection),
                "collection": str(collection),
                "attendance_rate": attendance_rate,
                "period_start": start_date.isoformat() if start_date else None,
                "period_end": end_date.isoformat() if end_date else None,
            }
        )
    return success_response(data)


@router.get("/api/reports/export/csv")
async def export_csv(
    report_type: str = Query("debts"),
    year: int | None = None,
    month: int | None = Query(None, ge=1, le=12),
    branch_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    from app.infrastructure.reports.tabular_export import export_rows
    rows = await _export_report_rows(report_type, year, month, branch_id, tenant, db)
    return success_response({"content": export_rows(rows, "csv"), "filename": f"{report_type}.csv"})


@router.get("/api/reports/attendance")
async def attendance_report(
    year: int | None = None,
    month: int | None = Query(None, ge=1, le=12),
    start_date: date | None = None,
    end_date: date | None = None,
    class_id: UUID | None = None,
    student_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = (
        select(AttendanceRecord, Student, ClassRoom, Branch)
        .join(Student, Student.id == AttendanceRecord.student_id)
        .join(ClassRoom, ClassRoom.id == AttendanceRecord.class_id)
        .join(Branch, Branch.id == AttendanceRecord.branch_id)
        .where(AttendanceRecord.deleted_at.is_(None))
        .order_by(AttendanceRecord.attendance_date.desc(), Student.first_name, Student.last_name)
    )
    if year and month:
        period_start = date(year, month, 1)
        period_end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
        query = query.where(
            AttendanceRecord.attendance_date >= period_start,
            AttendanceRecord.attendance_date < period_end,
        )
    if start_date:
        query = query.where(AttendanceRecord.attendance_date >= start_date)
    if end_date:
        query = query.where(AttendanceRecord.attendance_date <= end_date)
    if class_id:
        query = query.where(AttendanceRecord.class_id == class_id)
    if student_id:
        query = query.where(AttendanceRecord.student_id == student_id)
    if not tenant.is_super_admin and tenant.organization_id:
        query = query.where(AttendanceRecord.organization_id == tenant.organization_id)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(AttendanceRecord.branch_id.in_(allowed_branches))
    rows = (await db.execute(query)).all()
    return success_response(
        [
            {
                "id": str(record.id),
                "date": record.attendance_date.isoformat(),
                "student_id": str(student.id),
                "student_name": f"{student.first_name} {student.last_name}",
                "class_name": class_room.name,
                "branch_name": branch.name,
                "status": record.status.value,
                "check_in_time": record.check_in_time.isoformat() if record.check_in_time else None,
                "notes": record.notes,
            }
            for record, student, class_room, branch in rows
        ]
    )


@router.get("/api/reports/export/excel")
async def export_excel(
    report_type: str = Query("debts"),
    year: int | None = None,
    month: int | None = Query(None, ge=1, le=12),
    branch_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("report.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    import base64
    from app.infrastructure.reports.tabular_export import export_rows
    rows = await _export_report_rows(report_type, year, month, branch_id, tenant, db)
    return success_response({
        "content": base64.b64encode(export_rows(rows, "excel")).decode(),
        "filename": f"{report_type}.xlsx", "encoding": "base64",
    })


async def _export_report_rows(report_type, year, month, branch_id, tenant, db):
    from fastapi import HTTPException
    today = school_today()
    year = year or today.year
    month = month or today.month
    if report_type == "monthly-payments":
        result = await monthly_payments_report(year=year, month=month, branch_id=branch_id, tenant=tenant, db=db)
    elif report_type == "debts":
        result = await debts_report(branch_id=branch_id, tenant=tenant, db=db)
    elif report_type == "overdue-debts":
        result = await overdue_debts_report(days_overdue=0, branch_id=branch_id, tenant=tenant, db=db)
    elif report_type == "class-occupancy":
        result = await class_occupancy_report(branch_id=branch_id, tenant=tenant, db=db)
    elif report_type == "branch-performance":
        result = await branch_performance_report(tenant=tenant, db=db)
    elif report_type == "attendance":
        result = await attendance_report(year=year, month=month, tenant=tenant, db=db)
    else:
        raise HTTPException(status_code=422, detail="Desteklenmeyen rapor türü")
    rows = result["data"]
    return rows if isinstance(rows, list) else rows.get("items", [])


@router.get("/api/announcements/targets")
async def announcement_targets(
    kind: Literal["branches", "classes", "students"],
    search: str = Query("", max_length=100),
    selected_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("announcement.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    model = {"branches": Branch, "classes": ClassRoom, "students": Student}[kind]
    repo = BaseRepository(db, tenant)
    base = repo._branch_filter(repo._org_filter(select(model).where(model.deleted_at.is_(None)), model), model)
    columns = (Student.first_name, Student.last_name) if kind == "students" else (model.name,)
    term = search.strip()
    page = base.where(or_(*(column.ilike(f"%{term}%") for column in columns))) if term else base
    rows = list((await db.execute(page.order_by(*columns, model.id).limit(101))).scalars())
    choices = rows[:100]
    if selected_id and not any(row.id == selected_id for row in choices):
        selected = (await db.execute(base.where(model.id == selected_id))).scalar_one_or_none()
        if selected is not None:
            choices.append(selected)
    return success_response({"items": [{"id": str(row.id), "name": f"{row.first_name} {row.last_name}"
        if kind == "students" else row.name} for row in choices], "more": len(rows) > 100})


def _announcement_jobs(announcement: Announcement):
    return (
        NotificationJob.reference_type == "announcement",
        NotificationJob.reference_id == announcement.id,
        NotificationJob.organization_id == announcement.organization_id,
        NotificationJob.branch_id == announcement.branch_id,
    )


@router.get("/api/announcements/{announcement_id}")
async def get_announcement(
    announcement_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("announcement.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    announcement = await BaseRepository(db, tenant).get_by_id(announcement_id, Announcement)
    await _require_announcement_branch_scope(db, tenant, announcement)
    jobs = (
        (
            await db.execute(
                select(NotificationJob).where(*_announcement_jobs(announcement))
            )
        )
        .scalars()
        .all()
    )
    job_ids = [job.id for job in jobs]
    recipients = []
    if job_ids:
        recipients = (
            (
                await db.execute(
                    select(NotificationRecipient).where(
                        NotificationRecipient.notification_job_id.in_(job_ids)
                    )
                )
            )
            .scalars()
            .all()
        )
    return success_response(
        {
            "id": str(announcement.id),
            "title": announcement.title,
            "content": announcement.content,
            "audience": announcement.audience.value,
            "branch_id": str(announcement.branch_id) if announcement.branch_id else None,
            "class_id": str(announcement.class_id) if announcement.class_id else None,
            "student_id": str(announcement.student_id) if announcement.student_id else None,
            "channels": announcement.channels,
            "status": announcement.status.value,
            "scheduled_at": (
                announcement.scheduled_at.isoformat() if announcement.scheduled_at else None
            ),
            "sent_at": announcement.sent_at.isoformat() if announcement.sent_at else None,
            "recipient_count": len(recipients),
            "sent_count": sum(r.status == NotificationStatus.SENT for r in recipients),
            "failed_count": sum(r.status == NotificationStatus.FAILED for r in recipients),
            "created_at": announcement.created_at.isoformat(),
        }
    )


@router.get("/api/announcements/{announcement_id}/results")
async def announcement_results(
    announcement_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("announcement.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    announcement = await BaseRepository(db, tenant).get_by_id(announcement_id, Announcement)
    await _require_announcement_branch_scope(db, tenant, announcement)
    jobs = (
        (
            await db.execute(
                select(NotificationJob).where(*_announcement_jobs(announcement))
            )
        )
        .scalars()
        .all()
    )
    results = []
    for job in jobs:
        job_recipients = (
            (
                await db.execute(
                    select(NotificationRecipient).where(
                        NotificationRecipient.notification_job_id == job.id
                    )
                )
            )
            .scalars()
            .all()
        )
        results.append(
            {
                "job_id": str(job.id),
                "channel": job.channel.value,
                "sent": sum(r.status == NotificationStatus.SENT for r in job_recipients),
                "failed": sum(r.status == NotificationStatus.FAILED for r in job_recipients),
                "pending": sum(r.status == NotificationStatus.PENDING for r in job_recipients),
                "error": safe_provider_error(next((r.error_message for r in job_recipients if r.error_message), None)),
            }
        )
    return success_response(results)


@router.post("/api/announcements/{announcement_id}/retry")
async def retry_announcement(
    announcement_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("announcement.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    announcement = await BaseRepository(db, tenant).get_by_id(announcement_id, Announcement)
    await _require_announcement_branch_scope(db, tenant, announcement)
    now = datetime.now(UTC)
    failed_recipient = select(NotificationRecipient.id).where(
        NotificationRecipient.notification_job_id == NotificationJob.id,
        NotificationRecipient.status == NotificationStatus.FAILED,
    ).exists()
    jobs = (await db.execute(
        update(NotificationJob).where(
            *_announcement_jobs(announcement),
            NotificationJob.status.in_((NotificationStatus.PENDING, NotificationStatus.FAILED)),
            or_(NotificationJob.locked_until.is_(None), NotificationJob.locked_until <= now),
            failed_recipient,
        ).values(
            status=NotificationStatus.PENDING, retry_count=0, scheduled_at=now,
            processed_at=None, locked_until=None, lock_token=None,
        ).returning(NotificationJob.id)
    )).scalars().all()
    retried = 0
    if jobs:
        recipients = await db.execute(update(NotificationRecipient).where(
            NotificationRecipient.notification_job_id.in_(jobs),
            NotificationRecipient.status == NotificationStatus.FAILED,
        ).values(status=NotificationStatus.PENDING, error_message=None, provider_response=None))
        retried = recipients.rowcount
    return success_response(
        {"announcement_id": str(announcement.id), "recipients_retried": retried},
        "Başarısız gönderimler yeniden kuyruğa alındı" if retried else "Kuyruğa alınabilecek başarısız gönderim bulunamadı",
    )


@router.put("/api/announcements/{announcement_id}")
async def update_announcement(
    announcement_id: UUID,
    body: AnnouncementCreate,
    tenant: TenantContext = Depends(PermissionChecker("announcement.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    announcement = await BaseRepository(db, tenant).get_by_id(announcement_id, Announcement, for_update=True)
    await _require_announcement_branch_scope(db, tenant, announcement)
    if announcement.status == AnnouncementStatus.SENT:
        raise ValidationException("Gönderilmiş duyuru düzenlenemez")
    branch_id, class_id, student_id = await announcement_target(db, tenant, body)
    announcement.title = body.title
    announcement.content = body.content
    announcement.audience = AnnouncementAudience(body.audience)
    announcement.channels = list(dict.fromkeys(body.channels))
    announcement.branch_id, announcement.class_id, announcement.student_id = branch_id, class_id, student_id
    return success_response({"id": str(announcement.id)}, "Duyuru güncellendi")


@router.delete("/api/announcements/{announcement_id}")
async def delete_announcement(
    announcement_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("announcement.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    announcement = await BaseRepository(db, tenant).get_by_id(announcement_id, Announcement)
    await _require_announcement_branch_scope(db, tenant, announcement)
    announcement.deleted_at = datetime.now(UTC)
    return success_response(message="Duyuru silindi")


@router.post("/api/notifications/send")
@limiter.limit("5/minute")
async def send_notification(
    request: Request,
    body: dict,
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    if not isinstance(body, dict):
        raise ValidationException("Bildirim içeriği geçersiz")
    try:
        channel = NotificationChannel(body.get("channel", "EMAIL"))
    except (TypeError, ValueError) as exc:
        raise ValidationException("Geçerli bir bildirim kanalı seçin") from exc
    raw_branch_id = body.get("branch_id")
    try:
        branch_id = UUID(str(raw_branch_id)) if raw_branch_id else None
    except (TypeError, ValueError) as exc:
        raise ValidationException("Geçerli bir şube seçin") from exc
    if not tenant.organization_id:
        raise ForbiddenException("Bildirim için kurum bağlamı gerekli")
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        if not allowed_branches:
            raise ForbiddenException("Bildirim göndermek için atanmış bir şube gerekir")
        if branch_id is None and len(allowed_branches) == 1:
            branch_id = next(iter(allowed_branches))
        if branch_id not in allowed_branches:
            raise ForbiddenException("Yalnız atanmış şubeye bildirim gönderebilirsiniz")
    if branch_id:
        await BaseRepository(db, tenant).require_related(branch_id, Branch)
    subject = body.get("subject", "")
    message_body = body.get("body", "")
    recipients = body.get("recipients")
    if (not isinstance(subject, str) or len(subject) > 255 or "\r" in subject or "\n" in subject):
        raise ValidationException("Bildirim başlığı geçersiz")
    if not isinstance(message_body, str) or not message_body.strip() or len(message_body) > 10000:
        raise ValidationException("Bildirim metni geçersiz")
    if not isinstance(recipients, list) or not 1 <= len(recipients) <= 100:
        raise ValidationException("1 ile 100 arasında alıcı seçin")
    allowed_recipients = await _allowed_notification_recipients(
        db, tenant, tenant.organization_id, branch_id, channel)
    normalized_recipients = []
    seen_addresses = set()
    for recipient in recipients:
        if not isinstance(recipient, dict):
            raise ValidationException("Alıcı kaydı geçersiz")
        address = recipient.get("address")
        name = recipient.get("name", "")
        if (not isinstance(address, str) or not address.strip() or len(address) > 255
            or "\r" in address or "\n" in address):
            raise ValidationException("Alıcı adresi geçersiz")
        if not isinstance(name, str) or len(name) > 200:
            raise ValidationException("Alıcı adı geçersiz")
        key = _notification_address_key(address, channel)
        contact = allowed_recipients.get(key) if key else None
        if contact is None:
            raise ForbiddenException("Alıcı seçilen kurum/şubenin kayıtlı iletişim listesinde bulunamadı")
        if key not in seen_addresses:
            normalized_recipients.append(contact)
            seen_addresses.add(key)
    job = NotificationJob(
        organization_id=tenant.organization_id,
        branch_id=branch_id,
        channel=channel,
        subject=subject,
        body=message_body,
        created_by=user.id,
    )
    db.add(job)
    await db.flush()
    for address, name in normalized_recipients:
        db.add(
            NotificationRecipient(
                notification_job_id=job.id,
                recipient_name=name,
                recipient_address=address,
            )
        )
    return success_response({"id": str(job.id)}, "Bildirim kuyruğa alındı")


@router.post("/api/notifications/templates")
async def create_template(
    body: dict,
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    template = MessageTemplate(
        organization_id=tenant.organization_id,
        code=body["code"],
        name=body["name"],
        channel=NotificationChannel(body["channel"]),
        subject=body.get("subject"),
        body_template=body["body_template"],
    )
    db.add(template)
    await db.flush()
    return success_response({"id": str(template.id)}, "Şablon oluşturuldu")


@router.put("/api/notifications/templates/{template_id}")
async def update_template(
    template_id: UUID,
    body: dict,
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = select(MessageTemplate).where(
        MessageTemplate.id == template_id,
        MessageTemplate.deleted_at.is_(None),
    )
    if not tenant.is_super_admin:
        query = query.where(MessageTemplate.organization_id == tenant.organization_id)
    template = (await db.execute(query)).scalar_one_or_none()
    if not template:
        raise NotFoundException()
    for key in ("name", "subject", "body_template", "is_active"):
        if key in body:
            setattr(template, key, body[key])
    return success_response(message="Şablon güncellendi")


@router.get("/api/notifications/templates/{template_id}")
async def get_template(
    template_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("notification.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    template = (
        await db.execute(
            select(MessageTemplate).where(
                MessageTemplate.id == template_id,
                MessageTemplate.deleted_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if not template:
        raise NotFoundException()
    if (
        not tenant.is_super_admin
        and template.organization_id is not None
        and template.organization_id != tenant.organization_id
    ):
        raise NotFoundException()
    return success_response(
        {
            "id": str(template.id),
            "code": template.code,
            "name": template.name,
            "channel": template.channel.value,
            "subject": template.subject,
            "body_template": template.body_template,
            "is_active": template.is_active,
        }
    )


@router.put("/api/settings/integrations")
async def update_integrations(
    body: IntegrationUpdate,
    tenant: TenantContext = Depends(PermissionChecker("settings.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    from app.application.services.platform_service import lock_organization
    from app.core.integration_config import merge_config
    from app.infrastructure.models.models import IntegrationProvider

    try:
        provider = IntegrationProvider(body.provider)
    except (ValueError, TypeError) as exc:
        raise ValidationException("Geçerli bir entegrasyon sağlayıcısı seçin") from exc
    if tenant.organization_id is None or body.organization_id not in (None, tenant.organization_id):
        raise ForbiddenException("Seçili kurum değişti")
    # Serialise both initial creation and partial updates in SQLite/PostgreSQL.
    # Re-read after the lock so concurrent requests merge the current JSON.
    await lock_organization(db, tenant.organization_id)
    result = await db.execute(
        select(IntegrationSetting).where(
            IntegrationSetting.organization_id == tenant.organization_id,
            IntegrationSetting.provider == provider,
        ).execution_options(populate_existing=True).with_for_update()
    )
    integration = result.scalar_one_or_none()
    current = integration.config if integration else {}
    config = merge_config(current, body.config)
    if body.expected_config is not None:
        if set(body.expected_config) != set(body.config):
            raise ValidationException("Değişen her entegrasyon alanı için önceki değeri gönderin")
        from app.core.integration_config import redact_config

        visible = redact_config(current)
        for key, previous in body.expected_config.items():
            if visible.get(key) not in (previous, body.config[key]):
                raise ConflictException("Entegrasyon alanı değişti. Güncel kaydı yükleyip tekrar deneyin")
    if integration is None:
        integration = IntegrationSetting(
            organization_id=tenant.organization_id, provider=provider, is_active=body.is_active,
        )
        db.add(integration)
    elif "is_active" in body.model_fields_set:
        integration.is_active = body.is_active
    integration.config = config
    integration.updated_by = user.id
    await db.flush()
    return success_response({"id": str(integration.id), "provider": provider.value,
                             "organization_id": str(tenant.organization_id)}, "Entegrasyon ayarları güncellendi")


@router.get("/api/announcements")
async def list_announcements(
    branch_id: UUID | None = None,
    status: AnnouncementStatus | None = None,
    limit: int | None = Query(None, ge=1, le=100),
    offset: int = Query(0, ge=0),
    tenant: TenantContext = Depends(PermissionChecker("announcement.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = select(Announcement).where(Announcement.deleted_at.is_(None))
    repo = BaseRepository(db, tenant)
    query = repo._org_filter(query, Announcement)
    query = repo._branch_filter(query, Announcement)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(Announcement.branch_id.in_(allowed_branches))
    if branch_id is not None:
        await repo.require_related(branch_id, Branch)
        query = query.where(or_(Announcement.branch_id == branch_id, Announcement.branch_id.is_(None)))
    if status is not None:
        query = query.where(Announcement.status == status)
    result = await db.execute(query.order_by(Announcement.created_at.desc(), Announcement.id).limit(limit).offset(offset))
    items = [item for item in result.scalars().all() if item is not None]
    return success_response(
        [
            {
                "id": str(a.id),
                "title": a.title,
                "content": a.content,
                "audience": a.audience.value,
                "branch_id": str(a.branch_id) if a.branch_id else None,
                "channels": a.channels,
                "status": a.status.value,
                "created_at": a.created_at.isoformat(),
            }
            for a in items
        ]
    )


@router.post("/api/announcements")
async def create_announcement(
    body: AnnouncementCreate,
    tenant: TenantContext = Depends(PermissionChecker("announcement.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    if not tenant.organization_id:
        raise ForbiddenException()
    branch_id, class_id, student_id = await announcement_target(db, tenant, body)
    announcement = Announcement(
        organization_id=tenant.organization_id, branch_id=branch_id, class_id=class_id, student_id=student_id,
        title=body.title, content=body.content, audience=AnnouncementAudience(body.audience),
        channels=list(dict.fromkeys(body.channels)), status=AnnouncementStatus.DRAFT, created_by=user.id,
    )
    db.add(announcement)
    await db.flush()
    return success_response({"id": str(announcement.id)}, "Duyuru oluşturuldu")


async def announcement_target(db: AsyncSession, tenant: TenantContext, body: AnnouncementCreate):
    org_id = tenant.organization_id
    repo = BaseRepository(db, tenant)
    branch = await repo.require_related(body.branch_id, Branch) if body.branch_id else None
    classroom = await repo.require_related(body.class_id, ClassRoom) if body.class_id else None
    student = await repo.require_related(body.student_id, Student) if body.student_id else None
    audience = AnnouncementAudience(body.audience)
    if audience == AnnouncementAudience.BRANCH_PARENTS and not branch:
        raise ValidationException("Şube hedefi zorunludur")
    if audience == AnnouncementAudience.CLASS_PARENTS and not classroom:
        raise ValidationException("Sınıf hedefi zorunludur")
    if audience == AnnouncementAudience.SINGLE_STUDENT and not student:
        raise ValidationException("Öğrenci hedefi zorunludur")
    if branch and branch.organization_id != org_id:
        raise ValidationException("Şube duyuru organizasyonuna ait değil")
    if classroom and (
        classroom.organization_id != org_id or (branch and classroom.branch_id != branch.id)
    ):
        raise ValidationException("Sınıf duyuru kapsamıyla eşleşmiyor")
    if student and (
        student.organization_id != org_id
        or (branch and student.branch_id != branch.id)
        or (classroom and student.class_id != classroom.id)
    ):
        raise ValidationException("Öğrenci duyuru kapsamıyla eşleşmiyor")
    branch_id = branch.id if branch else student.branch_id if student else classroom.branch_id if classroom else None
    if branch_id is None and not tenant.has_institution_wide_branch_access:
        raise ForbiddenException("Kurum geneline duyuru yetkiniz yok. Şube hedefi seçin.")
    return branch_id, classroom.id if classroom else None, student.id if student else None


@router.post("/api/announcements/{announcement_id}/send")
async def send_announcement(
    announcement_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("announcement.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    announcement = await BaseRepository(db, tenant).get_by_id(announcement_id, Announcement)
    await _require_announcement_branch_scope(db, tenant, announcement)

    async def previously_queued():
        jobs = (await db.execute(select(func.count()).select_from(NotificationJob).where(
            NotificationJob.reference_type == "announcement", NotificationJob.reference_id == announcement.id))).scalar_one()
        return success_response({"announcement_id": str(announcement.id), "jobs_created": jobs, "already_queued": True})

    if announcement.status == AnnouncementStatus.SENT:
        return await previously_queued()
    if announcement.status not in {AnnouncementStatus.DRAFT, AnnouncementStatus.SCHEDULED}:
        raise ConflictException("Bu duyuru sıraya alınamaz")
    channels = list(dict.fromkeys(announcement.channels))
    if not channels or any(channel not in {member.value for member in NotificationChannel} for channel in channels):
        raise ValidationException("Geçerli bir bildirim kanalı seçin")
    if (announcement.audience == AnnouncementAudience.BRANCH_PARENTS and not announcement.branch_id or
        announcement.audience == AnnouncementAudience.CLASS_PARENTS and not announcement.class_id or
        announcement.audience == AnnouncementAudience.SINGLE_STUDENT and not announcement.student_id):
        raise ValidationException("Duyuru hedefi eksik")
    parents_q = (
        select(Parent)
        .join(StudentParent)
        .join(Student, Student.id == StudentParent.student_id)
        .where(
            Parent.organization_id == announcement.organization_id,
            Student.organization_id == announcement.organization_id,
            Student.deleted_at.is_(None),
            Parent.deleted_at.is_(None),
            Parent.receive_notifications.is_(True),
        )
    )
    if announcement.branch_id:
        parents_q = parents_q.where(Student.branch_id == announcement.branch_id)
    if announcement.audience == AnnouncementAudience.CLASS_PARENTS:
        parents_q = parents_q.where(Student.class_id == announcement.class_id)
    elif announcement.audience == AnnouncementAudience.SINGLE_STUDENT:
        parents_q = parents_q.where(Student.id == announcement.student_id)
    result = await db.execute(parents_q.distinct())
    parents = result.scalars().all()
    targets = {}
    for channel in channels:
        addresses = {}
        for parent in parents:
            address = parent.email if channel == "EMAIL" else (
                (parent.whatsapp_phone if channel == "WHATSAPP" else parent.sms_phone) or parent.phone)
            if address and address.strip():
                addresses.setdefault(address.strip(), parent)
        if addresses:
            targets[channel] = addresses
    if not targets:
        raise ValidationException("Gönderim için uygun alıcı adresi bulunamadı")
    claimed = await db.execute(update(Announcement).where(Announcement.id == announcement.id,
        Announcement.status.in_([AnnouncementStatus.DRAFT, AnnouncementStatus.SCHEDULED]))
        .values(status=AnnouncementStatus.SENT, sent_at=datetime.now(UTC))
        .execution_options(synchronize_session=False))
    if claimed.rowcount != 1:
        return await previously_queued()
    for channel, addresses in targets.items():
        job = NotificationJob(
            organization_id=announcement.organization_id,
            branch_id=announcement.branch_id,
            channel=NotificationChannel(channel),
            subject=announcement.title,
            body=announcement.content,
            reference_type="announcement",
            reference_id=announcement.id,
            created_by=user.id,
        )
        db.add(job)
        await db.flush()
        for address, parent in addresses.items():
            db.add(
                NotificationRecipient(
                    notification_job_id=job.id,
                    parent_id=parent.id,
                    recipient_name=f"{parent.first_name} {parent.last_name}",
                    recipient_address=address,
                )
            )
    return success_response({"announcement_id": str(announcement.id), "jobs_created": len(targets), "already_queued": False},
        "Duyuru gönderim kuyruğuna alındı")


@router.get("/api/notifications")
async def list_notifications(
    tenant: TenantContext = Depends(PermissionChecker("notification.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = select(NotificationJob)
    repo = BaseRepository(db, tenant)
    query = repo._org_filter(query, NotificationJob)
    query = repo._branch_filter(query, NotificationJob)
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(NotificationJob.branch_id.in_(allowed_branches))
    result = await db.execute(query.order_by(NotificationJob.created_at.desc()).limit(50))
    jobs = result.scalars().all()
    valid_jobs = [job for job in jobs if job is not None]
    return success_response(
        [
            {
                "id": str(j.id),
                "title": j.subject or "Bildirim",
                "type": j.channel.value,
                "target_audience": j.reference_type or "ALL",
                "scheduled_for": j.scheduled_at.isoformat() if j.scheduled_at else None,
                "channel": j.channel.value,
                "status": j.status.value,
                "retry_count": j.retry_count,
                "created_at": j.created_at.isoformat(),
            }
            for j in valid_jobs
        ]
    )


@router.post("/api/notifications")
@limiter.limit("5/minute")
async def create_notification(
    request: Request,
    payload: NotificationCreate,
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    """Queue a manually created notification and resolve its intended recipients."""
    organization_id = tenant.organization_id
    if not organization_id:
        raise ValidationException("Bildirim oluşturmak için bir kurum seçilmelidir")

    branch_id = payload.branch_id
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        if not allowed_branches:
            raise ForbiddenException("Bildirim göndermek için atanmış bir şube gerekir")
        if branch_id is None and len(allowed_branches) == 1:
            branch_id = next(iter(allowed_branches))
        if branch_id not in allowed_branches:
            raise ForbiddenException("Yalnız atanmış şubeye bildirim gönderebilirsiniz")
    if branch_id:
        await BaseRepository(db, tenant).require_related(branch_id, Branch)

    scheduled_at = payload.scheduled_for or datetime.now(UTC)
    if scheduled_at.tzinfo is None:
        scheduled_at = scheduled_at.replace(tzinfo=UTC)

    recipients: dict[str, tuple[UUID | None, UUID | None, str, str]] = {}
    include_parents = payload.target_audience in {"ALL", "PARENTS", "STUDENTS"}
    include_staff = payload.target_audience in {"ALL", "STAFF"}

    if include_parents:
        parent_query = select(Parent).join(
            StudentParent, StudentParent.parent_id == Parent.id
        ).join(Student, Student.id == StudentParent.student_id).where(
            Parent.organization_id == organization_id,
            Student.organization_id == organization_id,
            Parent.deleted_at.is_(None),
            Student.deleted_at.is_(None),
            Parent.receive_notifications.is_(True),
        )
        if branch_id:
            parent_query = parent_query.where(Student.branch_id == branch_id)
        for parent in (await db.execute(parent_query)).scalars():
            address = (
                parent.email
                if payload.type == NotificationChannel.EMAIL
                else parent.whatsapp_phone
                if payload.type == NotificationChannel.WHATSAPP
                else parent.sms_phone or parent.phone
            )
            key = _notification_address_key(address, payload.type) if address else None
            if key:
                recipients.setdefault(key, (
                    parent.id, None, f"{parent.first_name} {parent.last_name}", address
                ))

    if include_staff:
        from app.core.tenant_guard import scope_filters, staff_scope

        scoped_tenant = replace(tenant, branch_ids=[branch_id]) if branch_id else tenant
        branches, _, _, users = scope_filters(scoped_tenant, None)
        staff_ids = staff_scope(scoped_tenant, branches, users)
        staff_query = select(User).where(
            User.organization_id == organization_id,
            User.deleted_at.is_(None),
            User.id.in_(staff_ids),
        )
        for staff_member in (await db.execute(staff_query)).scalars():
            address = (
                staff_member.email
                if payload.type == NotificationChannel.EMAIL
                else staff_member.phone
            )
            key = _notification_address_key(address, payload.type) if address else None
            if key:
                recipients.setdefault(key, (
                    None, staff_member.id,
                    f"{staff_member.first_name} {staff_member.last_name}", address
                ))

    if not recipients:
        raise ValidationException("Seçilen hedef kitle için bu kanalın iletişim bilgisi bulunamadı")
    if len(recipients) > 500:
        raise ValidationException("Tek seferde en fazla 500 alıcı seçilebilir")

    job = NotificationJob(
        organization_id=organization_id,
        branch_id=branch_id,
        channel=payload.type,
        subject=payload.title,
        body=payload.content,
        scheduled_at=scheduled_at,
        reference_type=payload.target_audience,
        created_by=user.id,
    )
    db.add(job)
    await db.flush()
    db.add_all([
        NotificationRecipient(
            notification_job_id=job.id,
            parent_id=parent_id,
            user_id=user_id,
            recipient_name=name,
            recipient_address=address,
        )
        for parent_id, user_id, name, address in recipients.values()
    ])

    await db.commit()
    return success_response(
        {"id": str(job.id), "recipient_count": len(recipients)},
        "Bildirim gönderim kuyruğuna alındı",
    )


@router.get("/api/notifications/branch-options")
async def notification_branch_options(
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    if not tenant.organization_id:
        raise ForbiddenException("Şube seçimi için bir kurum seçilmelidir")
    query = select(Branch.id, Branch.name).where(
        Branch.organization_id == tenant.organization_id,
        Branch.deleted_at.is_(None),
    )
    allowed_branches = await _allowed_branch_ids(db, tenant)
    if allowed_branches is not None:
        query = query.where(Branch.id.in_(allowed_branches))
    rows = (await db.execute(query.order_by(Branch.name, Branch.id).limit(200))).all()
    return success_response([{"id": str(row.id), "name": row.name} for row in rows])


@router.delete("/api/notifications/{job_id}")
async def delete_notification(
    job_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    job = await BaseRepository(db, tenant).get_by_id(job_id, NotificationJob)
    await _require_notification_branch_scope(db, tenant, job)
    if job.locked_until and job.locked_until.replace(tzinfo=UTC) > datetime.now(UTC):
        from app.core.exceptions import ConflictException
        raise ConflictException("İşlenen gönderim silinemez")
    recipients = await db.execute(
        select(NotificationRecipient).where(NotificationRecipient.notification_job_id == job.id)
    )
    for recipient in recipients.scalars():
        await db.delete(recipient)
    await db.delete(job)
    await db.commit()
    return success_response(message="Bildirim silindi")


@router.post("/api/notifications/{job_id}/retry")
async def retry_notification(
    job_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("notification.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    from app.application.services.outbox_service import require_retryable_reset_link

    job = await BaseRepository(db, tenant).get_by_id(job_id, NotificationJob, for_update=True)
    await _require_notification_branch_scope(db, tenant, job)
    from app.core.exceptions import ConflictException
    if job.status == NotificationStatus.SENT:
        raise ConflictException("Gönderilmiş bildirim yeniden gönderilemez")
    if job.locked_until and job.locked_until.replace(tzinfo=UTC) > datetime.now(UTC):
        raise ConflictException("Bildirim şu anda işleniyor")
    require_retryable_reset_link(job)
    recipients = (await db.execute(select(NotificationRecipient).where(NotificationRecipient.notification_job_id == job.id))).scalars().all()
    if not recipients:
        raise ConflictException("Bildirimin alıcı kaydı yok")
    for recipient in recipients:
        if recipient.status != NotificationStatus.SENT:
            recipient.status = NotificationStatus.PENDING
            recipient.error_message = None
    job.status = NotificationStatus.PENDING
    job.retry_count = 0
    job.scheduled_at = datetime.now(UTC)
    return success_response(message="Bildirim tekrar kuyruğa alındı")


@router.get("/api/notifications/templates")
async def list_templates(
    tenant: TenantContext = Depends(PermissionChecker("notification.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = select(MessageTemplate).where(MessageTemplate.deleted_at.is_(None))
    if not tenant.is_super_admin:
        query = query.where(
            (MessageTemplate.organization_id == tenant.organization_id)
            | MessageTemplate.organization_id.is_(None)
        )
    result = await db.execute(query)
    templates = result.scalars().all()
    return success_response(
        [
            {
                "id": str(t.id),
                "code": t.code,
                "name": t.name,
                "channel": t.channel.value,
            }
            for t in templates
        ]
    )


@router.get("/api/notifications/{job_id}")
async def get_notification(
    job_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("notification.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    job = await BaseRepository(db, tenant).get_by_id(job_id, NotificationJob)
    await _require_notification_branch_scope(db, tenant, job)
    recipients = (
        (
            await db.execute(
                select(NotificationRecipient).where(
                    NotificationRecipient.notification_job_id == job_id
                )
            )
        )
        .scalars()
        .all()
    )
    return success_response(
        {
            "id": str(job.id),
            "channel": job.channel.value,
            "status": job.status.value,
            "retry_count": job.retry_count,
            "body": "Şifre sıfırlama e-postası" if job.reference_type == "PASSWORD_RESET" else job.body,
            "recipients": [
                {
                    "address": recipient.recipient_address,
                    "status": recipient.status.value,
                    "error": safe_provider_error(recipient.error_message),
                }
                for recipient in recipients
            ],
        }
    )


@router.get("/api/settings")
async def get_settings(
    tenant: TenantContext = Depends(PermissionChecker("settings.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    if tenant.organization_id is None:
        raise ForbiddenException("Önce bir kurum seçin")
    query = select(AppSetting).where(AppSetting.organization_id == tenant.organization_id)
    result = await db.execute(query)
    settings = result.scalars().all()
    return success_response({s.setting_key: s.setting_value for s in settings})


@router.put("/api/settings")
async def update_settings(
    body: dict,
    tenant: TenantContext = Depends(PermissionChecker("settings.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    from app.application.services.platform_service import lock_organization

    if tenant.organization_id is None:
        raise ForbiddenException("Önce bir kurum seçin")
    await lock_organization(db, tenant.organization_id)
    for key, value in body.items():
        result = await db.execute(
            select(AppSetting).where(
                AppSetting.setting_key == key,
                AppSetting.organization_id == tenant.organization_id,
            )
        )
        setting = result.scalar_one_or_none()
        if setting:
            setting.setting_value = value
            setting.updated_by = user.id
        else:
            db.add(
                AppSetting(
                    organization_id=tenant.organization_id,
                    setting_key=key,
                    setting_value=value,
                    updated_by=user.id,
                )
            )
    return success_response(message="Ayarlar güncellendi")


@router.get("/api/settings/preferences")
async def get_organization_preferences(
    tenant: TenantContext = Depends(PermissionChecker("settings.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    return success_response(await read_preferences(db, tenant.organization_id))


@router.put("/api/settings/preferences")
async def put_organization_preferences(
    body: PreferencesUpdate,
    tenant: TenantContext = Depends(PermissionChecker("settings.write")),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    return success_response(await save_preferences(db, tenant.organization_id, user.id, body))


@router.get("/api/settings/integrations")
async def get_integrations(
    organization_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("settings.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    from app.core.integration_config import config_view

    if tenant.organization_id is None or organization_id not in (None, tenant.organization_id):
        raise ForbiddenException("Seçili kurum değişti")
    result = await db.execute(
        select(IntegrationSetting).where(
            IntegrationSetting.organization_id == tenant.organization_id
        )
    )
    integrations = result.scalars().all()
    records = []
    for integration in integrations:
        public_config, requires_review = config_view(integration.config)
        records.append({
            "id": str(integration.id),
            "organization_id": str(tenant.organization_id),
            "provider": integration.provider.value,
            "is_active": integration.is_active,
            "config": public_config,
            "requires_review": requires_review,
        })
    return success_response(records)
