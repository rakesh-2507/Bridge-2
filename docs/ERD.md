# Bridge 2.0 — Entity Relationship Diagram

Status: logical ERD draft for review. It represents the consolidated PostgreSQL data dictionary and approved workflow decisions. It is not migration SQL.

## 1. Identity and system authorization

```mermaid
erDiagram
    USERS ||--o{ USER_SYSTEM_ROLES : receives
    SYSTEM_ROLES ||--o{ USER_SYSTEM_ROLES : assigned
    USERS o|--o{ USER_SYSTEM_ROLES : assigns
    SYSTEM_ROLES ||--o{ SYSTEM_ROLE_PERMISSIONS : grants
    PERMISSIONS ||--o{ SYSTEM_ROLE_PERMISSIONS : included

    USERS {
        uuid id PK
        string full_name
        string email UK
        string password_hash
        boolean is_active
    }
    SYSTEM_ROLES {
        uuid id PK
        string code UK
        string name
    }
    PERMISSIONS {
        uuid id PK
        string code UK
        string name
    }
    USER_SYSTEM_ROLES {
        uuid id PK
        uuid user_id FK
        uuid role_id FK
        uuid assigned_by FK
    }
    SYSTEM_ROLE_PERMISSIONS {
        uuid role_id PK,FK
        uuid permission_id PK,FK
    }
```

## 2. Template design

```mermaid
erDiagram
    PROJECT_TEMPLATES ||--o{ TEMPLATE_VERSIONS : versions
    USERS ||--o{ PROJECT_TEMPLATES : creates
    TEMPLATE_VERSIONS ||--o{ TEMPLATE_FOLDERS : contains
    TEMPLATE_FOLDERS o|--o{ TEMPLATE_FOLDERS : parent_of
    TEMPLATE_VERSIONS ||--o{ TEMPLATE_WORK_ROLES : defines
    TEMPLATE_FOLDERS ||--o{ TEMPLATE_FOLDER_ROLE_REQUIREMENTS : requires
    TEMPLATE_WORK_ROLES ||--o{ TEMPLATE_FOLDER_ROLE_REQUIREMENTS : required_for
    TEMPLATE_FOLDERS ||--o| TEMPLATE_FOLDER_SCHEDULES : duration
    TEMPLATE_FOLDERS ||--o{ TEMPLATE_FOLDER_DEPENDENCIES : predecessor
    TEMPLATE_FOLDERS ||--o{ TEMPLATE_FOLDER_DEPENDENCIES : successor

    PROJECT_TEMPLATES {
        uuid id PK
        string name
        boolean is_active
        uuid created_by FK
    }
    TEMPLATE_VERSIONS {
        uuid id PK
        uuid template_id FK
        int version_number
        string status
        uuid published_by FK
        datetime published_at
    }
    TEMPLATE_FOLDERS {
        uuid id PK
        uuid template_version_id FK
        uuid parent_folder_id FK
        string name
        int sort_order
    }
    TEMPLATE_WORK_ROLES {
        uuid id PK
        uuid template_version_id FK
        string name
    }
    TEMPLATE_FOLDER_ROLE_REQUIREMENTS {
        uuid id PK
        uuid template_folder_id FK
        uuid template_work_role_id FK
        boolean is_required
    }
    TEMPLATE_FOLDER_SCHEDULES {
        uuid id PK
        uuid template_folder_id FK
        int duration_days
    }
    TEMPLATE_FOLDER_DEPENDENCIES {
        uuid id PK
        uuid predecessor_folder_id FK
        uuid successor_folder_id FK
        string dependency_type
        int lag_days
    }
```

**Template integrity:** a folder's parent, role requirements and dependency endpoints must belong to the same template version. Published versions are immutable. Dependency edges are Finish-to-Start only and must be acyclic.

## 3. Project, membership and work assignment

