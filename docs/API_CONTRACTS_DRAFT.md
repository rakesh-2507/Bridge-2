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
| PATCH | /admin/users/{user_id} | Update permitted user details (not deactivation) | Admin |
| POST | /admin/users/{user_id}/deactivate | Deactivate user and revoke active project access/assignments transactionally | Admin |
| POST | /admin/users/{user_id}/reactivate | Reactivate account without restoring old memberships or assignments | Admin |
| PUT | /admin/users/{user_id}/system-roles | Replace system roles | Admin |
| GET | /admin/system-roles | List system roles and permissions | Admin |

Deactivating a user must revoke their access immediately and process active project assignments according to the agreed user-deactivation workflow. It must not delete content or history. Reactivation does not restore revoked assignments.

### Organization user administration

All endpoints below require the organization-wide `ADMIN` system role.

`POST /api/v1/admin/users` creates an active organization user. The request accepts `full_name`, normalized `email`, an Admin-provided initial `password` (12–256 characters), and optional `system_roles`. If omitted, the user receives `PROJECT_MEMBER`. There is no email/invitation workflow in release 1; the Admin securely provides the initial password to the user, who can change it through the authenticated change-password endpoint.

`GET /api/v1/admin/users` supports optional `q` (name/email search), `is_active`, `page` (default 1), and `page_size` (default 25, maximum 100). It returns `items`, `total`, `page`, and `page_size`.

`GET /api/v1/admin/users/{user_id}` returns one user and assigned system role codes. `PUT /api/v1/admin/users/{user_id}/system-roles` replaces the user's complete role set using `{"system_roles":["PROJECT_MEMBER"]}`. Only seeded system roles are assignable; Key Person is a folder assignment, not a system role. The last active Admin cannot have the ADMIN role removed. `GET /api/v1/admin/system-roles` returns the available system roles and their permission codes.

Password hashes and authentication tokens are never included in these responses. Duplicate email returns 409; unknown role codes return 422.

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
| POST | /projects/{project_id}/activate | Internal system operation after final setup mutation; not a manual user action | System only |
| POST | /projects/{project_id}/hold | Put ACTIVE project on hold with reason | Coordinator/Admin |
| POST | /projects/{project_id}/resume | Resume ON_HOLD project | Coordinator/Admin |
| POST | /projects/{project_id}/confirm-completion | Confirm completion after all official folders reach 100% | Coordinator |
| POST | /projects/{project_id}/cancel | Cancel project with reason | Coordinator/Admin, subject to policy |
| POST | /projects/{project_id}/reopen | Immediately reopen completed/cancelled project with selected folders and reason | Coordinator |

Project activation is automatic after the final setup mutation makes every activation condition valid. The validate endpoint is informational only. Every setup mutation runs readiness validation; when ready, the system activates the project in the same transaction (or through a reliable transactional outbox if activation requires asynchronous work). No Coordinator/Admin manual activation approval is required. The activation service rechecks all conditions transactionally.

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
| PATCH | /folders/{folder_id}/name | Rename an eligible member-created folder | Creator only; folder must be writable |
| POST | /folders/{folder_id}/delete | Soft-delete an empty member-created folder; no cascading deletion | Creator only; must contain no active documents or child folders |
| GET | /folders/{folder_id}/assignments | Direct assignments and Key Person | Coordinator/Admin |
| PUT | /folders/{folder_id}/assignments | Replace/update direct assignees | Coordinator |
| PUT | /folders/{folder_id}/key-person | Select Key Person from active direct assignees | Coordinator |
| POST | /folders/{folder_id}/resolve-assignment | Resolve ASSIGNMENT_PENDING by assigning active project members | Coordinator |
| POST | /folders/{folder_id}/resolve-key-person | Resolve KEY_PERSON_PENDING by selecting among active direct assignees | Coordinator |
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
| GET | /projects/{project_id}/folders/pending-assignments | List official folders with ASSIGNMENT_PENDING or KEY_PERSON_PENDING | Coordinator |

Schedule writes validate parent bounds, FS dependencies, cycles and project end-date recalculation in one transaction. If a folder is overdue and incomplete, member work access remains locked until an approved schedule change and all other access conditions permit work.

