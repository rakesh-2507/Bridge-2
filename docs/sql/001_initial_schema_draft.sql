-- Bridge 2.0 — Initial PostgreSQL schema draft
-- REVIEW ONLY: do not execute against production before schema approval.
-- PostgreSQL 15+ recommended. UUIDs use gen_random_uuid().
-- All timestamps are TIMESTAMPTZ (UTC); business dates are DATE.
-- Cross-row rules (cycles, role/template scope, access policy, activation) are
-- enforced by transactional application services and, where appropriate, triggers.

BEGIN;

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    full_name VARCHAR(160) NOT NULL,
    email VARCHAR(254) NOT NULL,
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_users_email_not_blank CHECK (length(trim(email)) > 0)
);
CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email));

CREATE TABLE system_roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(40) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    description TEXT
);
CREATE TABLE permissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code VARCHAR(100) NOT NULL UNIQUE,
    name VARCHAR(120) NOT NULL,
    description TEXT
);
CREATE TABLE user_system_roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    role_id UUID NOT NULL REFERENCES system_roles(id) ON DELETE RESTRICT,
    assigned_by UUID REFERENCES users(id) ON DELETE SET NULL,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_user_system_role UNIQUE (user_id, role_id)
);
CREATE INDEX ix_user_system_roles_role ON user_system_roles(role_id);
CREATE TABLE system_role_permissions (
    role_id UUID NOT NULL REFERENCES system_roles(id) ON DELETE RESTRICT,
    permission_id UUID NOT NULL REFERENCES permissions(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (role_id, permission_id)
);

CREATE TABLE project_templates (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name VARCHAR(180) NOT NULL,
    description TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_project_templates_active ON project_templates(is_active);

CREATE TABLE template_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id UUID NOT NULL REFERENCES project_templates(id) ON DELETE RESTRICT,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT','PUBLISHED','ARCHIVED')),
    published_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    published_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_template_version_number UNIQUE (template_id, version_number),
    CONSTRAINT uq_template_version_id_template UNIQUE (id, template_id)
);
CREATE INDEX ix_template_versions_template_status ON template_versions(template_id,status);

CREATE TABLE template_folders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_version_id UUID NOT NULL REFERENCES template_versions(id) ON DELETE RESTRICT,
    parent_folder_id UUID,
    name VARCHAR(180) NOT NULL,
    description TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_template_folder_version_id UNIQUE (template_version_id,id),
    CONSTRAINT fk_template_folder_parent_same_version
        FOREIGN KEY (template_version_id,parent_folder_id)
        REFERENCES template_folders(template_version_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_template_folder_not_own_parent CHECK (parent_folder_id IS NULL OR parent_folder_id <> id)
);
CREATE INDEX ix_template_folders_parent ON template_folders(template_version_id,parent_folder_id);

CREATE TABLE template_work_roles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_version_id UUID NOT NULL REFERENCES template_versions(id) ON DELETE RESTRICT,
    name VARCHAR(120) NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_template_work_role_version_id UNIQUE (template_version_id,id),
    CONSTRAINT uq_template_work_role_name UNIQUE (template_version_id,name)
);

