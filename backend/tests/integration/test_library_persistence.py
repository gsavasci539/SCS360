"""Verify a durable book loan and return on disposable databases."""
from datetime import date
from uuid import uuid4

import pytest
from test_parent_homework_outbox import portal_db  # noqa: F401

from app.application.schemas.common import LibraryBookCreate, LibraryBorrowRequest
from app.application.services import library_service
from app.core.exceptions import ConflictException
from app.core.tenant import TenantContext
from app.infrastructure.models.models import LibraryBook, LibraryLoan


async def test_library_create_borrow_return_is_persistent_and_return_is_not_repeated(portal_db, monkeypatch):
    sessions, data = portal_db
    day = date(2027, 1, 4)
    monkeypatch.setattr(library_service, "school_today", lambda: day)
    student = data["children"][0]
    tenant = TenantContext(user_id=data["teacher"].id, organization_id=student.organization_id, is_super_admin=True)

    async with sessions() as db:
        created = await library_service.create_book(db, tenant, LibraryBookCreate(
            title=f"Lifecycle {uuid4()}", author="Test", category="Test", total_copies=1,
        ))
        body = LibraryBorrowRequest(book_id=created["id"], student_id=str(student.id),
            student_name="untrusted", student_number="untrusted", class_name="untrusted", duration_days=14)
        loan = await library_service.borrow(db, tenant, body)
        await db.commit()
    async with sessions() as db:
        rows = await library_service.loans(db, tenant)
        saved = next(row for row in rows if row["id"] == loan["id"])
        assert saved["student_name"] == f"{student.first_name} {student.last_name}"
        assert saved["status"] == "BORROWED"
        assert saved["borrow_date"] == day.isoformat() and saved["due_date"] == "2027-01-18"
        await library_service.return_book(db, tenant, loan["id"])
        await db.commit()
    async with sessions() as db:
        with pytest.raises(ConflictException):
            await library_service.return_book(db, tenant, loan["id"])
        await db.rollback()
        book = await db.get(LibraryBook, created["id"])
        assert book.available_copies == 1
        returned = await db.get(LibraryLoan, loan["id"])
        assert returned.return_date == day
