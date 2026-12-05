"""
Timetable/Schedule Builder Module API
Handles timetable slots, classroom assignments, and conflict detection
"""
from __future__ import annotations
from datetime import datetime
from typing import Optional, List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select, and_, or_, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.application.services.homework_service import class_scope
from app.core.database import get_db
from app.core.exceptions import ForbiddenException, NotFoundException
from app.core.student_access import accessible_student_ids, uses_relationship_scope
from app.infrastructure.models.models import ClassRoom as Class, Organization, Student
from app.core.responses import success_response
from app.core.permissions import PermissionChecker
from app.core.tenant import TenantContext
from app.domain.entities import (
    TimetableSlot, ClassroomAssignment, Timetable, User
)

router = APIRouter(prefix="/api/timetable", tags=["Timetable"])


async def timetable_classes(db: AsyncSession, tenant: TenantContext):
    if tenant.organization_id is None:
        raise ForbiddenException("Ders programı için kurum çalışma alanı seçin")
    query = class_scope(db, tenant)
    if uses_relationship_scope(tenant) and "parent" in tenant.role_slugs and not tenant.has_teacher_role:
        student_ids = await accessible_student_ids(db, tenant) or set()
        linked_classes = select(Student.class_id).where(
            Student.id.in_(student_ids), Student.organization_id == tenant.organization_id,
            Student.deleted_at.is_(None),
        )
        query = select(Class.id).where(Class.id.in_(linked_classes))
    return query.where(Class.organization_id == tenant.organization_id, Class.deleted_at.is_(None))


async def require_timetable_class(db: AsyncSession, tenant: TenantContext, class_id: UUID, *, lock=False):
    visible = await timetable_classes(db, tenant)
    query = select(Class).where(Class.id == class_id, Class.id.in_(visible))
    if lock:
        query = query.with_for_update()
    classroom = await db.scalar(query)
    if classroom is None:
        raise NotFoundException("Sınıf bulunamadı")
    return classroom


async def require_class_assignment(db: AsyncSession, assignment_id: UUID | None, class_id: UUID):
    if assignment_id is not None and await db.scalar(select(ClassroomAssignment.id).where(
        ClassroomAssignment.id == assignment_id, ClassroomAssignment.class_id == class_id,
        or_(ClassroomAssignment.teacher_id.is_(None), ClassroomAssignment.teacher_id.in_(
            select(User.id).join(Class, Class.organization_id == User.organization_id).where(
                Class.id == class_id, User.deleted_at.is_(None),
            )
        )),
    )) is None:
        raise NotFoundException("Sınıf ataması bulunamadı")


def require_slot_catalog_admin(tenant: TenantContext):
    # Slots have no tenant owner. Only platform administrators may change the shared catalog.
    if not tenant.is_super_admin:
        raise ForbiddenException("Ortak ders saati kataloğu yalnız platform yönetiminde değiştirilebilir")


# ==================== Schemas ====================

class TimetableSlotCreate(BaseModel):
    day: str = Field(..., description="MONDAY, TUESDAY, etc.")
    start_time: str = Field(..., description="HH:MM format")
    end_time: str = Field(..., description="HH:MM format")
    is_break: bool = Field(default=False)

class TimetableSlotResponse(BaseModel):
    id: UUID
    day: str
    start_time: str
    end_time: str
    is_break: bool
    created_at: datetime
    updated_at: datetime

class ClassroomAssignmentCreate(BaseModel):
    class_id: UUID
    teacher_id: Optional[UUID] = None
    subject_id: Optional[UUID] = None
    room_number: Optional[str] = None
    capacity: int = Field(default=30, ge=1)

class ClassroomAssignmentResponse(BaseModel):
    id: UUID
    class_id: UUID
    class_name: Optional[str]
    teacher_id: Optional[UUID]
    teacher_name: Optional[str]
    subject_id: Optional[UUID]
    room_number: Optional[str]
    capacity: int
    created_at: datetime
    updated_at: datetime

