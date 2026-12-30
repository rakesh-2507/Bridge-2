# Bridge 2.0 — Database Design Status

## Phase 1 — Foundation

Reviewed areas:
- Users and system RBAC
- Project templates and immutable versions
- Template folder hierarchy
- Template work roles and folder role requirements
- Projects and Coordinator assignments
- Project membership and work-role assignments

Phase 1 has been reviewed and approved.

## Phase 2 — Project execution

Design areas drafted:
- Unified project folder hierarchy
- Direct folder assignments and Key Persons
- Template and project schedules
- Finish-to-Start dependencies and schedule history
- Delay requests
- Current folder progress and progress history
- Duration-weighted project progress
- Document metadata, multi-file uploads and versions
- Folder comments and document activity
- Notifications and preferences
- Audit and project lifecycle history
- Member leave and rejoin requests
- Dashboard and reporting queries

## Progress calculation rules

- Key Persons manually update percentages only for folders they are the exact direct Key Person of.
- Official leaf-folder progress is the source input for aggregation.
- Parent folder progress is calculated automatically from its official descendant leaf folders; it is not manually editable.
- Member-created folders are excluded.
- Project progress uses official leaf folders only, so parent and child work is never counted twice.
- Each official leaf folder is weighted by its baseline duration in calendar days captured at project activation.
- Baseline weights remain unchanged when schedules are extended, delayed or paused/resumed.

For each official leaf folder:

- Weight = baseline duration in calendar days captured at project activation.
- Contribution = current completion percentage × baseline duration.

Project progress:

`sum(completion_percentage * baseline_duration_days) / sum(baseline_duration_days)`

Round the result to the nearest whole percentage.

## Scheduling rules

- Initial release supports Finish-to-Start (FS) dependencies only.
- A successor folder starts after all of its predecessor folders finish, applying any configured calendar-day lag.
- All calendar days count; schedule start and end dates are inclusive.
- A folder with no predecessor starts on the project start date, subject to its parent schedule boundaries.
- The project end date is calculated from the latest end date among official template-generated folders.

## Document upload and versioning rules

- Any authorized project member with upload access to a folder may upload multiple files in one batch.
- Each file is validated independently for authorization, schedule access, file type, size and other configured constraints.
- **Partial success:** valid files are accepted even when other files in the batch fail; the response reports a result for each file so failures can be retried independently.
- Each newly uploaded file creates its own document record and initial version record.
- Uploading a revision to an existing document creates a new immutable version; it does not overwrite prior file bytes.
- The original document uploader remains the document owner/uploader of record.
- Every version separately records the member who uploaded that version.
Initial configurable upload limits:
- Maximum 20 files per batch.
- Maximum 100 MB per individual file.
- Maximum 500 MB combined size per batch.
- The backend is authoritative for all three limits; the frontend may display the same values for guidance.
- Validate each file independently. A file exceeding its individual limit fails independently; a batch exceeding the total batch limit is rejected before any file is accepted.
- Keep limits configurable so deployment settings can change them without a schema redesign.
- Retry/idempotency keys and the exact response contract remain to be finalized.

## Overdue folder and delay rules

- If an official folder is below 100% after its planned end date, member work access is locked.
- The Key Person may still submit a delay explanation while the folder is locked.
- The Coordinator reviews and approves or rejects the delay request.
- On approval, the Coordinator sets revised dates; access is restored only when assignment, project lifecycle and schedule rules permit it.
- On rejection, the folder remains locked. Schedule decisions and access lock/unlock events are retained in history.

## Project reopening rules

- A Coordinator can reopen a completed or cancelled project as an immediate audited action; no separate Admin approval is required.
- The Coordinator selects the official folders to reopen, supplies a mandatory reason and sets/reviews revised dates.
- Record one reopening operation and its selected folder-level changes, including previous progress and schedule values, in project lifecycle/audit history.
- Reopening is not a pending approval request workflow.

## Notifications in the website

- Each user has a notification panel in the website.
- The panel displays only notifications addressed to the signed-in user.
- Notifications are persisted in the database and retain read/unread state, including read timestamp.
- The UI can show unread count and allow a user to open a notification's related project, folder or request when applicable.
- In-app notifications are the initial required channel. Email delivery remains a separate scope decision and is not assumed.

## Consolidated PostgreSQL data dictionary

A consolidated data dictionary draft is available at [POSTGRESQL_DATA_DICTIONARY_DRAFT.md](POSTGRESQL_DATA_DICTIONARY_DRAFT.md). It covers identity/RBAC, templates, projects, membership, folder hierarchy and assignments, scheduling, progress, documents and batch uploads, notifications, lifecycle, reopening, audit, constraints, indexes and transaction boundaries. It remains a review draft; do not generate migrations until open policy items and the full schema are approved.

## Logical ERD

The logical entity relationship diagrams are now documented in [ERD.md](ERD.md), grouped into identity/RBAC, templates, projects/membership, folder assignments/scheduling/progress, documents/uploads, and notifications/lifecycle/audit. The ERD also records cross-project and cross-template integrity requirements and unresolved policy decisions. It is a review draft, not approved DDL.

