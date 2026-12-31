# Bridge 2.0 — Decision Log

This file records decisions confirmed during requirements and design discussions. Items marked **Proposed** still require review.

| ID | Area | Decision | Status |
|---|---|---|---|
| D-001 | Architecture | Modular monolith | Confirmed |
| D-002 | Backend | Python + FastAPI | Confirmed |
| D-003 | Frontend | React + TypeScript | Confirmed |
| D-004 | Database | PostgreSQL | Confirmed |
| D-005 | Organization | Single organization for initial release | Confirmed |
| D-006 | Hierarchy | Project → folders → subfolders → files | Confirmed |
| D-007 | Templates | Published template versions are immutable | Confirmed |
| D-008 | Roles | System roles are separate from template work roles | Confirmed |
| D-009 | Project activation | Automatic after setup validations pass | Confirmed |
| D-010 | Coordinator | Exactly one active Coordinator per project | Confirmed |
| D-011 | Folder assignment | Multiple direct assignees are supported | Confirmed |
| D-012 | Key Person | Exactly one Key Person per official folder | Confirmed |
| D-013 | Key Person selection | Auto-select if only one assignee; Coordinator selects if multiple | Confirmed |
| D-014 | Inherited access | Parent direct assignment grants descendant access | Confirmed |
| D-015 | Progress authority | Only the exact folder's Key Person updates official progress | Confirmed |
| D-016 | Progress source | Manual percentage and note; never inferred from uploads | Confirmed |
| D-017 | Project progress | Duration-weighted aggregate | Confirmed |
| D-018 | Progress weight | Baseline duration captured at project activation | Confirmed |
| D-019 | Parent progress | Parent folder progress is calculated automatically from official descendant leaf folders; no manual parent percentage | Confirmed |
| D-020 | Project aggregation | Official leaf folders counted once; parents excluded from project aggregate | Confirmed |
| D-021 | Calendar | All calendar days count; start/end dates are inclusive | Confirmed |
| D-022 | Dependencies | Finish-to-Start (FS) only for initial release; successor starts after all predecessors finish, plus configured lag if any | Confirmed |
| D-023 | Project end date | Calculated from latest official folder end date | Confirmed |
| D-024 | Hold/resume | Unfinished schedules preserve remaining duration | Confirmed |
| D-025 | Completion | Coordinator explicitly reviews and confirms; no automatic completion. Completion is blocked unless calculated official project progress is exactly 100%. | Confirmed |
| D-026 | Reopening | Coordinator can selectively reopen folders with reason and revised dates | Confirmed |
| D-027 | Storage | File bytes external to PostgreSQL; metadata in database | Confirmed |
| D-028 | File versions | Updating a document creates a new immutable version | Confirmed |
| D-029 | Deletion | Soft deletion and preservation of ownership history | Confirmed |
| D-030 | Multi-file upload | Any authorized member may upload multiple files in one batch to a folder where they have upload access | Confirmed |
| D-031 | Document collaboration | Any authorized member with upload access may upload a new version of an existing document; original document uploader and each version uploader are preserved separately | Confirmed |
| D-032 | Batch upload failures | Partial success: valid files are accepted; invalid files receive individual failure results and can be retried without re-uploading successful files | Confirmed |
| D-033 | Upload limits | Initial configurable limits: 20 files per batch, 100 MB per file and 500 MB total per batch; backend enforces limits | Confirmed |
| D-034 | Project reopening | Coordinator reopens immediately by selecting folders, providing a mandatory reason and revised dates; record the operation and folder-level changes in audit/history, with no Admin approval workflow | Confirmed |
| D-035 | Overdue folder access | An incomplete folder locks member work access after its planned end date; its Key Person retains the restricted ability to submit a delay explanation; Coordinator approval and valid revised dates may restore access, while rejection leaves it locked | Confirmed |
| D-036 | In-app notifications | The website provides a notification panel for each user, showing that user's notifications and read/unread state; notifications are persisted and scoped to their recipient | Confirmed |

