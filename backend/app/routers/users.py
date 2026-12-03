from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from pydantic import BaseModel, ConfigDict, Field

from app.application.schemas.common import (
    BranchAssignRequest,
    RoleAssignRequest,
    UserCreate,
    UserUpdate,
)
from app.application.services.auth_service import AuthService
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.exceptions import ConflictException, ForbiddenException, ValidationException
from app.core.permissions import PermissionChecker
from app.core.responses import paginate, success_response
from app.core.security import hash_password
from app.core.tenant import INSTITUTION_ADMIN_ROLE_SLUGS, TenantContext
from app.infrastructure.models.models import Branch, Organization, Role, User, UserBranch, UserRole, UserStatus
from app.infrastructure.repositories.base import BaseRepository

router = APIRouter(tags=["Users"])


def require_account_access(user, tenant):
    if user.is_super_admin and not tenant.is_super_admin:
        raise ForbiddenException("Platform hesabını yalnız ana yönetici düzenleyebilir")


def can_manage_owner_accounts(tenant):
    return tenant.is_super_admin or tenant.platform_admin or tenant.is_organization_owner


def can_change_role(tenant, role):
    if role.slug in {"super_admin", "superadmin"}:
        return False
    if role.slug == "owner" and not can_manage_owner_accounts(tenant):
        return False
    if role.slug in INSTITUTION_ADMIN_ROLE_SLUGS and not tenant.has_institution_wide_branch_access:
        return False
    return all(tenant.has_permission(permission.code) for permission in role.permissions)


async def access_ids(db, model, identifier):
    table = model.__table__
    column = table.c.role_id if model is UserRole else table.c.branch_id
    return set((await db.scalars(select(column).where(table.c.user_id == identifier))).all())


async def require_account_branch_scope(db, tenant, user_id):
    if tenant.has_institution_wide_branch_access and not tenant.branch_ids:
        return
    current_branches = await access_ids(db, UserBranch, user_id)
    if current_branches - set(tenant.branch_ids) or (
        not current_branches and await access_ids(db, UserRole, user_id)
    ):
        raise ForbiddenException("Yalnız şube kapsamınızdaki kullanıcıların erişimini düzenleyebilirsiniz")


async def require_account_security_mutation_access(db, tenant, user):
    if can_manage_owner_accounts(tenant):
        return
    await require_account_branch_scope(db, tenant, user.id)
    roles = await db.scalars(
        select(Role).join(UserRole, UserRole.role_id == Role.id)
        .options(selectinload(Role.permissions))
        .where(
            UserRole.user_id == user.id,
            Role.deleted_at.is_(None),
            (Role.organization_id == user.organization_id) | Role.organization_id.is_(None),
        )
        .order_by(Role.id)
        .with_for_update(of=Role)
    )
    if any(not can_change_role(tenant, role) for role in roles):
        raise ForbiddenException("Yetki kapsamınızı aşan hesabın erişimini değiştiremezsiniz")


async def lock_user_account(db, tenant, user_id):
    user = await BaseRepository(db, tenant).get_by_id(user_id, User, for_update=True)
    require_account_access(user, tenant)
    accounts = User.__table__
    await db.execute(update(accounts).where(accounts.c.id == user.id).values(updated_at=accounts.c.updated_at))
    return user


async def lock_user_access(db, tenant, user_id):
    user = await lock_user_account(db, tenant, user_id)
    await require_account_branch_scope(db, tenant, user_id)
    return user


def user_dict(u: User, roles: list[dict] | None = None) -> dict:
    return {
        "id": str(u.id),
        "email": u.email,
        "first_name": u.first_name,
        "last_name": u.last_name,
        "phone": u.phone,
        "position": u.position,
        "department": u.department,
        "status": u.status.value,
        "organization_id": str(u.organization_id) if u.organization_id else None,
        "is_super_admin": u.is_super_admin,
        "roles": roles if roles is not None else [{"id": str(r.id), "name": r.name, "slug": r.slug} for r in u.roles],
    }