class TimetableCreate(BaseModel):
    class_id: UUID
    slot_id: UUID
    classroom_assignment_id: Optional[UUID] = None
    academic_year: str = Field(..., description="e.g., 2024-2025")
    semester: str = Field(default="FALL", description="FALL, SPRING, SUMMER")

class TimetableResponse(BaseModel):
    id: UUID
    class_id: UUID
    class_name: Optional[str]
    slot_id: UUID
    slot_day: Optional[str]
    slot_start_time: Optional[str]
    slot_end_time: Optional[str]
    classroom_assignment_id: Optional[UUID]
    teacher_name: Optional[str]
    subject_id: Optional[UUID]
    room_number: Optional[str]
    academic_year: str
    semester: str
    is_active: bool
    created_at: datetime
    updated_at: datetime

class ConflictCheckResponse(BaseModel):
    has_conflicts: bool
    conflicts: List[dict]
    message: str

class BulkTimetableSave(BaseModel):
    entries: List[TimetableCreate]
    academic_year: str
    semester: str = "FALL"


# ==================== Timetable Slots Endpoints ====================

@router.get("/slots")
async def get_timetable_slots(
    day: Optional[str] = Query(None, description="Filter by day"),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.read"))
):
    """Get all timetable slots"""
    query = select(TimetableSlot)
    
    if day:
        query = query.where(TimetableSlot.day == day.upper())
    
    query = query.order_by(TimetableSlot.day, TimetableSlot.start_time)
    
    result = await db.execute(query)
    slots = result.scalars().all()
    
    return success_response([
        {
            "id": str(slot.id),
            "day": slot.day,
            "start_time": slot.start_time.strftime("%H:%M"),
            "end_time": slot.end_time.strftime("%H:%M"),
            "is_break": slot.is_break,
            "created_at": slot.created_at.isoformat(),
            "updated_at": slot.updated_at.isoformat()
        }
        for slot in slots
    ])


@router.post("/slots")
async def create_timetable_slot(
    slot: TimetableSlotCreate,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.write"))
):
    """Create a new timetable slot"""
    require_slot_catalog_admin(tenant)
    # Validate time format
    try:
        start_time = datetime.strptime(slot.start_time, "%H:%M").time()
        end_time = datetime.strptime(slot.end_time, "%H:%M").time()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid time format. Use HH:MM")
    
    if end_time <= start_time:
        raise HTTPException(status_code=400, detail="End time must be after start time")
    
    new_slot = TimetableSlot(
        day=slot.day.upper(),
        start_time=start_time,
        end_time=end_time,
        is_break=slot.is_break
    )
    db.add(new_slot)
    await db.commit()
    await db.refresh(new_slot)
    
    return success_response({
        "id": str(new_slot.id),
        "day": new_slot.day,
        "start_time": new_slot.start_time.strftime("%H:%M"),
        "end_time": new_slot.end_time.strftime("%H:%M"),
        "is_break": new_slot.is_break,
        "created_at": new_slot.created_at.isoformat(),
        "updated_at": new_slot.updated_at.isoformat()
    })


@router.delete("/slots/{slot_id}")
async def delete_timetable_slot(
    slot_id: UUID,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.write"))
):
    """Delete a timetable slot"""
    require_slot_catalog_admin(tenant)
    result = await db.execute(
        select(TimetableSlot).where(TimetableSlot.id == slot_id)
    )
    slot = result.scalar_one_or_none()
    
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    
    await db.delete(slot)
    await db.commit()
    
    return success_response({"message": "Slot deleted successfully"})