| D-037 | File/folder management | Creator may rename their own member-created folder/document within writable scope; original uploader may soft-delete own document; creator may soft-delete only an empty member-created folder; no cascading deletion; Coordinator has no content-ownership override; Admin exceptional repair must be explicit, reasoned and audited; folder/document moves are deferred. See FILE_AND_FOLDER_MANAGEMENT_POLICY_DRAFT.md. | Confirmed |
| D-038 | Notifications | Release 1 delivers in-app notifications only through each user's recipient-scoped notification panel; email delivery is out of scope for Release 1. | Confirmed |
| D-039 | Delay requests | At most one PENDING delay request per folder. After rejection, the Key Person may submit a new request while the folder remains overdue. Every submission is a new immutable history row; prior requests and decisions are retained. Approval records revised dates and re-evaluates access. A later overdue occurrence may create another request. | Confirmed |
| D-040 | Malware scanning | Every uploaded file and every new document version is quarantined until malware scanning reports CLEAN. Infected files are rejected; scanner failures/unavailability remain quarantined. Downloads are allowed only for CLEAN versions. A new version becomes current only after it passes scanning; the previous clean current version remains current until then. | Confirmed |
| D-041 | File type allowlist | Release 1 allows PDF, DOC, DOCX, TXT, XLS, XLSX, CSV, PPT, PPTX, JPG, JPEG, PNG, GIF, WEBP and ZIP. Executables, scripts, macro-enabled Office formats, disk images and unknown formats are blocked. Backend validates both extension and actual content/MIME signature. | Confirmed |
| D-042 | File storage | Release 1 stores file bytes on the application server's local filesystem, outside PostgreSQL. Storage access is private and uses opaque generated keys. Storage operations are isolated behind a replaceable storage service so a future provider (such as S3-compatible storage) can be adopted without changing document APIs or business logic. | Confirmed |
| D-043 | Soft-delete retention | Retain soft-deleted document file bytes for 90 days from `deleted_at`, then permanently delete eligible stored bytes. Preserve document/version metadata, uploader attribution and audit history. | Confirmed |

| D-044 | Quarantine evidence retention | Retain INFECTED quarantined file bytes in isolated private storage for 30 days from the malware detection timestamp, then permanently delete the bytes. Preserve scan metadata and audit history. PENDING_SCAN remains quarantined until scanning completes; SCAN_FAILED remains quarantined and is retried operationally until resolved. | Confirmed |

| D-045 | Malware scanner provider | No scanner product/provider is selected for Release 1. Keep the mandatory scan/quarantine lifecycle in D-040, but defer provider selection until implementation planning. Any selected scanner must integrate through a replaceable adapter and preserve fail-closed behavior. | Confirmed |
| D-046 | Document restore | Release 1 allows Admin-only restoration of soft-deleted documents within 90 days of deletion, only while the parent folder and project remain valid and required file bytes remain available. Require a reason and immutable audit record. Coordinators and Project Members cannot restore documents; expired or physically purged files cannot be restored. Folder restore is not included. | Confirmed |
| D-047 | In-app notification retention | Retain in-app notification records for one year from `created_at`, then permanently delete expired notification rows through an idempotent scheduled cleanup job. This does not delete or shorten retention of audit logs, project activity/history, documents, or other business records. | Confirmed |
| D-048 | Notifications after membership removal | Preserve existing notifications in the removed member's own notification history. Clicking a project-related notification never restores membership or access; the destination resource must enforce current authorization. D-047 one-year retention still applies. | Confirmed |

| D-049 | Membership leave/rejoin | Project Members submit mandatory-reason leave or rejoin requests; the assigned Coordinator reviews and approves/rejects them. Pending requests may be withdrawn. Leave approval ends the existing membership and assignments only after required Key Person replacements are appointed; rejection/withdrawal changes no membership access. Rejoin approval creates a new membership cycle with no restored roles, folder assignments or Key Person designation. Rejoin requests are allowed only for ACTIVE or ON_HOLD projects; terminal projects must be reopened first. | Confirmed |

## Open design items

- Finalize Phase 2 schema and constraints during implementation review.
- Define exact Admin exceptional repair endpoint scope beyond the approved document-restore operation (D-046).
- Select the deployment's local storage directory, disk capacity/backup strategy and permissions before production.
- Define per-file upload validation, retry/idempotency and batch response contract.
- Select a malware-scanning provider only when implementation planning evaluates operational effort, deployment complexity, update burden, performance and cost.

- Complete the data dictionary and API contracts.
