from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from app.core.dates import school_today
from app.infrastructure.models.models import ClassRoom as Class
from typing import Optional, Literal
from pydantic import BaseModel, Field
from uuid import UUID
from datetime import UTC, datetime, date

from app.core.database import get_db
from app.core.dependencies import get_current_user, get_tenant_context
from app.core.permissions import require_permission, PermissionChecker
from app.core.responses import success_response
from app.domain.entities.user import User
from app.core.tenant import TenantContext
from app.infrastructure.reports import ReportService

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])

_DASHBOARD_FINANCE = ("finance.read", "finance.view_summary", "dashboard.financial")


def _dashboard_scope(repo, model):
    return repo._branch_filter(repo._org_filter(select(model), model), model)


@router.get("/summary")
async def get_dashboard_summary(
    branch_id: UUID | None = None,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("dashboard.read", "dashboard.view")),
):
    from sqlalchemy import func
    from app.infrastructure.models.models import Student, StudentStatus, Branch, Debt, DebtStatus, Payment, AttendanceRecord, AttendanceStatus
    from app.infrastructure.repositories.base import BaseRepository
    from datetime import UTC, time
    repo = BaseRepository(db, tenant)
    if branch_id is not None:
        await repo.require_related(branch_id, Branch)
    def scoped(model):
        query = _dashboard_scope(repo, model)
        return query if branch_id is None else query.where(model.branch_id == branch_id)
    async def count(query):
        return (await db.execute(select(func.count()).select_from(query.subquery()))).scalar_one()
    students = scoped(Student).where(Student.deleted_at.is_(None))
    classes = scoped(Class).where(Class.deleted_at.is_(None))
    branches = repo._org_filter(select(Branch), Branch).where(Branch.deleted_at.is_(None))
    if tenant.branch_ids and not tenant.is_super_admin:
        branches = branches.where(Branch.id.in_(tenant.branch_ids))
    today = school_today()
    attendance = scoped(AttendanceRecord).where(
        AttendanceRecord.attendance_date == today,
        AttendanceRecord.deleted_at.is_(None),
    )
    allowed_students = db.info.get("accessible_student_ids")
    if allowed_students is not None:
        attendance = attendance.where(AttendanceRecord.student_id.in_(allowed_students))
    attendance = attendance.with_only_columns(AttendanceRecord.status, func.count()).group_by(AttendanceRecord.status)
    attendance_counts = dict((await db.execute(attendance)).tuples().all())
    today_by_status = {
        f"{status.value.lower()}_today": attendance_counts.get(status, 0)
        for status in AttendanceStatus
    }
    summary = {"total_students": await count(students),
        "active_students": await count(students.where(Student.status == StudentStatus.ACTIVE)),
        "total_branches": await count(branches if branch_id is None else branches.where(Branch.id == branch_id)),
        "total_classes": await count(classes),
        **today_by_status, "attendance_total_today": sum(today_by_status.values())}
    if tenant.has_any_permission(_DASHBOARD_FINANCE):
        start = datetime.combine(today.replace(day=1), time.min, tzinfo=UTC)
        end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
        payments = (await db.execute(scoped(Payment).where(Payment.cancelled_at.is_(None),
            Payment.payment_date >= start, Payment.payment_date < end).with_only_columns(Payment.amount))).all()
        debts = (await db.execute(scoped(Debt).where(Debt.deleted_at.is_(None), Debt.status != DebtStatus.CANCELLED)
            .with_only_columns((Debt.amount - Debt.paid_amount).label("remaining_amount"), Debt.due_date))).all()
        summary.update(
            monthly_payments=float(sum(row.amount for row in payments)),
            pending_debt=float(sum(row.remaining_amount for row in debts if row.remaining_amount > 0 and row.due_date >= today)),
            overdue_debt=float(sum(row.remaining_amount for row in debts if row.remaining_amount > 0 and row.due_date < today)),
        )
    return success_response(summary)