```mermaid
erDiagram
    TEMPLATE_VERSIONS ||--o{ PROJECTS : instantiated_as
    USERS ||--o{ PROJECTS : creates
    PROJECTS ||--o{ PROJECT_COORDINATOR_ASSIGNMENTS : coordinator_history
    USERS ||--o{ PROJECT_COORDINATOR_ASSIGNMENTS : coordinates
    PROJECTS ||--o{ PROJECT_MEMBERS : has_members
    USERS ||--o{ PROJECT_MEMBERS : participates
    PROJECT_MEMBERS ||--o{ PROJECT_ROLE_ASSIGNMENTS : receives
    TEMPLATE_WORK_ROLES ||--o{ PROJECT_ROLE_ASSIGNMENTS : assigned_role
    PROJECTS ||--o{ PROJECT_FOLDERS : contains
    TEMPLATE_FOLDERS o|--o{ PROJECT_FOLDERS : source_for
    PROJECT_FOLDERS o|--o{ PROJECT_FOLDERS : parent_of
    USERS ||--o{ PROJECT_FOLDERS : creates

    PROJECTS {
        uuid id PK
        string project_code UK
        uuid template_version_id FK
        date start_date
        date calculated_end_date
        string status
    }
    PROJECT_COORDINATOR_ASSIGNMENTS {
        uuid id PK
        uuid project_id FK
        uuid coordinator_user_id FK
        boolean is_active
        datetime assigned_at
        datetime ended_at
    }
    PROJECT_MEMBERS {
        uuid id PK
        uuid project_id FK
        uuid user_id FK
        string status
        datetime joined_at
        datetime left_at
    }
    PROJECT_ROLE_ASSIGNMENTS {
        uuid id PK
        uuid project_member_id FK
        uuid template_work_role_id FK
        string status
    }
    PROJECT_FOLDERS {
        uuid id PK
        uuid project_id FK
        uuid parent_folder_id FK
        string folder_source
        uuid template_folder_id FK
        string name
    }
```

**Project integrity:** the project uses one published template version. A project member's role assignment must reference a work role from that version. Every project folder and parent folder must belong to the same project. Template-origin folders must map to the project's selected template version. Member-created folders have no template origin.

A user's rejoin creates a new `PROJECT_MEMBERS` row (a new membership cycle); historical membership rows remain.

## 4. Folder assignments, Key Persons, scheduling and progress

```mermaid
erDiagram
    PROJECT_FOLDERS ||--o{ FOLDER_ASSIGNMENTS : directly_assigned
    PROJECT_MEMBERS ||--o{ FOLDER_ASSIGNMENTS : assigned_member
    FOLDER_ASSIGNMENTS ||--o{ FOLDER_ASSIGNMENT_HISTORY : history
    USERS ||--o{ FOLDER_ASSIGNMENT_HISTORY : performs
    PROJECT_FOLDERS ||--o| FOLDER_SCHEDULES : schedule
    PROJECT_FOLDERS ||--o{ SCHEDULE_DEPENDENCIES : predecessor
    PROJECT_FOLDERS ||--o{ SCHEDULE_DEPENDENCIES : successor
    FOLDER_SCHEDULES ||--o{ SCHEDULE_HISTORY : revisions
    PROJECT_FOLDERS ||--o{ FOLDER_DELAY_REQUESTS : delay_requests
    PROJECT_FOLDERS ||--o| FOLDER_PROGRESS : current_progress
    PROJECT_FOLDERS ||--o{ PROGRESS_HISTORY : progress_events
    PROJECTS ||--o{ PROJECT_SCHEDULE_PAUSE_HISTORY : pause_cycles
    PROJECT_SCHEDULE_PAUSE_HISTORY ||--o{ FOLDER_PAUSE_SNAPSHOTS : captures
    PROJECT_FOLDERS ||--o{ FOLDER_PAUSE_SNAPSHOTS : paused_schedule

    FOLDER_ASSIGNMENTS {
        uuid id PK
        uuid project_folder_id FK
        uuid project_member_id FK
        string status
        boolean is_key_person
    }
    FOLDER_ASSIGNMENT_HISTORY {
        uuid id PK
        uuid folder_assignment_id FK
        string action
        uuid performed_by FK
    }
    FOLDER_SCHEDULES {
        uuid id PK
        uuid project_folder_id FK
        date planned_start_date
        date planned_end_date
        int duration_days
        int baseline_duration_days
        string schedule_state
    }
    SCHEDULE_DEPENDENCIES {
        uuid id PK
        uuid predecessor_folder_id FK
        uuid successor_folder_id FK
        string dependency_type
        int lag_days
    }
    SCHEDULE_HISTORY {
        uuid id PK
        uuid folder_schedule_id FK
        date previous_start_date
        date previous_end_date
        date new_start_date
        date new_end_date
        uuid changed_by FK
    }
    FOLDER_DELAY_REQUESTS {
        uuid id PK
        uuid project_folder_id FK
        uuid submitted_by FK
        string status
        uuid reviewed_by FK
    }
    FOLDER_PROGRESS {
        uuid id PK
        uuid project_folder_id FK
        int completion_percentage
        uuid updated_by FK
    }
    PROGRESS_HISTORY {
        uuid id PK
        uuid project_folder_id FK
        int previous_percentage
        int new_percentage
        uuid updated_by FK
    }
    PROJECT_SCHEDULE_PAUSE_HISTORY {
        uuid id PK
        uuid project_id FK
        int pause_number
        datetime pause_started_at
        datetime resumed_at
    }
    FOLDER_PAUSE_SNAPSHOTS {
        uuid id PK
        uuid pause_history_id FK
        uuid project_folder_id FK
        int remaining_calendar_days
    }
```

