# Bridge 2.0 — API Permission Matrix and Workflow Validation

Status: design review draft. Base path: `/api/v1`. Authorization is enforced by FastAPI services on every request; frontend visibility is not authorization.

## 1. Authorization vocabulary

- **Admin**: active user with system role ADMIN. Organization-wide administration. Project-wide management actions are limited to explicitly listed endpoints.
- **Coordinator**: the one active Coordinator assigned to the target project. Coordinator access is project-scoped and does not require a project_members row.
- **Project Member**: active project_members row for the target project.
- **Key Person**: active Project Member whose active direct folder_assignment for the exact target official folder has is_key_person=true. This is an additional capability, not a separate system role.
- **Assigned Member**: active Project Member with direct or inherited access to the target folder. Inherited access is resolved through ancestor direct assignments.
- **Owner**: original document uploader or creator, as applicable. Ownership does not bypass project lifecycle, schedule or folder access restrictions.
- Unless a row explicitly grants access, deny by default. Inaccessible resources should normally return 404 to avoid resource enumeration; use 403 when the resource is visible but the requested action is forbidden.
- Admin and Coordinator management access does not make them Key Persons and does not grant them authority to submit official progress as a Key Person.

## 2. Role and scope rules

| Capability | Admin | Coordinator | Key Person | Project Member |
|---|---|---|---|---|
| Organization user administration | Yes | No | No | No |
| Template administration | Yes | No | No | No |
| Create project / select template | Yes | No | No | No |
| Project management | All projects, subject to endpoint | Assigned project | No | No |
| Add/remove project members | Admin emergency/administrative access; removal policy must be explicit | Yes, assigned project | No | No |
| Assign work roles and folders | Admin oversight | Yes, assigned project | No | No |
| Select Key Person | Admin emergency action only if explicitly authorized; not assumed | Yes | No | No |
| Browse project | Yes | Yes | Active membership/assignment scope | Active membership/assignment scope |
| Browse inherited descendants | Yes | Yes | Yes, where inherited access exists | Yes, where inherited access exists |
| Create member folders | No implicit member capability | Management access | As assigned member | As assigned member |
| Upload files / new versions | No implicit member upload capability | No implicit member upload capability | If assigned and writable | If assigned and writable |
| Update official progress | No | No | Exact folder only | No |
| Submit delay explanation | No | No | Exact designated folder only | No |
| Approve/reject delay | No | Yes | No | No |
| Hold/resume project | Yes | Yes | No | No |
| Confirm completion | No | Yes | No | No |
| Reopen completed/cancelled project | Admin capability is not part of the agreed immediate Coordinator workflow; reserve for explicitly granted emergency permission | Yes, immediate audited action | No | No |
| Read own notifications | Yes | Yes | Yes | Yes |
| Read another user's notifications | No | No | No | No |

**Important:** Admin access is not a blanket bypass of member-level content ownership. Exceptional file move/rename/restore/delete permissions remain unresolved and must be separately authorized, reasoned and audited.

## 3. Endpoint permission matrix

### 3.1 Authentication and profile

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| POST | /auth/login | Public | Public | Public | Public | Credentials valid; account active |
| POST | /auth/refresh | Own credential | Own credential | Own credential | Own credential | Valid refresh credential |
| POST | /auth/logout | Own session | Own session | Own session | Own session | Revoke current session |
| GET | /auth/me | Own | Own | Own | Own | Return own identity/roles/permissions |
| PATCH | /auth/me | Own | Own | Own | Own | Only permitted profile fields |
| POST | /auth/change-password | Own | Own | Own | Own | Verify current credential and policy |

### 3.2 Organization users and RBAC

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /admin/users | Yes | No | No | No | Organization user search |
| POST | /admin/users | Yes | No | No | No | Create organization account |
| GET | /admin/users/{user_id} | Yes | No | No | No | Organization user details |
| PATCH | /admin/users/{user_id} | Yes | No | No | No | Update/deactivate; deactivation workflow is atomic |
| PUT | /admin/users/{user_id}/system-roles | Yes | No | No | No | Assign system roles |
| GET | /admin/system-roles | Yes | No | No | No | Role/permission catalogue |