@router.get("/charts")
async def get_dashboard_charts(
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("dashboard.read", "dashboard.view")),
):
    if not tenant.has_any_permission(_DASHBOARD_FINANCE):
        return success_response({"monthly_income": []})

    from sqlalchemy import extract, func
    from app.infrastructure.models.models import Payment
    from app.infrastructure.repositories.base import BaseRepository

    today = school_today()
    month_index = today.year * 12 + today.month - 1
    first_year, first_month = divmod(month_index - 5, 12)
    end_year, end_month = divmod(month_index + 1, 12)
    year = extract("year", Payment.payment_date)
    month = extract("month", Payment.payment_date)
    query = _dashboard_scope(BaseRepository(db, tenant), Payment).where(
        Payment.cancelled_at.is_(None),
        Payment.payment_date >= datetime(first_year, first_month + 1, 1, tzinfo=UTC),
        Payment.payment_date < datetime(end_year, end_month + 1, 1, tzinfo=UTC),
    ).with_only_columns(year, month, func.sum(Payment.amount)).group_by(year, month)
    totals = {(yr, mo): float(amount) for yr, mo, amount in (await db.execute(query)).all()}
    names = ("Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara")
    result = []
    for index in range(month_index - 5, month_index + 1):
        yr, mo = divmod(index, 12)
        result.append({"month": names[mo], "amount": totals.get((yr, mo + 1), 0.0)})
    return success_response({"monthly_income": result})


@router.get("/overview")
async def get_dashboard_overview(
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("dashboard.read", "dashboard.view")),
):
    summary = (await get_dashboard_summary(branch_id=None, db=db, tenant=tenant))["data"]
    marked = summary["present_today"] + summary["absent_today"]
    summary["attendance_rate"] = round(summary["present_today"] / marked * 100, 1) if marked else 0

    if tenant.has_any_permission(_DASHBOARD_FINANCE):
        from sqlalchemy import func
        from app.infrastructure.models.models import Debt, DebtStatus, Payment
        from app.infrastructure.repositories.base import BaseRepository

        repo = BaseRepository(db, tenant)
        debt = Debt.amount - Debt.paid_amount
        dues = _dashboard_scope(repo, Debt).where(
            Debt.deleted_at.is_(None), Debt.status != DebtStatus.CANCELLED, debt > 0
        ).with_only_columns(func.sum(debt))
        payments = _dashboard_scope(repo, Payment).where(
            Payment.cancelled_at.is_(None)
        ).with_only_columns(func.sum(Payment.amount))
        summary["total_debt"] = float(await db.scalar(dues) or 0)
        summary["total_payments"] = float(await db.scalar(payments) or 0)
    return success_response(summary)


@router.get("/recent-activity")
async def get_recent_activity(
    limit: int = Query(10, ge=1, le=50),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("dashboard.read", "dashboard.view")),
):
    from app.infrastructure.models.models import AuditLog
    from app.infrastructure.repositories.base import BaseRepository

    if not tenant.has_permission("audit.read"):
        raise HTTPException(status_code=403, detail="Denetim kaydı okuma yetkisi gerekli")
    query = _dashboard_scope(BaseRepository(db, tenant), AuditLog)
    if not tenant.has_institution_wide_branch_access:
        query = query.where(AuditLog.branch_id.in_(tenant.branch_ids))
    query = query.with_only_columns(
        AuditLog.id, AuditLog.action, AuditLog.entity_type, AuditLog.branch_id, AuditLog.created_at
    ).order_by(AuditLog.created_at.desc(), AuditLog.id).limit(limit)
    return success_response([dict(row) for row in (await db.execute(query)).mappings()])


