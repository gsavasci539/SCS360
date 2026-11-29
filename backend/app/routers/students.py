from fastapi import APIRouter, Depends, Query, HTTPException, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from datetime import UTC, datetime
from zipfile import BadZipFile, ZipFile
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field

from app.application.schemas import StudentCreate, StudentUpdate, StudentResponse
from app.repositories import StudentRepository
from app.core.database import get_db
from app.core.dependencies import get_current_user, get_tenant_context
from app.core.permissions import require_permission, PermissionChecker
from app.core.responses import success_response
from app.domain.entities.user import User
from app.core.tenant import TenantContext
from app.infrastructure.models.models import Branch, ClassRoom, GenderType, Student, StudentStatus
from app.core.student_access import accessible_student_ids, require_student_access
from app.core.tenant_guard import scope_filters

router = APIRouter(prefix="/api/students", tags=["Students"])


@router.post("", response_model=StudentResponse)
@require_permission("students.create")
async def create_student(
    student: StudentCreate,
    db: AsyncSession = Depends(get_db, scope="function"),
    current_user: User = Depends(get_current_user)
):
    repo = StudentRepository()
    student_data = student.model_dump(exclude={"parent_ids"})
    student_data["created_by"] = current_user.id
    student_data["organization_id"] = current_user.organization_id
    
    db_student = await repo.create(db, student_data)
    await db.commit()
    
    # TODO: Handle parent relationships
    
    return success_response(db_student, "Öğrenci oluşturuldu")


@router.get("", response_model=list[StudentResponse])
async def list_students(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    branch_id: Optional[UUID] = None,
    class_id: Optional[UUID] = None,
    search: Optional[str] = None,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("students.read"))
):
    repo = StudentRepository()
    
    allowed_ids = await accessible_student_ids(db, tenant)
    if allowed_ids is not None:
        if not allowed_ids:
            return success_response([])
        query = select(Student).where(
            Student.organization_id == tenant.organization_id,
            Student.deleted_at.is_(None),
            Student.id.in_(allowed_ids),
        )
        if branch_id:
            query = query.where(Student.branch_id == branch_id)
        if class_id:
            query = query.where(Student.class_id == class_id)
        if search:
            pattern = f"%{search.strip()}%"
            query = query.where((Student.first_name.ilike(pattern)) | (Student.last_name.ilike(pattern)) | (Student.student_number.ilike(pattern)))
        result = await db.execute(query.offset(skip).limit(limit))
        return success_response(result.scalars().all())
    
    # Non-parent users use normal filtering
    filters = {"organization_id": tenant.organization_id}
    if branch_id:
        filters["branch_id"] = branch_id
    if class_id:
        filters["class_id"] = class_id
    
    if search:
        students = await repo.search_students(
            db, tenant.organization_id, search, skip, limit
        )
    else:
        students = await repo.get_multi(db, skip, limit, filters)
    
    return success_response(students)


@router.get("/{student_id}", response_model=StudentResponse)
async def get_student(
    student_id: UUID,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("students.read"))
):
    repo = StudentRepository()
    student = await repo.get(db, student_id)
    
    if not student or student.organization_id != tenant.organization_id:
        return success_response(None, "Öğrenci bulunamadı", success=False)
    await require_student_access(db, tenant, student.id)
    
    return success_response(student)


@router.put("/{student_id}", response_model=StudentResponse)
async def update_student(
    student_id: UUID,
    student: StudentUpdate,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("students.write"))
):
    repo = StudentRepository()
    db_student = await repo.get(db, student_id)
    
    if not db_student or db_student.organization_id != tenant.organization_id:
        return success_response(None, "Öğrenci bulunamadı", success=False)
    await require_student_access(db, tenant, db_student.id)
    
    student_data = student.model_dump(exclude_unset=True, exclude={"parent_ids"})
    student_data["updated_by"] = tenant.user_id
    
    updated_student = await repo.update(db, db_student, student_data)
    
    # TODO: Handle parent relationships if provided
    
    return success_response(updated_student, "Öğrenci güncellendi")


