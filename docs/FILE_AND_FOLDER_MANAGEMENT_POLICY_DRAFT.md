# Bridge 2.0 — File and Folder Management Policy

Status: Approved for the initial release, subject to the explicitly deferred items in Section 9. The user approved the conservative defaults below.

## 1. Confirmed rules carried forward

1. File bytes live on the application's private local filesystem for Release 1; PostgreSQL stores metadata. The storage adapter is replaceable for a future provider.
2. Every upload creates a document record and an immutable initial version.
3. Updating a document creates a new immutable version; previous bytes and uploader history remain.
4. Any authorized member with upload access may upload multiple files to a folder in one batch.
5. Partial success is supported; failed files can be retried without duplicating successful files.
6. The original document uploader and each version uploader are preserved separately.
7. Members may delete only their own uploads and folders they created.
8. Key Person status does not confer ownership of all content in a folder.
9. Shared assignment does not permit deleting another member's content.
10. Deleting a folder containing other users' content is blocked unless content can be safely moved/transferred through an authorized process.
11. Template-generated folders cannot be deleted by members.
12. Soft deletion and audit history are required.

## 2. Approved folder operations

| Operation | Project Member / Key Person | Coordinator | Admin |
|---|---|---|---|
| View folder | If direct/inherited access | Assigned project | Organization administration |
| Create member-created child folder | If assigned and writable | Project management | No implicit member action |
| Rename member-created folder | Creator only, while writable | No default override | Exceptional override proposed, reason + audit |
| Rename template-generated folder | No | No default override | Controlled repair only; proposed |
| Delete own member-created folder | Only if empty of documents and child folders | No default override | Exceptional repair proposed |
| Delete another member's folder | No | No default override | Exceptional repair proposed |
| Delete template-generated folder | No | No | No normal deletion; template version is immutable |
| Restore deleted folder | Not included in Release 1 | Not included | Not included |

**Approved:** a member-created folder may be soft-deleted by its creator only when it contains no active documents and no child folders. Non-empty folders are blocked from deletion; no cascading delete.

A member-created folder containing another member's content cannot be deleted by its creator merely because they created the folder.

## 3. Approved document operations

| Operation | Original uploader | Other assigned member | Coordinator | Admin |
|---|---|---|---|---|
| View/download current document | If folder access | If folder access | If assigned project | Organization administration |
| View/download version history | If folder access | If folder access | If assigned project | Organization administration |
| Upload a new version | If upload access | If upload access | No implicit member upload bypass | No implicit member upload bypass |
| Soft-delete document | Own document only, subject to checks | No | No default override | Exceptional override proposed |
| Restore document | No | No | Admin only, within 90-day retention, valid parent/project, reason and audit (D-046) |
| Rename document display name | Own document only, subject to checks | No | No default override | Exceptional override proposed |
| Move document to another folder | No default permission | No | No default override | Exceptional move proposed |

Document ownership is the original uploader, not the most recent version uploader. New versions do not transfer ownership. Each version preserves its own uploader.

**Approved:** document soft-delete is available only to the original uploader, subject to active writable project/folder checks and retention/workflow rules. It never immediately erases version bytes.

A new version uploaded by another member does not give that member permission to delete the document.

## 4. Move and rename integrity rules

If these operations are approved:
- A move is a metadata operation; it must not change original uploader or version history.
- Source and destination must belong to the same project.
- The caller must have access to both source and destination and permission to move the content.
- Destination must be writable and schedule-accessible.
- A move must not bypass inherited folder access, lifecycle locks or overdue locks.
- Moving a document preserves all version records and storage object keys.
- Moving a folder must reject cycles and validate project identity, access and schedule boundaries for the entire subtree.
- Moving official template-generated folders is prohibited in normal operations.
- Every move/rename records old and new parent/name, actor, reason and timestamp.
- A move must not silently transfer ownership.

## 5. Soft-delete and restore model

