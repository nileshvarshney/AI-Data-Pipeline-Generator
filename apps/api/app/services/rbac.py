from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Permission, Role, RolePermission


@dataclass(frozen=True)
class RoleSeed:
    key: str
    display_name: str
    permissions: tuple[str, ...]


DEFAULT_ROLE_PERMISSIONS: tuple[RoleSeed, ...] = (
    RoleSeed(
        key="admin",
        display_name="Admin",
        permissions=(
            "workspace.read",
            "workspace.manage",
            "pipeline.read",
            "pipeline.write",
            "auth.manage",
        ),
    ),
    RoleSeed(
        key="architect",
        display_name="Architect",
        permissions=("workspace.read", "pipeline.read", "pipeline.write"),
    ),
    RoleSeed(
        key="engineer",
        display_name="Engineer",
        permissions=("workspace.read", "pipeline.read", "pipeline.write"),
    ),
    RoleSeed(
        key="viewer",
        display_name="Viewer",
        permissions=("workspace.read", "pipeline.read"),
    ),
)


def role_map(db: Session) -> dict[str, Role]:
    roles = db.scalars(select(Role)).all()
    return {r.key: r for r in roles}


def ensure_default_rbac_seed(db: Session) -> None:
    existing_roles = role_map(db)
    if all(seed.key in existing_roles for seed in DEFAULT_ROLE_PERMISSIONS):
        return

    permission_lookup = {p.key: p for p in db.scalars(select(Permission)).all()}
    for seed in DEFAULT_ROLE_PERMISSIONS:
        for permission_key in seed.permissions:
            if permission_key not in permission_lookup:
                permission = Permission(
                    key=permission_key,
                    description=f"Permission for {permission_key}",
                )
                db.add(permission)
                db.flush()
                permission_lookup[permission.key] = permission

    for seed in DEFAULT_ROLE_PERMISSIONS:
        role = existing_roles.get(seed.key)
        if role is None:
            role = Role(key=seed.key, display_name=seed.display_name, is_system=True)
            db.add(role)
            db.flush()
            existing_roles[seed.key] = role

        assigned_permission_ids = {
            rp.permission_id
            for rp in db.scalars(select(RolePermission).where(RolePermission.role_id == role.id)).all()
        }
        for permission_key in seed.permissions:
            permission = permission_lookup[permission_key]
            if permission.id in assigned_permission_ids:
                continue
            db.add(RolePermission(role_id=role.id, permission_id=permission.id))


def get_permission_keys_for_role(db: Session, role_id: str) -> list[str]:
    rows = db.scalars(
        select(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role_id)
    ).all()
    return list(rows)


def slugify(value: str) -> str:
    normalized = "-".join(value.strip().lower().split())
    return normalized[:200]


def unique_slug(base: str, existing_slugs: Iterable[str]) -> str:
    if base not in existing_slugs:
        return base
    index = 2
    while f"{base}-{index}" in existing_slugs:
        index += 1
    return f"{base}-{index}"