@router.delete("/{student_id}")
async def delete_student(
    student_id: UUID,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("students.write"))
):
    repo = StudentRepository()
    db_student = await repo.get(db, student_id)
    
    if not db_student or db_student.organization_id != tenant.organization_id:
        return success_response(None, "Öğrenci bulunamadı", success=False)
    await require_student_access(db, tenant, db_student.id)
    
    await repo.soft_delete(db, student_id)
    
    return success_response(message="Öğrenci silindi")


# ==================== Excel Import/Export Endpoints ====================

_EXCEL_STUDENT_HEALTH_HEADERS = {
    "allergy", "allergies", "blood_group", "blood_type", "health_notes",
    "alerji", "alerjiler", "kan_grubu", "sağlik_notu", "sağlik_notlari",
}


@router.post("/import-excel")
@require_permission("students.import")
async def import_students_excel(
    file: UploadFile = File(...),
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(get_tenant_context),
):
    """Import general student roster data from Excel."""
    import pandas as pd
    import io

    from app.application.services.import_service import required

    if not tenant.organization_id:
        raise HTTPException(status_code=403, detail="Önce kurum çalışma alanı seçilmelidir")
    
    # Validate file type
    filename = (file.filename or "").lower()
    if not filename.endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Sadece Excel dosyaları (.xlsx, .xls) yüklenebilir")
    modern_workbook = filename.endswith(".xlsx")
    
    try:
        from app.core.config import get_settings

        max_upload_size = get_settings().max_upload_size_bytes
        contents = await file.read(max_upload_size + 1)
        if len(contents) > max_upload_size:
            raise HTTPException(status_code=413, detail="İçe aktarma dosyası boyut sınırını aşıyor")
        if modern_workbook:
            try:
                with ZipFile(io.BytesIO(contents)) as workbook:
                    members = workbook.infolist()
                    expanded_size = sum(member.file_size for member in members)
                    if len(members) > 1024 or expanded_size > 64 * 1024 * 1024:
                        raise HTTPException(status_code=413, detail="Excel arşivi işleme sınırını aşıyor")
            except HTTPException:
                raise
            except (BadZipFile, OSError, ValueError):
                raise HTTPException(status_code=400, detail="Excel dosyası okunamadı") from None
        try:
            df = pd.read_excel(
                io.BytesIO(contents),
                engine="openpyxl" if modern_workbook else "xlrd",
                dtype=str,
                keep_default_na=False,
                nrows=5001,
            )
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning(
                "student_excel_parse_failed exception_type=%s", type(exc).__name__
            )
            raise HTTPException(status_code=400, detail="Excel dosyası okunamadı") from None

        if len(df) > 5000:
            raise HTTPException(status_code=413, detail="Bir dosyada en fazla 5000 satır içe aktarılabilir")
        normalized_headers = {
            "_".join(str(column).casefold().replace("ı", "i").replace("-", " ").split())
            for column in df.columns
        }
        if normalized_headers & _EXCEL_STUDENT_HEALTH_HEADERS:
            raise HTTPException(status_code=400, detail="Öğrenci Excel dosyası sağlık bilgisi sütunları içeremez.")
        
        # Validate required columns
        required_columns = ['student_number', 'first_name', 'last_name', 'class_id']
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            raise HTTPException(
                status_code=400, 
                detail=f"Eksik sütunlar: {', '.join(missing_columns)}"
            )
        
        # Process students
        imported_students = []
        errors = []
        
        for index, row in df.iterrows():
            try:
                async with db.begin_nested():
                    class_id = UUID(required(row, "class_id"))
                    classroom = (await db.execute(select(ClassRoom).where(
                        ClassRoom.id == class_id,
                        ClassRoom.organization_id == tenant.organization_id,
                        ClassRoom.deleted_at.is_(None),
                        ClassRoom.is_active.is_(True),
                    ))).scalar_one_or_none()
                    if classroom is None:
                        raise ValueError("class_unavailable")

                    branch_value = row.get("branch_id", "").strip()
                    requested_branch_id = UUID(branch_value) if branch_value else classroom.branch_id
                    branch = (await db.execute(select(Branch).where(
                        Branch.id == requested_branch_id,
                        Branch.organization_id == tenant.organization_id,
                        Branch.deleted_at.is_(None),
                        Branch.is_active.is_(True),
                    ))).scalar_one_or_none()
                    if (
                        branch is None
                        or classroom.branch_id != branch.id
                        or (tenant.branch_ids and branch.id not in tenant.branch_ids)
                    ):
                        raise ValueError("branch_unavailable")

                    birth_date = row.get("birth_date", "").strip()
                    gender = row.get("gender", "").strip()
                    new_student = Student(
                        student_number=required(row, "student_number"),
                        first_name=required(row, "first_name"),
                        last_name=required(row, "last_name"),
                        class_id=classroom.id,
                        organization_id=tenant.organization_id,
                        branch_id=branch.id,
                        birth_date=pd.to_datetime(birth_date).date() if birth_date else None,
                        gender=GenderType(gender.upper()) if gender else None,
                        status=StudentStatus.ACTIVE,
                        created_by=tenant.user_id,
                    )
                    db.add(new_student)
                    await db.flush()
                imported_students.append({
                    "row": index + 2,  # Excel row number (1-indexed + header)
                    "student_id": str(new_student.id),
                    "student_number": new_student.student_number,
                    "name": f"{new_student.first_name} {new_student.last_name}",
                    "status": "SUCCESS"
                })
            except Exception:
                errors.append({
                    "row": index + 2,
                    "error": "Kayıt doğrulanamadı veya işlenemedi",
                })
        
        await db.commit()
        
        return success_response({
            "total_rows": len(df),
            "imported": len(imported_students),
            "failed": len(errors),
            "students": imported_students,
            "errors": errors
        }, f"{len(imported_students)} öğrenci başarıyla içe aktarıldı")
        
    except HTTPException:
        await db.rollback()
        raise
    except Exception:
        await db.rollback()
        raise HTTPException(status_code=500, detail="Excel içe aktarma işlemi tamamlanamadı") from None