### 3.3 Templates

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /templates | Yes | No | No | No | Template administration |
| POST | /templates | Yes | No | No | No | Create template |
| GET | /templates/{template_id} | Yes | No | No | No | Read template and versions |
| PATCH | /templates/{template_id} | Yes | No | No | No | Edit template metadata |
| POST | /templates/{template_id}/versions | Yes | No | No | No | Create draft version |
| GET | /template-versions/{version_id} | Yes | No | No | No | Read template version |
| PUT | /template-versions/{version_id}/folders | Yes, draft | No | No | No | Save hierarchy |
| PUT | /template-versions/{version_id}/work-roles | Yes, draft | No | No | No | Save work roles |
| PUT | /template-versions/{version_id}/role-requirements | Yes, draft | No | No | No | Save required/optional roles |
| PUT | /template-versions/{version_id}/schedules | Yes, draft | No | No | No | Save durations |
| PUT | /template-versions/{version_id}/dependencies | Yes, draft | No | No | No | Save FS links; reject cycles |
| POST | /template-versions/{version_id}/publish | Yes | No | No | No | Validate and freeze version |
| POST | /template-versions/{version_id}/archive | Yes | No | No | No | Archive without breaking existing projects |

Published template versions are immutable. Existing projects retain their selected version.

### 3.4 Projects and lifecycle

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /projects | All | Assigned projects | Member projects | Member projects | Return only visible projects |
| POST | /projects | Yes | No | No | No | Create DRAFT from published version; set start date and Coordinator |
| GET | /projects/{id} | Yes | Assigned project | Member project | Member project | Project scope check |
| PATCH | /projects/{id} | DRAFT | DRAFT, assigned project | No | No | Only permitted DRAFT metadata |
| PUT | /projects/{id}/coordinator | Yes | No | No | No | Replace Coordinator; preserve assignment history |
| GET | /projects/{id}/dashboard | Yes | Assigned project | Member project | Member project | Data filtered to permitted project scope |
| POST | /projects/{id}/validate-activation | Yes | Assigned project | No | No | Readiness report; no state mutation |
| POST | /projects/{id}/activate | System after final setup mutation | System after final setup mutation | No | No | No manual approval gate; transaction revalidates |
| POST | /projects/{id}/hold | Yes | Assigned project | No | No | Mandatory reason; freeze remaining duration |
| POST | /projects/{id}/resume | Yes | Assigned project | No | No | Recalculate remaining schedules |
| POST | /projects/{id}/confirm-completion | No | Assigned project | No | No | Only after all official folders are 100% |
| POST | /projects/{id}/cancel | Yes | Assigned project | No | No | Mandatory reason; confirm exact cancellation policy before implementation |
| POST | /projects/{id}/reopen | No by default | Assigned project | No | No | Immediate audited selective reopen; reason and revised dates required |

Project status constraints apply to every endpoint, including direct object URLs. ON_HOLD is read-only for members. COMPLETED/CANCELLED are read-only except the explicit reopening operation.

### 3.5 Membership, work roles and member requests

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /projects/{id}/members | Yes | Assigned project | No by default | Own membership only | Historical membership visible to management |
| POST | /projects/{id}/members | No by default | Assigned project | No | No | Add existing active organization user |
| DELETE | /projects/{id}/members/{membership_id} | Admin deactivation workflow only | Assigned project | No | No | Mandatory reason; revoke access and assignments |
| GET | /projects/{id}/work-roles | Yes | Assigned project | No | No | List template roles and assignments |
| PUT | /projects/{id}/work-role-assignments | No by default | Assigned project | No | No | Assign active project members to template roles |
| GET | /projects/{id}/member-requests | Yes, oversight | Assigned project | Own requests only | Own requests only | Scope to request owner/manager |
| POST | /projects/{id}/member-requests/{request_id}/approve | No by default | Assigned project | No | No | Approve eligible leave/rejoin request |
| POST | /projects/{id}/member-requests/{request_id}/reject | No by default | Assigned project | No | No | Rejection note required |
| POST | /projects/{id}/member-requests/{request_id}/withdraw | No | No | Own pending request | Own pending request | Only requester; pending state only |
| POST | /projects/{id}/leave-requests | No | No | Own active membership | Own active membership | Reason required |
| POST | /projects/{id}/rejoin-requests | No | No | Own former membership | Own former membership | Allowed only when lifecycle permits |

