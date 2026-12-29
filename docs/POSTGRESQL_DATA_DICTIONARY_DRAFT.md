# Bridge 2.0 — PostgreSQL Data Dictionary Draft

Status: consolidated review draft. This is not yet an approved migration script.
Database: PostgreSQL. Primary identifiers: UUID. Timestamps: TIMESTAMPTZ stored in UTC. Business dates: DATE.
Use CHECK constraints for status values initially rather than PostgreSQL ENUM types, so adding statuses does not require enum migrations.

## 1. Database conventions

- Use `gen_random_uuid()` for UUID primary keys.
- Use `created_at TIMESTAMPTZ NOT NULL DEFAULT now()` and `updated_at TIMESTAMPTZ NOT NULL DEFAULT now()` where records are mutable.
- Use `deleted_at TIMESTAMPTZ NULL` for soft-deletable content. Do not soft-delete audit/history/version rows.
- Store file bytes on the application server's local filesystem for Release 1, outside PostgreSQL. Store an opaque generated storage key, never a public URL or filesystem path. Resolve the key only through the replaceable storage service adapter; do not expose physical paths through database-backed API responses.
- Use `BIGINT` for file sizes in bytes; use `SMALLINT` for percentages; use `INTEGER` for day counts and sort order.
- Use restrictive foreign keys for historical records. Avoid cascading deletion of project, member, document, version, progress, schedule or audit history.
- Add indexes for foreign keys and common project-scoped filters. Unique constraints should include project scope where appropriate.
- Every authorization-sensitive write is validated server-side inside a transaction. Frontend visibility is not authorization.

## 2. Identity and system authorization

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| users | id UUID PK; full_name VARCHAR(160); email CITEXT; password_hash TEXT; is_active BOOLEAN; created_at, updated_at TIMESTAMPTZ | UNIQUE(email); index(is_active). Use CITEXT extension or normalize email to lowercase with a unique index. |
| system_roles | id UUID PK; code VARCHAR(40); name VARCHAR(100); description TEXT | UNIQUE(code). Seed ADMIN, COORDINATOR, PROJECT_MEMBER. |
| permissions | id UUID PK; code VARCHAR(100); name VARCHAR(120); description TEXT | UNIQUE(code). |
| user_system_roles | id UUID PK; user_id UUID FK users; role_id UUID FK system_roles; assigned_by UUID FK users NULL; assigned_at TIMESTAMPTZ | UNIQUE(user_id, role_id); indexes on user_id and role_id. |
| system_role_permissions | role_id UUID FK system_roles; permission_id UUID FK permissions; created_at TIMESTAMPTZ | Composite PK(role_id, permission_id). |

System roles authorize access to application modules. Template work roles are project responsibilities and must not be used as system RBAC roles.

## 3. Templates and template structure

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| project_templates | id UUID PK; name VARCHAR(180); description TEXT NULL; is_active BOOLEAN; created_by UUID FK users; created_at, updated_at TIMESTAMPTZ | Index(is_active); name index for search. |
| template_versions | id UUID PK; template_id UUID FK project_templates; version_number INTEGER; status VARCHAR(20); published_by UUID FK users NULL; published_at TIMESTAMPTZ NULL; created_at TIMESTAMPTZ | UNIQUE(template_id, version_number); CHECK status IN ('DRAFT','PUBLISHED','ARCHIVED'). Published versions are immutable. |
| template_folders | id UUID PK; template_version_id UUID FK template_versions; parent_folder_id UUID NULL; name VARCHAR(180); description TEXT NULL; sort_order INTEGER; created_at, updated_at TIMESTAMPTZ | Composite self-FK (template_version_id,parent_folder_id) to same-version folder; UNIQUE(template_version_id,id); prevent cycles in service/recursive validation; index(version,parent_folder_id). |
| template_work_roles | id UUID PK; template_version_id UUID FK template_versions; name VARCHAR(120); description TEXT NULL; created_at TIMESTAMPTZ | UNIQUE(template_version_id,name); UNIQUE(template_version_id,id). |
| template_folder_role_requirements | id UUID PK; template_folder_id UUID FK template_folders; template_work_role_id UUID FK template_work_roles; is_required BOOLEAN | UNIQUE(template_folder_id,template_work_role_id). Validate both records belong to the same template version. |
| template_folder_schedules | id UUID PK; template_folder_id UUID FK template_folders; duration_days INTEGER; created_at, updated_at TIMESTAMPTZ | UNIQUE(template_folder_id); CHECK duration_days > 0. |
| template_folder_dependencies | id UUID PK; predecessor_folder_id UUID FK template_folders; successor_folder_id UUID FK template_folders; dependency_type VARCHAR(2) DEFAULT 'FS'; lag_days INTEGER DEFAULT 0 | UNIQUE(predecessor_folder_id,successor_folder_id); CHECK dependency_type='FS'; CHECK lag_days >= 0; CHECK predecessor <> successor; both folders must be in same template version; reject cycles. |