## PostgreSQL DDL draft

An ordered initial schema draft is available at [sql/001_initial_schema_draft.sql](sql/001_initial_schema_draft.sql). It defines core tables, foreign keys, composite project-scope relationships, partial unique indexes, checks, indexes and seed system roles. It is explicitly review-only; cycle detection, activation validation, authorization, template immutability and other cross-row rules remain application/trigger responsibilities. Do not execute it as a production migration before review.

## DDL structural review

The first-pass DDL review and remaining validation checklist are documented in [DDL_REVIEW.md](DDL_REVIEW.md). The SQL draft has been strengthened with composite same-template/project foreign keys, official-folder scope, same-folder document/upload constraints, and additional uniqueness checks. It remains unexecuted against PostgreSQL and is not approved for production use.

## API contracts draft

The first API contract draft is available at [API_CONTRACTS_DRAFT.md](API_CONTRACTS_DRAFT.md). It maps authentication, users/RBAC, templates, projects, membership, folders, assignments, schedules, progress, uploads, documents, notifications, reports and audit endpoints to the database model. It includes proposed response envelopes, pagination, upload partial-success behavior and cross-cutting authorization rules. It remains a review draft.

## Required next reviews

1. Consolidate Phase 1 and Phase 2 into one ER model.
2. Finalize remaining policy decisions in DECISION_LOG.md.
3. Produce a complete data dictionary with types, nullability, constraints and indexes.
4. Produce API request/response contracts.
5. Review the schema and API contracts before coding.


## File and folder management policy

Created [FILE_AND_FOLDER_MANAGEMENT_POLICY_DRAFT.md](FILE_AND_FOLDER_MANAGEMENT_POLICY_DRAFT.md). It preserves confirmed ownership, soft-delete and content-protection rules, and proposes conservative defaults for creator rename, original-uploader soft-delete, blocked non-empty folder deletion, restore/retention, moves and exceptional Admin repair. All unconfirmed permissions remain explicitly Proposed; no Coordinator/Admin content override is treated as approved.


## Approved file and folder management policy

- Creator may rename their own member-created folders/documents within writable scope.
- Creator may soft-delete their own member-created folder only when it has no active documents or child folders; cascading deletion is prohibited.
- Original uploader may soft-delete their own document, subject to lifecycle, schedule and retention checks.
- Original uploader identity and each version uploader remain preserved.
- Coordinator has no content-ownership override.
- Admin exceptional repair requires explicit operations, a mandatory reason and immutable audit history.
- Folder/document move is deferred from the initial release.
- Soft-deleted document bytes are retained for 90 days from `deleted_at` (D-043). Admin-only document restore within that window is approved by D-046, subject to valid parent/project, available bytes, mandatory reason and audit. Folder restore is excluded from Release 1.
- See [FILE_AND_FOLDER_MANAGEMENT_POLICY_DRAFT.md](FILE_AND_FOLDER_MANAGEMENT_POLICY_DRAFT.md).


## Notification delivery scope — confirmed

Release 1 uses in-app notifications only. Each user sees only their own persisted notifications, with unread count and read/unread state. Notification creation is idempotent per event/target/recipient, and clicking a notification rechecks authorization at the destination. Email delivery, email preferences and email delivery jobs are out of scope for Release 1. No notification preference table is required initially. See D-038 in DECISION_LOG.md.


## In-app notification design

Release 1 notification delivery is confirmed as in-app only (D-038). The API and SQL drafts now exclude notification preference endpoints/table and email delivery. A draft event catalogue is available at [NOTIFICATION_EVENT_CATALOGUE_DRAFT.md](NOTIFICATION_EVENT_CATALOGUE_DRAFT.md), covering recipient mapping, idempotency/deduplication, read APIs and event delivery reliability. Notification retention is confirmed at one year from `created_at` (D-047); only cleanup cadence, batch size and monitoring remain to be specified.

## Delay request resubmission — confirmed (D-039)

A folder may have at most one PENDING delay request. A pending request blocks another submission (409). After rejection, the exact folder Key Person may submit a new request while the folder remains overdue; each submission is a separate history row and prior decisions are preserved. Approval records revised dates and schedule history transactionally, recalculates dependencies/parent/project dates and re-evaluates access. A later overdue occurrence may create another request.


## Mandatory malware scanning — confirmed (D-040)

Every upload and every new document version enters quarantine with `PENDING_SCAN`. Only a `CLEAN` version is downloadable. A new version becomes current only after a clean result; the prior clean current version remains current while scanning. `INFECTED` versions are rejected and the uploader is notified. Scanner failures or unavailability remain quarantined and fail closed; operational retries do not require re-upload. The data dictionary, SQL draft, upload security policy, API contract and permission validation include per-version scan status and this lifecycle. Quarantine evidence retention is confirmed separately by D-044; scanner provider selection is deferred by D-045.


## File type allowlist — confirmed (D-041)

