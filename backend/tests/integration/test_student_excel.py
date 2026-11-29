from datetime import UTC, datetime
from io import BytesIO

from openpyxl import load_workbook

from app.infrastructure.models.models import Branch, Permission, Role, Student, User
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