A published template version and all its folders, roles, schedules and dependencies are immutable. Changes are made in a new draft version and published as a new version.

## 4. Projects, Coordinator and membership

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| projects | id UUID PK; project_code VARCHAR(50); name VARCHAR(180); description TEXT NULL; template_version_id UUID FK template_versions; start_date DATE; calculated_end_date DATE NULL; status VARCHAR(20); created_by UUID FK users; created_at, updated_at TIMESTAMPTZ | UNIQUE(project_code); CHECK status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED'); index(status); index(template_version_id). |
| project_coordinator_assignments | id UUID PK; project_id UUID FK projects; coordinator_user_id UUID FK users; assigned_by UUID FK users; assigned_at TIMESTAMPTZ; ended_at TIMESTAMPTZ NULL; reason TEXT NULL; is_active BOOLEAN | Partial UNIQUE(project_id) WHERE is_active; index(coordinator_user_id,is_active). Keep ended assignment rows for history. |
| project_members | id UUID PK; project_id UUID FK projects; user_id UUID FK users; status VARCHAR(20); joined_at TIMESTAMPTZ; left_at TIMESTAMPTZ NULL; created_by UUID FK users; created_at TIMESTAMPTZ | CHECK status IN ('ACTIVE','REMOVED','LEFT'); partial UNIQUE(project_id,user_id) WHERE status='ACTIVE'; UNIQUE(project_id,id); index(user_id,status). A rejoin creates a new membership row/cycle. |
| project_role_assignments | id UUID PK; project_member_id UUID FK project_members; template_work_role_id UUID FK template_work_roles; assigned_by UUID FK users; assigned_at TIMESTAMPTZ; ended_at TIMESTAMPTZ NULL; status VARCHAR(20) | CHECK status IN ('ACTIVE','ENDED'); partial uniqueness for one active assignment of a role to a member; validate role belongs to project's selected template version. |

A Coordinator is not automatically a project member. Exactly one active Coordinator is allowed per project. A Coordinator can add only existing active organization users as project members.

## 5. Project folder hierarchy and direct assignments

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| project_folders | id UUID PK; project_id UUID FK projects; parent_folder_id UUID NULL; name VARCHAR(180); description TEXT NULL; folder_source VARCHAR(20); template_folder_id UUID NULL FK template_folders; created_by UUID FK users; sort_order INTEGER; created_at, updated_at TIMESTAMPTZ; deleted_at TIMESTAMPTZ NULL | CHECK folder_source IN ('TEMPLATE','MEMBER_CREATED'); CHECK TEMPLATE requires template_folder_id and MEMBER_CREATED requires NULL; UNIQUE(project_id,id); composite self-FK(project_id,parent_folder_id) to project_folders(project_id,id); index(project_id,parent_folder_id); prevent cycles. Validate template origin belongs to project's selected template version. |
| folder_assignments | id UUID PK; project_folder_id UUID; project_member_id UUID; assigned_by UUID FK users; assigned_at TIMESTAMPTZ; ended_at TIMESTAMPTZ NULL; status VARCHAR(20); is_key_person BOOLEAN DEFAULT FALSE | CHECK status IN ('ACTIVE','REVOKED'); partial UNIQUE(project_folder_id,project_member_id) WHERE status='ACTIVE'; partial UNIQUE(project_folder_id) WHERE is_key_person AND status='ACTIVE'; composite FKs must ensure folder and member belong to same project; indexes on project_member_id/status and project_folder_id/status. |
| folder_assignment_history | id UUID PK; folder_assignment_id UUID FK folder_assignments; action VARCHAR(30); previous_key_person_user_id UUID NULL FK users; new_key_person_user_id UUID NULL FK users; performed_by UUID FK users; reason TEXT NULL; created_at TIMESTAMPTZ | CHECK action IN ('ASSIGNED','REVOKED','KEY_PERSON_SELECTED','KEY_PERSON_REMOVED'); index(folder_assignment_id,created_at). Keep append-only. |