@router.get("/upcoming-events")
async def get_upcoming_events(
    limit: int = Query(5, ge=1, le=20),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("dashboard.read", "dashboard.view")),
):
    from app.infrastructure.models.models import Announcement, AnnouncementStatus, Debt, DebtStatus
    from app.infrastructure.repositories.base import BaseRepository

    repo = BaseRepository(db, tenant)
    data = {"announcements": [], "upcoming_payments": []}
    if tenant.has_any_permission(("announcement.read", "announcements.read")):
        announcements = _dashboard_scope(repo, Announcement).where(
            Announcement.deleted_at.is_(None),
            Announcement.status == AnnouncementStatus.SCHEDULED,
            Announcement.scheduled_at >= datetime.now(UTC),
        ).order_by(Announcement.scheduled_at, Announcement.id).limit(limit)
        data["announcements"] = (await db.scalars(announcements)).all()

    if tenant.has_any_permission(_DASHBOARD_FINANCE):
        debts = _dashboard_scope(repo, Debt).where(
            Debt.deleted_at.is_(None), Debt.status != DebtStatus.CANCELLED,
            Debt.due_date >= school_today(), Debt.amount > Debt.paid_amount,
        ).with_only_columns(
            Debt.id, Debt.student_id, Debt.branch_id, Debt.debt_type, Debt.due_date, Debt.amount, Debt.paid_amount, Debt.status
        ).order_by(Debt.due_date, Debt.id).limit(limit)
        data["upcoming_payments"] = [dict(row) for row in (await db.execute(debts)).mappings()]
    return success_response(data)


@router.get("/financial-summary")
@require_permission("dashboard.financial")
async def get_financial_summary(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user)
):
    """Get financial summary for dashboard"""
    
    report_service = ReportService(db)
    report = await report_service.get_financial_report(
        current_user.organization_id,
        None,
        start_date,
        end_date
    )
    
    return success_response(report)


@router.get("/attendance-summary")
@require_permission("dashboard.attendance")
async def get_attendance_summary(
    class_id: Optional[UUID] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user)
):
    """Get attendance summary for dashboard"""
    
    report_service = ReportService(db)
    report = await report_service.get_attendance_report(
        current_user.organization_id,
        class_id,
        start_date,
        end_date
    )
    
    return success_response(report)


# ==================== OWNER DASHBOARD ENDPOINTS ====================

@router.get("/owner/dashboard/overview")
@require_permission("branch.view_all")
async def get_owner_dashboard_overview(
    academic_year_id: Optional[UUID] = None,
    date_range: Optional[str] = None,
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user)
):
    """Get consolidated dashboard overview for Owner/Kurum Sahibi"""
    
    from app.repositories import (
        StudentRepository,
        ClassRepository,
        DebtRepository,
        PaymentRepository,
        AttendanceRepository
    )
    from app.infrastructure.models.models import Branch
    
    student_repo = StudentRepository()
    class_repo = ClassRepository()
    debt_repo = DebtRepository()
    payment_repo = PaymentRepository()
    attendance_repo = AttendanceRepository()
    
    # Get all branches
    result = await db.execute(
        select(Branch).where(Branch.organization_id == current_user.organization_id)
    )
    branches = result.scalars().all()
    
    # Calculate totals across all branches
    total_students = 0
    total_active_students = 0
    total_classes = 0
    total_staff = 0
    total_capacity = 0
    total_debt = 0
    total_collected = 0
    
    branch_metrics = []
    
    for branch in branches:
        # Branch specific metrics
        branch_students = await student_repo.count(db, {"branch_id": branch.id})
        branch_active_students = await student_repo.count(db, {"branch_id": branch.id, "status": "active"})
        branch_classes = await class_repo.count(db, {"branch_id": branch.id})
        
        # Financial metrics
        try:
            branch_debts = await debt_repo.get_by_branch(db, branch.id)
            branch_debt_total = sum(d.remaining_amount for d in branch_debts if d.remaining_amount > 0)
        except:
            branch_debt_total = 0
        
        try:
            branch_payments = await payment_repo.get_by_branch(db, branch.id)
            branch_collected = sum(p.amount for p in branch_payments if p.status == "completed")
        except:
            branch_collected = 0
        
        # Attendance rate for today
        today = school_today()
        present_count = 0
        absent_count = 0
        try:
            branch_classes_result = await db.execute(
                select(Class).where(Class.branch_id == branch.id)
            )
            branch_classes_list = branch_classes_result.scalars().all()
            
            for cls in branch_classes_list:
                class_attendance = await attendance_repo.get_by_class_and_date(
                    db, cls.id, datetime(today.year, today.month, today.day)
                )
                present_count += len([a for a in class_attendance if a.status == "present"])
                absent_count += len([a for a in class_attendance if a.status == "absent"])
        except:
            pass
        
        attendance_rate = round(present_count / (present_count + absent_count) * 100, 1) if (present_count + absent_count) > 0 else 0
        
        branch_metrics.append({
            "branch_id": str(branch.id),
            "branch_name": branch.name,
            "students": branch_students,
            "active_students": branch_active_students,
            "classes": branch_classes,
            "capacity": branch.capacity,
            "occupancy_rate": round(branch_active_students / branch.capacity * 100, 1) if branch.capacity > 0 else 0,
            "debt_total": float(branch_debt_total),
            "collected": float(branch_collected),
            "attendance_rate": attendance_rate
        })
        
        # Add to totals
        total_students += branch_students
        total_active_students += branch_active_students
        total_classes += branch_classes
        total_capacity += branch.capacity
        total_debt += branch_debt_total
        total_collected += branch_collected
    
    # Calculate collection rate
    collection_rate = round(total_collected / (total_collected + total_debt) * 100, 1) if (total_collected + total_debt) > 0 else 0
    
    return success_response({
        "total_students": total_students,
        "total_active_students": total_active_students,
        "total_branches": len(branches),
        "total_classes": total_classes,
        "total_capacity": total_capacity,
        "occupancy_rate": round(total_active_students / total_capacity * 100, 1) if total_capacity > 0 else 0,
        "total_debt": float(total_debt),
        "total_collected": float(total_collected),
        "collection_rate": collection_rate,
        "branch_metrics": branch_metrics
    })