CREATE TABLE template_folder_role_requirements (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_version_id UUID NOT NULL,
    template_folder_id UUID NOT NULL,
    template_work_role_id UUID NOT NULL,
    is_required BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT fk_requirement_folder_same_version
        FOREIGN KEY (template_version_id,template_folder_id)
        REFERENCES template_folders(template_version_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_requirement_role_same_version
        FOREIGN KEY (template_version_id,template_work_role_id)
        REFERENCES template_work_roles(template_version_id,id) ON DELETE RESTRICT,
    CONSTRAINT uq_folder_role_requirement UNIQUE (template_folder_id,template_work_role_id)
);

CREATE TABLE template_folder_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_folder_id UUID NOT NULL UNIQUE REFERENCES template_folders(id) ON DELETE RESTRICT,
    duration_days INTEGER NOT NULL CHECK (duration_days > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE template_folder_dependencies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    template_version_id UUID NOT NULL,
    predecessor_folder_id UUID NOT NULL,
    successor_folder_id UUID NOT NULL,
    dependency_type VARCHAR(2) NOT NULL DEFAULT 'FS' CHECK (dependency_type = 'FS'),
    lag_days INTEGER NOT NULL DEFAULT 0 CHECK (lag_days >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_template_dependency_predecessor_same_version
        FOREIGN KEY (template_version_id,predecessor_folder_id)
        REFERENCES template_folders(template_version_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_template_dependency_successor_same_version
        FOREIGN KEY (template_version_id,successor_folder_id)
        REFERENCES template_folders(template_version_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_template_dependency_not_self CHECK (predecessor_folder_id <> successor_folder_id),
    CONSTRAINT uq_template_dependency UNIQUE (predecessor_folder_id,successor_folder_id)
);
CREATE INDEX ix_template_dependency_successor ON template_folder_dependencies(successor_folder_id);

CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(180) NOT NULL,
    description TEXT,
    template_version_id UUID NOT NULL REFERENCES template_versions(id) ON DELETE RESTRICT,
    start_date DATE NOT NULL,
    calculated_end_date DATE,
    status VARCHAR(20) NOT NULL DEFAULT 'DRAFT'
        CHECK (status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')),
    created_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_project_id_template_version UNIQUE (id,template_version_id)
);
CREATE INDEX ix_projects_status_end_date ON projects(status,calculated_end_date);
CREATE INDEX ix_projects_template_version ON projects(template_version_id);

CREATE TABLE project_coordinator_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    coordinator_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    assigned_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at TIMESTAMPTZ,
    reason TEXT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT ck_coordinator_end_date CHECK (
        (is_active AND ended_at IS NULL) OR (NOT is_active AND ended_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_project_active_coordinator
    ON project_coordinator_assignments(project_id) WHERE is_active;
CREATE INDEX ix_coordinator_user_active
    ON project_coordinator_assignments(coordinator_user_id,is_active);

CREATE TABLE project_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    status VARCHAR(20) NOT NULL CHECK (status IN ('ACTIVE','REMOVED','LEFT')),
    joined_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    left_at TIMESTAMPTZ,
    created_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_project_member_project_id UNIQUE (project_id,id),
    CONSTRAINT ck_project_member_dates CHECK (
        (status = 'ACTIVE' AND left_at IS NULL) OR
        (status IN ('REMOVED','LEFT') AND left_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_active_project_member ON project_members(project_id,user_id)
    WHERE status = 'ACTIVE';
CREATE INDEX ix_project_members_user_status ON project_members(user_id,status);

CREATE TABLE project_role_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    template_version_id UUID NOT NULL,
    project_member_id UUID NOT NULL,
    template_work_role_id UUID NOT NULL,
    assigned_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL CHECK (status IN ('ACTIVE','ENDED')),
    CONSTRAINT fk_project_role_member_same_project
        FOREIGN KEY (project_id,project_member_id)
        REFERENCES project_members(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_project_role_project_template
        FOREIGN KEY (project_id,template_version_id)
        REFERENCES projects(id,template_version_id) ON DELETE RESTRICT,
    CONSTRAINT fk_project_role_same_template_version
        FOREIGN KEY (template_version_id,template_work_role_id)
        REFERENCES template_work_roles(template_version_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_project_role_assignment_dates CHECK (
        (status='ACTIVE' AND ended_at IS NULL) OR (status='ENDED' AND ended_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_active_member_work_role
    ON project_role_assignments(project_member_id,template_work_role_id)
    WHERE status='ACTIVE';
CREATE INDEX ix_project_role_assignment_role ON project_role_assignments(template_work_role_id);

-- Include template_version_id as a copied scope key so template origin can be
-- constrained to the exact template version selected by the project.
CREATE TABLE project_folders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    template_version_id UUID NOT NULL,
    parent_folder_id UUID,
    name VARCHAR(180) NOT NULL,
    description TEXT,
    folder_source VARCHAR(20) NOT NULL CHECK (folder_source IN ('TEMPLATE','MEMBER_CREATED')),
    template_folder_id UUID,
    created_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ,
    CONSTRAINT fk_project_folder_project_template
        FOREIGN KEY (project_id,template_version_id)
        REFERENCES projects(id,template_version_id) ON DELETE RESTRICT,
    CONSTRAINT uq_project_folder_project_id UNIQUE (project_id,id),
    CONSTRAINT uq_project_folder_project_id_source UNIQUE (project_id,id,folder_source),
    CONSTRAINT fk_project_folder_parent_same_project
        FOREIGN KEY (project_id,parent_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_project_folder_template_origin
        FOREIGN KEY (template_version_id,template_folder_id)
        REFERENCES template_folders(template_version_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_project_folder_origin CHECK (
        (folder_source='TEMPLATE' AND template_folder_id IS NOT NULL) OR
        (folder_source='MEMBER_CREATED' AND template_folder_id IS NULL)
    ),
    CONSTRAINT ck_project_folder_not_own_parent CHECK (parent_folder_id IS NULL OR parent_folder_id <> id)
);
CREATE UNIQUE INDEX uq_project_template_folder_origin
    ON project_folders(project_id,template_folder_id)
    WHERE folder_source='TEMPLATE';
CREATE INDEX ix_project_folders_parent
    ON project_folders(project_id,parent_folder_id) WHERE deleted_at IS NULL;
CREATE INDEX ix_project_folders_source
    ON project_folders(project_id,folder_source) WHERE deleted_at IS NULL;

CREATE TABLE folder_assignments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    project_member_id UUID NOT NULL,
    assigned_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ended_at TIMESTAMPTZ,
    status VARCHAR(20) NOT NULL CHECK (status IN ('ACTIVE','REVOKED')),
    is_key_person BOOLEAN NOT NULL DEFAULT FALSE,
    CONSTRAINT fk_folder_assignment_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_folder_assignment_member
        FOREIGN KEY (project_id,project_member_id)
        REFERENCES project_members(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_folder_assignment_key_person CHECK (NOT is_key_person OR status='ACTIVE'),
    CONSTRAINT ck_folder_assignment_dates CHECK (
        (status='ACTIVE' AND ended_at IS NULL) OR (status='REVOKED' AND ended_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_active_folder_member
    ON folder_assignments(project_folder_id,project_member_id) WHERE status='ACTIVE';
CREATE UNIQUE INDEX uq_active_folder_key_person
    ON folder_assignments(project_folder_id)
    WHERE is_key_person=TRUE AND status='ACTIVE';
CREATE INDEX ix_folder_assignments_member_status ON folder_assignments(project_member_id,status);
CREATE INDEX ix_folder_assignments_folder_status ON folder_assignments(project_folder_id,status);

CREATE TABLE folder_assignment_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    folder_assignment_id UUID NOT NULL REFERENCES folder_assignments(id) ON DELETE RESTRICT,
    action VARCHAR(30) NOT NULL CHECK (
        action IN ('ASSIGNED','REVOKED','KEY_PERSON_SELECTED','KEY_PERSON_REMOVED')
    ),
    previous_key_person_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    new_key_person_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    performed_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_folder_assignment_history_time ON folder_assignment_history(folder_assignment_id,created_at);

CREATE TABLE folder_schedules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    folder_source VARCHAR(20) NOT NULL DEFAULT 'TEMPLATE' CHECK (folder_source='TEMPLATE'),
    planned_start_date DATE NOT NULL,
    planned_end_date DATE NOT NULL,
    duration_days INTEGER NOT NULL CHECK (duration_days > 0),
    baseline_duration_days INTEGER CHECK (baseline_duration_days IS NULL OR baseline_duration_days > 0),
    schedule_state VARCHAR(20) NOT NULL DEFAULT 'PLANNED'
        CHECK (schedule_state IN ('PLANNED','AVAILABLE','DELAYED','PAUSED')),
    paused_remaining_days INTEGER CHECK (paused_remaining_days IS NULL OR paused_remaining_days >= 0),
    paused_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_folder_schedule_project_folder UNIQUE(project_id,project_folder_id),
    CONSTRAINT fk_folder_schedule_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_folder_schedule_official_source
        FOREIGN KEY (project_id,project_folder_id,folder_source)
        REFERENCES project_folders(project_id,id,folder_source) ON DELETE RESTRICT,
    CONSTRAINT ck_folder_schedule_date_span CHECK (planned_end_date >= planned_start_date),
    CONSTRAINT ck_folder_schedule_duration_span CHECK (
        planned_end_date = planned_start_date + (duration_days - 1)
    )
);
CREATE INDEX ix_folder_schedules_end_state ON folder_schedules(planned_end_date,schedule_state);

CREATE TABLE schedule_dependencies (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    predecessor_folder_id UUID NOT NULL,
    successor_folder_id UUID NOT NULL,
    dependency_type VARCHAR(2) NOT NULL DEFAULT 'FS' CHECK (dependency_type='FS'),
    lag_days INTEGER NOT NULL DEFAULT 0 CHECK (lag_days >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_schedule_dependency_predecessor
        FOREIGN KEY (project_id,predecessor_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_schedule_dependency_successor
        FOREIGN KEY (project_id,successor_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_schedule_dependency_not_self CHECK (predecessor_folder_id <> successor_folder_id),
    CONSTRAINT uq_schedule_dependency UNIQUE(predecessor_folder_id,successor_folder_id)
);
CREATE INDEX ix_schedule_dependencies_successor ON schedule_dependencies(successor_folder_id);

CREATE TABLE schedule_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    folder_schedule_id UUID NOT NULL REFERENCES folder_schedules(id) ON DELETE RESTRICT,
    previous_start_date DATE,
    previous_end_date DATE,
    new_start_date DATE NOT NULL,
    new_end_date DATE NOT NULL,
    changed_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    change_source VARCHAR(30) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_schedule_history_dates CHECK (new_end_date >= new_start_date)
);
CREATE INDEX ix_schedule_history_time ON schedule_history(folder_schedule_id,created_at);

CREATE TABLE folder_delay_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    submitted_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING','APPROVED','REJECTED')),
    reviewed_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    review_note TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_delay_request_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_delay_review_fields CHECK (
        (status='PENDING' AND reviewed_at IS NULL) OR
        (status IN ('APPROVED','REJECTED') AND reviewed_at IS NOT NULL AND reviewed_by IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_one_pending_delay_request
    ON folder_delay_requests(project_folder_id) WHERE status='PENDING';
CREATE INDEX ix_delay_requests_project_status ON folder_delay_requests(project_id,status,created_at);

CREATE TABLE project_schedule_pause_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    pause_number INTEGER NOT NULL CHECK (pause_number > 0),
    pause_started_at TIMESTAMPTZ NOT NULL,
    resumed_at TIMESTAMPTZ,
    reason TEXT NOT NULL,
    paused_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    resumed_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT uq_project_pause_number UNIQUE(project_id,pause_number),
    CONSTRAINT uq_project_pause_id UNIQUE(project_id,id),
    CONSTRAINT ck_project_pause_resume CHECK (
        (resumed_at IS NULL AND resumed_by IS NULL) OR
        (resumed_at IS NOT NULL AND resumed_by IS NOT NULL AND resumed_at >= pause_started_at)
    )
);
CREATE UNIQUE INDEX uq_project_unclosed_pause
    ON project_schedule_pause_history(project_id) WHERE resumed_at IS NULL;

CREATE TABLE folder_pause_snapshots (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    pause_history_id UUID NOT NULL,
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    remaining_calendar_days INTEGER NOT NULL CHECK (remaining_calendar_days >= 0),
    captured_start_date DATE NOT NULL,
    captured_end_date DATE NOT NULL,
    resumed_start_date DATE,
    resumed_end_date DATE,
    CONSTRAINT uq_pause_snapshot UNIQUE(pause_history_id,project_folder_id),
    CONSTRAINT fk_pause_snapshot_same_project
        FOREIGN KEY (project_id,pause_history_id)
        REFERENCES project_schedule_pause_history(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_pause_snapshot_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_pause_snapshot_dates CHECK (captured_end_date >= captured_start_date),
    CONSTRAINT ck_pause_snapshot_resumed_dates CHECK (
        (resumed_start_date IS NULL AND resumed_end_date IS NULL) OR
        (resumed_start_date IS NOT NULL AND resumed_end_date >= resumed_start_date)
    )
);
CREATE INDEX ix_pause_snapshots_folder ON folder_pause_snapshots(project_folder_id);

CREATE TABLE folder_progress (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    folder_source VARCHAR(20) NOT NULL DEFAULT 'TEMPLATE' CHECK (folder_source='TEMPLATE'),
    completion_percentage SMALLINT NOT NULL DEFAULT 0
        CHECK (completion_percentage BETWEEN 0 AND 100),
    progress_note TEXT,
    updated_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_folder_progress_project_folder UNIQUE(project_id,project_folder_id),
    CONSTRAINT fk_folder_progress_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_folder_progress_official_source
        FOREIGN KEY (project_id,project_folder_id,folder_source)
        REFERENCES project_folders(project_id,id,folder_source) ON DELETE RESTRICT
);
CREATE INDEX ix_folder_progress_project ON folder_progress(project_id);

CREATE TABLE progress_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    previous_percentage SMALLINT CHECK (previous_percentage BETWEEN 0 AND 100),
    new_percentage SMALLINT NOT NULL CHECK (new_percentage BETWEEN 0 AND 100),
    progress_note TEXT,
    updated_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_progress_history_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT
);
CREATE INDEX ix_progress_history_folder_time ON progress_history(project_folder_id,created_at DESC);

CREATE TABLE project_documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    original_filename VARCHAR(255) NOT NULL,
    uploaded_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    current_version_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ,
    deleted_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    deletion_reason TEXT,
    CONSTRAINT fk_project_document_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT uq_document_project_id UNIQUE(project_id,id),
    CONSTRAINT uq_document_project_folder UNIQUE(id,project_id,project_folder_id)
);
CREATE INDEX ix_project_documents_folder_time
    ON project_documents(project_folder_id,created_at DESC) WHERE deleted_at IS NULL;
CREATE INDEX ix_project_documents_soft_delete_cleanup
    ON project_documents(deleted_at) WHERE deleted_at IS NOT NULL;

CREATE TABLE document_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES project_documents(id) ON DELETE RESTRICT,
    version_number INTEGER NOT NULL CHECK (version_number > 0),
    storage_key TEXT NOT NULL UNIQUE,
    original_filename VARCHAR(255) NOT NULL,
    mime_type VARCHAR(160) NOT NULL,
    file_extension VARCHAR(20),
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0),
    checksum_sha256 CHAR(64),
    uploaded_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    scan_status VARCHAR(20) NOT NULL DEFAULT 'PENDING_SCAN'
        CHECK (scan_status IN ('PENDING_SCAN','CLEAN','INFECTED','SCAN_FAILED')),
    scanned_at TIMESTAMPTZ,
    scanner_name VARCHAR(120),
    scanner_version VARCHAR(80),
    scan_result_code VARCHAR(80),
    storage_deleted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_document_version_number UNIQUE(document_id,version_number),
    CONSTRAINT uq_document_version_id_document UNIQUE(id,document_id)
);
-- Deferred because document_versions must exist first. The composite FK also
-- guarantees current_version_id belongs to this exact document.
ALTER TABLE project_documents
    ADD CONSTRAINT fk_document_current_version_same_document
    FOREIGN KEY (current_version_id,id)
    REFERENCES document_versions(id,document_id)
    DEFERRABLE INITIALLY DEFERRED;

CREATE INDEX ix_document_versions_scan_queue
    ON document_versions(scan_status,created_at) WHERE scan_status IN ('PENDING_SCAN','SCAN_FAILED');

CREATE TABLE project_folder_comments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    document_id UUID,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    comment TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ,
    CONSTRAINT fk_comment_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_comment_document_same_folder
        FOREIGN KEY (document_id,project_id,project_folder_id)
        REFERENCES project_documents(id,project_id,project_folder_id) ON DELETE RESTRICT
);
CREATE INDEX ix_folder_comments_time ON project_folder_comments(project_folder_id,created_at);

CREATE TABLE document_activity_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES project_documents(id) ON DELETE RESTRICT,
    document_version_id UUID,
    actor_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    action VARCHAR(30) NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT fk_document_activity_version_same_document
        FOREIGN KEY (document_version_id,document_id)
        REFERENCES document_versions(id,document_id) ON DELETE RESTRICT
);
CREATE INDEX ix_document_activity_time ON document_activity_logs(document_id,created_at);

CREATE TABLE upload_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    uploaded_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    idempotency_key VARCHAR(120) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PROCESSING'
        CHECK (status IN ('PROCESSING','PARTIAL_SUCCESS','SUCCEEDED','FAILED')),
    total_files INTEGER NOT NULL CHECK (total_files BETWEEN 1 AND 20),
    total_bytes BIGINT NOT NULL CHECK (total_bytes > 0 AND total_bytes <= 524288000),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at TIMESTAMPTZ,
    CONSTRAINT fk_upload_batch_folder
        FOREIGN KEY (project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT uq_upload_batch_idempotency UNIQUE(uploaded_by,idempotency_key),
    CONSTRAINT uq_upload_batch_target UNIQUE(id,project_id,project_folder_id)
);
CREATE INDEX ix_upload_batches_folder_time ON upload_batches(project_folder_id,created_at DESC);

CREATE TABLE upload_batch_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    batch_id UUID NOT NULL,
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    input_index INTEGER NOT NULL CHECK (input_index >= 0),
    original_filename VARCHAR(255) NOT NULL,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0 AND file_size_bytes <= 104857600),
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING','SUCCEEDED','FAILED')),
    project_document_id UUID,
    error_code VARCHAR(80),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_upload_batch_input UNIQUE(batch_id,input_index),
    CONSTRAINT fk_upload_item_batch_target
        FOREIGN KEY (batch_id,project_id,project_folder_id)
        REFERENCES upload_batches(id,project_id,project_folder_id) ON DELETE RESTRICT,
    CONSTRAINT fk_upload_item_document_same_target
        FOREIGN KEY (project_document_id,project_id,project_folder_id)
        REFERENCES project_documents(id,project_id,project_folder_id) ON DELETE RESTRICT,
    CONSTRAINT ck_upload_item_result CHECK (
        (status='SUCCEEDED' AND project_document_id IS NOT NULL AND error_code IS NULL) OR
        (status='FAILED' AND project_document_id IS NULL AND error_code IS NOT NULL) OR
        (status='PENDING' AND project_document_id IS NULL AND error_code IS NULL)
    )
);
CREATE INDEX ix_upload_batch_items_status ON upload_batch_items(batch_id,status);

CREATE TABLE notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    recipient_user_id UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    project_id UUID REFERENCES projects(id) ON DELETE RESTRICT,
    event_type VARCHAR(80) NOT NULL,
    deduplication_key VARCHAR(180) NOT NULL UNIQUE,
    title VARCHAR(180) NOT NULL,
    message TEXT NOT NULL,
    reference_type VARCHAR(50),
    reference_id UUID,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    read_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_notification_read_state CHECK (
        (is_read=FALSE AND read_at IS NULL) OR (is_read=TRUE AND read_at IS NOT NULL)
    )
);
CREATE INDEX ix_notifications_recipient_unread
    ON notifications(recipient_user_id,created_at DESC) WHERE is_read=FALSE;
CREATE INDEX ix_notifications_recipient_time
    ON notifications(recipient_user_id,created_at DESC);

-- Release 1 has mandatory in-app notifications only; no preference table is required.
-- D-047: retain notification rows for one year from created_at, then remove expired
-- rows through an idempotent scheduled cleanup job. Cleanup must not touch audit or
-- project/business history. Use bounded batches; no additional retention column is needed.
-- D-048: do not delete notification rows when project membership is removed or revoked.
-- Former members retain their own notification history until the D-047 retention cleanup.
-- Notification references are never authorization grants; target APIs re-check access.

CREATE TABLE project_status_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    previous_status VARCHAR(20),
    new_status VARCHAR(20) NOT NULL
        CHECK (new_status IN ('DRAFT','ACTIVE','ON_HOLD','COMPLETED','CANCELLED')),
    changed_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_project_status_history_time ON project_status_history(project_id,created_at);

CREATE TABLE project_reopen_operations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE RESTRICT,
    reopened_by UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    reason TEXT NOT NULL,
    previous_project_status VARCHAR(20) NOT NULL
        CHECK (previous_project_status IN ('COMPLETED','CANCELLED')),
    new_project_status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
        CHECK (new_project_status='ACTIVE'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_project_reopen_operation_project_id UNIQUE(project_id,id)
);
CREATE INDEX ix_project_reopen_operations_time ON project_reopen_operations(project_id,created_at);

CREATE TABLE project_reopen_folders (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    reopen_operation_id UUID NOT NULL REFERENCES project_reopen_operations(id) ON DELETE RESTRICT,
    project_id UUID NOT NULL,
    project_folder_id UUID NOT NULL,
    previous_progress SMALLINT CHECK (previous_progress BETWEEN 0 AND 100),
    new_progress SMALLINT CHECK (new_progress BETWEEN 0 AND 100),
    previous_start_date DATE,
    previous_end_date DATE,
    new_start_date DATE NOT NULL,
    new_end_date DATE NOT NULL,
    CONSTRAINT uq_reopen_folder UNIQUE(reopen_operation_id,project_folder_id),
    CONSTRAINT fk_reopen_folder_operation_project
        FOREIGN KEY (project_id,reopen_operation_id)
        REFERENCES project_reopen_operations(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT fk_reopen_folder_scope FOREIGN KEY(project_id,project_folder_id)
        REFERENCES project_folders(project_id,id) ON DELETE RESTRICT,
    CONSTRAINT ck_reopen_folder_dates CHECK(new_end_date >= new_start_date)
);

CREATE TABLE project_member_requests (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_member_id UUID NOT NULL REFERENCES project_members(id) ON DELETE RESTRICT,
    request_type VARCHAR(20) NOT NULL CHECK (request_type IN ('LEAVE','REJOIN')),
    reason TEXT NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING','APPROVED','REJECTED','WITHDRAWN')),
    reviewed_by UUID REFERENCES users(id) ON DELETE RESTRICT,
    review_note TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    reviewed_at TIMESTAMPTZ,
    withdrawn_at TIMESTAMPTZ,
    CONSTRAINT ck_member_request_terminal_fields CHECK (
        (status='PENDING' AND reviewed_at IS NULL AND withdrawn_at IS NULL) OR
        (status IN ('APPROVED','REJECTED') AND reviewed_at IS NOT NULL AND withdrawn_at IS NULL) OR
        (status='WITHDRAWN' AND withdrawn_at IS NOT NULL)
    )
);
CREATE UNIQUE INDEX uq_pending_member_request_type
    ON project_member_requests(project_member_id,request_type) WHERE status='PENDING';
CREATE INDEX ix_member_requests_member_status ON project_member_requests(project_member_id,status);

CREATE TABLE audit_logs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id UUID REFERENCES users(id) ON DELETE RESTRICT,
    project_id UUID REFERENCES projects(id) ON DELETE RESTRICT,
    entity_type VARCHAR(60) NOT NULL,
    entity_id UUID NOT NULL,
    action VARCHAR(80) NOT NULL,
    old_values JSONB,
    new_values JSONB,
    reason TEXT,
    ip_address INET,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_project_time ON audit_logs(project_id,created_at DESC);
CREATE INDEX ix_audit_entity_time ON audit_logs(entity_type,entity_id,created_at DESC);
CREATE INDEX ix_audit_actor_time ON audit_logs(actor_user_id,created_at DESC);

-- Seed minimum system roles. Permission catalog and mappings are seeded
-- alongside the application's permission matrix.
INSERT INTO system_roles(code,name,description) VALUES
 ('ADMIN','Administrator','Organization-wide administration'),
 ('COORDINATOR','Coordinator','Project coordination and management'),
 ('PROJECT_MEMBER','Project Member','Project participation and assigned work')
ON CONFLICT (code) DO NOTHING;

COMMIT;

-- IMPORTANT IMPLEMENTATION VALIDATIONS (not expressible as simple CHECKs):
-- 1. Published template immutability and project use of a PUBLISHED version.
-- 2. Same template-version scope for template role requirements/dependencies.
-- 3. Same-project scope for project role assignment vs project's template version.
-- 4. A project_folder parent chain and all template/project dependency graphs are acyclic.
-- 5. Only TEMPLATE-origin folders receive schedules; MEMBER_CREATED folders do not.
-- 6. Only official template LEAF folders receive editable folder_progress.
-- 7. Every official template folder has >=1 active direct assignee and exactly one Key Person at activation.
-- 8. Key Person is an active direct assignee and active project member.
-- 9. Only exact folder Key Person can update official leaf progress.
-- 10. A member may create folders/upload/edit only when assignment inheritance, schedule,
--     project status, user status and membership status all permit the action.
-- 11. Parent schedule bounds contain child schedules; FS successors start after all predecessors
--     finish plus lag; project end date is max official folder end date.
-- 12. Progress aggregation uses official leaf folders and baseline_duration_days captured at activation.
-- 13. Project creation, activation, progress updates, schedule changes, hold/resume, reopening,
--     document-version creation and notification event creation are transactionally consistent.
-- 14. Upload total bytes and per-file size limits must be validated before storage writes;
--     each item outcome is committed independently to support partial success.
-- 15. Protect append-only history tables from UPDATE/DELETE through DB privileges or triggers.
-- 16. Soft-deleted document bytes are retained for 90 days from deleted_at (D-043),
--     then removed by an idempotent cleanup job only when no live version references the object.
--     Keep document/version metadata and audit/uploader history; document_versions.storage_deleted_at
--     records physical byte cleanup. Admin-only document restore is permitted within the same
--     90-day window only when the parent folder/project remain valid and required bytes remain;
--     require a mandatory reason and immutable audit record (D-046). Folder restore is excluded
--     from Release 1. Quarantine evidence has a separate retention policy.