Only direct assignments are stored. A direct assignment to a parent grants inherited access to descendants; descendant access is resolved by walking ancestors. Inherited access does not grant Key Person or progress authority. A Key Person must be an active direct assignee of that exact official folder. Activation validation requires at least one active direct assignee and exactly one active Key Person for every official template folder. If one assignee exists, select them automatically; if multiple exist, Coordinator selects one.

If a Key Person leaves or loses assignment, remove the designation and set the folder's setup condition to KEY_PERSON_PENDING until Coordinator selects a replacement. If no active direct assignees remain, mark ASSIGNMENT_PENDING. Do not auto-promote a replacement when multiple assignees remain.

## 6. Schedules, dependencies and delay requests

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| folder_schedules | id UUID PK; project_folder_id UUID FK project_folders; planned_start_date DATE; planned_end_date DATE; duration_days INTEGER; baseline_duration_days INTEGER NULL; schedule_state VARCHAR(20); paused_remaining_days INTEGER NULL; paused_at TIMESTAMPTZ NULL; created_at, updated_at TIMESTAMPTZ | UNIQUE(project_folder_id); CHECK planned_end_date >= planned_start_date; CHECK duration_days > 0; CHECK baseline_duration_days IS NULL OR > 0; CHECK schedule_state IN ('PLANNED','AVAILABLE','DELAYED','PAUSED'); official folders only. |
| schedule_dependencies | id UUID PK; predecessor_folder_id UUID FK project_folders; successor_folder_id UUID FK project_folders; dependency_type VARCHAR(2) DEFAULT 'FS'; lag_days INTEGER DEFAULT 0; created_at TIMESTAMPTZ | UNIQUE(predecessor_folder_id,successor_folder_id); CHECK dependency_type='FS'; CHECK lag_days >= 0; CHECK predecessor <> successor; both folders same project; reject cycles. |
| schedule_history | id UUID PK; folder_schedule_id UUID FK folder_schedules; previous_start_date DATE NULL; previous_end_date DATE NULL; new_start_date DATE; new_end_date DATE; changed_by UUID FK users; reason TEXT; change_source VARCHAR(30); created_at TIMESTAMPTZ | index(folder_schedule_id,created_at); append-only. |
| folder_delay_requests | id UUID PK; project_folder_id UUID FK project_folders; submitted_by UUID FK users; reason TEXT; status VARCHAR(20); reviewed_by UUID FK users NULL; review_note TEXT NULL; reviewed_at TIMESTAMPTZ NULL; created_at TIMESTAMPTZ | CHECK status IN ('PENDING','APPROVED','REJECTED'); partial UNIQUE(project_folder_id) WHERE status='PENDING'; indexes on project_folder_id/status and submitted_by. Enforce at most one PENDING request per folder with the partial unique index. After REJECTED, the Key Person may submit a new request while the folder remains overdue; every submission inserts a new row and prior decisions remain immutable. APPROVED requests record revised schedule dates through schedule_history. A later overdue occurrence may create another request. |
| project_schedule_pause_history | id UUID PK; project_id UUID FK projects; pause_number INTEGER; pause_started_at TIMESTAMPTZ; resumed_at TIMESTAMPTZ NULL; reason TEXT; paused_by UUID FK users; resumed_by UUID FK users NULL | UNIQUE(project_id,pause_number); index(project_id,pause_started_at). |
| folder_pause_snapshots | id UUID PK; pause_history_id UUID FK project_schedule_pause_history; project_folder_id UUID FK project_folders; remaining_calendar_days INTEGER; captured_start_date DATE; captured_end_date DATE; resumed_start_date DATE NULL; resumed_end_date DATE NULL | UNIQUE(pause_history_id,project_folder_id); CHECK remaining_calendar_days >= 0. Captures unfinished schedules for cumulative pause/resume handling. |