@router.get("/owner/branches/metrics-comparison")
@require_permission("branch.view_all")
async def get_branches_metrics_comparison(
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user)
):
    """Get metrics comparison across all branches for Owner"""
    
    from app.repositories import (
        StudentRepository,
        ClassRepository,
        DebtRepository,
        PaymentRepository,
        AttendanceRepository
    )
    from app.infrastructure.models.models import Branch
    
    student_repo = StudentRepository()
    class_repo = ClassRepository()
    debt_repo = DebtRepository()
    payment_repo = PaymentRepository()
    attendance_repo = AttendanceRepository()
    
    result = await db.execute(
        select(Branch).where(Branch.organization_id == current_user.organization_id)
    )
    branches = result.scalars().all()
    
    comparison_data = []
    
    for branch in branches:
        # Get student metrics
        students = await student_repo.count(db, {"branch_id": branch.id})
        active_students = await student_repo.count(db, {"branch_id": branch.id, "status": "active"})
        
        # Get class metrics
        classes = await class_repo.count(db, {"branch_id": branch.id})
        
        # Get financial metrics
        try:
            debts = await debt_repo.get_by_branch(db, branch.id)
            debt_total = sum(d.remaining_amount for d in debts if d.remaining_amount > 0)
        except:
            debt_total = 0
        
        try:
            payments = await payment_repo.get_by_branch(db, branch.id)
            collected = sum(p.amount for p in payments if p.status == "completed")
        except:
            collected = 0
        
        # Get attendance metrics for last 30 days
        from datetime import timedelta
        thirty_days_ago = school_today() - timedelta(days=30)
        
        attendance_rate = 0
        try:
            branch_classes_result = await db.execute(
                select(Class).where(Class.branch_id == branch.id)
            )
            branch_classes_list = branch_classes_result.scalars().all()
            
            total_present = 0
            total_absent = 0
            
            for cls in branch_classes_list:
                # Get attendance for this period
                class_attendance = await attendance_repo.get_by_class_and_date_range(
                    db, cls.id, thirty_days_ago, school_today()
                )
                total_present += len([a for a in class_attendance if a.status == "present"])
                total_absent += len([a for a in class_attendance if a.status == "absent"])
            
            attendance_rate = round(total_present / (total_present + total_absent) * 100, 1) if (total_present + total_absent) > 0 else 0
        except:
            pass
        
        comparison_data.append({
            "branch_id": str(branch.id),
            "branch_name": branch.name,
            "students": students,
            "active_students": active_students,
            "classes": classes,
            "debt_total": float(debt_total),
            "collected": float(collected),
            "attendance_rate": attendance_rate,
            "occupancy_rate": round(active_students / branch.capacity * 100, 1) if branch.capacity > 0 else 0
        })
    
    return success_response(comparison_data)


