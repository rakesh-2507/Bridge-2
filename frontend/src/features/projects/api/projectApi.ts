import { apiBaseUrl } from "../../../api";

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

export async function getProjects(token: string): Promise<Project[]> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/projects`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<Project[]>;
}

async function projectRequest<T>(token: string, projectId: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/projects/${projectId}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<T>;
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