Rejoin creates a new membership cycle and does not restore work roles, folder assignments or Key Person designation. Rejoin is allowed in ACTIVE and ON_HOLD; the latter remains read-only. COMPLETED/CANCELLED projects must be reopened first.

### 3.6 Folders, assignments and Key Persons

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /projects/{id}/folders/tree | Yes | Assigned project | Authorized folder scope | Authorized folder scope | Return only folders user may browse |
| GET | /folders/{id} | Yes | Assigned project | Direct/inherited access | Direct/inherited access | Verify project and folder visibility |
| POST | /folders/{id}/children | No implicit permission | Assigned project | If assigned and writable | If assigned and writable | Creates MEMBER_CREATED child only |
| PATCH | /folders/{id} | Admin override unresolved | Coordinator management | Creator, permitted fields | Creator, permitted fields | No template-folder mutation; lifecycle/schedule checks |
| DELETE | /folders/{id} | Admin override unresolved | Coordinator management | Creator, if eligible | Creator, if eligible | Soft delete only; block unsafe cascade/content loss |
| GET | /folders/{id}/assignments | Yes | Assigned project | No | No | Direct assignment roster |
| PUT | /folders/{id}/assignments | Admin emergency policy unresolved | Assigned project | No | No | Assign/revoke active same-project members |
| PUT | /folders/{id}/key-person | Admin emergency policy unresolved | Assigned project | No | No | Choose only among active direct assignees |
| GET | /folders/{id}/effective-access | Yes | Assigned project | No | No | Administrative explanation of direct/inherited paths |

A folder parent assignment grants inherited browse/work access to descendants while the path remains valid. Revoking one path does not remove access if another valid path remains. Inherited access never grants Key Person status or progress authority.

### 3.7 Schedule and delay workflows

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /projects/{id}/schedule | Yes | Assigned project | Member project | Member project | Authorized schedule view |
| GET | /folders/{id}/schedule | Yes | Assigned project | Authorized folder | Authorized folder | Scope check |
| PUT | /projects/{id}/schedule | Admin oversight; mutation not assumed | Assigned project | No | No | Validate parent bounds, FS graph and end date |
| POST | /folders/{id}/delay-requests | No | No | Exact folder Key Person | No | Key Person may submit while overdue-locked; one pending request per folder; after rejection a new request is allowed while still overdue |
| GET | /projects/{id}/delay-requests | Yes | Assigned project | Own submitted requests | Own submitted requests | Do not expose unrelated private requests |
| POST | /delay-requests/{id}/approve | No by default | Assigned project | No | No | Revised dates and decision recorded |
| POST | /delay-requests/{id}/reject | No by default | Assigned project | No | No | Review note; folder remains locked |

Schedule changes must preserve calendar-day inclusive duration, FS predecessor rules, parent-child date bounds and project end-date calculation. Approval never bypasses ON_HOLD/COMPLETED/CANCELLED, membership, assignment or other schedule rules.

### 3.8 Progress

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /folders/{id}/progress | Yes | Assigned project | Authorized folder | Authorized folder | Current/derived value and history |
| PUT | /folders/{id}/progress | No | No | Exact active Key Person only | No | Official leaf folders only; percentage and note |
| GET | /projects/{id}/progress | Yes | Assigned project | Member project | Member project | Official leaf breakdown and duration-weighted aggregate |

Parent progress is derived from official descendant leaves; project progress counts official leaves once, weighted by baseline duration captured at activation. Upload activity never changes progress. Progress writes are rejected while held, closed, overdue-locked or otherwise not writable.