Delay-request rules: only the exact folder Key Person may submit while the folder is overdue-locked. At most one PENDING request may exist per folder; a submission while another is pending returns 409 `DELAY_REQUEST_ALREADY_PENDING`. If a request is rejected, the Key Person may submit a new request while the folder remains overdue; the new submission creates a new request ID and immutable history row. Approved/rejected requests are never overwritten or reopened. Approval must include valid revised dates, update the schedule and schedule history transactionally, recalculate dependent/parent/project dates, and re-evaluate access. If a later approved schedule occurrence becomes overdue again, another new request may be submitted.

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
| POST | /documents/{document_id}/delete | Soft-delete own eligible document | Original uploader only; writable state and retention checks apply |
| POST | /projects/{project_id}/documents/{document_id}/restore | Restore a soft-deleted document with audit record | Admin only; within 90 days and required bytes available |

| POST | /upload-batches/{batch_id}/items/{item_id}/retry | Retry one failed upload item without repeating successful items | Original uploader/member with current upload access |
| GET | /folders/{folder_id}/comments | List folder comments | Authorized folder user |
| POST | /folders/{folder_id}/comments | Add comment | Authorized user when project/folder is writable |

### Upload request and response

Request: `multipart/form-data` with repeated `files` parts and an `Idempotency-Key` header. Maximum 20 files, 100 MiB per file and 500 MiB combined. If combined size exceeds the batch limit, reject the entire request before accepting files. A successful upload acceptance creates a quarantined document version with `scan_status=PENDING_SCAN`; acceptance does not mean the file is downloadable.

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
        "version_id": "uuid",
        "scan_status": "PENDING_SCAN",
        "download_available": false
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
        "version_id": "uuid",
        "scan_status": "PENDING_SCAN",
        "download_available": false
      }
    ]
  }
}
```

A retry with the same idempotency key returns existing outcomes and must not duplicate successful documents. Upload-item `SUCCEEDED` means accepted into quarantine, not cleared for download. Expose scan state separately. A retry strategy for only failed items will be defined with the final upload contract; it must retain references to the original batch/item results. Exact file allowlist remains a policy decision.

### Approved file types (D-041)

The backend allowlist is PDF, DOC, DOCX, TXT, XLS, XLSX, CSV, PPT, PPTX, JPG, JPEG, PNG, GIF, WEBP and ZIP. Reject executables, scripts, macro-enabled Office formats (including DOCM/XLSM/PPTM), disk images and unknown formats. Validate extension, detected MIME and file signature/content; the client-provided Content-Type is not trusted. This applies independently to every file in a batch and every new document version. A mismatch returns `FILE_CONTENT_TYPE_MISMATCH`; a disallowed extension/type returns `FILE_TYPE_NOT_ALLOWED`.

### Mandatory malware scan lifecycle (D-040)

- Every initial upload and every new version enters `PENDING_SCAN`; store the object in quarantine and enqueue a scan.
- Scan states are `PENDING_SCAN`, `CLEAN`, `INFECTED` and `SCAN_FAILED`. Only `CLEAN` permits download. No preview or download endpoint may serve any other state.
- A first version is not set as `current_version_id` until it becomes CLEAN. When replacing an existing document, retain the previous CLEAN current version until the new version is CLEAN; then atomically promote the new version.
- A CLEAN result records `scanned_at`, scanner name/version and a safe result code. INFECTED is rejected, never promoted, and triggers an in-app notification to the uploader. SCAN_FAILED remains quarantined and triggers operational retry/alerting; notify the uploader that the file is unavailable if it cannot be scanned.
- Scanner timeout/unavailability is fail-closed. The user must not be able to bypass scanning by retrying download or changing the file URL.
- Scan completion is an internal service operation, not a public member endpoint. It must verify the scan job/version identity and update scan state/current version transactionally. Scan status changes are audited.
- New-version upload responses include `scan_status` and `download_available`; document detail/version responses expose the same safe fields. Download endpoints resolve only a CLEAN version. The API never exposes quarantine keys or raw scanner output.


### 10.1 Approved ownership and deletion rules

- A member may rename only a member-created folder they created, while the project and folder are writable. Template-generated folders cannot be renamed through member endpoints.
- A member may soft-delete only a member-created folder they created, and only when it has no active child folders and no active documents. Deletion never cascades.
- The original document uploader may soft-delete that document while the project/folder is writable and no retention/workflow restriction blocks it. A later version uploader does not gain document ownership.
- Soft deletion immediately hides the document from ordinary listings/downloads and records `deleted_at`, `deleted_by` and the deletion reason.
- Retain the document's stored version bytes for 90 days from `deleted_at`; after that, an internal scheduled cleanup permanently deletes eligible bytes after confirming no live version references the storage object.
- Keep document/version metadata, original uploader and per-version uploader attribution, and audit history after byte deletion. Record physical cleanup completion per version; never expose local filesystem paths or storage keys.
- Admin may restore a soft-deleted document only within the 90-day window, while its parent folder/project remain valid and required stored bytes are still available (D-046). The restore request requires a reason and creates an immutable audit record.
- Coordinator project-management authority does not override content ownership.
- Admin exceptional repair is not a general bypass. Any approved repair action must use an explicit Admin endpoint, require a reason and write immutable before/after audit data.
- Folder/document move is excluded from the initial release.
- `POST /projects/{project_id}/documents/{document_id}/restore` is Admin-only. It requires `{ "reason": "..." }`, validates the 90-day window, existing/restorable parent folder and non-cancelled project, and availability of the current CLEAN version bytes, then restores the document and writes an immutable audit record transactionally. Project Members and Coordinators receive 403; folder restore is not supported in Release 1. A file whose bytes have been permanently purged cannot be restored.

## 11. Notifications

Release 1 notification events are mandatory in-app messages. There are no user preference endpoints, email endpoints or email delivery jobs. The notification record includes a unique server-generated deduplication key so repeated event processing cannot create duplicate recipient notifications.

| Method | Endpoint | Purpose | Access |
|---|---|---|---|
| GET | /notifications | Current user's notifications, paginated | Authenticated |
| GET | /notifications/unread-count | Current user's unread count | Authenticated |
| PATCH | /notifications/{notification_id}/read | Mark own notification read | Recipient only |
| POST | /notifications/mark-all-read | Mark all own notifications read | Authenticated |


Every query is scoped to the authenticated recipient. A notification click is only a navigation hint; the destination resource is re-authorized normally. Release 1 is in-app only. Notifications are mandatory workflow events; there are no notification preference endpoints or email endpoints in Release 1. Each notification has a server-generated deduplication key. Notification records are retained for one year from `created_at`, after which an internal cleanup job deletes expired notification rows (D-047). This does not affect audit or project activity history.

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
- Exact list of Admin exceptional repair actions beyond the approved Admin-only document restore (D-046).
- Exact allowed file extensions/MIME types.
- Upload retry endpoint semantics for failed items after a partial-success batch.
- Define notification event catalogue and deduplication-key format; one-year retention is confirmed by D-047. Finalize only the cleanup job's cadence, batch size and monitoring; email is excluded from Release 1.
- Whether Coordinator can read project audit logs or only Admin.
- Folder restore remains excluded from Release 1; Admin-only document restore is confirmed by D-046.
- Whether to return 404 or 403 for inaccessible resources (recommend 404 to avoid resource enumeration).

## 15. Next review

Review endpoint coverage against every workflow and confirm unresolved policy items. Then finalize request/response schemas, permission matrix, status/error codes and OpenAPI tags. Do not implement routes until the API contract is approved.


## 16. API contract amendments — permission and workflow review

This section supersedes conflicting first-draft endpoint descriptions above. It incorporates the permission matrix and workflow validation.

### 16.1 Automatic activation

There is no user-facing activation command in the normal workflow. Every setup-changing operation (work-role assignment, folder assignment, Key Person selection and schedule configuration) invokes a common readiness evaluator. When the final required condition becomes valid:
1. Lock/re-read the relevant project setup state.
2. Validate required work roles, all official folder assignments, exactly one Key Person per official folder, schedules, parent-child bounds, dependency graph and calculated project end date.
3. Capture baseline duration weights for official leaf folders.
4. Change project status from DRAFT to ACTIVE.
5. Record project status/audit history and create notification events.
6. Commit atomically.

The readiness-preview endpoint is read-only. A concurrent mutation must not activate an invalid or partially configured project.

### 16.2 Assignment readiness and Key Person replacement

Folder details and Coordinator assignment views expose readiness: READY, ASSIGNMENT_PENDING or KEY_PERSON_PENDING.
- Zero active direct assignees => ASSIGNMENT_PENDING and no Key Person.
- Exactly one active direct assignee => automatically make that member Key Person.
- More than one active direct assignee and no valid Key Person => KEY_PERSON_PENDING; Coordinator selects one.
- If the current Key Person leaves, is removed or is deactivated, revoke their assignment and apply the same rules immediately.
- Notify the Coordinator of affected folders.
- Activation is blocked until every official folder is READY.

The Coordinator resolution endpoint may only choose active project members with active direct assignment to that exact folder. A single remaining eligible assignee is auto-selected by the service.

### 16.3 Upload retry contract

`POST /upload-batches/{batch_id}/items/{item_id}/retry`

- Requires current authentication, active user, current project/folder upload access and writable lifecycle/schedule state.
- Only a failed item can be retried. A successful item returns its existing result and is never uploaded again.
- The server uses persisted batch-item identity/idempotency data; the client must not create a new document identity for a retry.
- Request body is multipart with one replacement file payload for the failed item. The payload is revalidated for size, type, content signature and current authorization.
- Response returns the same batch item identity with updated status and, on success, document_id and version_id.
- Repeated retry requests are idempotent. Concurrent retries for one item are serialized so only one can create a document.
- Failed items may be retried independently; successful siblings remain unchanged.
- Existing limits remain: at most 20 files per batch, 100 MiB per file and 500 MiB combined original batch size. A batch whose declared combined size exceeds 500 MiB is rejected before accepting any item.
- Store a stable client item key plus server item ID and idempotency record. Do not rely on filename alone as identity.

### 16.4 User deactivation and reactivation

Deactivation is a dedicated Admin operation, not a plain account-status patch:
1. Mark the user inactive and invalidate active sessions/refresh credentials.
2. Revoke active project memberships/assignments according to the agreed deactivation workflow.
3. Clear Key Person designations and resolve affected folders using assignment readiness rules.
4. Preserve documents, comments, progress history, audit history and original uploader identity.
5. Notify affected Coordinators.
6. Commit state changes and audit record transactionally.

Reactivation restores account sign-in only. It does not restore prior project membership, work-role assignments, folder assignments or Key Person designation.

### 16.5 Scheduled workflow events

These are backend scheduled jobs/domain events, not browser-triggered endpoints:
- When an official folder becomes overdue and remains below 100%, enforce the member write lock and notify the Coordinator.
- At the calculated project end date, notify the Coordinator with incomplete official folders, their progress and delay-request status.
- When all official template folders reach 100%, notify the Coordinator that the project is ready for review. The project remains ACTIVE until the Coordinator explicitly confirms completion.
- Notification generation must be idempotent per event/target/recipient so job retries do not create duplicate notifications.
- Notification records are persisted for each recipient. All list, count, mark-read and mark-all-read operations are scoped to the authenticated user.
- Release 1 delivers notifications in-app only. Email delivery is explicitly out of scope for Release 1.
- The notification panel, unread count, mark-one-read and mark-all-read operations are recipient-scoped to the authenticated user.
- Notifications are generated from committed business events and persisted; creation must be idempotent per event, target and recipient.
- A notification click returns/opens only a reference; the destination API must independently recheck current authorization.
- Do not expose email notification preferences, email delivery jobs or email-specific API fields in Release 1.

### 16.6 Audit event requirements

The following operations create immutable audit/history entries with actor, target, timestamp, reason where required and relevant before/after values:
- user deactivation/reactivation;
- project creation, Coordinator replacement and project status changes;
- hold/resume, completion confirmation, cancellation and reopening;
- member add/remove, leave/rejoin request decisions;
- work-role assignments, folder assignments and Key Person changes;
- schedule changes, delay submissions/decisions and access lock/unlock transitions;
- progress changes;
- document upload, new version, rename/move/delete/restore where enabled;
- folder create/rename/delete/restore.

Audit history is read-only through application APIs. Coordinator project audit-read access remains proposed; Admin can read organization-wide audit records.

### 16.7 Project state transition enforcement

The service enforces the transition table in the permission/workflow document:
- DRAFT -> ACTIVE only by automatic setup completion.
- ACTIVE -> ON_HOLD by Coordinator or Admin with mandatory reason.
- ON_HOLD -> ACTIVE by Coordinator or Admin after resume recalculation.
- ACTIVE -> COMPLETED only by Coordinator after all official folders are 100%.
- ACTIVE -> CANCELLED by Coordinator or Admin with mandatory reason, subject to final cancellation policy.
- COMPLETED/CANCELLED -> ACTIVE only through Coordinator selective reopening with mandatory reason, selected folders and validated revised dates.
- No direct ON_HOLD -> COMPLETED transition; resume/review and explicit completion confirmation are required.
- DRAFT cancellation behavior remains undecided and must not be added implicitly.

All state-changing endpoints use optimistic concurrency or row-level locking as appropriate and return 409 for stale/conflicting transitions.

### 16.8 Authorization invariants

- Key Person is a capability attached to an active direct folder assignment, not a system role.
- A Coordinator's authority is limited to the project where they are the active Coordinator.
- Coordinator management access does not automatically grant project-member upload, progress or document ownership rights.
- Admin does not automatically become Key Person or document owner.
- Parent assignment grants inherited descendant access; child assignment does not grant parent/sibling access.
- Every document read/download and notification navigation rechecks current access.
- Project ON_HOLD, COMPLETED and CANCELLED block member writes. The only agreed overdue-lock exception is the exact folder Key Person submitting a delay explanation.
- Project Member writes require active account, active membership, applicable folder access, ACTIVE project, valid schedule and operation-specific ownership/Key Person authority.

### 16.9 Standard endpoint error codes

| HTTP | Error code examples | Meaning |
|---|---|---|
| 401 | AUTHENTICATION_REQUIRED, SESSION_REVOKED | No valid active session |
| 403 | ACTION_NOT_PERMITTED, PROJECT_ROLE_REQUIRED | Resource visible but operation not permitted |
| 404 | RESOURCE_NOT_FOUND | Missing or not visible to caller |
| 409 | INVALID_STATE_TRANSITION, STALE_UPDATE, KEY_PERSON_CONFLICT, IDEMPOTENCY_CONFLICT | Current state/version conflicts with request |
| 413 | FILE_TOO_LARGE, BATCH_TOO_LARGE | Upload size limits exceeded |
| 422 | PROJECT_NOT_READY, ASSIGNMENT_PENDING, KEY_PERSON_PENDING, SCHEDULE_INVALID, DEPENDENCY_CYCLE, FOLDER_OVERDUE_LOCKED | Request is structurally valid but violates business rules |
| 429 | RATE_LIMITED | Request throttled |

Do not return internal storage keys, password hashes, token secrets, stack traces or another user's private notification data.

## 17. Final API review checklist before implementation

- [ ] Permission matrix reviewed against every endpoint.
- [ ] Admin, Coordinator, Key Person and Project Member scopes approved.
- [ ] Automatic activation is triggered by final valid setup mutation.
- [ ] Assignment and Key Person pending-resolution workflows are specified.
- [ ] User deactivation/reactivation semantics are transactional.
- [ ] Failed upload item retry is idempotent and cannot duplicate successful items.
- [ ] Scheduled deadline and completion-ready notification events are specified.
- [ ] All lifecycle and content mutations have audit/history coverage.
- [ ] Request/response schemas and error codes are complete.
- [ ] Open policy decisions are resolved before final OpenAPI and implementation tasks.

## Malware scanning integration — D-040, D-044 and D-045

- No scanner product/provider is selected for Release 1 (D-045).
- Upload endpoints store bytes in private quarantine and return the per-version scan state (normally `PENDING_SCAN`). A quarantined version is not downloadable or previewable.
- The selected scanner will be invoked only through an internal scanner worker/adapter. The browser, project member, Coordinator and Admin cannot call a public endpoint to mark a file CLEAN or provide a scan result.
- The trusted internal result handler must validate the version and scan attempt, persist `scan_status`, `scanned_at`, `scanner_name`, `scanner_version` and `scan_result_code`, and atomically promote a newly CLEAN version when appropriate.
- `CLEAN` is the only downloadable state. `INFECTED` is rejected and retained in isolated quarantine for 30 days from detection (D-044), after which internal cleanup deletes bytes but retains metadata/audit. `SCAN_FAILED` remains quarantined and is retried; scanner outage or timeout fails closed.
- Keep scanner integration behind a replaceable adapter so provider selection or replacement does not change the public API contract. If no scanner is configured or available, files remain quarantined; all other upload security controls remain required.

## Notification history after membership removal

Existing notifications remain available to their original recipient after project membership removal, voluntary leave, or assignment revocation. Notification list and read-state endpoints remain recipient-scoped and do not require current membership in the referenced project. The one-year retention policy applies.

A notification reference never grants access. Every referenced resource endpoint must independently authorize the current user. If the user no longer has access, return the normal 404/403 behavior for that resource; do not restore membership or assignments.
