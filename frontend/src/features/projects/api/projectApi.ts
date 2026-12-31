import { apiBaseUrl } from "../../../api";
import type { Project, ProjectFolder, ProjectDocument, ProjectMember, MembershipRequest, FolderAssignment, FolderAssignmentHistoryItem } from "../types";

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

async function projectRequest<T>(token: string, projectId: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/projects/${projectId}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<T>;
}

export async function getProjects(token: string): Promise<Project[]> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/projects`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<Project[]>;
}

export async function deleteDraftProject(token: string, projectId: string): Promise<void> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/projects/${projectId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
}

export function getProjectFolders(token: string, projectId: string): Promise<ProjectFolder[]> {
  return projectRequest(token, projectId, "/folders");
}

export type ProjectScheduleFolder = {
  project_folder_id: string;
  name: string;
  parent_folder_id: string | null;
  duration_days: number;
  planned_start_date: string;
  planned_end_date: string | null;
  is_scheduled: boolean;
};

export type ProjectScheduleDependency = {
  predecessor_folder_id: string;
  successor_folder_id: string;
  dependency_type: "FS";
  lag_days: number;
};

export type ProjectScheduleData = {
  project_start_date: string;
  calculated_end_date: string | null;
  folders: ProjectScheduleFolder[];
  dependencies: ProjectScheduleDependency[];
};

export function getProjectSchedule(token: string, projectId: string): Promise<ProjectScheduleData> {
  return projectRequest(token, projectId, "/schedule");
}

export function saveProjectSchedule(
  token: string,
  projectId: string,
  payload: {
    folders: Array<{ project_folder_id: string; duration_days: number; planned_start_date: string }>;
    dependencies: ProjectScheduleDependency[];
  },
): Promise<{
  project_id: string;
  project_start_date: string;
  calculated_end_date: string;
  folders: Array<{ project_folder_id: string; duration_days: number; planned_start_date: string; planned_end_date: string }>;
  dependencies: ProjectScheduleDependency[];
}> {
  return projectRequest(token, projectId, "/schedule", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getProjectDocuments(token: string, projectId: string): Promise<ProjectDocument[]> {
  return projectRequest(token, projectId, "/documents");
}

export type ProjectUserOption = {
  id: string;
  full_name: string;
  email: string;
};

export function searchProjectMemberCandidates(
  token: string,
  projectId: string,
  query: string,
): Promise<ProjectUserOption[]> {
  return projectRequest(token, projectId, `/members/search?q=${encodeURIComponent(query)}`);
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

export function getMyProjectMembership(token: string, projectId: string): Promise<ProjectMember> {
  return projectRequest(token, projectId, "/members/me");
}

export function getMyMembershipRequests(token: string, projectId: string): Promise<MembershipRequest[]> {
  return projectRequest(token, projectId, "/members/me/membership-requests");
}

async function submitMyMembershipRequest(
  token: string,
  projectId: string,
  requestType: "LEAVE" | "REJOIN",
  reason: string,
): Promise<MembershipRequest> {
  const path = requestType === "LEAVE" ? "/members/me/leave-requests" : "/members/me/rejoin-requests";
  return projectRequest(token, projectId, path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
}

export function requestProjectLeave(token: string, projectId: string, reason: string): Promise<MembershipRequest> {
  return submitMyMembershipRequest(token, projectId, "LEAVE", reason);
}

export function requestProjectRejoin(token: string, projectId: string, reason: string): Promise<MembershipRequest> {
  return submitMyMembershipRequest(token, projectId, "REJOIN", reason);
}

export function withdrawMyMembershipRequest(
  token: string,
  projectId: string,
  requestId: string,
): Promise<MembershipRequest> {
  return projectRequest(token, projectId, `/membership-requests/${requestId}/withdraw`, { method: "POST" });
}

export function addFolderAssignment(token: string, projectId: string, folderId: string, projectMemberId: string): Promise<FolderAssignment> {
  return projectRequest(token, projectId, `/folders/${folderId}/assignments`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ project_member_id: projectMemberId }),
  });
}

export function getFolderAssignmentHistory(
  token: string,
  projectId: string,
  folderId: string,
): Promise<FolderAssignmentHistoryItem[]> {
  return projectRequest(token, projectId, `/folders/${folderId}/assignments/history`);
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
};

export function getProjectTemplates(token: string): Promise<ProjectTemplateOption[]> {
  return fetch(`${apiBaseUrl()}${API_PREFIX}/templates`, {
    headers: { Authorization: `Bearer ${token}` },
  }).then(async response => {
    if (!response.ok) throw new Error(await readError(response));
    return response.json() as Promise<ProjectTemplateOption[]>;
  });
}

export async function searchEligibleProjectMembers(token: string, query: string): Promise<ProjectUserOption[]> {
  const params = new URLSearchParams({ q: query.trim(), is_active: "true", page: "1", page_size: "100" });
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/admin/users?${params.toString()}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  const data = await response.json() as { items: ProjectUserOption[] };
  return data.items;
}

export async function getEligibleCoordinators(token: string): Promise<CoordinatorOption[]> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/admin/users?is_active=true&page=1&page_size=100`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  const data = await response.json() as { items: CoordinatorOption[] };
  return data.items.filter(user => user.is_active);
}

export async function createProject(
  token: string,
  payload: {
    project_code: string;
    name: string;
    description: string | null;
    template_version_id: string;
    start_date: string;
    coordinator_user_id: string;
    initial_member_user_ids: string[];
  },
): Promise<Project> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/projects`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<Project>;
}


export type ProjectLifecycleAuditItem = {
  id: string;
  project_id: string;
  from_status: string;
  to_status: string;
  actor_user_id: string;
  reason: string | null;
  occurred_at: string;
};

export function getProjectLifecycleHistory(token: string, projectId: string): Promise<ProjectLifecycleAuditItem[]> {
  return projectRequest(token, projectId, "/lifecycle-history");
}

export function activateProject(token: string, projectId: string): Promise<Project> {
  return projectRequest(token, projectId, "/activate", { method: "POST" });
}

export function holdProject(token: string, projectId: string): Promise<Project> {
  return projectRequest(token, projectId, "/hold", { method: "POST" });
}

export function resumeProject(token: string, projectId: string): Promise<Project> {
  return projectRequest(token, projectId, "/resume", { method: "POST" });
}

export function completeProject(token: string, projectId: string): Promise<Project> {
  return projectRequest(token, projectId, "/complete", { method: "POST" });
}


export type ProjectWorkRole = {
  id: string;
  name: string;
  description: string | null;
};

export type ProjectRoleAssignmentItem = {
  id: string;
  project_member_id: string;
  member_name: string;
  member_email: string;
  template_work_role_id: string;
  work_role_name: string;
  status: string;
  assigned_at: string;
};

export type ProjectWorkRoleData = {
  roles: ProjectWorkRole[];
  assignments: ProjectRoleAssignmentItem[];
};

export function getProjectWorkRoles(token: string, projectId: string): Promise<ProjectWorkRoleData> {
  return projectRequest(token, projectId, "/work-roles");
}

export function assignProjectWorkRole(
  token: string,
  projectId: string,
  projectMemberId: string,
  templateWorkRoleId: string,
): Promise<{ id: string; project_id: string; project_member_id: string; template_work_role_id: string; status: string }> {
  return projectRequest(token, projectId, "/role-assignments", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      project_member_id: projectMemberId,
      template_work_role_id: templateWorkRoleId,
    }),
  });
}