All calendar days count. Dates are inclusive: end date = start date + duration days - 1. A folder without predecessors starts at project start, within parent boundaries. A Finish-to-Start successor starts after all predecessors finish plus configured calendar-day lag. Parent dates bound child dates. Dependencies must be acyclic. The project end date is the latest end date among official template-generated folders only.

When a folder deadline passes below 100%, member work access locks. Its Key Person may still submit a delay explanation. Coordinator approves/rejects and may set revised dates. Rejection leaves it locked. Approval restores access only when project status, assignment and schedule rules permit. Hold/resume preserves remaining inclusive calendar duration; completed folders are not rescheduled.

## 7. Progress

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| folder_progress | id UUID PK; project_folder_id UUID FK project_folders; completion_percentage SMALLINT; progress_note TEXT NULL; updated_by UUID FK users; updated_at TIMESTAMPTZ | UNIQUE(project_folder_id); CHECK percentage BETWEEN 0 AND 100; only official leaf folders receive editable progress rows. |
| progress_history | id UUID PK; project_folder_id UUID FK project_folders; previous_percentage SMALLINT NULL; new_percentage SMALLINT; progress_note TEXT NULL; updated_by UUID FK users; created_at TIMESTAMPTZ | CHECK percentages BETWEEN 0 AND 100; index(project_folder_id,created_at); append-only. |

Only the exact folder's Key Person may update its official leaf progress. Percentage determines status: 0 NOT_STARTED, 1–99 IN_PROGRESS, 100 COMPLETED. Parent progress is derived from official descendant leaf folders and is not manually stored. Member-created folders are excluded. Project progress uses only official leaf folders, weighted by baseline duration captured at activation, rounded to the nearest whole percentage. Baseline weights never change due to extensions, delays or hold/resume.

A progress update and its history row must commit in one transaction. Reject an update that would violate the rule that a parent cannot be 100% while any official descendant remains incomplete; derived parent progress should naturally enforce this rule.