### 3.9 Uploads, documents, comments and versions

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /folders/{id}/documents | Yes | Assigned project | Authorized folder | Authorized folder | List metadata only |
| POST | /folders/{id}/uploads | No implicit upload bypass | No implicit upload bypass | If assigned and writable | If assigned and writable | Multi-file, partial success, configured limits |
| GET | /documents/{id} | Yes | Assigned project | Authorized document | Authorized document | Verify folder access |
| GET | /documents/{id}/versions | Yes | Assigned project | Authorized document | Authorized document | Preserve version history |
| POST | /documents/{id}/versions | No implicit upload bypass | No implicit upload bypass | If assigned and writable | If assigned and writable | New immutable version |
| GET | /documents/{id}/download | Yes | Assigned project | Authorized document | Authorized document | Stream through authorized storage service |
| GET | /documents/{id}/versions/{version_id}/download | Yes | Assigned project | Authorized document | Authorized document | Version must belong to document |
| DELETE | /documents/{id} | Admin override unresolved | Coordinator override unresolved | Original uploader, if eligible | Original uploader, if eligible | Soft delete; never delete another member's content |
| POST | /admin/documents/{id}/restore | Admin only | No | No | No | Admin-only; within 90-day retention, valid parent/project and stored bytes, mandatory reason and audit (D-046) |
| GET | /folders/{id}/comments | Yes | Assigned project | Authorized folder | Authorized folder | Read comments in visible scope |
| POST | /folders/{id}/comments | No | If writable management action | If writable | If writable | Block during hold/closed/locked states |

The original uploader remains recorded permanently. Each document version has its own uploader. A member can delete only their own eligible upload. Key Person status does not confer ownership over folder content.

### 3.10 Notifications, reports and audit

| Method | Endpoint | Admin | Coordinator | Key Person | Project Member | Rule |
|---|---|---:|---:|---:|---:|---|
| GET | /notifications | Own only | Own only | Own only | Own only | Recipient ID always comes from auth context |
| GET | /notifications/unread-count | Own only | Own only | Own only | Own only | Recipient-scoped count |
| PATCH | /notifications/{id}/read | Own only | Own only | Own only | Own only | Must be recipient |
| POST | /notifications/mark-all-read | Own only | Own only | Own only | Own only | Only current user's notifications |

| GET | /projects/{id}/reports/progress | Yes | Assigned project | No by default | No by default | Management report |
| GET | /projects/{id}/reports/schedule | Yes | Assigned project | No by default | No by default | Management report |
| GET | /projects/{id}/reports/assignments | Yes | Assigned project | No by default | No by default | Management report |
| GET | /projects/{id}/audit-logs | Yes | Assigned project, own project only | No | No | Coordinator read access is recommended for managing their project; Admin all projects |

Audit events are not editable/deletable through normal application APIs. Every sensitive state change records actor, entity, action, reason where required, and before/after values.

## 4. Cross-cutting authorization decision sequence

Every protected request must evaluate in this order:

1. Authenticate the caller and confirm the user is active.
2. Resolve the target resource and its project/template scope.
3. Determine system role and project-specific role (Coordinator, active member, Key Person, owner).
4. Check exact operation permission.
5. Check direct/inherited folder access where relevant.
6. Check project lifecycle state.
7. Check folder schedule, overdue lock and pause state.
8. Check ownership and exact Key Person constraints for the operation.
9. Execute the mutation and write required history/audit/notifications in the same transaction or via a reliable transactional outbox.

Never trust a user ID, role, membership ID, recipient ID, uploader ID or Key Person flag supplied by the client without resolving it from authoritative database state.

## 5. Workflow validation checklist

