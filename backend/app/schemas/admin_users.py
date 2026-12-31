"""Schemas for organization user administration."""

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AdminUserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=12, max_length=256)

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Full name cannot be blank")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password cannot contain only whitespace")
        return value


class AdminUserUpdate(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    email: str = Field(min_length=3, max_length=255)

    @field_validator("full_name")
    @classmethod
    def normalize_update_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Full name cannot be blank")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_update_email(cls, value: str) -> str:
        value = value.strip().lower()
        if not re.fullmatch(r"[^\\s@]+@[^\\s@]+\\.[^\\s@]+", value):
            raise ValueError("Enter a valid email address")
        return value


class AdminUserRolesUpdate(BaseModel):
    system_roles: list[str] = Field(min_length=1)

    @field_validator("system_roles")
    @classmethod
    def normalize_roles(cls, values: list[str]) -> list[str]:
        normalized = [value.strip().upper() for value in values]
        if any(not value for value in normalized):
            raise ValueError("System role codes cannot be blank")
        if len(set(normalized)) != len(normalized):
            raise ValueError("System role codes must be unique")
        return normalized


class AdminUserResponse(BaseModel):
    id: str
    full_name: str
    email: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    system_roles: list[str]


class AdminUserListResponse(BaseModel):
    items: list[AdminUserResponse]
    total: int
    page: int
    page_size: int


class AdminSystemRoleResponse(BaseModel):
    code: str
    name: str
    description: str | None
    permissions: list[str]


class AdminUserLifecycleRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)
    coordinator_replacements: dict[str, str] = Field(default_factory=dict)
    key_person_replacements: dict[str, str] = Field(default_factory=dict)

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("A nonblank reason is required")
        return value


class AdminUserLifecycleResponse(BaseModel):
    user: AdminUserResponse
    action: str
    affected_project_memberships: int = 0
    revoked_folder_assignments: int = 0
    ended_work_role_assignments: int = 0
    ended_coordinator_assignments: int = 0
    revoked_sessions: int = 0
