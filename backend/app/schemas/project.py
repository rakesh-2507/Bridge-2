"""Project API request and response schemas."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProjectCreate(BaseModel):
    project_code: str = Field(min_length=2, max_length=50)
    name: str = Field(min_length=2, max_length=180)
    description: str | None = Field(default=None, max_length=5000)
    template_version_id: str
    start_date: date
    coordinator_user_id: str
    initial_member_user_ids: list[str] = Field(default_factory=list, max_length=500)

    @field_validator("project_code", "name")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Value cannot be blank")
        return normalized


class ProjectResponse(BaseModel):
    id: str
    project_code: str
    name: str
    description: str | None
    template_version_id: str
    start_date: date
    calculated_end_date: date | None
    status: str
    coordinator_user_id: str | None
    progress_percentage: int | None = None

    model_config = ConfigDict(from_attributes=True)


class ProjectMemberCreate(BaseModel):
    user_id: str


class ProjectMemberResponse(BaseModel):
    id: str
    project_id: str
    user_id: str
    full_name: str
    email: str
    status: str
    removal_reason: str | None = None


class ProjectUserSearchResult(BaseModel):
    id: str
    full_name: str
    email: str


class ProjectMemberRemove(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)
    key_person_replacements: dict[str, str] = Field(default_factory=dict)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Removal reason must contain at least five characters")
        return normalized


class ProjectMemberRequestCreate(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Request reason must contain at least five characters")
        return normalized


class ProjectMemberRequestDecision(BaseModel):
    decision: str = Field(pattern="^(APPROVE|REJECT)$")
    review_note: str | None = Field(default=None, min_length=3, max_length=1000)
    key_person_replacements: dict[str, str] = Field(default_factory=dict)

    @field_validator("review_note")
    @classmethod
    def strip_review_note(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip()
        if len(normalized) < 3:
            raise ValueError("Review note must contain at least three characters")
        return normalized


class ProjectMemberRequestResponse(BaseModel):
    id: str
    project_id: str
    project_member_id: str
    user_id: str
    request_type: str
    reason: str
    status: str
    reviewed_by: str | None = None
    review_note: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None
    withdrawn_at: datetime | None = None


class ProjectRoleAssignmentCreate(BaseModel):
    project_member_id: str
    template_work_role_id: str


class ProjectRoleAssignmentResponse(BaseModel):
    id: str
    project_id: str
    project_member_id: str
    template_work_role_id: str
    status: str


class FolderAssignmentCreate(BaseModel):
    project_member_id: str


class FolderAssignmentRevoke(BaseModel):
    replacement_key_person_member_id: str | None = None


class FolderAssignmentResponse(BaseModel):
    id: str
    project_id: str
    project_folder_id: str
    project_member_id: str
    is_key_person: bool
    status: str



class ProjectMemberLeaveResponse(ProjectMemberResponse):
    left_at: datetime | None = None


class ProjectCoordinatorReplace(BaseModel):
    coordinator_user_id: str
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Coordinator change reason must contain at least five characters")
        return normalized


class ProjectCoordinatorAssignmentResponse(BaseModel):
    id: str
    project_id: str
    coordinator_user_id: str
    assigned_by: str | None
    assigned_at: datetime
    ended_at: datetime | None
    reason: str | None
    is_active: bool



class MemberFolderCreate(BaseModel):
    parent_folder_id: str
    name: str = Field(min_length=1, max_length=180)

    @field_validator("name")
    @classmethod
    def strip_folder_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Folder name cannot be blank")
        return normalized


class MemberFolderRename(BaseModel):
    name: str = Field(min_length=1, max_length=180)

    @field_validator("name")
    @classmethod
    def strip_folder_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Folder name cannot be blank")
        return normalized


class DocumentRename(BaseModel):
    display_name: str = Field(min_length=1, max_length=255)

    @field_validator("display_name")
    @classmethod
    def strip_display_name(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Document name cannot be blank")
        return normalized


class DocumentDelete(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Deletion reason must contain at least 5 characters")
        return normalized


class DocumentRestore(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Restore reason must contain at least five characters")
        return normalized


class ProjectFolderResponse(BaseModel):
    id: str
    project_id: str
    parent_folder_id: str | None
    name: str
    folder_source: str
    created_by: str | None


class FolderProgressUpdate(BaseModel):
    percentage: int = Field(ge=0, le=100)
    note: str = Field(min_length=1, max_length=2000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("Progress note cannot be blank")
        return normalized


class FolderProgressResponse(BaseModel):
    project_id: str
    project_folder_id: str
    percentage: int
    note: str | None
    updated_by: str | None
    updated_at: datetime | None
    is_calculated: bool = False


class FolderProgressAuditResponse(BaseModel):
    id: UUID
    project_id: UUID
    project_folder_id: UUID
    from_percentage: int
    to_percentage: int
    note: str
    actor_user_id: UUID
    occurred_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectCancellation(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Cancellation reason must contain at least five characters")
        return normalized


class FolderReopenSelection(BaseModel):
    project_folder_id: UUID
    planned_start_date: date
    planned_end_date: date
    progress_action: str = Field(pattern="^(RESET|PRESERVE)$")


class ProjectReopen(BaseModel):
    reason: str = Field(min_length=5, max_length=1000)
    folders: list[FolderReopenSelection] = Field(min_length=1, max_length=200)

    @field_validator("reason")
    @classmethod
    def strip_reason(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Reopening reason must contain at least five characters")
        return normalized

    @field_validator("folders")
    @classmethod
    def validate_unique_folders(cls, value: list[FolderReopenSelection]) -> list[FolderReopenSelection]:
        ids = [item.project_folder_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("A folder can only be selected once")
        for item in value:
            if item.planned_end_date < item.planned_start_date:
                raise ValueError("Folder end date cannot be before its start date")
        return value


class FolderDelayRequestCreate(BaseModel):
    explanation: str = Field(min_length=5, max_length=4000)

    @field_validator("explanation")
    @classmethod
    def strip_explanation(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Delay explanation must contain at least five characters")
        return normalized


class FolderDelayRequestDecision(BaseModel):
    revised_start_date: date
    revised_end_date: date
    decision_note: str | None = Field(default=None, max_length=2000)

    @field_validator("decision_note")
    @classmethod
    def strip_decision_note(cls, value: str | None) -> str | None:
        normalized = value.strip() if value is not None else None
        return normalized or None

    @field_validator("revised_end_date")
    @classmethod
    def validate_revised_end_date(cls, value: date, info) -> date:
        start = info.data.get("revised_start_date")
        if start is not None and value < start:
            raise ValueError("Revised end date cannot precede revised start date")
        return value


class FolderDelayRequestReject(BaseModel):
    decision_note: str = Field(min_length=5, max_length=2000)

    @field_validator("decision_note")
    @classmethod
    def strip_decision_note(cls, value: str) -> str:
        normalized = value.strip()
        if len(normalized) < 5:
            raise ValueError("Rejection note must contain at least five characters")
        return normalized


class FolderDelayRequestResponse(BaseModel):
    id: UUID
    project_id: UUID
    project_folder_id: UUID
    submitted_by: UUID
    explanation: str
    status: str
    submitted_at: datetime
    decided_by: UUID | None
    decision_note: str | None
    decided_at: datetime | None
    revised_start_date: date | None
    revised_end_date: date | None

    model_config = ConfigDict(from_attributes=True)


class ProjectLifecycleAuditResponse(BaseModel):
    id: str
    project_id: str
    from_status: str
    to_status: str
    actor_user_id: str
    reason: str | None
    occurred_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectFolderScheduleInput(BaseModel):
    project_folder_id: UUID
    duration_days: int = Field(ge=1, le=3650)
    planned_start_date: date | None = None


class ProjectScheduleDependencyInput(BaseModel):
    predecessor_folder_id: UUID
    successor_folder_id: UUID
    dependency_type: str = Field(default="FS", pattern="^FS$")
    lag_days: int = Field(default=0, ge=0, le=3650)


class ProjectScheduleUpdate(BaseModel):
    folders: list[ProjectFolderScheduleInput] = Field(min_length=1, max_length=500)
    dependencies: list[ProjectScheduleDependencyInput] = Field(default_factory=list, max_length=2000)

    @field_validator("folders")
    @classmethod
    def validate_unique_folders(cls, value: list[ProjectFolderScheduleInput]) -> list[ProjectFolderScheduleInput]:
        ids = [item.project_folder_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("A folder can only be scheduled once")
        return value

    @field_validator("dependencies")
    @classmethod
    def validate_unique_dependencies(
        cls, value: list[ProjectScheduleDependencyInput]
    ) -> list[ProjectScheduleDependencyInput]:
        pairs = [(item.predecessor_folder_id, item.successor_folder_id) for item in value]
        if len(pairs) != len(set(pairs)):
            raise ValueError("A dependency can only be configured once")
        if any(predecessor == successor for predecessor, successor in pairs):
            raise ValueError("A folder cannot depend on itself")
        return value
