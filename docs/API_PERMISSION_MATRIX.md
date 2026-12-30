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

## Domain action matrix

| API/resource area | Admin | Coordinator (assigned project only) | Project Member | Key Person (exact folder) |
|---|---|---|---|---|
| Organization users | Create, update, deactivate/reactivate | No organization-user administration | No | No |
| Templates and template versions | Create/edit/publish immutable versions | Read project snapshot as needed; no template mutation | No template administration | No template administration |
| Project creation/setup | Create project from published template; assign Coordinator | Complete project setup within assigned project | No project setup authority | No project setup authority |
| Project membership | Organization/project administration subject to explicit endpoint policy | Add/remove existing active organization users; record removal reason | No membership administration | No membership administration |
| Folder structure | Template structure administration; exceptional audited repair only | Manage project work structure within project workflow | Create nested member folders within assigned writable areas; cannot delete official template folders | Same as member; no additional structure privilege |
| Folder assignments and Key Person | Organization-level exceptional administration only where explicitly exposed | Assign members; select/replace Key Person; resolve assignment readiness | No assignment administration | No assignment administration |
| Schedule/dependencies | Exceptional audited lifecycle/repair only | Set and revise dates/durations/FS dependencies; prevent cycles; manage hold/reopen/completion workflows | No schedule administration | Submit delay explanation for exact folder |
| Official progress | No ordinary member-progress override | View project progress; no impersonation of Key Person | No, unless also Key Person for exact folder | Update exact designated folder only |
| Files/documents | No automatic ownership override | No automatic ownership override | Browse assigned/inherited scope; upload to writable folders; own-content actions only | Same as member; Key Person status adds no file ownership |
| Notifications | Own notifications only | Own notifications only | Own notifications only | Own notifications only |
| Audit history | Organization scope | Assigned-project scope | Only explicitly exposed user-visible history | Only explicitly exposed user-visible history |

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

## Current route inventory

The current backend exposes health and authentication routes only. The domain rows above are the authorization contract for the project/template/folder/file/notification routes as those routers are implemented. Add concrete route paths and stable permission codes in the same change that introduces each route; do not seed speculative permissions before endpoint contracts exist.