| Agreed workflow | Required API operation(s) | Coverage | Validation / missing detail |
|---|---|---|---|
| Admin creates template and nested folders | Template CRUD; draft folder save | Covered | Validate same-version parent references and hierarchy cycles |
| Admin defines work roles and required/optional folder roles | Work-role and role-requirement save | Covered | Required roles must be assigned before activation |
| Admin configures durations and FS dependencies | Schedule/dependency save | Covered | Reject self-links/cycles; positive durations; non-negative lag |
| Admin publishes immutable version | Publish endpoint | Covered | Validate all template structure before publication |
| Admin creates project with start date and Coordinator | Project create | Covered | Generate folders/schedules/dependencies atomically |
| Coordinator adds existing organization users | Add member | Covered | Active organization user only; no organization-user creation |
| Coordinator assigns work roles | Work-role assignment | Covered | Required roles assigned; optional roles may remain vacant |
| Work-role assignment generates folder assignments | Assignment service | Partial | Contract must specify deterministic mapping from each role to all required folders and avoid duplicate active assignments |
| Coordinator assigns direct folder assignees | Folder assignment save | Covered | Same-project active membership only |
| One assignee becomes Key Person automatically | Assignment service | Partial | Trigger/service must auto-designate sole assignee |
| Multiple assignees require Coordinator selection | Key Person endpoint | Covered | Enforce candidate is active direct assignee |
| Key Person leaves/deactivated/removed | Membership/deactivation transaction | Partial | Revoke assignment, clear Key Person, mark KEY_PERSON_PENDING; one remaining direct assignee auto-selected; multiple require Coordinator; zero => ASSIGNMENT_PENDING; notify Coordinator |
| Coordinator resolves assignment pending | Assignment and Key Person endpoints | Covered | Activation blocked until all official folders valid |
| Project becomes ACTIVE after setup is complete | Automatic activation service | Partial | Activation must occur automatically after final valid setup mutation; transactionally revalidate all conditions |
| Project end date derives from latest official folder | Schedule service | Covered | Exclude member-created folders |
| Parent/child schedule windows and FS dependencies | Schedule service | Covered | Inclusive calendar-day arithmetic; child within parent; multiple predecessors |
| Hold project with reason | Hold endpoint | Covered | Freeze remaining inclusive duration; preserve completed folders |
| Resume project | Resume endpoint | Covered | Multiple holds; cumulative pause; recalculate dependency/parent dates and end date |
| Member-created nested folders | Child-folder endpoint | Covered | Inherited access, same-project parent, cycle prevention, only while writable |
| Multi-file upload with partial success | Upload batch endpoint | Covered | Per-file outcomes; max count/per-file/total limits; total over limit rejects entire batch |
| Retry failed files without duplicating successes | Upload retry contract | Partial | Define retry-failed-items endpoint or batch item retry; stable per-item idempotency key and persisted item outcomes required |
| Upload new version of existing document | Version endpoint | Covered | Immutable version; original uploader and version uploader retained |
| Member deletes own upload/folder | Delete endpoints | Partial | Eligibility, soft-delete descendant behavior and safe restore need exact rules |
| Only exact Key Person updates official progress | Progress endpoint | Covered | Leaf-only, 0–100, note, append-only history, lifecycle/schedule enforcement |
| Parent progress derives from descendant leaves | Progress read/service | Covered | Duration-weighted baseline calculation; no parent manual writes |
| Incomplete folder locks after end date | Schedule access service | Covered | Lock must be enforced server-side on every write, not only UI |
| Key Person submits delay explanation while locked | Delay request endpoint | Covered | Exception must allow only this narrowly scoped action |
| Coordinator approves/rejects delay | Delay review endpoints | Covered | Approval sets revised dates and re-evaluates access; rejection leaves lock |
| All official folders reach 100% | Notification event | Partial | Emit Coordinator notification; project remains ACTIVE until confirmation |
| Project end date reached with incomplete folders | Deadline event | Partial | Scheduled background job required to notify Coordinator with incomplete folders/progress/delay state |
| Coordinator confirms completion | Completion endpoint | Covered | Recheck all official folders at transaction time |
| Coordinator cancels project | Cancel endpoint | Partial | Cancellation reason/history agreed; endpoint semantics and permitted source states need a strict transition table |
| Coordinator reopens selected folders in closed project | Reopen endpoint | Covered | Immediate; mandatory reason; selected folders; preserve previous values; selected progress reset appropriately; validate revised schedule |
| Member leave request and Coordinator decision | Leave/review endpoints | Covered | Pending withdrawal allowed; processed request cannot be withdrawn |
| Member rejoin request | Rejoin endpoint | Covered | New membership cycle; no assignment restoration; only ACTIVE/ON_HOLD projects |
| User deactivation by Admin | Admin user update + workflow service | Partial | Must atomically revoke all active project access/assignments and notify Coordinators; reactivation does not restore |
| Per-user in-app notifications | Notification endpoints | Covered | Recipient scoping at query and mutation; unread count/read timestamp |
| Notification navigation | Notification link + resource GET | Covered | Destination always re-authorized |
| Audit and history | Audit/status/progress/schedule/assignment histories | Partial | Define event catalogue and ensure all high-impact transitions emit audit records |
| Project dashboards/reports | Dashboard/report endpoints | Covered | Read-only, paginated where lists; no aggregate double-counting |