@router.get("/api/users")
async def list_users(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=1000),
    search: str | None = None,
    branch_id: UUID | None = None,
    tenant: TenantContext = Depends(PermissionChecker("user.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    query = select(User).where(User.deleted_at.is_(None))
    repo = BaseRepository(db, tenant)
    if not tenant.is_super_admin:
        query = query.where(User.organization_id == tenant.organization_id, User.is_super_admin.is_(False))
    user_branches = UserBranch.__table__
    if branch_id is not None:
        await repo.get_by_id(branch_id, Branch)
        query = query.where(User.id.in_(select(user_branches.c.user_id).where(user_branches.c.branch_id == branch_id)))
    if search:
        query = query.where(
            User.first_name.ilike(f"%{search}%")
            | User.last_name.ilike(f"%{search}%")
            | User.email.ilike(f"%{search}%")
        )
    items, total = await repo.paginate(query.order_by(User.last_name, User.first_name, User.id), page, page_size)
    roles_by_user = {account.id: [] for account in items}
    if items:
        members, roles, accounts = UserRole.__table__, Role.__table__, User.__table__
        assigned = await db.execute(select(members.c.user_id, roles.c.id, roles.c.name, roles.c.slug)
            .join(roles, roles.c.id == members.c.role_id).join(accounts, accounts.c.id == members.c.user_id)
            .where(members.c.user_id.in_(roles_by_user), roles.c.deleted_at.is_(None),
                (roles.c.organization_id == accounts.c.organization_id) | roles.c.organization_id.is_(None))
            .order_by(roles.c.name, roles.c.id))
        for member, identifier, name, slug in assigned:
            roles_by_user[member].append({"id": str(identifier), "name": name, "slug": slug})
    return success_response(paginate([user_dict(account, roles_by_user[account.id]) for account in items], total, page, page_size))


@router.get("/api/users/options")
async def user_options(organization_id: UUID | None = None, tenant: TenantContext = Depends(PermissionChecker("user.write")), db: AsyncSession = Depends(get_db, scope="function")):
    target = organization_id or tenant.organization_id
    if target and not tenant.can_access_organization(target):
        raise ForbiddenException()
    orgs = select(Organization).where(Organization.deleted_at.is_(None))
    if not tenant.is_super_admin:
        orgs = orgs.where(Organization.id == tenant.organization_id)
    organizations = (await db.execute(orgs.order_by(Organization.name, Organization.id).limit(1000))).scalars().all()
    roles, branches = [], []
    if target:
        await BaseRepository(db, tenant).require_related(target, Organization)
        roles = (await db.execute(select(Role).options(selectinload(Role.permissions)).where(
            Role.deleted_at.is_(None), (Role.organization_id == target) | Role.organization_id.is_(None)
        ).order_by(Role.name, Role.id))).scalars().all()
        branches = (await db.execute(select(Branch).where(Branch.deleted_at.is_(None), Branch.organization_id == target).order_by(Branch.name))).scalars().all()
    return success_response({"organizations": [{"id": str(row.id), "name": row.name} for row in organizations],
        "roles": [{"id": str(row.id), "name": row.name, "slug": row.slug, "organization_id": str(row.organization_id) if row.organization_id else None,
            "assignable": can_change_role(tenant, row)} for row in roles],
        "branches": [{"id": str(row.id), "name": row.name} for row in branches],
        "allows_institution_scope": not tenant.branch_ids})


class RoleCatalogRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    organization_id: UUID


@router.post("/api/users/role-catalog")
async def complete_role_catalog(body: RoleCatalogRequest, tenant: TenantContext = Depends(PermissionChecker("user.write")), db: AsyncSession = Depends(get_db, scope="function")):
    from app.core.role_catalog import ROLE_NAMES, default_permissions, institution_roles
    from app.infrastructure.models.models import Permission
    from app.application.services.platform_service import lock_organization, audit, commit
    from types import SimpleNamespace
    if not (tenant.is_super_admin or tenant.platform_admin or {"owner", "org_admin"}.intersection(tenant.role_slugs)) or not tenant.has_permission("role.write"):
        raise ForbiddenException("Standart rolleri yalnız kurum sahibi veya kurum yöneticisi tamamlayabilir")
    if not tenant.can_access_organization(body.organization_id):
        raise ForbiddenException()
    org = await lock_organization(db, body.organization_id)
    roles = (await db.execute(select(Role).where(Role.organization_id == org.id, Role.deleted_at.is_(None)))).scalars().all()
    codes = default_permissions("owner")
    permissions = list((await db.execute(select(Permission).where(Permission.code.in_(codes)))).scalars())
    if codes - {row.code for row in permissions}:
        raise ConflictException("Kurum rol kataloğu için platform izin kurulumu tamamlanmalı")
    created = institution_roles(org.id, permissions, [row.slug for row in roles])
    db.add_all(created)
    if created:
        audit(db, SimpleNamespace(id=tenant.user_id), org, "INSTITUTION_ROLE_CATALOG_COMPLETED", {"slugs": [row.slug for row in created]})
    await commit(db)
    return success_response({"organization_id": str(org.id), "role_slugs": sorted(ROLE_NAMES), "created_count": len(created)})


@router.post("/api/users")
async def create_user(
    body: UserCreate,
    tenant: TenantContext = Depends(PermissionChecker("user.write")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    existing = await db.execute(select(User).where(User.email == body.email.lower()))
    if existing.scalar_one_or_none():
        raise ConflictException("Bu e-posta zaten kayıtlı")
    org_id = UUID(body.organization_id) if body.organization_id else tenant.organization_id
    if not org_id or not tenant.can_access_organization(org_id):
        raise ForbiddenException()
    await BaseRepository(db, tenant).require_related(org_id, Organization)
    branch_id = body.branch_id
    if branch_id is None and tenant.branch_ids:
        if len(tenant.branch_ids) != 1:
            raise ValidationException("Yeni kullanıcı için yetkili şube seçin")
        branch_id = tenant.branch_ids[0]
    branches = []
    if branch_id is not None:
        branch = await BaseRepository(db, tenant).get_by_id(branch_id, Branch)
        if branch.organization_id != org_id:
            raise ForbiddenException("Şube seçili kuruma ait olmalı")
        branches = [branch]
    user = User(
        organization_id=org_id,
        email=body.email.lower(),
        password_hash=hash_password(body.password),
        first_name=body.first_name,
        last_name=body.last_name,
        phone=body.phone,
        position=body.position,
        department=body.department,
        created_by=current_user.id,
        updated_by=current_user.id,
        roles=[],
        branches=branches,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictException("Bu e-posta zaten kayıtlı veya kullanıcı ilişkisi geçersiz") from exc
    return success_response(user_dict(user), "Kullanıcı oluşturuldu")


@router.get("/api/users/{user_id}")
async def get_user(
    user_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("user.read")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    repo = BaseRepository(db, tenant)
    user = await repo.get_by_id(user_id, User)
    require_account_access(user, tenant)
    await db.refresh(user, ["roles"])
    return success_response(user_dict(user))


@router.put("/api/users/{user_id}")
async def update_user(
    user_id: UUID,
    body: UserUpdate,
    tenant: TenantContext = Depends(PermissionChecker("user.write")),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    user = await lock_user_account(db, tenant, user_id)
    await db.refresh(user, ["roles", "email", "status"])
    data = body.model_dump(exclude_unset=True)
    if user.is_super_admin and "status" in data and data["status"] != "ACTIVE":
        raise ConflictException("Ana platform hesabı kullanıcı ekranından kapatılamaz")
    email_changed = "email" in data and data["email"] != user.email
    password = data.pop("password", None)
    if "status" in data:
        data["status"] = UserStatus(data["status"])
    status_changed = data.get("status", user.status) != user.status
    revoke_sessions = password is not None or status_changed
    if email_changed or revoke_sessions:
        await require_account_security_mutation_access(db, tenant, user)
    if email_changed:
        table = User.__table__
        if (await db.execute(select(table.c.id).where(table.c.email == data["email"], table.c.id != user.id))).first():
            raise ConflictException("Bu e-posta zaten kayıtlı")
    if password:
        user.password_hash = hash_password(password)
    for k, v in data.items():
        setattr(user, k, v)
    user.updated_by = current_user.id
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise ConflictException("Bu e-posta zaten kayıtlı veya kullanıcı ilişkisi geçersiz") from exc
    if revoke_sessions or email_changed:
        await AuthService(db).invalidate_account_tokens(user.id, revoke_sessions=revoke_sessions)
    return success_response(user_dict(user), "Kullanıcı güncellendi")


@router.delete("/api/users/{user_id}")
async def delete_user(
    user_id: UUID,
    tenant: TenantContext = Depends(PermissionChecker("user.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    repo = BaseRepository(db, tenant)
    user = await lock_user_account(db, tenant, user_id)
    if user.is_super_admin:
        raise ConflictException("Ana platform hesabı kullanıcı ekranından silinemez")
    await require_account_security_mutation_access(db, tenant, user)
    user.status = UserStatus.PASSIVE
    await repo.soft_delete(user)
    await AuthService(db).invalidate_account_tokens(user.id, revoke_sessions=True)
    return success_response(message="Kullanıcı pasife alındı")


@router.post("/api/users/{user_id}/roles")
async def assign_roles(
    user_id: UUID,
    body: RoleAssignRequest,
    tenant: TenantContext = Depends(PermissionChecker("user.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    user = await lock_user_access(db, tenant, user_id)
    role_ids = {UUID(role_id) for role_id in body.role_ids}
    if tenant.branch_ids and role_ids and not await access_ids(db, UserBranch, user_id):
        raise ForbiddenException("Önce kullanıcıya yetkili şubeyi atayın")
    current_ids = await access_ids(db, UserRole, user_id)
    roles = list(
        (await db.execute(select(Role).options(selectinload(Role.permissions))
            .where(Role.id.in_(role_ids | current_ids), Role.deleted_at.is_(None))
            .order_by(Role.id).with_for_update(of=Role)))
        .scalars()
        .all()
    )
    if role_ids - {role.id for role in roles}:
        raise ConflictException("Geçersiz rol kaydı")
    if any(role.id in role_ids and role.organization_id not in (None, user.organization_id) for role in roles):
        raise ForbiddenException()
    if any(role.id in (role_ids ^ current_ids) and not can_change_role(tenant, role) for role in roles):
        raise ForbiddenException("Bu rolü atama veya kaldırma yetkiniz bulunmuyor")
    if current_ids - role_ids:
        await db.execute(UserRole.__table__.delete().where(UserRole.user_id == user_id,
            UserRole.role_id.in_(current_ids - role_ids)))
    for role_id in role_ids - current_ids:
        db.add(UserRole(user_id=user_id, role_id=role_id, assigned_by=tenant.user_id))
    return success_response(message="Roller atandı")


@router.post("/api/users/{user_id}/branches")
async def assign_branches(
    user_id: UUID,
    body: BranchAssignRequest,
    tenant: TenantContext = Depends(PermissionChecker("user.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    repo = BaseRepository(db, tenant)
    user = await lock_user_access(db, tenant, user_id)
    branch_ids = {UUID(branch_id) for branch_id in body.branch_ids}
    if tenant.branch_ids and not branch_ids:
        raise ForbiddenException("Şube kapsamındaki kullanıcı için en az bir şube seçin")
    branches = [await repo.require_related(branch_id, Branch) for branch_id in branch_ids]
    if any(branch.organization_id != user.organization_id for branch in branches):
        raise ForbiddenException()
    current_ids = await access_ids(db, UserBranch, user_id)
    if current_ids != branch_ids:
        await require_account_security_mutation_access(db, tenant, user)
    if current_ids - branch_ids:
        await db.execute(UserBranch.__table__.delete().where(UserBranch.user_id == user_id,
            UserBranch.branch_id.in_(current_ids - branch_ids)))
    for branch_id in branch_ids - current_ids:
        db.add(UserBranch(user_id=user_id, branch_id=branch_id, assigned_by=tenant.user_id))
    return success_response(message="Şubeler atandı")


class UserAccessWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role_ids: list[UUID] = Field(max_length=1000)
    branch_ids: list[UUID] = Field(max_length=1000)
    expected_role_ids: list[UUID] | None = Field(default=None, max_length=1000)
    expected_branch_ids: list[UUID] | None = Field(default=None, max_length=1000)


@router.put("/api/users/{user_id}/access")
async def assign_access(user_id: UUID, body: UserAccessWrite, tenant: TenantContext = Depends(PermissionChecker("user.write")), db: AsyncSession = Depends(get_db, scope="function")):
    await lock_user_access(db, tenant, user_id)
    desired_roles, desired_branches = set(body.role_ids), set(body.branch_ids)
    old_roles = await access_ids(db, UserRole, user_id)
    old_branches = await access_ids(db, UserBranch, user_id)
    acknowledgement = {"user_id": str(user_id), "role_ids": sorted(map(str, desired_roles)),
        "branch_ids": sorted(map(str, desired_branches))}
    if (desired_roles, desired_branches) == (old_roles, old_branches):
        return success_response(acknowledgement)
    if (body.expected_role_ids is not None and set(body.expected_role_ids) != old_roles) or (
        body.expected_branch_ids is not None and set(body.expected_branch_ids) != old_branches
    ):
        raise ConflictException("Kullanıcı erişimi değişti. Güncel kaydı yeniden açın.")
    # Apply branches before roles so a delegated role has a valid branch scope.
    await assign_branches(user_id, BranchAssignRequest(branch_ids=[str(value) for value in body.branch_ids]), tenant, db)
    await db.flush()
    await assign_roles(user_id, RoleAssignRequest(role_ids=[str(value) for value in body.role_ids]), tenant, db)
    await db.flush()
    return success_response(acknowledgement)


@router.get("/api/roles")
async def list_roles(
    limit: int | None = Query(None, ge=1, le=100),
    offset: int = Query(0, ge=0),
    tenant: TenantContext = Depends(PermissionChecker("user.read", "role.read", "role.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    if tenant.is_super_admin or tenant.organization_id is None:
        raise ForbiddenException("Önce kurum çalışma alanını seçin")
    query = select(Role).where(Role.deleted_at.is_(None),
        (Role.organization_id == tenant.organization_id) | (Role.organization_id.is_(None) & Role.is_system.is_(True))
    ).order_by(Role.name, Role.id).limit(limit).offset(offset)
    result = await db.execute(query)
    roles = result.scalars().all()
    return success_response([{"id": str(r.id), "name": r.name, "slug": r.slug, "description": r.description,
        "is_system": r.is_system, "organization_id": str(r.organization_id) if r.organization_id else None} for r in roles])


@router.get("/api/permissions")
async def list_permissions(
    limit: int | None = Query(None, ge=1, le=100),
    offset: int = Query(0, ge=0),
    tenant: TenantContext = Depends(PermissionChecker("user.read", "role.read", "role.write")),
    db: AsyncSession = Depends(get_db, scope="function"),
):
    from app.infrastructure.models.models import Permission

    result = await db.execute(select(Permission).order_by(Permission.module, Permission.code, Permission.id).limit(limit).offset(offset))
    perms = result.scalars().all()
    return success_response(
        [{"id": str(p.id), "code": p.code, "name": p.name, "module": p.module, "description": p.description,
            "assignable": tenant.has_permission(p.code)} for p in perms]
    )
