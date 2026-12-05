from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, EmailStr, Field


def _ip_to_str(value: Any) -> str | None:
    return None if value is None else str(value)


IpStr = Annotated[str | None, BeforeValidator(_ip_to_str)]


class LoginRequest(BaseModel):
    login: str = Field(min_length=1, max_length=255, description="Username atau email")
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    full_name: str
    is_active: bool
    roles: list[str]
    last_login_at: datetime | None
    created_at: datetime


class MeOut(UserOut):
    permissions: list[str]
    session_id: uuid.UUID


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: MeOut


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class SessionOut(BaseModel):
    id: uuid.UUID
    user_agent: str
    ip_address: IpStr
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime
    current: bool


class UserCreate(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    full_name: str = Field(default="", max_length=128)
    password: str = Field(min_length=1, max_length=256)
    roles: list[str] = Field(min_length=1)


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None
    roles: list[str] | None = Field(default=None, min_length=1)


class RoleOut(BaseModel):
    name: str
    description: str
    is_system: bool
    permissions: list[str]


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    actor_type: str
    actor_id: uuid.UUID | None
    actor_label: str
    action: str
    resource_type: str | None
    resource_id: str | None
    outcome: str
    ip_address: IpStr
    request_id: str | None
    details: dict


class AuditLogPage(BaseModel):
    items: list[AuditLogOut]
    total: int
    limit: int
    offset: int