## 6. Missing API operations to add before implementation

The current API contract needs these explicit additions or clarifications:

1. **Automatic activation hook:** activation is triggered by the final setup mutation after validation; do not make a manual activation endpoint a required user action. Keep a readiness endpoint for preview.
2. **Folder assignment status/readiness:** expose assignment-pending and key-person-pending state in folder details and activation validation.
3. **Failed upload retry:** add a batch-item retry operation, for example `POST /upload-batches/{batch_id}/items/{item_id}/retry`, authorized against the original folder and current access. A retry must not repeat successful items.
4. **Deadline notifications:** add a scheduled job/event for project-end and overdue-folder notifications; these are not caused by a browser request.
5. **Completion notification:** emit a Coordinator notification when all official template folders reach 100%.
6. **User deactivation workflow:** make Admin deactivation a dedicated transactional service with assignment cleanup and Coordinator notifications; avoid a simple boolean update only.
7. **Key Person replacement workflow:** add a Coordinator action to resolve KEY_PERSON_PENDING; enforce automatic selection when exactly one eligible direct assignee remains.
8. **Folder pending status:** persist or reliably derive ASSIGNMENT_PENDING and KEY_PERSON_PENDING so the dashboard and activation validator can show actionable issues.
9. **Audit event coverage:** ensure project hold/resume, completion, cancellation, reopening, user deactivation, member removal/leave/rejoin, assignments, Key Person changes, delay decisions, schedule changes, document operations and progress updates are audited.
10. **Notification preferences:** keep in-app delivery mandatory and recipient-scoped. Do not expose email preferences as a release-one promise until email scope is decided.

## 7. Workflow state validation

### Project transitions

| Current state | Allowed next state | Actor | Required conditions |
|---|---|---|---|
| DRAFT | ACTIVE | System on final valid setup mutation | All required work roles, official folder assignees, exactly one Key Person per official folder, valid schedules/dependencies, calculated end date |
| ACTIVE | ON_HOLD | Coordinator or Admin | Mandatory reason |
| ON_HOLD | ACTIVE | Coordinator or Admin | Resume recalculation succeeds |
| ACTIVE | COMPLETED | Coordinator | All official template folders at 100%; explicit confirmation |
| ACTIVE | CANCELLED | Coordinator or Admin | Mandatory reason; exact cancellation policy to be finalized |
| COMPLETED | ACTIVE | Coordinator | Mandatory reason, selected folders, revised dates and validation |
| CANCELLED | ACTIVE | Coordinator | Same selective reopening validation |
| COMPLETED | ON_HOLD | No | Invalid |
| CANCELLED | ON_HOLD | No | Invalid |
| ON_HOLD | COMPLETED | No direct transition | Resume/review first, then explicit completion confirmation |
| DRAFT | CANCELLED | Not specified | Do not implement until draft cancellation behavior is explicitly decided |

### Folder/member access state precedence

A write is allowed only when all applicable checks pass:
- project is ACTIVE;
- user is active and has active project membership (unless Coordinator/Admin management operation);
- folder access is direct or inherited and operation is permitted;
- folder is within its valid schedule and not overdue-locked;
- the exact operation's ownership/Key Person condition passes.

