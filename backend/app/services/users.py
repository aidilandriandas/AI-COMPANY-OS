"""Manajemen user & role (RBAC)."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import Role, User, user_roles
from backend.app.security.passwords import hash_password, validate_password_strength


class UserServiceError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def get_roles(db: Session, names: list[str]) -> list[Role]:
    unique = sorted(set(names))
    roles = list(db.scalars(select(Role).where(Role.name.in_(unique))))
    found = {r.name for r in roles}
    unknown = [n for n in unique if n not in found]
    if unknown:
        raise UserServiceError(f"Role tidak dikenal: {', '.join(unknown)}")
    return roles


def count_active_managers(db: Session, exclude_user: uuid.UUID | None = None) -> int:
    stmt = (
        select(func.count(func.distinct(User.id)))
        .join(user_roles, user_roles.c.user_id == User.id)
        .join(Role, Role.id == user_roles.c.role_id)
        .where(Role.name == "manager", User.is_active.is_(True))
    )
    if exclude_user is not None:
        stmt = stmt.where(User.id != exclude_user)
    return db.scalar(stmt) or 0


def create_user(
    db: Session,
    *,
    username: str,
    email: str,
    full_name: str,
    password: str,
    role_names: list[str],
    password_min_length: int,
) -> User:
    username = username.strip()
    email = email.strip().lower()
    problems = validate_password_strength(password, password_min_length, username=username, email=email)
    if problems:
        raise UserServiceError(" ".join(problems))
    exists = db.scalar(
        select(User.id).where(
            (func.lower(User.username) == username.lower()) | (func.lower(User.email) == email)
        )
    )
    if exists:
        raise UserServiceError("Username atau email sudah dipakai.", status_code=409)
    user = User(
        username=username,
        email=email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        account_type="human",
        roles=get_roles(db, role_names),
    )
    db.add(user)
    db.flush()
    return user


def update_user(
    db: Session,
    user: User,
    *,
    acting_user_id: uuid.UUID,
    full_name: str | None,
    is_active: bool | None,
    role_names: list[str] | None,
) -> dict[str, object]:
    changes: dict[str, object] = {}
    removes_manager = (
        role_names is not None and "manager" not in role_names and "manager" in user.role_names
    ) or (is_active is False and "manager" in user.role_names)
    if removes_manager and count_active_managers(db, exclude_user=user.id) == 0:
        raise UserServiceError("Tidak dapat menonaktifkan / mencabut role Manager terakhir.", status_code=409)
    if is_active is False and user.id == acting_user_id:
        raise UserServiceError("Anda tidak dapat menonaktifkan akun sendiri.", status_code=409)

    if full_name is not None and full_name != user.full_name:
        changes["full_name"] = {"from": user.full_name, "to": full_name}
        user.full_name = full_name
    if is_active is not None and is_active != user.is_active:
        changes["is_active"] = {"from": user.is_active, "to": is_active}
        user.is_active = is_active
    if role_names is not None:
        new_roles = get_roles(db, role_names)
        before = user.role_names
        user.roles = new_roles
        after = sorted(r.name for r in new_roles)
        if before != after:
            changes["roles"] = {"from": before, "to": after}
    db.flush()
    return changes