@router.put("/slots/{slot_id}")
async def update_timetable_slot(
    slot_id: UUID,
    slot: TimetableSlotCreate,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.write"))
):
    """Update a timetable slot"""
    require_slot_catalog_admin(tenant)
    result = await db.execute(
        select(TimetableSlot).where(TimetableSlot.id == slot_id)
    )
    existing_slot = result.scalar_one_or_none()
    
    if not existing_slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    
    # Validate time format
    try:
        start_time = datetime.strptime(slot.start_time, "%H:%M").time()
        end_time = datetime.strptime(slot.end_time, "%H:%M").time()
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid time format. Use HH:MM")
    
    if end_time <= start_time:
        raise HTTPException(status_code=400, detail="End time must be after start time")
    
    existing_slot.day = slot.day.upper()
    existing_slot.start_time = start_time
    existing_slot.end_time = end_time
    existing_slot.is_break = slot.is_break
    
    await db.commit()
    
    return success_response({
        "id": str(existing_slot.id),
        "day": existing_slot.day,
        "start_time": existing_slot.start_time.strftime("%H:%M"),
        "end_time": existing_slot.end_time.strftime("%H:%M"),
        "is_break": existing_slot.is_break,
        "updated_at": existing_slot.updated_at.isoformat()
    }, "Slot güncellendi")


# ==================== Classroom Assignments Endpoints ====================

@router.get("/classroom-assignments")
async def get_classroom_assignments(
    class_id: Optional[UUID] = Query(None),
    teacher_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.read"))
):
    """Get classroom assignments"""
    visible = await timetable_classes(db, tenant)
    query = select(ClassroomAssignment).where(ClassroomAssignment.class_id.in_(visible))
    
    if class_id:
        query = query.where(ClassroomAssignment.class_id == class_id)
    if teacher_id:
        query = query.where(ClassroomAssignment.teacher_id == teacher_id)
    
    result = await db.execute(query)
    assignments = result.scalars().all()
    
    enriched_assignments = []
    for assignment in assignments:
        # Get class name
        class_name = None
        cls = None
        if assignment.class_id:
            class_result = await db.execute(
                select(Class).where(Class.id == assignment.class_id)
            )
            cls = class_result.scalar_one_or_none()
            if cls:
                class_name = cls.name
        
        # Get teacher name
        teacher_name = None
        teacher = None
        if assignment.teacher_id and cls is not None:
            teacher_result = await db.execute(
                select(User).where(
                    User.id == assignment.teacher_id, User.organization_id == cls.organization_id,
                    User.deleted_at.is_(None),
                )
            )
            teacher = teacher_result.scalar_one_or_none()
            if teacher:
                teacher_name = f"{teacher.first_name} {teacher.last_name}"
        
        enriched_assignments.append({
            "id": str(assignment.id),
            "class_id": str(assignment.class_id),
            "class_name": class_name,
            "teacher_id": str(teacher.id) if teacher else None,
            "teacher_name": teacher_name,
            "subject_id": str(assignment.subject_id) if assignment.subject_id else None,
            "room_number": assignment.room_number,
            "capacity": assignment.capacity,
            "created_at": assignment.created_at.isoformat(),
            "updated_at": assignment.updated_at.isoformat()
        })
    
    return success_response(enriched_assignments)


@router.post("/classroom-assignments")
async def create_classroom_assignment(
    assignment: ClassroomAssignmentCreate,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.write"))
):
    """Create a new classroom assignment"""
    classroom = await require_timetable_class(db, tenant, assignment.class_id)
    if assignment.teacher_id is not None and await db.scalar(select(User.id).where(
        User.id == assignment.teacher_id, User.organization_id == classroom.organization_id,
        User.deleted_at.is_(None),
    )) is None:
        raise NotFoundException("Öğretmen bulunamadı")
    new_assignment = ClassroomAssignment(
        class_id=assignment.class_id,
        teacher_id=assignment.teacher_id,
        subject_id=assignment.subject_id,
        room_number=assignment.room_number,
        capacity=assignment.capacity
    )
    db.add(new_assignment)
    await db.commit()
    await db.refresh(new_assignment)
    
    return success_response({
        "id": str(new_assignment.id),
        "class_id": str(new_assignment.class_id),
        "teacher_id": str(new_assignment.teacher_id) if new_assignment.teacher_id else None,
        "subject_id": str(new_assignment.subject_id) if new_assignment.subject_id else None,
        "room_number": new_assignment.room_number,
        "capacity": new_assignment.capacity,
        "created_at": new_assignment.created_at.isoformat(),
        "updated_at": new_assignment.updated_at.isoformat()
    })