**Assignment and progress rules:**
- Store direct assignments only. Resolve inherited access from parent folders at authorization time.
- A Key Person is one active direct assignee on the exact folder. Enforce one active Key Person with a partial unique index.
- Every official template folder, including parent folders, requires a Key Person. Only official leaf folders have editable progress.
- Parent progress is derived from official descendant leaf progress; it is not manually entered or stored as a parent progress record.
- Project progress uses official template-generated leaf folders weighted by baseline duration captured at activation.
- Schedule dependencies must remain within one project and form an acyclic FS graph.
- Member-created folders do not contribute to official project progress or project end date.

## 5. Documents, versions, upload batches and collaboration

```mermaid
erDiagram
    PROJECTS ||--o{ PROJECT_DOCUMENTS : contains
    PROJECT_FOLDERS ||--o{ PROJECT_DOCUMENTS : stores_in
    USERS ||--o{ PROJECT_DOCUMENTS : original_uploader
    PROJECT_DOCUMENTS ||--o{ DOCUMENT_VERSIONS : has_versions
    USERS ||--o{ DOCUMENT_VERSIONS : version_uploader
    PROJECT_FOLDERS ||--o{ PROJECT_FOLDER_COMMENTS : has_comments
    PROJECT_DOCUMENTS o|--o{ PROJECT_FOLDER_COMMENTS : referenced_by
    USERS ||--o{ PROJECT_FOLDER_COMMENTS : writes
    PROJECT_DOCUMENTS ||--o{ DOCUMENT_ACTIVITY_LOGS : activity
    DOCUMENT_VERSIONS o|--o{ DOCUMENT_ACTIVITY_LOGS : version_activity
    USERS ||--o{ DOCUMENT_ACTIVITY_LOGS : performs
    PROJECTS ||--o{ UPLOAD_BATCHES : upload_batches
    PROJECT_FOLDERS ||--o{ UPLOAD_BATCHES : target_folder
    USERS ||--o{ UPLOAD_BATCHES : submits
    UPLOAD_BATCHES ||--|{ UPLOAD_BATCH_ITEMS : contains
    PROJECT_DOCUMENTS o|--o{ UPLOAD_BATCH_ITEMS : successful_item

    PROJECT_DOCUMENTS {
        uuid id PK
        uuid project_id FK
        uuid project_folder_id FK
        string original_filename
        uuid uploaded_by FK
        uuid current_version_id FK
        datetime deleted_at
    }
    DOCUMENT_VERSIONS {
        uuid id PK
        uuid document_id FK
        int version_number
        string storage_key UK
        bigint file_size_bytes
        string checksum_sha256
        uuid uploaded_by FK
    }
    PROJECT_FOLDER_COMMENTS {
        uuid id PK
        uuid project_folder_id FK
        uuid document_id FK
        uuid user_id FK
        string comment
    }
    DOCUMENT_ACTIVITY_LOGS {
        uuid id PK
        uuid document_id FK
        uuid document_version_id FK
        uuid actor_user_id FK
        string action
        json details
    }
    UPLOAD_BATCHES {
        uuid id PK
        uuid project_id FK
        uuid project_folder_id FK
        uuid uploaded_by FK
        string idempotency_key
        string status
    }
    UPLOAD_BATCH_ITEMS {
        uuid id PK
        uuid batch_id FK
        int input_index
        string status
        uuid project_document_id FK
        string error_code
    }
```

The `PROJECT_DOCUMENTS.current_version_id` relationship points to one row in `DOCUMENT_VERSIONS`; it is a circular reference because each version also belongs to its document. Create the FK after both tables exist. Validate that the selected current version belongs to the same document.

Upload batch items allow partial success and per-file retry reporting. A successful item references its created document; a failed item stores a stable error code/message. Idempotency prevents retrying an already successful item into a duplicate document.

## 6. Notifications, lifecycle, membership requests and audit

