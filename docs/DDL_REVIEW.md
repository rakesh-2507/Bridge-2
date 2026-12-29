# Bridge 2.0 — Initial DDL Review

Status: first-pass structural review completed; SQL remains a draft and has not been executed against a PostgreSQL instance.

Reviewed file: [sql/001_initial_schema_draft.sql](sql/001_initial_schema_draft.sql)

## 1. Corrections applied during review

The initial draft was strengthened with the following database-level protections:

1. **Template role requirements:** composite foreign keys now require the folder and work role to belong to the same template version.
2. **Template dependencies:** both dependency endpoints are constrained to the same template version.
3. **Project work-role assignments:** the row now carries project and template-version scope keys. Composite foreign keys require the member, project and work role to belong to the same project/template version.
4. **Official folder schedules:** the schedule row is constrained to a TEMPLATE-origin project folder; member-created folders cannot receive official schedules through this table.
5. **Official progress rows:** progress rows are constrained to TEMPLATE-origin project folders; leaf-only validation remains transactional because determining leaf status depends on other rows.
6. **Pause snapshots:** a snapshot's pause record and folder must belong to the same project.
7. **Reopening records:** selected folder rows must belong to the same project as their reopening operation.
8. **Folder comments:** a referenced document must be in the same project folder as the comment.
9. **Upload batch items:** each item is constrained to the same target folder as its batch; successful document references must point to a document in that same folder.
10. **Per-file upload size:** item rows enforce the 100 MiB maximum. Batch rows enforce the 500 MiB maximum and 20-file maximum.
11. **Document activity:** an activity row's version, when supplied, must belong to the same document.
12. **Membership requests:** at most one pending request of each request type is allowed per membership cycle.
13. **Current document version:** a deferred composite foreign key ensures the current version belongs to that exact document.

## 2. Constraints covered directly by the DDL

- UUID primary keys and foreign keys.
- Case-insensitive unique email using a unique index on lower(email).
- One active Coordinator per project.
- One active membership per user/project.
- One active direct assignment per folder/member pair.
- At most one active Key Person per folder.
- Same-project folder parent, assignment, dependency, schedule, document and pause relationships.
- Same-template-version folder/role relationships.
- Only FS dependency type and non-negative lag.
- Positive schedule durations and inclusive date-span consistency.
- Progress percentage bounds.
- Unique document version numbers and storage keys.
- Notification read/unread timestamp consistency.
- Upload batch and per-file size limits.
- One pending delay request per folder.
- One unclosed project pause cycle.
- Append-only history tables are protected by restrictive relationships, but database privileges/triggers are still needed to prohibit updates/deletes.

## 3. Rules that require transactional service validation or database triggers

These cannot be fully guaranteed by ordinary foreign keys and CHECK constraints:

- Dependency graph and folder hierarchy cycle prevention.
- Template version must be PUBLISHED when a project is created from it.
- Published template content must be immutable.
- Project role assignment and folder assignment must be made only by authorized actors.
- Key Person must be an active direct assignee and active project member.
- Every official folder must have at least one active direct assignee and exactly one Key Person before project activation.
- Only official leaf folders can receive editable progress; parent progress is derived from official descendant leaves.
- Only the exact active Key Person can update leaf progress.
- Parent/child schedule bounds and FS recalculation after schedule changes.
- Project end date recalculation from official template folders only.
- Hold/resume remaining-duration calculations and schedule snapshots.
- User deactivation and membership removal must revoke access and active assignments without deleting history or content.
- Access authorization must combine user status, membership status, direct/inherited assignment, project lifecycle and schedule state.
- Upload authorization, actual file-content validation, storage lifecycle and independent per-item commit behavior.
- Notification recipient scoping and destination authorization.
- Reopening authorization and selected-folder validation.

## 4. Decisions intentionally not hard-coded yet

- Coordinator/Admin exceptional content move, rename, restore and delete permissions.
- Initial file-type allowlist.
- Whether email notifications are part of release one. In-app notifications are required.
- Final soft-delete/restore behavior for folder trees.
- Upload idempotency retention period and API response contract.
- Exact file storage provider.

## 5. Review items before calling the DDL approved

- Run the complete script on a clean PostgreSQL database of the target major version.
- Run a second migration test with representative project/template data.
- Test all composite and deferred foreign keys, especially current document version.
- Test uniqueness under concurrent assignment, Key Person selection, membership, delay-request and upload requests.
- Test project creation/activation and schedule recalculation in rollback scenarios.
- Test upload partial success and retry behavior.
- Add database privileges or triggers protecting append-only history.
- Confirm query plans for dashboard, folder tree, notification panel and audit history before adding further indexes.

## 6. Approval gate

This is a structural review, not final database approval. The next artifact should be an API contract draft mapped to these entities and workflows. Before generating a production migration, the DDL must be executed and tested against PostgreSQL and the remaining policy decisions must be closed.
