# Bridge 2.0 API authorization contract

Status: implementation baseline for release 1. This document records the agreed authorization boundaries. Route-specific permission codes are introduced alongside their actual endpoint contracts; do not infer a permission code from a UI role label.

## Identity and authority model

| Authority | Scope | Allowed responsibility | Explicit boundary |
|---|---|---|---|
| Admin | Organization-wide | Manage organization users, templates, and project setup; perform explicitly authorized exceptional lifecycle/repair actions | Does not gain ownership of members' files or unrestricted content-edit rights |
| Coordinator | Projects where the user is the active Coordinator | Manage project members, work allocation, Key Persons, schedules, dependencies, delay decisions, and project completion | Cannot administer organization users/templates through project authority; cannot bypass file ownership rules |
| Project Member | Active project membership plus folder assignment scope | Browse assigned work, including inherited descendant browsing; upload and perform permitted content actions in writable areas | Membership alone does not grant access to every folder or progress authority |
| Key Person | Exact folder for which the member is the active Key Person | Update that folder's official progress and submit its delay explanation | Is not a separate system role; inherited access and ordinary assignment do not grant this authority |

System roles and template work roles remain separate. Template work-role assignment determines project work allocation; it must not silently grant an organization-wide system role.

## Resource-scope rules

1. Every authenticated request must validate the user is active and the access token's session is active and unexpired.
2. Coordinator authority is limited to projects where the user is the currently assigned active Coordinator.
3. Project Member access requires active project membership and the applicable direct or inherited folder assignment.
4. Inherited folder access grants browse access to descendants only. It does not grant progress-update or Key Person authority.
5. Only the active Key Person assigned to the exact official folder may update that folder's progress (0–100) or submit its delay explanation.
6. Project hold/closure, overdue locks, assignment revocation, and file quarantine/scan state are additional policy gates. A role check must never bypass them.
7. Notifications are recipient-private. A user can read/update only their own notifications.
8. Content ownership is independent of Admin/Coordinator role: creator may rename own member-created folder/document within writable scope; original uploader may soft-delete own document; creator may soft-delete only an empty member-created folder. No cascading delete and no Coordinator content-ownership override. Exceptional Admin repair must be explicit, reasoned, and audited.

## HTTP authorization outcomes

- **401 Unauthorized:** missing, invalid, expired, or revoked authentication/session.
- **404 Not Found:** resource does not exist or is outside the caller's visibility scope; use this to avoid disclosing hidden project/folder/file existence.
- **403 Forbidden:** resource is visible to the caller, but the requested action is not allowed (for example, a visible folder's progress is being changed by a non-Key Person).
- **409 Conflict:** validly identified resource, but the operation conflicts with current workflow state (hold, completion, pending delay request, stale version, dependency cycle, etc.).
- **422 Unprocessable Entity:** request data violates validation or domain constraints.

## Enforcement sequence

1. Authenticate user and validate active session.
2. Load the target resource through a visibility-scoped query; return 404 if not visible.
3. Verify active project membership or active Coordinator assignment as applicable.
4. Verify system role or explicit permission for the action.
5. Verify folder assignment / exact Key Person / ownership rules.
6. Verify lifecycle, schedule, overdue, quarantine, and concurrency constraints.
7. Perform the mutation transactionally and write the required audit event.

A system-role or permission dependency is only one layer. It is not a substitute for project/folder scope, ownership, or workflow-state validation.

## Implemented project routes

| Method | Path | Authority | Behavior |
|---|---|---|---|
| POST | /api/v1/projects | Admin | Create a DRAFT project from a published template, assign its Coordinator, instantiate folders and schedules |
| GET | /api/v1/projects | Admin, assigned Coordinator, active Project Member | List only projects visible to the caller |
| GET | /api/v1/projects/{project_id} | Admin, assigned Coordinator, active Project Member | Read a project only within caller visibility scope |
| GET | /api/v1/projects/{project_id}/members | Assigned Coordinator | List active project members |
| GET | /api/v1/projects/{project_id}/members/history | Assigned Coordinator | List current and historical project membership records |
| POST | /api/v1/projects/{project_id}/members/me/leave | Active Project Member | Leave own project membership; revoke own assignments and preserve history; Key Persons must be replaced first |
| PUT | /api/v1/projects/{project_id}/coordinator | Admin | Replace the active project Coordinator with an active organization Coordinator; preserve assignment history and require a reason |
| GET | /api/v1/projects/{project_id}/coordinator/history | Admin | List current and historical Coordinator assignments |
| POST | /api/v1/projects/{project_id}/members/{member_id}/remove | Assigned Coordinator | Remove a member with reason; revoke assignments and roles, requiring replacement Key Persons where needed |
| POST | /api/v1/projects/{project_id}/members | Assigned Coordinator | Add an existing active organization user with PROJECT_MEMBER system role |
| POST | /api/v1/projects/{project_id}/role-assignments | Assigned Coordinator | Assign a template work role to an active project member during DRAFT setup |
| POST | /api/v1/projects/{project_id}/folders/{folder_id}/assignments | Assigned Coordinator | Create a direct folder assignment; first assignee becomes Key Person |
| POST | /api/v1/projects/{project_id}/folders | Active Project Member with direct or inherited access to the parent | Create a member-owned child folder in an ACTIVE project |
| PATCH | /api/v1/projects/{project_id}/folders/{folder_id}/name | Original folder creator with current folder access | Rename own member-created folder in an ACTIVE project; official folders and another member's folders are forbidden |
| PUT | /api/v1/projects/{project_id}/folders/{folder_id}/key-person | Assigned Coordinator | Select or replace the exact folder's active Key Person |
| POST | /api/v1/projects/{project_id}/folders/{folder_id}/assignments/{assignment_id}/revoke | Assigned Coordinator | Revoke a direct assignment, preserve history, and replace a Key Person before revocation; official folders retain at least one active direct assignee |
| POST | /api/v1/projects/{project_id}/activate | Assigned Coordinator | Validate setup and activate only when every official folder is ready |

## Current route inventory

The backend also exposes health and authentication routes. New domain routes must be added to this inventory in the same change as their implementation.