@router.get("/export-excel")
async def export_students_excel(
    branch_id: Optional[UUID] = None,
    class_id: Optional[UUID] = None,
    db: AsyncSession = Depends(get_db, scope="function"),
    tenant: TenantContext = Depends(PermissionChecker("students.export")),
):
    """Export the scoped student roster without health information."""
    from fastapi.responses import StreamingResponse
    from io import BytesIO
    from openpyxl import Workbook

    if tenant.organization_id is None:
        raise HTTPException(status_code=403, detail="Önce kurum çalışma alanı seçilmelidir")

    accessible_ids = await accessible_student_ids(db, tenant)
    _, student_scope, _, _ = scope_filters(tenant, accessible_ids)
    # Select only the roster fields written to the workbook.
    columns = (
        Student.student_number, Student.first_name, Student.last_name,
        Student.class_id, Student.branch_id, Student.birth_date,
        Student.gender, Student.status, Student.created_at,
    )
    query = select(*columns).where(Student.id.in_(student_scope))
    if branch_id:
        query = query.where(Student.branch_id == branch_id)
    if class_id:
        query = query.where(Student.class_id == class_id)
    students = (await db.execute(query.order_by(Student.id).limit(10000))).all()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Öğrenciler"
    sheet.append([column.key for column in columns])
    for row_index, student in enumerate(students, start=2):
        values = (
            student.student_number, student.first_name, student.last_name,
            str(student.class_id) if student.class_id else None,
            str(student.branch_id), student.birth_date.isoformat() if student.birth_date else None,
            student.gender.value if student.gender else None, student.status.value,
            student.created_at.isoformat() if student.created_at else None,
        )
        for column_index, value in enumerate(values, start=1):
            if value is not None:
                # A user-supplied text value must remain text in the spreadsheet.
                sheet.cell(row=row_index, column=column_index, value=value).data_type = "s"

    output = BytesIO()
    workbook.save(output)
    output.seek(0)

    filename = f"students_export_{datetime.now(UTC).strftime('%Y%m%d_%H%M%S')}.xlsx"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )
