# Consolidated Database Relationships — Draft

This is a relationship-level draft, not yet the final migration schema. Exact column types, composite foreign keys, indexes, deletion rules and several open policy decisions must be finalized in the data dictionary.

## Identity and authorization

- users 1—many user_system_roles
- system_roles 1—many user_system_roles
- system_roles many—many permissions through system_role_permissions

## Template design

- project_templates 1—many template_versions
- template_versions 1—many template_folders
- template_folders 1—many child template_folders through parent_folder_id
- template_versions 1—many template_work_roles
- template_folders many—many template_work_roles through template_folder_role_requirements
- template_folders 1—0/1 template_folder_schedules
- template_folders 1—many template_folder_dependencies as predecessor and successor

## Project and membership

- template_versions 1—many projects
- projects 1—many project_coordinator_assignments
- projects 1—many project_members across membership cycles
- project_members 1—many project_role_assignments
- template_work_roles 1—many project_role_assignments

## Project folders and assignments

- projects 1—many project_folders
- project_folders 1—many child project_folders through parent_folder_id
- template_folders 1—many project_folders as template origin
- project_folders 1—many folder_assignments
- project_members 1—many folder_assignments
- folder_assignments 1—many folder_assignment_history

Direct assignments are stored only on the folder to which the Coordinator assigned the member. Descendant access is resolved from ancestor assignments; it is not represented by duplicated assignment rows.

## Scheduling

- project_folders 1—0/1 folder_schedules
- project_folders 1—many schedule_dependencies as predecessor and successor
- folder_schedules 1—many schedule_history
- project_folders 1—many folder_delay_requests
- projects 1—many project_schedule_pause_history

Dependency rules:
- Initial release supports Finish-to-Start (FS) dependencies only.
- A successor starts after every predecessor has finished, plus any configured lag in calendar days.
- A successor with multiple predecessors must wait for the latest applicable predecessor completion.
- Dependency graphs must be acyclic.
- A folder with no predecessor starts on the project start date, subject to parent schedule boundaries.

## Progress

- project_folders 1—0/1 folder_progress
- project_folders 1—many progress_history

Progress rules:
- Leaf-folder Key Persons submit official progress percentages and notes.
- Parent folder progress is derived automatically from its official descendant leaf folders; no manual parent percentage is stored.
- Official leaf folders are weighted by baseline duration in calendar days captured at project activation.
- Parent folders are excluded from project-level aggregation to avoid double-counting.
- Member-created folders are excluded from official progress calculations.

## Documents and collaboration

- project_folders 1—many project_documents
- project_documents 1—many document_versions
- project_folders 1—many project_folder_comments
- project_documents 1—many project_folder_comments (optional document reference)
- project_documents 1—many document_activity_logs

Document rules:
- Any authorized member with upload access may upload multiple files to a folder in one batch.
- Each newly uploaded file has its own project_documents row and initial document_versions row.
- A revision to an existing document creates another immutable document_versions row.
- project_documents.uploaded_by records the original document uploader; document_versions.uploaded_by records the uploader of each version.
- A batch upload does not combine separate files into one document record.
- Every file is validated independently against folder authorization, schedule access, allowed file types, size and other upload constraints.
- **Partial success:** successful files are committed independently; failed files return individual error results and can be retried without re-uploading successful files.
- Original uploader and version history remain preserved when a member leaves or is removed.

## Overdue folder access and delay review\n\n- An incomplete official folder locks member work access after its planned end date.\n- The Key Person retains a restricted action to submit a delay explanation while the folder is locked.\n- The Coordinator approves or rejects the request and may set revised dates.\n- Approval does not bypass project hold/completed/cancelled state, assignment validity or other schedule constraints; access returns only when all applicable rules permit it.\n- Rejection leaves the folder locked. Record request decisions, schedule changes and access lock/unlock events in history/audit.\n\n## Notifications\n\n- Each signed-in user has a website notification panel showing only notifications addressed to that user.\n- Persist notification records with recipient, event, message, related entity reference, created timestamp and read/unread state.\n- Support unread count and marking an individual notification as read; read state is per recipient.\n- Notification links may navigate to the related project, folder or request, subject to normal authorization checks.\n- In-app delivery is required for the initial website. Email delivery is a separate decision and is not implied.\n\n## Lifecycle, notifications and audit

- projects 1—many project_status_history
- projects 1—many project_reopen_requests
- project_reopen_requests 1—many project_reopen_folders
- project_members 1—many project_member_requests
- users 1—many notifications as recipient
- users 1—many notification_preferences
- users 1—many audit_logs as actor

## Required integrity rules

1. A project folder and its parent must belong to the same project.
2. A folder hierarchy must be acyclic.
3. A project folder's template origin must belong to the template version selected by that project.
4. A project member assigned to a folder must belong to the same project.
5. A Key Person must be an active direct assignee of that exact official folder.
6. At most one active Key Person per official folder is enforced with a partial unique index; activation service validates at least one.
7. Only official template-generated folders have official schedules and progress.
8. Parent progress is derived; official progress updates are accepted only from the exact folder's Key Person.
9. Project progress aggregation must not count both a parent and its descendants.
10. Schedule dependency graph must be acyclic; only FS dependency type is valid in the initial release.
11. Document ownership and historical versions must survive member removal and soft deletion.
12. A batch upload creates independent document records per file; it must not merge file ownership or version histories.
13. Every batch response must identify each input file and its outcome; failed files can be retried without repeating successful uploads.
14. Project generation and progress update operations must be transaction-safe and idempotent where applicable.

## Open decisions before migration generation

- Exact Coordinator/Admin override rules for file operations.
- Reopening is an immediate Coordinator action, not an approval workflow; persist the operation and selected folder changes for history/audit.
- Whether folder delay requests can be resubmitted after rejection and how multiple requests are versioned.
- Exact semantics for paused remaining calendar days and inclusive dates.
- Batch upload partial-failure behavior and initial limits (20 files, 100 MB per file, 500 MB per batch) are confirmed; retry/idempotency rules remain to be finalized.
