from datetime import UTC, date, datetime
from io import BytesIO

import xlwt
from openpyxl import Workbook, load_workbook
from sqlalchemy import select

from app.infrastructure.models.models import Branch, ClassRoom, GenderType, Permission, Role, Student, User
from app.infrastructure.storage import tabular_import
from test_material_files import headers, materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401


async def test_student_excel_exports_only_scoped_roster_columns(materials_client):
    client, sessions, data = materials_client
    org_id = data["org"].id
    branch_id = data["branch"].id
    async with sessions() as db:
        export_role = Role(name="Test exporter", slug="staff", organization_id=org_id, permissions=[
            Permission(code="students.export", name="Export students", module="students"),
        ])
        exporter = User(first_name="Roster", last_name="Exporter", email="roster@test.invalid", password_hash="unused",
            organization_id=org_id, branches=[await db.get(Branch, branch_id)], roles=[export_role])
        other_branch = Branch(name="Other branch", organization_id=org_id)
        db.add_all([exporter, other_branch])
        await db.flush()
        student = await db.get(Student, data["children"][0].id)
        student.student_number = "=1+1"
        student.health_notes = "Synthetic private health note"
        db.add_all([
            Student(first_name="Another", last_name="Branch", organization_id=org_id, branch_id=other_branch.id),
            Student(first_name="Archived", last_name="Student", organization_id=org_id, branch_id=branch_id,
                deleted_at=datetime.now(UTC)),
        ])
        await db.commit()

    url = "/api/students/export-excel"
    assert (await client.get(url, headers=headers(data["user"]))).status_code == 403
    response = await client.get(url, headers=headers(exporter))
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store, max-age=0"
    workbook = load_workbook(BytesIO(response.content))
    try:
        sheet = workbook["Öğrenciler"]
        heading, *rows = list(sheet.values)
        assert heading == ("student_number", "first_name", "last_name", "class_id", "branch_id", "birth_date",
            "gender", "status", "created_at")
        assert {row[1] for row in rows} == {"Child0", "Child1"}
        number_cell = next(row[0] for row in sheet.iter_rows(min_row=2) if row[1].value == "Child0")
        assert number_cell.value == "=1+1" and number_cell.data_type == "s"
        assert all("Synthetic private health note" not in row for row in rows)
    finally:
        workbook.close()


