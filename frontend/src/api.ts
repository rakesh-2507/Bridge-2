export type User = {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  system_roles: string[];
  permissions: string[];
};

export type Session = {
  access_token: string;
  expires_in: number;
  user: User;
};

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

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const API_PREFIX = "/api/v1";

async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    const detail = body?.detail;
    if (typeof detail === "string") return detail;
    if (detail) return JSON.stringify(detail);
  } catch {
    // Keep a useful fallback for non-JSON responses.
  }
  return `Request failed (${response.status})`;
}

export async function login(email: string, password: string): Promise<Session> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/auth/login`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<Session>;
}

export async function refreshSession(): Promise<Session> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/auth/refresh`, {
    method: "POST",
    credentials: "include",
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<Session>;
}

export async function logout(token: string): Promise<void> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/auth/logout`, {
    method: "POST",
    credentials: "include",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok && response.status !== 401) throw new Error(await readError(response));
}

export async function getProjects(token: string): Promise<Project[]> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/projects`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<Project[]>;
}

export function apiBaseUrl(): string {
  return API_BASE;
}


export type NotificationItem = {
  id: string;
  event_type: string;
  title: string;
  message: string;
  project_id: string | null;
  is_read: boolean;
  created_at: string;
};

export async function getNotifications(token: string): Promise<{ items: NotificationItem[]; total: number }> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/notifications?limit=8&offset=0`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<{ items: NotificationItem[]; total: number }>;
}

export async function getUnreadNotificationCount(token: string): Promise<number> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/notifications/unread-count`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  const data = await response.json() as { unread_count: number };
  return data.unread_count;
}

export async function markNotificationRead(token: string, notificationId: string): Promise<void> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/notifications/${notificationId}/read`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
}

export async function markAllNotificationsRead(token: string): Promise<void> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/notifications/mark-all-read`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
}


export type DashboardProject = {
  id: string;
  project_code: string;
  name: string;
  description: string | null;
  start_date: string;
  calculated_end_date: string | null;
  status: string;
  coordinator_user_id: string | null;
  progress_percentage: number | null;
  roles: string[];
};

export type DashboardWorkItem = {
  project_id: string;
  project_name: string;
  folder_id: string;
  folder_name: string;
  progress_percentage: number;
  planned_start_date: string;
  planned_end_date: string;
  is_key_person: boolean;
  schedule_state: string;
};

export type DashboardSummary = {
  user_id: string;
  is_admin: boolean;
  project_count: number;
  project_status_counts: Record<string, number>;
  projects: DashboardProject[];
  assigned_work: DashboardWorkItem[];
  overdue_work: DashboardWorkItem[];
  upcoming_work: DashboardWorkItem[];
  pending_membership_requests: Array<{
    id: string; project_id: string; project_name: string; user_id: string;
    request_type: string; reason: string; created_at: string;
  }>;
  pending_delay_requests: Array<{
    id: string; project_id: string; project_name: string; folder_id: string;
    folder_name: string; explanation: string; submitted_at: string;
  }>;
  counts: {
    assigned_folders: number; overdue_folders: number; upcoming_deadlines: number;
    pending_membership_requests: number; pending_delay_requests: number;
  };
};

export async function getDashboardSummary(token: string): Promise<DashboardSummary> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/dashboard/summary`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<DashboardSummary>;
}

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

export async function getProjectFolders(token: string, projectId: string): Promise<ProjectFolder[]> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/projects/${projectId}/folders`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<ProjectFolder[]>;
}

export async function getProjectDocuments(token: string, projectId: string): Promise<ProjectDocument[]> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/projects/${projectId}/documents`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<ProjectDocument[]>;
}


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

async function projectRequest<T>(token: string, projectId: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/projects/${projectId}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<T>;
}

export function getProjectMembers(token: string, projectId: string): Promise<ProjectMember[]> {
  return projectRequest(token, projectId, "/members");
}

export function addProjectMember(token: string, projectId: string, userId: string): Promise<ProjectMember> {
  return projectRequest(token, projectId, "/members", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ user_id: userId }),
  });
}

export function getMembershipRequests(token: string, projectId: string): Promise<MembershipRequest[]> {
  return projectRequest(token, projectId, "/membership-requests?request_status=PENDING");
}


export function addFolderAssignment(token: string, projectId: string, folderId: string, projectMemberId: string): Promise<FolderAssignment> {
  return projectRequest(token, projectId, `/folders/${folderId}/assignments`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_member_id: projectMemberId }),
  });
}

export function setFolderKeyPerson(token: string, projectId: string, folderId: string, projectMemberId: string): Promise<FolderAssignment> {
  return projectRequest(token, projectId, `/folders/${folderId}/key-person`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_member_id: projectMemberId }),
  });
}

export function revokeFolderAssignment(
  token: string,
  projectId: string,
  folderId: string,
  assignmentId: string,
  replacementKeyPersonMemberId?: string,
): Promise<FolderAssignment> {
  return projectRequest(token, projectId, `/folders/${folderId}/assignments/${assignmentId}/revoke`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      replacement_key_person_member_id: replacementKeyPersonMemberId ?? null,
    }),
  });
}

export type FolderAssignment = {
  id: string;
  project_id: string;
  project_folder_id: string;
  project_member_id: string;
  is_key_person: boolean;
  status: string;
};

export function decideMembershipRequest(
  token: string,
  projectId: string,
  requestId: string,
  decision: "APPROVE" | "REJECT",
  reviewNote?: string,
  keyPersonReplacements?: Record<string, string>,
): Promise<MembershipRequest> {
  return projectRequest(token, projectId, `/membership-requests/${requestId}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      decision,
      ...(reviewNote ? { review_note: reviewNote } : {}),
      ...(keyPersonReplacements ? { key_person_replacements: keyPersonReplacements } : {}),
    }),
  });
}