# ==================== Timetable Endpoints ====================

@router.get("/classes/{class_id}")
async def get_class_timetable(
    class_id: UUID,
    academic_year: str = Query(..., description="e.g., 2024-2025"),
    semester: str = Query("FALL", description="FALL, SPRING, SUMMER"),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.read"))
):
    """Get timetable for a specific class"""
    classroom = await require_timetable_class(db, tenant, class_id)
    query = select(Timetable).where(
        and_(
            Timetable.class_id == class_id,
            Timetable.academic_year == academic_year,
            Timetable.semester == semester,
            Timetable.is_active == True
        )
    )
    
    result = await db.execute(query)
    timetables = result.scalars().all()
    
    enriched_timetables = []
    for timetable in timetables:
        # Get slot details
        slot_result = await db.execute(
            select(TimetableSlot).where(TimetableSlot.id == timetable.slot_id)
        )
        slot = slot_result.scalar_one_or_none()
        
        # Get classroom assignment details
        assignment = None
        teacher_name = None
        room_number = None
        if timetable.classroom_assignment_id:
            assignment_result = await db.execute(
                select(ClassroomAssignment).where(
                    ClassroomAssignment.id == timetable.classroom_assignment_id,
                    ClassroomAssignment.class_id == classroom.id,
                )
            )
            assignment = assignment_result.scalar_one_or_none()
            if assignment:
                room_number = assignment.room_number
                if assignment.teacher_id:
                    teacher_result = await db.execute(
                        select(User).where(
                            User.id == assignment.teacher_id, User.organization_id == classroom.organization_id,
                            User.deleted_at.is_(None),
                        )
                    )
                    teacher = teacher_result.scalar_one_or_none()
                    if teacher:
                        teacher_name = f"{teacher.first_name} {teacher.last_name}"
        
        enriched_timetables.append({
            "id": str(timetable.id),
            "class_id": str(timetable.class_id),
            "class_name": classroom.name,
            "slot_id": str(timetable.slot_id),
            "slot_day": slot.day if slot else None,
            "slot_start_time": slot.start_time.strftime("%H:%M") if slot else None,
            "slot_end_time": slot.end_time.strftime("%H:%M") if slot else None,
            "classroom_assignment_id": str(assignment.id) if assignment else None,
            "teacher_name": teacher_name,
            "subject_id": str(assignment.subject_id) if assignment and assignment.subject_id else None,
            "room_number": room_number,
            "academic_year": timetable.academic_year,
            "semester": timetable.semester,
            "is_active": timetable.is_active,
            "created_at": timetable.created_at.isoformat(),
            "updated_at": timetable.updated_at.isoformat()
        })
    
    return success_response(enriched_timetables)


