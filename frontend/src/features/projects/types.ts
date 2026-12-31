export type Project = {
  id: string;
  project_code: string;
  name: string;
  description: string | null;
  template_version_id: string;
  start_date: string;
  calculated_end_date: string | null;
  status: "DRAFT" | "ACTIVE" | "ON_HOLD" | "COMPLETED" | "CANCELLED" | string;
  coordinator_user_id: string | null;
  progress_percentage: number | null;
};

export type ProjectFolder = {
  id: string;
  project_id: string;
  parent_folder_id: string | null;
  name: string;
  folder_source: string;
  schedule: {
    planned_start_date: string;
    planned_end_date: string;
    duration_days: number;
    progress_percentage: number;
    schedule_state: string;
  } | null;
  assignments: Array<{ id: string; project_member_id: string; is_key_person: boolean }>;
};

export type ProjectDocument = {
  id: string;
  project_id: string;
  folder_id: string;
  display_name: string;
  original_filename: string;
  created_at: string;
  updated_at: string;
  versions: Array<{
    id: string;
    version_number: number;
    original_filename: string;
    size_bytes: number;
    detected_mime_type: string | null;
    scan_status: string;
    is_current: boolean;
    bytes_available: boolean;
    created_at: string;
  }>;
};

export type ProjectMember = {
  id: string;
  project_id: string;
  user_id: string;
  status: string;
  removal_reason: string | null;
};

export type MembershipRequest = {
  id: string;
  project_id: string;
  project_member_id: string;
  user_id: string;
  request_type: string;
  reason: string;
  status: string;
  reviewed_by: string | null;
  review_note: string | null;
  created_at: string;
  reviewed_at: string | null;
  withdrawn_at: string | null;
};

export type FolderAssignment = {
  id: string;
  project_id: string;
  project_folder_id: string;
  project_member_id: string;
  is_key_person: boolean;
  status: string;
};


export type FolderAssignmentHistoryItem = {
  id: string;
  project_id: string;
  project_folder_id: string;
  project_member_id: string;
  member_user_id: string;
  member_name: string;
  assigned_by: string | null;
  assigned_at: string;
  ended_at: string | null;
  status: "ACTIVE" | "REVOKED" | string;
  is_key_person: boolean;
};


export type ProjectTemplateOption = {
  id: string;
  name: string;
  is_active: boolean;
  versions: Array<{ id: string; version_number: number; status: string }>;
};

export type CoordinatorOption = {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  system_roles: string[];
};
