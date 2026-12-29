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

## Progress

- project_folders 1—0/1 folder_progress
- project_folders 1—many progress_history

Official project progress is derived from official leaf folders only. Each leaf's weight is its baseline duration in calendar days captured at project activation.

## Documents and collaboration

- project_folders 1—many project_documents
- project_documents 1—many document_versions
- project_folders 1—many project_folder_comments
- project_documents 1—many project_folder_comments (optional document reference)
- project_documents 1—many document_activity_logs

## Lifecycle, notifications and audit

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
8. Project progress aggregation must not count both a parent and its descendants.
9. Schedule dependency graph must be acyclic.
10. Document ownership and historical versions must survive member removal and soft deletion.
11. Project generation and progress update operations must be transaction-safe and idempotent where applicable.

## Open decisions before migration generation

- Whether parent folder progress is manually entered by its Key Person or derived from child folders.
- Whether initial dependencies are FS-only.
- Exact Coordinator/Admin override rules for file operations.
- Whether a reopening operation needs a PENDING record or can be recorded as an immediate audited action.
- Whether folder delay requests can be resubmitted after rejection and how multiple requests are versioned.
- Exact semantics for paused remaining calendar days and inclusive dates.