@router.get("/owner/financial-trends")
@require_permission("finance.view_summary")
async def get_owner_financial_trends(
    interval: str = Query("monthly", description="monthly, quarterly, yearly"),
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user)
):
    """Get financial trends across all branches for Owner"""

    from app.repositories import PaymentRepository
    from app.domain.entities.payment import Payment
    from sqlalchemy import func, extract, select
    from app.infrastructure.models.models import Branch

    payment_repo = PaymentRepository()

    # Get all branches
    result = await db.execute(
        select(Branch).where(Branch.organization_id == current_user.organization_id)
    )
    branches = result.scalars().all()
    branch_ids = [b.id for b in branches]

    # Determine date range based on interval
    from datetime import timedelta
    if interval == "monthly":
        months = 12
        date_format = "%Y-%m"
    elif interval == "quarterly":
        months = 24
        date_format = "%Y-Q%q"
    else:  # yearly
        months = 36
        date_format = "%Y"

    trends = []

    for i in range(months):
        # Calculate date for this period
        current_date = datetime.utcnow() - timedelta(days=30 * i)

        if interval == "monthly":
            period_start = current_date.replace(day=1)
            if period_start.month == 12:
                period_end = period_start.replace(year=period_start.year + 1, month=1, day=1) - timedelta(days=1)
            else:
                period_end = period_start.replace(month=period_start.month + 1, day=1) - timedelta(days=1)
            period_label = period_start.strftime("%Y-%m")
        elif interval == "quarterly":
            quarter = (period_start.month - 1) // 3 + 1
            period_start = period_start.replace(month=((quarter - 1) * 3 + 1), day=1)
            if quarter == 4:
                period_end = period_start.replace(year=period_start.year + 1, month=1, day=1) - timedelta(days=1)
            else:
                period_end = period_start.replace(month=(quarter * 3 + 1), day=1) - timedelta(days=1)
            period_label = f"{period_start.year}-Q{quarter}"
        else:  # yearly
            period_start = current_date.replace(month=1, day=1)
            period_end = period_start.replace(year=period_start.year + 1, month=1, day=1) - timedelta(days=1)
            period_label = str(period_start.year)

        # Get payments for this period across all branches
        try:
            result = await db.execute(
                select(func.sum(Payment.amount))
                .where(
                    Payment.organization_id == current_user.organization_id,
                    Payment.payment_date >= period_start,
                    Payment.payment_date <= period_end,
                    Payment.status == "completed"
                )
            )
            amount = result.scalar() or 0
        except:
            amount = 0

        trends.append({
            "period": period_label,
            "amount": float(amount),
            "start_date": period_start.isoformat(),
            "end_date": period_end.isoformat()
        })

    # Reverse to show chronological order
    trends.reverse()

    return success_response({
        "interval": interval,
        "trends": trends
    })


# ==================== ADMIN DASHBOARD ENDPOINTS ====================