Confirmed soft-delete behavior:
- Soft deletion sets `deleted_at`, `deleted_by` and `deletion_reason`; it does not immediately erase file bytes from the private local filesystem.
- Deleted items disappear from ordinary folder listings and downloads.
- Audit and uploader/version history remain.
- A parent folder cannot be soft-deleted while it contains active descendants or active documents.
- Document restore is approved for Admin only (D-046): it must occur within 90 days of document deletion, the parent folder and project must still exist and be in a restorable state, and required stored version bytes must still be available. Require a mandatory reason and immutable before/after audit record. Reject expired documents and documents whose bytes have already been permanently purged. Restore does not grant access to users who otherwise lack current authorization.
- Restore does not reactivate old membership, assignments or permissions.
- Soft-deleted document file bytes are retained for **90 days from `deleted_at`**. After that period, an automated cleanup process permanently deletes eligible stored bytes.
- Cleanup must verify that no active/live document version references the storage object before deleting it; cleanup is idempotent and records its outcome for operational audit.
- Document records, version metadata, original uploader/version uploader attribution and audit history remain in PostgreSQL after physical byte deletion.
- The 90-day period is the storage grace period and restore eligibility window. Admin-only document restoration within that window is approved by D-046. Folder restoration remains excluded from Release 1.

## 6. Exceptional administrative operations

Approved initial-release rules:
- Coordinator has project-management authority but cannot silently rename, move, restore or delete content created by another member.
- Admin may perform exceptional repair actions only through explicit endpoints with mandatory reason, before/after audit record and clear confirmation.
- Admin actions never change original uploader/version uploader.
- Admin does not become Key Person or document owner through an override.
- Template-generated structure is not edited in-place after publication; corrections require a new template version or separately audited project-level repair that does not rewrite template history.

Admin exceptional repair authority is approved only for controlled, audited repair operations. It does not grant silent or unrestricted content access.

## 7. Endpoint contract implications

If accepted, use explicit endpoints rather than a generic unrestricted PATCH:
- `PATCH /folders/{folder_id}/name` — creator-only for eligible member-created folders.
- `POST /folders/{folder_id}/delete` — soft-delete with eligibility validation.
- Folder restore is not exposed in Release 1.
- `PATCH /documents/{document_id}/name` — original-uploader-only by default.
- `POST /documents/{document_id}/delete` — original-uploader soft delete.
- `POST /admin/documents/{document_id}/restore` — Admin-only document restore; requires a reason and enforces D-046.
- `POST /documents/{document_id}/move` — only if move permission is approved.
- Admin exceptional operations should be explicit and require a reason, e.g. `/admin/.../repair`, not an invisible bypass in ordinary member endpoints.

All write endpoints recheck active user, project membership/Coordinator scope, direct/inherited folder access, project state, schedule lock, ownership and target project consistency.

## 8. Required tests

1. A member cannot delete another member's document.
2. A later version uploader cannot delete the original document unless they are also the original uploader.
3. Key Person cannot delete other members' uploads merely due to Key Person status.
4. A creator cannot delete a folder containing another user's document.
5. A folder with child folders cannot be deleted through a cascading delete.
6. A template-generated folder cannot be deleted by a member or Coordinator.
7. Soft deletion does not remove document versions or uploader history.
8. A deleted document cannot be downloaded through its normal endpoint.
9. Admin document restore rejects expired retention, missing parent, invalid project/folder lifecycle state, unavailable file bytes and invalid ownership/consistency state.
10. Move cannot cross project boundaries or create hierarchy cycles.
11. Moving content preserves original uploader and all version uploaders.
12. Admin exceptional action requires reason and produces immutable audit history.
13. Coordinator cannot use management authority to bypass ownership rules.
14. Deactivation/removal of an uploader does not erase their content or ownership history.

## 9. Deferred decisions (not included unless separately approved)

- Whether folder/document move is added after the initial release; it is deferred from the initial release.
- Folder restore is excluded from Release 1. Admin-only document restore follows D-046; no member or Coordinator restore endpoint exists.
- Exact repair actions available to Admin, with each action implemented as an explicit audited endpoint.