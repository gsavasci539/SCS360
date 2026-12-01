from sqlalchemy import select

from test_material_files import headers, materials_client  # noqa: F401
from test_parent_homework_outbox import portal_db  # noqa: F401

from app.core.web_session import ACCESS_COOKIE
from app.infrastructure.models.models import Branch, Parent, Permission, Role, Student, StudentParent, User, UserBranch, UserRole


async def test_parent_contacts_follow_assignments_and_preserve_authorized_reads(materials_client):
    client, sessions, data = materials_client
    org_id = data["org"].id
    parent_user, teacher, branch = data["user"], data["teacher"], data["branch"]

    async with sessions() as db:
        read_permission = Permission(code="parents.read", name="Read parent contacts", module="parents")
        read_role = Role(name="Parent contact reader", slug="contact_reader", organization_id=org_id, permissions=[read_permission])
        owner_role = Role(name="Owner", slug="owner", organization_id=org_id)
        unassigned = User(email="unassigned@test.invalid", password_hash="unused", first_name="Unassigned", last_name="Test", organization_id=org_id)
        branch_staff = User(email="branch@test.invalid", password_hash="unused", first_name="Branch", last_name="Test", organization_id=org_id)
        owner = User(email="owner@test.invalid", password_hash="unused", first_name="Owner", last_name="Test", organization_id=org_id)
        other_branch = Branch(name="Second campus", organization_id=org_id)
        db.add_all([read_role, owner_role, unassigned, branch_staff, owner, other_branch])
        await db.flush()
        db.add_all([UserRole(user_id=user.id, role_id=read_role.id) for user in (unassigned, branch_staff, parent_user, teacher)])
        db.add_all([UserRole(user_id=owner.id, role_id=owner_role.id), UserBranch(user_id=branch_staff.id, branch_id=branch.id)])

        own = await db.scalar(select(Parent).where(Parent.user_id == parent_user.id))
        own_unlinked = Parent(user_id=parent_user.id, organization_id=org_id, first_name="Own unlinked", last_name="Test")
        same_branch = Parent(organization_id=org_id, first_name="Same branch", last_name="Test")
        other_campus = Parent(organization_id=org_id, first_name="Other campus", last_name="Test")
        foreign = Parent(organization_id=data["stranger"].organization_id, first_name="Other institution", last_name="Test")
        same_branch_child = Student(organization_id=org_id, branch_id=branch.id, class_id=data["other_class"].id, first_name="Other class", last_name="Test")
        other_campus_child = Student(organization_id=org_id, branch_id=other_branch.id, first_name="Other campus", last_name="Test")
        db.add_all([own_unlinked, same_branch, other_campus, foreign, same_branch_child, other_campus_child])
        await db.flush()
        db.add_all([
            StudentParent(parent_id=same_branch.id, student_id=same_branch_child.id),
            StudentParent(parent_id=other_campus.id, student_id=other_campus_child.id),
            StudentParent(parent_id=foreign.id, student_id=data["stranger"].id),
        ])
        await db.commit()

    async def listed_ids(auth, **params):
        response = await client.get("/api/parents", headers=auth, params=params)
        assert response.status_code == 200
        assert response.json()["success"] is True
        return {item["id"] for item in response.json()["data"]}

    assert await listed_ids(headers(unassigned)) == set()
    assert await listed_ids(headers(unassigned), search="Test") == set()
    assert await listed_ids(headers(branch_staff), search="Test") == {str(own.id), str(same_branch.id)}
    assert await listed_ids(headers(teacher)) == {str(own.id)}
    assert await listed_ids(headers(parent_user)) == {str(own.id), str(own_unlinked.id)}
    web_cookie = headers(owner)["Authorization"].removeprefix("Bearer ")
    assert await listed_ids({"Cookie": f"{ACCESS_COOKIE}={web_cookie}"}) == {
        str(own.id), str(own_unlinked.id), str(same_branch.id), str(other_campus.id),
    }

    visible = await client.get(f"/api/parents/{own.id}", headers=headers(branch_staff))
    assert visible.status_code == 200 and visible.json()["data"]["id"] == str(own.id)
    outside_scope = await client.get(f"/api/parents/{own.id}", headers=headers(unassigned))
    assert outside_scope.status_code == 200
    assert outside_scope.json()["success"] is False and outside_scope.json()["data"] is None
