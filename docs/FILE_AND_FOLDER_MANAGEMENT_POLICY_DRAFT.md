# Bridge 2.0 — File and Folder Management Policy

Status: Proposed policy for review. Existing confirmed requirements remain authoritative. This document does not silently approve administrative overrides.

## 1. Confirmed rules carried forward

1. File bytes live in external/object storage; PostgreSQL stores metadata.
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

## 2. Proposed folder operations

| Operation | Project Member / Key Person | Coordinator | Admin |
|---|---|---|---|
| View folder | If direct/inherited access | Assigned project | Organization administration |
| Create member-created child folder | If assigned and writable | Project management | No implicit member action |
| Rename member-created folder | Creator only, while writable | No default override | Exceptional override proposed, reason + audit |
| Rename template-generated folder | No | No default override | Controlled repair only; proposed |
| Delete own member-created folder | Only if empty of documents and child folders | No default override | Exceptional repair proposed |
| Delete another member's folder | No | No default override | Exceptional repair proposed |
| Delete template-generated folder | No | No | No normal deletion; template version is immutable |
| Restore deleted folder | No default permission | No default permission | Proposed controlled restore with audit |

**Proposed safe default:** member-created folders may be soft-deleted by their creator only when they contain no active documents and no child folders. If a folder has content, the creator must first move eligible content through an approved process or request exceptional handling.

A member-created folder containing another member's content cannot be deleted by its creator merely because they created the folder.

## 3. Proposed document operations

| Operation | Original uploader | Other assigned member | Coordinator | Admin |
|---|---|---|---|---|
| View/download current document | If folder access | If folder access | If assigned project | Organization administration |
| View/download version history | If folder access | If folder access | If assigned project | Organization administration |
| Upload a new version | If upload access | If upload access | No implicit member upload bypass | No implicit member upload bypass |
| Soft-delete document | Own document only, subject to checks | No | No default override | Exceptional override proposed |
| Restore document | No default permission | No | No default permission | Proposed controlled restore |
| Rename document display name | Own document only, subject to checks | No | No default override | Exceptional override proposed |
| Move document to another folder | No default permission | No | No default override | Exceptional move proposed |

Document ownership is the original uploader, not the most recent version uploader. New versions do not transfer ownership. Each version preserves its own uploader.

**Proposed safe default:** document deletion is a soft-delete operation available to the original uploader only, while the document is in an active writable project/folder and no retention or workflow rule blocks deletion. It does not erase version bytes immediately. A restore window/retention period must be configured before implementation.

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

Proposed behavior:
- Soft deletion sets deleted_at, deleted_by and deletion_reason; it does not physically erase object storage bytes.
- Deleted items disappear from ordinary folder listings and downloads.
- Audit and uploader/version history remain.
- A parent folder cannot be soft-deleted while it contains active descendants or active documents.
- Restore is permitted only if the parent exists, the target path is valid, no name conflict exists and project/folder state permits restoration.
- Restore does not reactivate old membership, assignments or permissions.
- Physical object deletion is a separate retention/cleanup process after a configurable retention period and only when no live document version references the object.

The retention period and legal/organizational retention requirements remain unresolved; do not hard-code a number yet.

## 6. Exceptional administrative operations

Recommended default for initial release:
- Coordinator has project-management authority but cannot silently rename, move, restore or delete content created by another member.
- Admin may perform exceptional repair actions only through explicit endpoints with mandatory reason, before/after audit record and clear confirmation.
- Admin actions never change original uploader/version uploader.
- Admin does not become Key Person or document owner through an override.
- Template-generated structure is not edited in-place after publication; corrections require a new template version or separately audited project-level repair that does not rewrite template history.

These Admin powers are **proposed**, not confirmed.

## 7. Endpoint contract implications

If accepted, use explicit endpoints rather than a generic unrestricted PATCH:
- `PATCH /folders/{folder_id}/name` — creator-only for eligible member-created folders.
- `POST /folders/{folder_id}/delete` — soft-delete with eligibility validation.
- `POST /folders/{folder_id}/restore` — restricted restore operation.
- `PATCH /documents/{document_id}/name` — original-uploader-only by default.
- `POST /documents/{document_id}/delete` — original-uploader soft delete.
- `POST /documents/{document_id}/restore` — controlled restore.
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
9. Restore rejects missing parent, invalid lifecycle state and name conflict.
10. Move cannot cross project boundaries or create hierarchy cycles.
11. Moving content preserves original uploader and all version uploaders.
12. Admin exceptional action requires reason and produces immutable audit history.
13. Coordinator cannot use management authority to bypass ownership rules.
14. Deactivation/removal of an uploader does not erase their content or ownership history.

## 9. Decisions still requiring explicit approval

- Whether Admin receives exceptional rename/move/restore/delete powers.
- Whether Coordinator receives any content override powers (recommended: no in initial release).
- Whether creators may rename their own member-created folders/documents (recommended: yes, within writable scope).
- Whether original uploaders may soft-delete their own documents (recommended: yes, subject to retention and folder checks).
- Exact retention period before physical storage cleanup.
- Whether folder move is included in the first release (recommended: defer unless essential).
- Whether restore is included in the first release (recommended: Admin-only controlled restore, or defer).