def excel_upload(columns, rows):
    workbook = Workbook()
    workbook.active.append(columns)
    for row in rows:
        workbook.active.append(row)
    contents = BytesIO()
    workbook.save(contents)
    workbook.close()
    return {"file": ("registry.xlsx", contents.getvalue(),
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}


def legacy_xls_upload(columns, row):
    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Students")
    for row_index, values in enumerate((columns, row)):
        for column_index, value in enumerate(values):
            sheet.write(row_index, column_index, value)
    contents = BytesIO()
    workbook.save(contents)
    return {"file": ("registry.xls", contents.getvalue(), "application/vnd.ms-excel")}


async def test_legacy_xls_student_import_preserves_roster_privacy(materials_client):
    client, sessions, data = materials_client
    org_id = data["org"].id
    async with sessions() as db:
        role = Role(name="Test XLS importer", slug="staff", organization_id=org_id, permissions=[
            Permission(code=code, name=code, module="students") for code in ("students.import", "students.write")
        ])
        importer = User(first_name="Roster", last_name="Importer", email="legacy-xls@test.invalid",
            password_hash="unused", organization_id=org_id, branches=[await db.get(Branch, data["branch"].id)], roles=[role])
        db.add(importer)
        await db.commit()

    columns = ("student_number", "first_name", "last_name", "class_id")
    row = ("00021", "Synthetic", "Student", str(data["classroom"].id))
    url = "/api/students/import-excel"
    rejected = await client.post(url, headers=headers(importer), files=legacy_xls_upload(
        (*columns, "health_notes"), ("00022", *row[1:], "Synthetic private health note"),
    ))
    assert rejected.status_code == 400
    assert "Synthetic private health note" not in rejected.text
    unsupported = await client.post("/api/import/students", headers=headers(importer), files=legacy_xls_upload(columns, row))
    assert unsupported.status_code == 400
    assert unsupported.json()["detail"] == "İzin verilen dosya biçimleri .xlsx, .csv."
    response = await client.post(url, headers=headers(importer), files=legacy_xls_upload(columns, row))
    assert response.status_code == 200
    assert response.json()["data"]["imported"] == 1
    async with sessions() as db:
        saved = (await db.scalars(select(Student).where(Student.student_number.in_(("00021", "00022"))))).all()
    assert [(student.student_number, student.health_notes) for student in saved] == [("00021", None)]


async def test_student_excel_imports_scoped_roster_and_refuses_health_columns(materials_client):
    client, sessions, data = materials_client
    org_id, branch_id = data["org"].id, data["branch"].id
    class_id = data["classroom"].id
    async with sessions() as db:
        role = Role(name="Test importer", slug="staff", organization_id=org_id, permissions=[
            Permission(code="students.import", name="Import students", module="students"),
        ])
        importer = User(first_name="Roster", last_name="Importer", email="roster-import@test.invalid",
            password_hash="unused", organization_id=org_id, branches=[await db.get(Branch, branch_id)], roles=[role])
        other_branch = Branch(name="Other branch", organization_id=org_id)
        db.add_all([importer, other_branch])
        await db.flush()
        other_class = ClassRoom(name="Unassigned class", organization_id=org_id, branch_id=other_branch.id)
        db.add(other_class)
        await db.commit()

    url = "/api/students/import-excel"
    columns = ("student_number", "first_name", "last_name", "class_id", "branch_id", "birth_date", "gender")
    accepted_row = ("00012", "Local", "Student", str(class_id), None, date(2010, 6, 15), "female")
    payload = excel_upload(columns, [
        accepted_row,
        ("00013", "Other", "Branch", str(other_class.id), str(other_branch.id), None, None),
        ("00014", "", "Incomplete", str(class_id), str(branch_id), None, None),
        ("00015", "Next", "Student", str(class_id), str(branch_id), None, None),
    ])
    assert (await client.post(url, files=payload, headers=headers(data["user"]))).status_code == 403
    authorization = headers(importer)
    rejected_number = "00016"
    for health_header in ("allergies", " Sağlık Notu ", "BLOOD-GROUP"):
        rejected = await client.post(url, headers=authorization, files=excel_upload((*columns, health_header), [
            (rejected_number, *accepted_row[1:], "Synthetic private health note"),
        ]))
        assert rejected.status_code == 400
        assert rejected.json()["detail"] == "Öğrenci içe aktarma dosyası sağlık bilgisi sütunları içeremez."
        assert "Synthetic private health note" not in rejected.text

    response = await client.post(url, files=payload, headers=authorization)
    assert response.status_code == 200
    result = response.json()["data"]
    assert (result["total_rows"], result["imported"], result["failed"]) == (4, 2, 2)
    assert [row["row"] for row in result["errors"]] == [3, 4]
    async with sessions() as db:
        imported = (await db.scalars(select(Student).where(Student.student_number.is_not(None)))).all()
    students = {student.student_number: student for student in imported}
    assert set(students) == {"00012", "00015"}
    assert students["00012"].birth_date == date(2010, 6, 15)
    assert students["00012"].gender is GenderType.FEMALE
    assert all(student.organization_id == org_id and student.branch_id == branch_id and student.class_id == class_id
        and student.created_by == importer.id and student.health_notes is None for student in imported)


async def test_shared_student_import_accepts_csv_and_xlsx_with_common_limits(materials_client, monkeypatch):
    client, sessions, data = materials_client
    org_id = data["org"].id
    branch_id, class_id = str(data["branch"].id), str(data["classroom"].id)
    async with sessions() as db:
        role = Role(name="Roster importer", slug="staff", organization_id=org_id, permissions=[
            Permission(code=code, name=code, module="students") for code in ("students.write", "students.import")
        ])
        importer = User(first_name="Roster", last_name="Importer", email="shared-import@test.invalid",
            password_hash="unused", organization_id=org_id, branches=[await db.get(Branch, data["branch"].id)], roles=[role])
        db.add(importer)
        await db.commit()

    shared_url, legacy_url = "/api/import/students", "/api/students/import-excel"
    auth = headers(importer)
    columns = ("student_number", "first_name", "last_name", "class_id", "branch_id")

    def csv_upload(csv_columns, rows):
        contents = "\n".join(",".join(row) for row in (csv_columns, *rows))
        return {"file": ("template.csv", contents.encode("utf-8-sig"), "text/csv")}

    csv_row = ("00021", "Temel", "Kayıt", class_id, branch_id)
    xlsx_row = ("00022", "Temel", "Liste", class_id, branch_id)
    for file in (csv_upload(columns, [csv_row]), excel_upload(columns, [xlsx_row])):
        result = await client.post(shared_url, headers=auth, files=file)
        assert result.status_code == 200
        assert result.json()["data"]["imported"] == 1
        assert result.json()["data"]["errors"] == []

    limited_row = ("00023", "Sınır", "Kaydı", class_id, branch_id)
    health_columns = (*columns, "health_notes")
    health_rows = [(*limited_row, "Synthetic private health note")]
    for file in (csv_upload(health_columns, health_rows), excel_upload(health_columns, health_rows)):
        rejected = await client.post(shared_url, headers=auth, files=file)
        assert rejected.status_code == 400
        assert "sağlık bilgisi" in rejected.json()["detail"]
        assert "Synthetic private health note" not in rejected.text

    with monkeypatch.context() as limits:
        limits.setattr(tabular_import, "MAX_IMPORT_ROWS", 1)
        rejected = await client.post(shared_url, headers=auth, files=csv_upload(columns, [limited_row, xlsx_row]))
        assert rejected.status_code == 413
        assert "en fazla 1 satır" in rejected.json()["detail"]

    with monkeypatch.context() as limits:
        limits.setattr(tabular_import, "MAX_XLSX_MEMBERS", 1)
        rejected = await client.post(shared_url, headers=auth, files=excel_upload(columns, [limited_row]))
        assert rejected.status_code == 413
        assert "Excel arşivi" in rejected.json()["detail"]

    with monkeypatch.context() as limits:
        limits.setattr(tabular_import, "MAX_XLSX_EXPANDED_BYTES", 1)
        rejected = await client.post(legacy_url, headers=auth, files=excel_upload(columns, [limited_row]))
        assert rejected.status_code == 413
        assert "Excel arşivi" in rejected.json()["detail"]

    async with sessions() as db:
        numbers = (await db.scalars(select(Student.student_number).where(Student.student_number.is_not(None)))).all()
    assert set(numbers) == {"00021", "00022"}