## 8. Documents, versions, comments and upload batches

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| project_documents | id UUID PK; project_id UUID FK projects; project_folder_id UUID FK project_folders; original_filename VARCHAR(255); uploaded_by UUID FK users; current_version_id UUID NULL; created_at, updated_at TIMESTAMPTZ; deleted_at TIMESTAMPTZ NULL; deleted_by UUID NULL FK users; deletion_reason TEXT NULL | index(project_folder_id,created_at); partial cleanup index on deleted_at WHERE deleted_at IS NOT NULL; validate folder belongs to project. Original uploader remains unchanged when later versions are uploaded. |
| document_versions | id UUID PK; document_id UUID FK project_documents; version_number INTEGER; storage_key TEXT; original_filename VARCHAR(255); mime_type VARCHAR(160); file_extension VARCHAR(20); file_size_bytes BIGINT; checksum_sha256 CHAR(64) NULL; uploaded_by UUID FK users; scan_status VARCHAR(20) DEFAULT 'PENDING_SCAN'; scanned_at TIMESTAMPTZ NULL; scanner_name VARCHAR(120) NULL; scanner_version VARCHAR(80) NULL; scan_result_code VARCHAR(80) NULL; storage_deleted_at TIMESTAMPTZ NULL; created_at TIMESTAMPTZ | UNIQUE(document_id,version_number); UNIQUE(storage_key); CHECK version_number > 0; CHECK file_size_bytes > 0; CHECK scan_status IN ('PENDING_SCAN','CLEAN','INFECTED','SCAN_FAILED'); index(document_id,created_at); index(scan_status,created_at). Immutable version metadata and bytes; scan metadata is updated only by trusted scan service. `storage_key` is provider-neutral and must not encode an absolute local path, allowing a future storage provider migration. |
| project_folder_comments | id UUID PK; project_folder_id UUID FK project_folders; document_id UUID NULL FK project_documents; user_id UUID FK users; comment TEXT; created_at, updated_at TIMESTAMPTZ; deleted_at TIMESTAMPTZ NULL | index(project_folder_id,created_at); document, if present, must belong to same folder/project. |
| document_activity_logs | id UUID PK; document_id UUID FK project_documents; document_version_id UUID NULL FK document_versions; actor_user_id UUID FK users; action VARCHAR(30); details JSONB; created_at TIMESTAMPTZ | append-only; index(document_id,created_at). |
| upload_batches | id UUID PK; project_id UUID FK projects; project_folder_id UUID FK project_folders; uploaded_by UUID FK users; idempotency_key VARCHAR(120); status VARCHAR(20); total_files INTEGER; total_bytes BIGINT; created_at, completed_at TIMESTAMPTZ NULL | UNIQUE(uploaded_by,idempotency_key); CHECK total_files BETWEEN 1 AND 20; CHECK total_bytes <= 524288000; CHECK status IN ('PROCESSING','PARTIAL_SUCCESS','SUCCEEDED','FAILED'); |
| upload_batch_items | id UUID PK; batch_id UUID FK upload_batches; input_index INTEGER; original_filename VARCHAR(255); file_size_bytes BIGINT; status VARCHAR(20); project_document_id UUID NULL FK project_documents; error_code VARCHAR(80) NULL; error_message TEXT NULL; created_at TIMESTAMPTZ | UNIQUE(batch_id,input_index); CHECK file_size_bytes > 0; CHECK status IN ('PENDING','SUCCEEDED','FAILED'); index(batch_id,status). |

Soft-deleted document bytes are retained for 90 days from `project_documents.deleted_at` (D-043), then permanently removed by an idempotent cleanup process after confirming no live reference remains. `document_versions.storage_deleted_at` records physical byte cleanup; document/version metadata, uploader attribution and audit history remain. Admin-only document restore is permitted within the same 90-day window under D-046, provided the parent folder/project remain valid and required bytes are still available; record the mandatory reason and action in audit history. Folder restore is excluded from Release 1. Versions reported INFECTED are retained in private quarantine for 30 days from detection (D-044), then their bytes are permanently deleted by the internal cleanup process; scan metadata and audit history remain. PENDING_SCAN and SCAN_FAILED bytes remain quarantined until scanning resolves; SCAN_FAILED is retried operationally.

Release 1 accepts only PDF, DOC, DOCX, TXT, XLS, XLSX, CSV, PPT, PPTX, JPG, JPEG, PNG, GIF, WEBP and ZIP (D-041); executables, scripts, macro-enabled Office formats, disk images and unknown formats are blocked. Backend validates extension and detected content/MIME signature. Any authorized member with upload access may upload multiple files and upload new versions. Every new file has its own document and initial version; every revision creates a new immutable version. Preserve original uploader and per-version uploader separately. Every version starts in PENDING_SCAN and remains quarantined until the trusted scanner marks it CLEAN. No scanner provider is selected for Release 1 at this design stage (D-045). The schema records scanner identity/version and safe result code per version without coupling to a specific vendor. INFECTED and SCAN_FAILED versions are never downloadable. The document current_version_id may reference only a CLEAN version: when a revision is scanning, retain the previous CLEAN current version; promote the new version atomically only after CLEAN. A first version is not downloadable until CLEAN. Store scan status, scan timestamp, scanner name/version and safe result code per version. Batch limits initially: 20 files, 100 MiB per file, 500 MiB total. Backend enforcement is authoritative. Files are validated independently; valid files succeed when other files fail. If aggregate batch size exceeds 500 MiB, reject the batch before accepting any item. Use idempotency keys to prevent duplicate successful uploads during retries. Each input item returns its own outcome. Upload acceptance and malware clearance are separate states: the upload item can be accepted while its version is PENDING_SCAN. Scan completion updates the version and item-visible scan status; malware rejection notifies the uploader. Scanner unavailability/timeouts fail closed and keep the version quarantined for operational retry.