Release 1 allows PDF, DOC, DOCX, TXT, XLS, XLSX, CSV, PPT, PPTX, JPG, JPEG, PNG, GIF, WEBP and ZIP. Executables, scripts, macro-enabled Office formats, disk images and unknown formats are blocked. Backend validates extension and actual detected content/MIME signature. Every accepted file is still quarantined pending the mandatory D-040 malware scan.


## File storage — confirmed (D-042)

Release 1 stores file bytes on the application server's private local filesystem, outside PostgreSQL. The storage service uses opaque provider-neutral keys and does not expose filesystem paths. A replaceable adapter allows a future S3-compatible or other storage provider without changing document APIs/business logic. Production deployment still needs a persistent storage path/volume, permissions, capacity monitoring and backup policy.


## Soft-deleted document retention — confirmed (D-043)

Soft-deleted document version bytes remain on the application's private local filesystem for 90 days from the document's `deleted_at` timestamp. An idempotent internal cleanup process then permanently deletes eligible bytes after checking that no live version references the storage object. Document/version metadata, original uploader and version-uploader attribution, and audit history remain in PostgreSQL. Admin-only document restore within the 90-day window is approved by D-046, subject to valid parent/project, available bytes, mandatory reason and audit. Folder restore is excluded from Release 1. Infected/quarantined upload evidence has a separate retention policy.


## Quarantine evidence retention — confirmed (D-044)

- Retain bytes for versions reported INFECTED in isolated private quarantine for 30 days from the scanner's detection timestamp (scanned_at).
- After 30 days, an internal idempotent cleanup process permanently deletes infected bytes while preserving scan metadata and audit history.
- PENDING_SCAN remains quarantined until scanning completes.
- SCAN_FAILED remains quarantined and is retried operationally; it is not deleted under the infected-file retention rule unless a later scan reports INFECTED.
- This 30-day policy is separate from D-043's 90-day soft-deleted-document retention.


## Malware scanner provider — deferred (D-045)

No scanner product/provider is selected or required for Release 1 at this design stage. The mandatory D-040 quarantine, CLEAN-only download and fail-closed rules remain unchanged. The schema and API contracts remain provider-neutral and can integrate a scanner through an internal replaceable adapter once implementation planning selects an option. Provider selection should consider maintenance effort, deployment complexity, updates, performance, reliability and cost.

## Confirmed notification policies

- D-047: in-app notification rows are retained for one year from creation, then removed by an idempotent scheduled cleanup. Audit and project history are unaffected.
- D-048: membership removal does not delete existing notifications. A former member retains their own notification history until normal retention cleanup.
- Notification references never grant access; every destination enforces current authorization. No membership or assignment is recreated by opening a notification.

## Implementation transition

The requirements and initial design are sufficient to begin the application foundation. Remaining implementation-level details will be resolved against executable migrations, tests and API schemas rather than extending the design-only phase. The next build sequence is:
1. Backend foundation: FastAPI app, settings, PostgreSQL connection, SQLAlchemy models, Alembic migrations, health endpoint and test setup.
2. Authentication and system RBAC: users, login/session lifecycle, current-user endpoint and Admin user management.
3. Template and project foundation, then folder assignments, scheduling and progress.
4. Documents, local storage adapter, quarantine integration boundary and notifications.
5. React application shell, authentication, role-aware navigation and feature screens wired to the API.


## Implemented document metadata foundation

The first document schema slice is implemented in migration `0005_documents`:
- `documents` stores project/folder scope, original uploader ownership, display/original filename, and soft-delete metadata.
- `document_versions` stores immutable version number, per-version uploader, opaque storage key, detected MIME type, byte size, SHA-256 digest, scan lifecycle metadata, and physical-byte cleanup timestamp.
- A partial unique index permits at most one current version per document; a current version must have CLEAN scan status.
- Every document is constrained to a folder in the same project. Historical uploader references are restrictive.
- Version metadata supports PENDING_SCAN, CLEAN, INFECTED and SCAN_FAILED. Infected versions require a detection timestamp.
- File bytes, upload APIs, scanner integration, download authorization, retention jobs and document audit events are not implemented by this schema migration; they remain separate implementation slices.


## Implemented private local filesystem storage adapter

The backend now has a provider-neutral storage protocol and a private local filesystem implementation:
- File bytes are stored under a configurable `PRIVATE_STORAGE_PATH` (default: `backend/var/private-files` when the API is started from the backend directory).
- The adapter generates opaque UUID-based keys; original filenames and user-controlled paths are never used as filesystem paths.
- Objects are stored in two-character prefix directories, with exclusive creation to prevent overwrites.
- Storage keys are strictly validated. Path traversal, unexpected key formats and symlinked object paths are rejected.
- Reads return a binary stream; deletes are idempotent and report whether an object existed.
- Failed writes remove partial objects. The adapter does not expose filesystem paths through its interface.
- Upload endpoints, content/MIME validation, quarantine orchestration, malware scanning, download authorization and retention cleanup remain separate implementation slices.