```mermaid
erDiagram
    USERS ||--o{ NOTIFICATIONS : receives
    PROJECTS o|--o{ NOTIFICATIONS : related_to
    USERS ||--o{ NOTIFICATION_PREFERENCES : configures
    PROJECTS ||--o{ PROJECT_STATUS_HISTORY : status_events
    USERS ||--o{ PROJECT_STATUS_HISTORY : changes
    PROJECTS ||--o{ PROJECT_REOPEN_OPERATIONS : reopened
    USERS ||--o{ PROJECT_REOPEN_OPERATIONS : performs
    PROJECT_REOPEN_OPERATIONS ||--|{ PROJECT_REOPEN_FOLDERS : selects
    PROJECT_FOLDERS ||--o{ PROJECT_REOPEN_FOLDERS : reopened_folder
    PROJECT_MEMBERS ||--o{ PROJECT_MEMBER_REQUESTS : requests
    USERS o|--o{ AUDIT_LOGS : acts
    PROJECTS o|--o{ AUDIT_LOGS : scoped_audit

    NOTIFICATIONS {
        uuid id PK
        uuid recipient_user_id FK
        uuid project_id FK
        string event_type
        string title
        string reference_type
        uuid reference_id
        boolean is_read
        datetime read_at
    }
    NOTIFICATION_PREFERENCES {
        uuid id PK
        uuid user_id FK
        string event_type
        boolean in_app_enabled
        boolean email_enabled
    }
    PROJECT_STATUS_HISTORY {
        uuid id PK
        uuid project_id FK
        string previous_status
        string new_status
        uuid changed_by FK
        string reason
    }
    PROJECT_REOPEN_OPERATIONS {
        uuid id PK
        uuid project_id FK
        uuid reopened_by FK
        string reason
    }
    PROJECT_REOPEN_FOLDERS {
        uuid id PK
        uuid reopen_operation_id FK
        uuid project_folder_id FK
        int previous_progress
        int new_progress
    }
    PROJECT_MEMBER_REQUESTS {
        uuid id PK
        uuid project_member_id FK
        string request_type
        string status
        uuid reviewed_by FK
    }
    AUDIT_LOGS {
        uuid id PK
        uuid actor_user_id FK
        uuid project_id FK
        string entity_type
        uuid entity_id
        string action
        json old_values
        json new_values
    }
```

Each notification belongs to one recipient user. The notification's polymorphic `reference_type/reference_id` pair is a navigation reference, not an unrestricted authorization grant. The destination must be loaded through normal project/folder/request access checks.

## 7. Relationship and integrity rules not expressible in a basic ERD

The following must be enforced with composite foreign keys, partial unique indexes, transactional service validation or database triggers:

1. **Project scope:** a folder's parent, folder assignment's member, dependency endpoints, document folder, comment document and pause snapshot folder must belong to the same project.
2. **Template scope:** template parent, folder-role requirement endpoints and dependency endpoints must belong to the same template version.
3. **Active Coordinator:** at most one active Coordinator assignment per project.
4. **Active membership:** at most one ACTIVE membership row per user/project; historical cycles remain.
5. **Active assignment:** at most one ACTIVE direct assignment for a given folder/member pair.
6. **Key Person:** at most one active Key Person per folder; activation workflow ensures exactly one for every official template folder.
7. **Role assignment:** project role assignment must reference a work role from the project's selected template version.
8. **Hierarchy/dependency cycles:** recursive validation is required; ordinary foreign keys and CHECK constraints cannot prevent cycles.
9. **Progress authority:** only the active Key Person for an official leaf folder may update progress. Parent progress is derived, not manually editable.
10. **Immutable records:** published template versions, document versions, progress history, schedule history, assignment history, status history and audit logs are append-only or protected against update/delete.
11. **Upload idempotency:** one user/idempotency key identifies one upload batch; retries return recorded item results.
12. **Notification privacy:** recipient filtering is mandatory in every notification query; never expose another user's notification rows.

## 8. Review notes / remaining policy decisions

- Coordinator/Admin exceptional content-operation permissions still need confirmation.
- Exact initial file-type allowlist still needs confirmation.
- Email notifications are not assumed in release one; in-app notifications are confirmed.
- Delay request resubmission is modeled as a new request after a prior decision, with at most one pending request per folder.
- Upload idempotency retention and exact API response contract will be finalized in API design.
- Soft-deleted folder descendant and restore behavior still needs a final policy.
- The ERD is logical. Exact composite foreign keys, deferred constraints, indexes and trigger/service responsibilities are finalized in the PostgreSQL DDL review.

## 9. Next stage

Review this ERD alongside [POSTGRESQL_DATA_DICTIONARY_DRAFT.md](POSTGRESQL_DATA_DICTIONARY_DRAFT.md). After relationship review, produce the PostgreSQL DDL in dependency order, then API contracts. Do not begin feature implementation until both are approved.