File-type allowlist is configurable and must be validated against extension, detected content signature and MIME type, not filename alone. The proposed initial list and upload security rules are in [UPLOAD_SECURITY_POLICY_DRAFT.md](UPLOAD_SECURITY_POLICY_DRAFT.md); the exact initial allowlist is still awaiting confirmation.

## 9. Notifications

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| notifications | id UUID PK; recipient_user_id UUID FK users; project_id UUID NULL FK projects; event_type VARCHAR(80); deduplication_key VARCHAR(180) UNIQUE; title VARCHAR(180); message TEXT; reference_type VARCHAR(50) NULL; reference_id UUID NULL; is_read BOOLEAN DEFAULT FALSE; read_at TIMESTAMPTZ NULL; created_at TIMESTAMPTZ | UNIQUE(deduplication_key); index(recipient_user_id,is_read,created_at DESC); index(project_id,created_at DESC). |
| (No notification preference table in Release 1) | In-app workflow notifications are mandatory; no per-event opt-out or email preference API is included in the initial release. | Avoid storing unused preference flags; add a preferences table only when configurable delivery channels are implemented. |

Each website user has a notification panel. The server creates a unique deduplication_key for each logical event/target/recipient so retries do not create duplicate rows. It shows only notifications addressed to the signed-in user, supports unread count and read state, and can link to a related project/folder/request after normal authorization checks. In-app notification storage and panel are required. Release 1 is in-app only; email delivery, email preference fields and email delivery jobs are out of scope. Retain notification rows for one year from `created_at`, then delete them through an idempotent scheduled cleanup job (D-047). This cleanup must not affect audit logs or project/business history. D-048: preserve existing notification rows in the original recipient's own history after project membership removal, leave or assignment revocation. Notification APIs remain recipient-scoped; opening a referenced resource always rechecks current authorization and never restores access.

## 10. Project lifecycle, reopening, membership requests and audit

| Table | Important columns and PostgreSQL types | Constraints / indexes |
|---|---|---|
| project_status_history | id UUID PK; project_id UUID FK projects; previous_status VARCHAR(20) NULL; new_status VARCHAR(20); changed_by UUID FK users; reason TEXT NULL; notes TEXT NULL; created_at TIMESTAMPTZ | index(project_id,created_at); append-only. |
| project_reopen_operations | id UUID PK; project_id UUID FK projects; reopened_by UUID FK users; reason TEXT; previous_project_status VARCHAR(20); new_project_status VARCHAR(20); created_at TIMESTAMPTZ | index(project_id,created_at); immediate audited operation, not an approval request. |
| project_reopen_folders | id UUID PK; reopen_operation_id UUID FK project_reopen_operations; project_folder_id UUID FK project_folders; previous_progress SMALLINT; new_progress SMALLINT; previous_start_date DATE NULL; previous_end_date DATE NULL; new_start_date DATE; new_end_date DATE | UNIQUE(reopen_operation_id,project_folder_id); retain the selected folder set and before/after values. |
| project_member_requests | id UUID PK; project_member_id UUID FK project_members; request_type VARCHAR(20); reason TEXT; status VARCHAR(20); reviewed_by UUID FK users NULL; review_note TEXT NULL; created_at, reviewed_at, withdrawn_at TIMESTAMPTZ NULL | CHECK request_type IN ('LEAVE','REJOIN'); CHECK status IN ('PENDING','APPROVED','REJECTED','WITHDRAWN'); index(project_member_id,status). Rejoin creates a new membership cycle after approval. |
| audit_logs | id UUID PK; actor_user_id UUID FK users NULL; project_id UUID NULL FK projects; entity_type VARCHAR(60); entity_id UUID; action VARCHAR(80); old_values JSONB NULL; new_values JSONB NULL; reason TEXT NULL; ip_address INET NULL; created_at TIMESTAMPTZ | indexes(project_id,created_at), (entity_type,entity_id,created_at), (actor_user_id,created_at); append-only. |