@router.get("/teachers/{teacher_id}")
async def get_teacher_timetable(
    teacher_id: UUID,
    academic_year: str = Query(..., description="e.g., 2024-2025"),
    semester: str = Query("FALL", description="FALL, SPRING, SUMMER"),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.read"))
):
    """Get timetable for a specific teacher"""
    visible = await timetable_classes(db, tenant)
    if uses_relationship_scope(tenant) and tenant.has_teacher_role and tenant.user_id != teacher_id:
        raise ForbiddenException("Öğretmen programı için yetkiniz yok")
    if await db.scalar(select(User.id).where(
        User.id == teacher_id, User.organization_id == tenant.organization_id, User.deleted_at.is_(None),
    )) is None:
        raise NotFoundException("Öğretmen bulunamadı")
    # Get classroom assignments for this teacher
    assignment_result = await db.execute(
        select(ClassroomAssignment).where(
            ClassroomAssignment.teacher_id == teacher_id, ClassroomAssignment.class_id.in_(visible),
        )
    )
    assignments = assignment_result.scalars().all()
    
    assignment_ids = [a.id for a in assignments]
    
    if not assignment_ids:
        return success_response([])
    
    # Get timetables for these assignments
    query = select(Timetable).where(
        and_(
            Timetable.classroom_assignment_id.in_(assignment_ids),
            Timetable.class_id.in_(visible),
            Timetable.classroom_assignment_id.in_(select(ClassroomAssignment.id).where(
                ClassroomAssignment.class_id == Timetable.class_id,
            )),
            Timetable.academic_year == academic_year,
            Timetable.semester == semester,
            Timetable.is_active == True
        )
    )
    
    result = await db.execute(query)
    timetables = result.scalars().all()
    
    enriched_timetables = []
    for timetable in timetables:
        # Get slot details
        slot_result = await db.execute(
            select(TimetableSlot).where(TimetableSlot.id == timetable.slot_id)
        )
        slot = slot_result.scalar_one_or_none()
        
        # Get class name
        class_result = await db.execute(
            select(Class).where(Class.id == timetable.class_id)
        )
        cls = class_result.scalar_one_or_none()
        class_name = cls.name if cls else None
        
        enriched_timetables.append({
            "id": str(timetable.id),
            "class_id": str(timetable.class_id),
            "class_name": class_name,
            "slot_id": str(timetable.slot_id),
            "slot_day": slot.day if slot else None,
            "slot_start_time": slot.start_time.strftime("%H:%M") if slot else None,
            "slot_end_time": slot.end_time.strftime("%H:%M") if slot else None,
            "academic_year": timetable.academic_year,
            "semester": timetable.semester,
            "is_active": timetable.is_active
        })
    
    return success_response(enriched_timetables)


@router.post("/bulk-save")
async def bulk_save_timetable(
    request: BulkTimetableSave,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.write"))
):
    """Bulk save timetable entries with conflict checking"""
    organization_id = tenant.organization_id
    if request.entries:
        if organization_id is None:
            raise ForbiddenException("Ders programı için kurum çalışma alanı seçin")
        # Serialize teacher availability checks across classes in the organization.
        await db.execute(
            update(Organization).where(Organization.id == organization_id)
            .values(updated_at=Organization.updated_at)
        )
    for class_id in sorted({entry.class_id for entry in request.entries}):
        await require_timetable_class(db, tenant, class_id, lock=True)
    for entry in request.entries:
        await require_class_assignment(db, entry.classroom_assignment_id, entry.class_id)
        if await db.get(TimetableSlot, entry.slot_id) is None:
            raise NotFoundException("Ders saati bulunamadı")
    conflicts = []

    for entry in request.entries:
        existing_rows = (await db.scalars(select(Timetable).where(
            Timetable.class_id == entry.class_id,
            Timetable.slot_id == entry.slot_id,
            Timetable.academic_year == request.academic_year,
            Timetable.semester == request.semester,
        ).limit(2))).all()
        if len(existing_rows) > 1:
            conflicts.append({
                "entry": entry.model_dump(),
                "conflict": {
                    "type": "CLASS_CONFLICT",
                    "message": "Multiple lessons already exist for this class and time slot",
                },
            })
            continue

        existing = existing_rows[0] if existing_rows else None
        conflict = await check_conflict(
            db, entry.class_id, entry.slot_id, entry.classroom_assignment_id,
            request.academic_year, request.semester, organization_id,
            exclude_timetable_id=existing.id if existing else None,
        )

        if conflict:
            conflicts.append({
                "entry": entry.model_dump(),
                "conflict": conflict
            })
            continue

        if existing:
            existing.classroom_assignment_id = entry.classroom_assignment_id
            existing.is_active = True
        else:
            new_timetable = Timetable(
                class_id=entry.class_id,
                slot_id=entry.slot_id,
                classroom_assignment_id=entry.classroom_assignment_id,
                academic_year=request.academic_year,
                semester=request.semester,
                is_active=True
            )
            db.add(new_timetable)
        await db.flush()

    await db.commit()
    
    if conflicts:
        return success_response({
            "has_conflicts": True,
            "conflicts": conflicts,
            "message": f"{len(conflicts)} conflicts detected. Some entries were not saved."
        })
    
    return success_response({
        "has_conflicts": False,
        "conflicts": [],
        "message": "All entries saved successfully."
    })