@router.get("/branch-summary")
@require_permission("dashboard.view")
async def get_branch_summary(
    branch_id: UUID,
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user)
):
    """Get branch summary statistics for Admin"""

    from app.repositories import (
        StudentRepository,
        ClassRepository,
        DebtRepository,
        PaymentRepository,
        AttendanceRepository
    )
    from app.infrastructure.models.models import Branch

    student_repo = StudentRepository()
    class_repo = ClassRepository()
    debt_repo = DebtRepository()
    payment_repo = PaymentRepository()
    attendance_repo = AttendanceRepository()

    # Verify branch access
    result = await db.execute(
        select(Branch).where(Branch.id == branch_id)
    )
    branch = result.scalar_one_or_none()

    if not branch:
        raise HTTPException(status_code=404, detail="Şube bulunamadı")

    # Get counts
    total_students = await student_repo.count(db, {"branch_id": branch_id})
    active_students = await student_repo.count(db, {"branch_id": branch_id, "status": "active"})
    total_classes = await class_repo.count(db, {"branch_id": branch_id})

    # Get financial summary
    try:
        debts = await debt_repo.get_by_branch(db, branch_id)
        total_debt = sum(d.remaining_amount for d in debts if d.remaining_amount > 0)
        pending_debt = sum(d.remaining_amount for d in debts if d.remaining_amount > 0 and d.status == "pending")
        overdue_debt = sum(d.remaining_amount for d in debts if d.remaining_amount > 0 and d.due_date < datetime.utcnow())
    except:
        total_debt = 0
        pending_debt = 0
        overdue_debt = 0

    try:
        payments = await payment_repo.get_by_branch(db, branch_id)
        daily_payments = sum(p.amount for p in payments if p.status == "completed" and p.payment_date and p.payment_date.date() == school_today())
    except:
        daily_payments = 0

    # Get today's attendance
    today = school_today()
    present_today = 0
    absent_today = 0
    excused_today = 0
    late_today = 0

    try:
        for cls in await class_repo.get_active_classes(db, branch_id):
            class_attendance = await attendance_repo.get_by_class_and_date(
                db, cls.id, datetime(today.year, today.month, today.day)
            )
            present_today += len([a for a in class_attendance if a.status == "present"])
            absent_today += len([a for a in class_attendance if a.status == "absent"])
            excused_today += len([a for a in class_attendance if a.status == "excused"])
            late_today += len([a for a in class_attendance if a.status == "late"])
    except:
        pass

    return success_response({
        "branch_id": str(branch_id),
        "branch_name": branch.name,
        "total_students": total_students,
        "active_students": active_students,
        "total_classes": total_classes,
        "present_today": present_today,
        "absent_today": absent_today,
        "excused_today": excused_today,
        "late_today": late_today,
        "attendance_rate": round(present_today / (present_today + absent_today) * 100, 1) if (present_today + absent_today) > 0 else 0,
        "total_debt": float(total_debt),
        "pending_debt": float(pending_debt),
        "overdue_debt": float(overdue_debt),
        "daily_payments": float(daily_payments)
    })


