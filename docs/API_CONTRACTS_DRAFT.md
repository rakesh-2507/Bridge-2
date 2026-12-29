# Bridge 2.0 — API Contracts Draft

Status: first API contract draft. Routes and payloads are proposed for review and are mapped to the current PostgreSQL data model. Base path: `/api/v1`.

## 1. API conventions

- JSON REST API; file upload endpoints use `multipart/form-data`.
- Authentication: bearer access token is the current proposal. Exact token/session and refresh strategy remains a security implementation decision.
- Authorization is enforced by the backend on every request. Frontend route guards are not security controls.
- IDs are UUID strings.
- Dates use ISO 8601 `YYYY-MM-DD`; timestamps use ISO 8601 UTC.
- Default pagination: `page=1&page_size=20`; maximum page size: 100.
- List responses include `items` and `pagination`.
- Mutating requests that may be retried should support an `Idempotency-Key` header.
- Use HTTP status codes consistently: 200 read/update, 201 create, 202 accepted asynchronous work, 204 successful no-content action, 400 invalid input, 401 unauthenticated, 403 forbidden, 404 not found or not visible, 409 state/conflict, 413 payload too large, 422 business validation, 429 rate limited.
- Do not expose storage keys, password hashes, internal exception text or another user's private notifications.

### Standard response shapes

Success:
```json
{
  "data": {},
  "meta": {}
}
```

Paginated list:
```json
{
  "data": [],
  "pagination": {
    "page": 1,
    "page_size": 20,
    "total_items": 0,
    "total_pages": 0
  }
}
```

Validation/business error:
```json
{
  "error": {
    "code": "PROJECT_NOT_READY",
    "message": "The project cannot be activated yet.",
    "details": [
      {
        "field": "folders",
        "code": "KEY_PERSON_PENDING",
        "message": "An official folder still needs a Key Person."
      }
    ],
    "request_id": "uuid"
  }
}
```

## 2. Authentication and current user

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| POST | /auth/login | Sign in | Public |
| POST | /auth/refresh | Refresh session/token | Authenticated refresh credential |
| POST | /auth/logout | Revoke current session | Authenticated |
| GET | /auth/me | Current user, system roles and permissions | Authenticated |
| PATCH | /auth/me | Update allowed profile fields | Authenticated |
| POST | /auth/change-password | Change password | Authenticated |

The current-user response includes user identity, active status, system role codes and permission codes. It must not expose password or token hashes.

## 3. Organization users and system RBAC

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /admin/users | Search/list organization users | Admin |
| POST | /admin/users | Create organization user | Admin |
| GET | /admin/users/{user_id} | User details | Admin |
| PATCH | /admin/users/{user_id} | Update user details/status | Admin |
| PUT | /admin/users/{user_id}/system-roles | Replace system roles | Admin |
| GET | /admin/system-roles | List system roles and permissions | Admin |

Deactivating a user must revoke their access immediately and process active project assignments according to the agreed user-deactivation workflow. It must not delete content or history. Reactivation does not restore revoked assignments.

## 4. Project templates

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /templates | List templates | Admin |
| POST | /templates | Create template | Admin |
| GET | /templates/{template_id} | Template details and versions | Admin |
| PATCH | /templates/{template_id} | Edit template metadata | Admin |
| POST | /templates/{template_id}/versions | Create a new draft version | Admin |
| GET | /template-versions/{version_id} | Read version structure | Admin |
| PUT | /template-versions/{version_id}/folders | Save folder hierarchy | Admin, draft only |
| PUT | /template-versions/{version_id}/work-roles | Save work roles | Admin, draft only |
| PUT | /template-versions/{version_id}/role-requirements | Save folder role requirements | Admin, draft only |
| PUT | /template-versions/{version_id}/schedules | Save folder durations | Admin, draft only |
| PUT | /template-versions/{version_id}/dependencies | Save FS dependencies | Admin, draft only |
| POST | /template-versions/{version_id}/publish | Validate and publish version | Admin |
| POST | /template-versions/{version_id}/archive | Archive version | Admin |

Published versions are read-only. Draft save operations validate same-version references and reject dependency cycles. Publish validates required template structure, positive durations and dependency graph integrity.

## 5. Projects and Coordinator

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /projects | List projects visible to current user | Authenticated |
| POST | /projects | Create DRAFT project from published template; set start date and Coordinator | Admin |
| GET | /projects/{project_id} | Project details and summary | Authorized project user |
| PATCH | /projects/{project_id} | Edit allowed DRAFT project metadata | Admin |
| PUT | /projects/{project_id}/coordinator | Assign/replace Coordinator | Admin |
| GET | /projects/{project_id}/dashboard | Project progress, schedule and alerts | Authorized project user |
| POST | /projects/{project_id}/validate-activation | Return readiness issues without activating | Coordinator/Admin |
| POST | /projects/{project_id}/activate | Activate only when all required checks pass | System action after setup; Coordinator/Admin may request |
| POST | /projects/{project_id}/hold | Put ACTIVE project on hold with reason | Coordinator/Admin |
| POST | /projects/{project_id}/resume | Resume ON_HOLD project | Coordinator/Admin |
| POST | /projects/{project_id}/confirm-completion | Confirm completion after all official folders reach 100% | Coordinator |
| POST | /projects/{project_id}/cancel | Cancel project with reason | Coordinator/Admin, subject to policy |
| POST | /projects/{project_id}/reopen | Immediately reopen completed/cancelled project with selected folders and reason | Coordinator |

Project activation remains automatic when all required setup validations pass. The validate endpoint is informational; the activation operation rechecks all conditions transactionally to avoid race conditions.

### Create project request

```json
{
  "project_code": "BR-2027-001",
  "name": "Bridge Project",
  "description": "Project description",
  "template_version_id": "uuid",
  "start_date": "2027-01-15",
  "coordinator_user_id": "uuid"
}
```

Creation generates the official project folder hierarchy, project work-role references, schedules and dependencies from the selected published template version in one transaction. The project begins in DRAFT.

### Activation validation response

```json
{
  "data": {
    "is_ready": false,
    "checks": {
      "required_work_roles_assigned": true,
      "official_folders_have_assignees": false,
      "official_folders_have_key_persons": false,
      "schedules_valid": true,
      "parent_child_dates_valid": true,
      "dependencies_acyclic": true,
      "project_end_date_calculated": true
    },
    "issues": [
      {
        "folder_id": "uuid",
        "code": "ASSIGNMENT_PENDING",
        "message": "At least one direct active assignee is required."
      }
    ]
  }
}
```

## 6. Project members and work roles

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /projects/{project_id}/members | List current and historical members | Coordinator/Admin |
| POST | /projects/{project_id}/members | Add an existing active organization user | Coordinator |
| DELETE | /projects/{project_id}/members/{membership_id} | Remove member with mandatory reason | Coordinator |
| GET | /projects/{project_id}/work-roles | List template roles and current assignments | Coordinator/Admin |
| PUT | /projects/{project_id}/work-role-assignments | Assign project members to template work roles | Coordinator |
| GET | /projects/{project_id}/member-requests | Review leave/rejoin requests | Coordinator |
| POST | /projects/{project_id}/member-requests/{request_id}/approve | Approve request | Coordinator |
| POST | /projects/{project_id}/member-requests/{request_id}/reject | Reject request with note | Coordinator |
| POST | /projects/{project_id}/member-requests/{request_id}/withdraw | Withdraw own pending request | Requesting user |
| POST | /projects/{project_id}/leave-requests | Submit leave request and reason | Active member |
| POST | /projects/{project_id}/rejoin-requests | Request rejoin where lifecycle permits | Former member |

Member addition only selects existing active organization users. Rejoin creates a new membership cycle and does not restore previous work roles, folder assignments or Key Person status.

## 7. Folder hierarchy and assignments

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /projects/{project_id}/folders/tree | Read authorized folder tree | Authorized project user |
| GET | /folders/{folder_id} | Folder details and effective access summary | Authorized folder user |
| POST | /folders/{folder_id}/children | Create member-created child folder | Member with create access and schedule permission |
| PATCH | /folders/{folder_id} | Rename/update allowed folder metadata | Authorized creator/Coordinator according to policy |
| DELETE | /folders/{folder_id} | Soft-delete eligible member-created folder | Creator, subject to content checks |
| GET | /folders/{folder_id}/assignments | Direct assignments and Key Person | Coordinator/Admin |
| PUT | /folders/{folder_id}/assignments | Replace/update direct assignees | Coordinator |
| PUT | /folders/{folder_id}/key-person | Select Key Person from active direct assignees | Coordinator |
| GET | /folders/{folder_id}/effective-access | Explain direct/inherited access for administration | Coordinator/Admin |

The folder tree response distinguishes TEMPLATE and MEMBER_CREATED folders. Direct assignments are stored; inherited access is calculated by the backend. Inherited access does not grant progress update rights or Key Person status.

## 8. Scheduling and delay requests

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /projects/{project_id}/schedule | Project schedule overview | Authorized project user |
| GET | /folders/{folder_id}/schedule | Folder schedule and dependency information | Authorized project user |
| PUT | /projects/{project_id}/schedule | Save/recalculate project folder dates and dependencies | Coordinator |
| POST | /folders/{folder_id}/delay-requests | Submit delay explanation | Folder Key Person |
| GET | /projects/{project_id}/delay-requests | List delay requests | Coordinator |
| POST | /delay-requests/{request_id}/approve | Approve with revised dates where applicable | Coordinator |
| POST | /delay-requests/{request_id}/reject | Reject with review note | Coordinator |

Schedule writes validate parent bounds, FS dependencies, cycles and project end-date recalculation in one transaction. If a folder is overdue and incomplete, member work access remains locked until an approved schedule change and all other access conditions permit work.

## 9. Progress

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /folders/{folder_id}/progress | Read current/derived progress and history | Authorized folder user |
| PUT | /folders/{folder_id}/progress | Update official leaf progress percentage and note | Exact active Key Person only |
| GET | /projects/{project_id}/progress | Project duration-weighted progress and official leaf breakdown | Authorized project user |

Progress update request:
```json
{
  "completion_percentage": 65,
  "progress_note": "Implementation is underway; testing remains."
}
```

The API rejects progress updates for member-created folders, non-leaf official folders, non-Key Persons, inactive members, held/closed projects or folders whose access is locked. Parent progress is calculated from official descendant leaves; project progress uses baseline-duration weighting.

## 10. Documents, versions and upload

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /folders/{folder_id}/documents | List documents in authorized folder | Authorized folder user |
| POST | /folders/{folder_id}/uploads | Multi-file upload batch | Member with upload access |
| GET | /documents/{document_id} | Document metadata/current version | Authorized user |
| GET | /documents/{document_id}/versions | Version history | Authorized user |
| POST | /documents/{document_id}/versions | Upload new version | Member with upload access |
| GET | /documents/{document_id}/download | Download current version | Authorized user |
| GET | /documents/{document_id}/versions/{version_id}/download | Download historical version | Authorized user |
| DELETE | /documents/{document_id} | Soft-delete own eligible upload | Original uploader, subject to policy |
| POST | /documents/{document_id}/restore | Restore eligible soft-deleted document | Authorized role, policy pending |
| GET | /folders/{folder_id}/comments | List folder comments | Authorized folder user |
| POST | /folders/{folder_id}/comments | Add comment | Authorized user when project/folder is writable |

### Upload request and response

Request: `multipart/form-data` with repeated `files` parts and an `Idempotency-Key` header. Maximum 20 files, 100 MiB per file and 500 MiB combined. If combined size exceeds the batch limit, reject the entire request before accepting files.

Partial-success response example:
```json
{
  "data": {
    "batch_id": "uuid",
    "status": "PARTIAL_SUCCESS",
    "total_files": 3,
    "succeeded": 2,
    "failed": 1,
    "items": [
      {
        "input_index": 0,
        "filename": "plan.pdf",
        "status": "SUCCEEDED",
        "document_id": "uuid",
        "version_id": "uuid"
      },
      {
        "input_index": 1,
        "filename": "invalid-file.exe",
        "status": "FAILED",
        "error": {
          "code": "FILE_TYPE_NOT_ALLOWED",
          "message": "This file type is not allowed."
        }
      },
      {
        "input_index": 2,
        "filename": "budget.xlsx",
        "status": "SUCCEEDED",
        "document_id": "uuid",
        "version_id": "uuid"
      }
    ]
  }
}
```

A retry with the same idempotency key returns existing outcomes and must not duplicate successful documents. A retry strategy for only failed items will be defined with the final upload contract; it must retain references to the original batch/item results. Exact file allowlist remains a policy decision.

## 11. Notifications

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /notifications | Current user's notifications, paginated | Authenticated |
| GET | /notifications/unread-count | Current user's unread count | Authenticated |
| PATCH | /notifications/{notification_id}/read | Mark own notification read | Recipient only |
| POST | /notifications/mark-all-read | Mark all own notifications read | Authenticated |
| GET | /notification-preferences | Read own preferences | Authenticated |
| PUT | /notification-preferences | Update own event preferences | Authenticated |

Every query is scoped to the authenticated recipient. A notification click is only a navigation hint; the destination resource is re-authorized normally. In-app notifications are required; email delivery remains outside the confirmed first-release scope.

## 12. Reports and audit

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /projects/{project_id}/reports/progress | Folder/project progress report | Coordinator/Admin |
| GET | /projects/{project_id}/reports/schedule | Planned/actual/delayed schedule report | Coordinator/Admin |
| GET | /projects/{project_id}/reports/assignments | Work-role, direct-assignment and Key Person report | Coordinator/Admin |
| GET | /projects/{project_id}/audit-logs | Project audit history | Admin; Coordinator access policy to confirm |

Reports are paginated/filterable and calculated from authoritative records. Dashboard aggregates may be cached later, but PostgreSQL records remain the source of truth.

## 13. Cross-cutting authorization and state rules

Every protected write must verify:
1. User is active.
2. User has the required system permission or project role.
3. Project membership is active when membership is required.
4. Folder direct/inherited access permits the operation.
5. Project lifecycle permits the operation.
6. Folder schedule and overdue lock permit the operation.
7. Exact Key Person authority is present for official progress updates.
8. The target record belongs to the expected project/template scope.

Project ON_HOLD is read-only for members; Coordinator/Admin retain management actions. COMPLETED/CANCELLED are read-only except the explicit reopen flow. No API may bypass these rules merely because a client supplied an ID.

## 14. Open contract decisions

- Access/refresh token strategy and session revocation implementation.
- Whether project activation is invoked explicitly by the Coordinator or triggered automatically by the final setup mutation. Business rule remains automatic activation once all validations pass; endpoint behavior should not imply a manual approval gate.
- Exact Coordinator/Admin file move/rename/restore/delete authority.
- Exact allowed file extensions/MIME types.
- Upload retry endpoint semantics for failed items after a partial-success batch.
- Whether email notification endpoints/preferences are included in release one.
- Whether Coordinator can read project audit logs or only Admin.
- Final folder soft-delete/restore behavior.
- Whether to return 404 or 403 for inaccessible resources (recommend 404 to avoid resource enumeration).

## 15. Next review

Review endpoint coverage against every workflow and confirm unresolved policy items. Then finalize request/response schemas, permission matrix, status/error codes and OpenAPI tags. Do not implement routes until the API contract is approved.