Reopening is an immediate Coordinator action: select folders, provide mandatory reason, set/review revised dates, validate, then record the operation and selected folder before/after values. No Admin approval workflow. Completed/cancelled projects remain read-only except through this explicit reopening flow.

## 11. Key integrity rules and transaction boundaries

1. Same-project constraints: folder parent, assignment member, schedule dependency endpoints, comments and document folder references must all resolve within the same project. Prefer composite foreign keys using project_id plus entity id where practical.
2. Same-template constraints: template parent, role requirements and dependency endpoints must belong to one template version.
3. Hierarchies and dependency graphs must be acyclic. Enforce in service-layer transactions using recursive queries and suitable locking; a simple CHECK cannot prevent cycles.
4. Project creation from a published template must create all official project folders, copied roles/requirements, schedules and dependencies atomically.
5. Project activation validation must run transactionally and verify required roles, every official folder's direct assignees and exactly one Key Person, valid schedules, parent bounds, acyclic dependencies and calculated project end date.
6. Assignment changes must revalidate Key Person status and required folder assignment state. Preserve revoked assignment history.
7. Progress update plus progress history must be atomic; only the exact leaf Key Person can submit.
8. Schedule change plus schedule history, dependency recalculation and project end-date recalculation must be atomic.
9. Hold/resume must persist project pause history and per-folder remaining-duration snapshots before changing access.
10. Each upload item is independently committed and reported. A failed item must not roll back successful sibling items. A retry with the same idempotency key must return existing item outcomes rather than create duplicate documents.
11. Document version creation must atomically insert version metadata and update current_version_id; prior version rows and storage objects are immutable.
12. Reopening must atomically update project status, selected folder progress/schedules and all related history/audit rows.
13. Notification creation should be transactionally coupled to the business event, preferably through a transactional outbox if asynchronous delivery is introduced.
14. User deactivation/member removal revokes access and assignments but never deletes files, comments, progress, history or original uploader attribution.
15. Soft deletion of folders/documents must never cascade-delete content belonging to other users. Members may delete only their own uploaded files and folders they created; template-generated folders are not member-deletable.

## 12. Indexing baseline

In addition to primary/unique indexes above, create indexes on:
- Every frequently joined foreign key not already covered by a composite index.
- projects(status, calculated_end_date).
- project_folders(project_id, folder_source, parent_folder_id) WHERE deleted_at IS NULL.
- folder_assignments(project_folder_id, status) and folder_assignments(project_member_id, status).
- folder_schedules(planned_end_date, schedule_state).
- folder_delay_requests(status, created_at).
- progress_history(project_folder_id, created_at DESC).
- project_documents(project_folder_id, created_at DESC) WHERE deleted_at IS NULL.
- notifications(recipient_user_id, created_at DESC) and unread notification index.
- audit_logs(project_id, created_at DESC).

Validate index choices against actual query plans once representative data exists; do not add speculative indexes to every column.

## 13. Items still requiring final policy review

These are not blockers to drafting the schema, but must be settled before migration generation:
- Exact Coordinator/Admin exceptional content-operation permissions. Current proposed model: Coordinator views/downloads but does not silently modify/delete member content; Admin exceptional move/rename/restore/delete requires reason and audit.
- Select the deployment's local storage directory, disk capacity/backup strategy and permissions before production.
- Define notification cleanup cadence, batch size and operational monitoring for the confirmed one-year retention policy (D-047); in-app-only Release 1 scope is confirmed.
- Select a scanner provider during implementation planning and define its deployment/operational configuration; no scanner vendor is currently selected (D-045).

- Final idempotency retention period and upload response shape.
- Whether user email uniqueness should be case-insensitive via CITEXT or normalized lowercase.
- Final treatment of soft-deleted folder descendants; folder restore is excluded from Release 1 (D-046).

Next review: validate the data dictionary against the approved business rules and produce executable migrations incrementally. Application foundation work may proceed; feature migrations must be reviewed and tested before they are applied.