@router.post("/check-conflict")
async def check_timetable_conflict(
    class_id: UUID,
    slot_id: UUID,
    classroom_assignment_id: Optional[UUID] = None,
    academic_year: str = Query(...),
    semester: str = Query("FALL"),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.read"))
):
    """Check for timetable conflicts"""
    await require_timetable_class(db, tenant, class_id)
    await require_class_assignment(db, classroom_assignment_id, class_id)
    if await db.get(TimetableSlot, slot_id) is None:
        raise NotFoundException("Ders saati bulunamadı")
    conflict = await check_conflict(
        db, class_id, slot_id, classroom_assignment_id, academic_year, semester, tenant.organization_id
    )
    
    if conflict:
        return success_response({
            "has_conflicts": True,
            "conflicts": [conflict],
            "message": "Conflict detected"
        })
    
    return success_response({
        "has_conflicts": False,
        "conflicts": [],
        "message": "No conflicts detected"
    })


@router.delete("/{timetable_id}")
async def delete_timetable_entry(
    timetable_id: UUID,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("timetable.write"))
):
    """Delete a timetable entry"""
    visible = await timetable_classes(db, tenant)
    result = await db.execute(
        select(Timetable).where(Timetable.id == timetable_id, Timetable.class_id.in_(visible))
    )
    timetable = result.scalar_one_or_none()
    
    if not timetable:
        raise HTTPException(status_code=404, detail="Timetable entry not found")
    
    await db.delete(timetable)
    await db.commit()
    
    return success_response({"message": "Timetable entry deleted successfully"})


# ==================== Helper Functions ====================

async def check_conflict(
    db: AsyncSession,
    class_id: UUID,
    slot_id: UUID,
    classroom_assignment_id: Optional[UUID],
    academic_year: str,
    semester: str,
    organization_id: UUID | None,
    *,
    exclude_timetable_id: UUID | None = None,
) -> Optional[dict]:
    """Check for timetable conflicts"""
    candidates = select(Timetable.id).where(
        Timetable.slot_id == slot_id,
        Timetable.academic_year == academic_year,
        Timetable.semester == semester,
        Timetable.is_active.is_(True),
    )
    if exclude_timetable_id is not None:
        candidates = candidates.where(Timetable.id != exclude_timetable_id)

    class_conflict = await db.scalar(
        candidates.where(Timetable.class_id == class_id).limit(1)
    )
    if class_conflict is not None:
        return {
            "type": "CLASS_CONFLICT",
            "message": "Class already has a lesson at this time slot",
        }

    if classroom_assignment_id is None:
        return None
    teacher_id = await db.scalar(select(ClassroomAssignment.teacher_id).where(
        ClassroomAssignment.id == classroom_assignment_id,
        ClassroomAssignment.class_id == class_id,
    ))
    if teacher_id is None:
        return None

    teacher_assignments = select(ClassroomAssignment.id).where(ClassroomAssignment.teacher_id == teacher_id)
    organization_classes = select(Class.id).where(
        Class.organization_id == organization_id, Class.deleted_at.is_(None),
    )
    teacher_conflict = await db.scalar(candidates.where(
        Timetable.classroom_assignment_id.in_(teacher_assignments),
        Timetable.class_id.in_(organization_classes),
    ).limit(1))
    if teacher_conflict is not None:
        return {
            "type": "TEACHER_CONFLICT",
            "message": "Teacher is already assigned at this time slot",
        }
    return None