ON_HOLD, COMPLETED and CANCELLED override normal member write access. A Key Person may submit only the agreed delay explanation on an overdue-locked folder. That exception does not permit uploads, comments, progress changes or other edits.

## 8. Security and consistency test cases

The API test suite must include at least:

1. Project Member A cannot read Project Member B's notifications or unread count.
2. A member cannot access a folder in another project by guessing its UUID.
3. A child-folder assignment does not grant access to its parent or sibling.
4. A parent-folder assignment grants inherited access to descendants.
5. Revoking one assignment path does not revoke access if another valid path remains.
6. An inherited assignee cannot update progress unless directly designated Key Person on that exact folder.
7. A Key Person for Folder A cannot update Folder B progress.
8. A non-Key Person cannot submit delay explanation.
9. An overdue Key Person can submit delay explanation but cannot upload or update progress.
10. No member can write while project is ON_HOLD, COMPLETED or CANCELLED.
11. Coordinator cannot confirm completion while any official folder is below 100%.
12. Member-created folders never affect official project progress or end date.
13. A template role/folder reference from another version is rejected.
14. A parent folder from another project is rejected.
15. A removed/deactivated member immediately loses access even if stale frontend state or token claims remain.
16. Rejoining does not restore old assignments or Key Person status.
17. A duplicate upload retry does not create duplicate successful documents or versions.
18. An invalid batch total is rejected before any file is accepted.
19. Two concurrent Key Person selections cannot produce two active Key Persons.
20. Concurrent activation attempts cannot activate an incompletely configured project.
21. Concurrent schedule changes cannot violate parent bounds or dependency order.
22. Notification destination navigation rechecks resource authorization.
23. Reopening only changes selected folders and preserves all unselected folder values.
24. Project end date is recalculated after approved schedule changes and resume.
25. Every sensitive state change has a corresponding audit/history record.

## 9. Remaining decisions (do not silently assume)

- Exact list of Admin exceptional repair operations beyond the approved Admin-only document restore (D-046); Coordinator has no content-ownership override.
- Exact initial file-type allowlist and content sniffing policy.
- Finalize cleanup cadence, batch size and monitoring for the confirmed one-year notification retention policy (D-047); Release 1 is confirmed in-app only.
- Folder restore is excluded from Release 1. Admin-only document restore is approved within the 90-day retention window, subject to valid parent/project and available bytes, mandatory reason and audit (D-046).
- Cancellation allowed from DRAFT or ON_HOLD, and whether members can request cancellation.
- Coordinator access to audit logs is recommended for assigned projects; confirm if desired.
- Exact upload item retry contract and idempotency retention.
- Whether Admin can act as emergency Coordinator for folder assignments/Key Person replacement. Current default is no implicit override.
- Authentication access/refresh token lifecycle and forced revocation on user deactivation.

## 10. Approval gate and next stage

This matrix and checklist are the authorization/workflow review baseline, not implementation approval. Before coding:
1. Resolve the policy items in section 9.
2. Update API_CONTRACTS_DRAFT.md with missing operations and exact request/response models.
3. Generate OpenAPI schemas and endpoint tests from the approved contracts.
4. Only then implement FastAPI routes and React permission-aware screens.



## 11. Approved file and folder ownership rules

The initial-release policy is approved and is defined in `FILE_AND_FOLDER_MANAGEMENT_POLICY_DRAFT.md`:
- Creator may rename their own member-created folder/document within writable scope.
- Creator may soft-delete their own member-created folder only when it has no active documents or child folders. No cascading deletion.
- Original document uploader may soft-delete their own document subject to lifecycle, schedule and retention checks.
- A later version uploader does not become document owner.
- Coordinator project-management access does not override content ownership.
- Admin exceptional repair must use explicit, reason-required, audited operations; no silent bypass.
- Folder/document move is deferred from the initial release.
- Soft-deleted document version bytes are retained for 90 days from `deleted_at`, then physically deleted by an internal cleanup process after checking for live references (D-043). Metadata, uploader attribution and audit history remain.
- The 90-day retention period is also the approved document-restore eligibility window for Admin only (D-046). Do not expose member, Coordinator or folder restore endpoints.