@router.get("/daily-stats")
@require_permission("dashboard.view")
async def get_daily_stats(
    branch_id: UUID,
    date: Optional[date] = None,
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user),
):
    from sqlalchemy import func, cast, String
    from app.infrastructure.models.models import Branch, AttendanceRecord, DailyDevelopmentReport, Student
    branch = (await db.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if branch is None:
        raise HTTPException(status_code=404, detail="Şube bulunamadı")
    target_date = date or school_today()
    normalized_status = func.upper(cast(AttendanceRecord.status, String))
    rows = (await db.execute(select(normalized_status, func.count()).where(
        AttendanceRecord.branch_id == branch_id, AttendanceRecord.attendance_date == target_date,
        AttendanceRecord.deleted_at.is_(None)).group_by(normalized_status))).all()
    counts = {getattr(status, "value", status): count for status, count in rows}
    total = sum(counts.values())
    meal_rows = (await db.execute(select(DailyDevelopmentReport.meal_status, func.count())
        .join(Student, Student.id == DailyDevelopmentReport.student_id)
        .where(Student.branch_id == branch_id, Student.deleted_at.is_(None),
            DailyDevelopmentReport.date == target_date).group_by(DailyDevelopmentReport.meal_status))).all()
    meals = dict(meal_rows)
    return success_response({"branch_id": str(branch_id), "date": target_date.isoformat(),
        "attendance": {"present": counts.get("PRESENT", 0), "absent": counts.get("ABSENT", 0),
            "excused": counts.get("EXCUSED", 0), "late": counts.get("LATE", 0),
            "half_day": counts.get("HALF_DAY", 0), "total": total,
            "rate": round(counts.get("PRESENT", 0) / total * 100, 1) if total else 0},
        "meals": {"full": meals.get("ALL", 0), "half": meals.get("HALF", 0), "none": meals.get("NONE", 0),
            "total": sum(meals.values())}})


@router.get("/pending-actions")
@require_permission("dashboard.view")
async def get_pending_actions(
    branch_id: UUID,
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user),
    tenant: TenantContext = Depends(get_tenant_context),
):
    from sqlalchemy import func, or_, cast, String
    from app.domain.entities.health import MedicationSchedule
    from app.infrastructure.models.models import Branch, Debt, Student, OperationalRecord
    from app.application.services.excuse_service import serialize
    branch = (await db.execute(select(Branch).where(Branch.id == branch_id))).scalar_one_or_none()
    if branch is None:
        raise HTTPException(status_code=404, detail="Şube bulunamadı")
    today = school_today()
    medicine_count, medicine = 0, []
    if tenant.has_permission("health.read"):
        from app.application.services.infirmary_service import status_expression
        medicine_query = select(MedicationSchedule, Student).join(Student, MedicationSchedule.student_id == Student.id).where(
            Student.branch_id == branch_id, Student.deleted_at.is_(None), MedicationSchedule.is_active.is_(True),
            MedicationSchedule.updated_by.is_(None), MedicationSchedule.start_date <= today,
            or_(MedicationSchedule.end_date.is_(None), MedicationSchedule.end_date >= today), status_expression() == "PENDING")
        medicine_count = (await db.execute(medicine_query.with_only_columns(func.count()).order_by(None))).scalar_one()
        medicine_rows = (await db.execute(medicine_query.order_by(MedicationSchedule.created_at.desc()).limit(10))).all()
        medicine = [{"id": str(row.id), "student_id": str(row.student_id),
            "student_name": f"{student.first_name} {student.last_name}", "medicine_name": row.medication_name,
            "dosage": row.dosage, "time_to_give": row.frequency, "created_at": row.created_at.isoformat()}
            for row, student in medicine_rows]
    excuse_count, excuses = 0, []
    if tenant.has_permission("students.write"):
        excuse_query = select(OperationalRecord).where(OperationalRecord.kind == "STUDENT_EXCUSE",
            OperationalRecord.branch_id == branch_id, OperationalRecord.status == "PENDING")
        excuse_count = (await db.execute(excuse_query.with_only_columns(func.count()).select_from(OperationalRecord))).scalar_one()
        excuses = [serialize(row) for row in (await db.execute(excuse_query.order_by(
            OperationalRecord.created_at.desc()).limit(10))).scalars()]
    debt_count, debts = 0, []
    if tenant.has_permission("finance.read"):
        debt_query = select(Debt).where(Debt.branch_id == branch_id, Debt.deleted_at.is_(None),
            Debt.due_date < today, Debt.amount > Debt.paid_amount)
        debt_count = (await db.execute(debt_query.with_only_columns(func.count()).select_from(Debt))).scalar_one()
        debt_items = debt_query.with_only_columns(cast(Debt.id, String).label("id"),
            cast(Debt.student_id, String).label("student_id"), (Debt.amount - Debt.paid_amount).label("remaining_amount"), Debt.due_date)
        debts = [{"id": str(row.id), "student_id": str(row.student_id), "amount": float(row.remaining_amount),
            "due_date": row.due_date.isoformat(), "days_overdue": (today - row.due_date).days}
            for row in (await db.execute(debt_items.order_by(Debt.due_date).limit(10))).all()]
    return success_response({"branch_id": str(branch_id),
        "medicine_requests": {"count": medicine_count, "items": medicine},
        "excuse_requests": {"count": excuse_count, "items": excuses},
        "overdue_debts": {"count": debt_count, "items": debts},
        "total_pending": medicine_count + excuse_count + debt_count})


class ExcuseReview(BaseModel):
    status: Literal["APPROVED", "REJECTED"]
    comment: str | None = Field(None, max_length=2000)


@router.put("/excuse-requests/{request_id}")
async def review_excuse_request(
    request_id: UUID,
    body: ExcuseReview,
    tenant: TenantContext = Depends(PermissionChecker("students.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    from app.application.services import excuse_service
    return success_response(await excuse_service.review(db, tenant, request_id, body.status, body.comment),
        "Mazeret talebi değerlendirildi")