## 12. Soft-delete retention and restore workflow (D-043, D-046)

- Soft deletion immediately removes a document from ordinary listings and download access.
- Retain all stored version bytes for 90 days from the document's `deleted_at` timestamp.
- An internal, idempotent cleanup job permanently deletes eligible version bytes after 90 days and only when no active/live document version references the storage object.
- Preserve document/version metadata, original uploader and version uploader attribution, and audit history after byte deletion.
- Record per-version physical cleanup using `storage_deleted_at`; cleanup failures are retried and do not silently mark bytes as deleted.
- Admin may restore a document only within 90 days of `deleted_at`, when the parent folder/project remain valid and required bytes are still present. Require a reason and immutable audit record. Project Members and Coordinators cannot restore; folders cannot be restored in Release 1.
- Quarantined malware evidence has a separate retention policy.

## 13. Confirmed delay-request resubmission rules

- At most one PENDING delay request exists per folder, enforced by a partial unique database index.
- A second submission while a request is pending is rejected with 409 `DELAY_REQUEST_ALREADY_PENDING`.
- After rejection, the exact folder Key Person may submit a new request if the folder remains overdue-locked.
- Each submission creates a new request row; previous requests, review notes and decisions remain immutable history.
- Approval requires valid revised dates and transactionally updates schedule history, dependent dates, parent bounds and project end date before access is re-evaluated.
- A later overdue occurrence after an approved revision may generate another new request.

## 13. Confirmed notification channel scope

Release 1 is in-app only. Notification panel/list/count/read operations are scoped to the authenticated recipient. Email delivery, email preferences, notification preference endpoints and email jobs are excluded. Notifications are mandatory workflow events and use a unique server-generated deduplication key per logical event/target/recipient. Destination authorization is checked again when the user follows a notification. Notification rows are retained for one year from `created_at` and then removed by an idempotent cleanup job (D-047); audit logs and project/business history are not affected.
\n\n## 14. Confirmed mandatory malware scanning — D-040\n\n- Every uploaded file and every new document version is quarantined and starts in `PENDING_SCAN`.\n- Only versions in `CLEAN` state can be downloaded or previewed. Scan status must be checked server-side on every download; possession of a document/version ID or URL never bypasses it.\n- A new version does not replace a document's current version until it is `CLEAN`; the prior CLEAN current version remains available. A first version is unavailable until it becomes CLEAN.\n- `INFECTED` versions are rejected, never promoted, and the uploader is notified. `SCAN_FAILED`/scanner unavailability remains quarantined and is retried operationally; unknown scan outcomes are never treated as clean.\n- Scan-state changes and current-version promotion are transactional and audited. The scanner callback/worker is an internal trusted operation, not a public member endpoint.\n- Upload permission does not grant permission to download a quarantined version. Admin/Coordinator permissions do not bypass malware clearance.\n

## 15. Malware scanner provider — deferred (D-045)

- No scanner product/provider is selected or required for Release 1 at this design stage.
- The D-040 quarantine and fail-closed rules remain mandatory regardless of provider choice.
- Any provider selected during implementation planning must be invoked through an internal replaceable adapter. No browser user, Project Member, Key Person, Coordinator or Admin can directly set scan status or call a public scan-completion endpoint.
- The backend validates scan job/version identity and owns the authoritative state transition. Only a CLEAN result permits download; Admin and Coordinator access does not bypass quarantine.
- If no scanner is configured or available, files remain quarantined and unavailable; no role can bypass scanning.

## Notification authorization after membership removal

- All roles may read and update read state only for their own notification rows.
- Former Project Members retain access to their own existing notification history, even after membership removal or leave.
- This does not grant project, folder, document, report or request access. Referenced resources are independently authorized at access time.
- Notification cleanup follows D-047 and does not depend on current membership status.
