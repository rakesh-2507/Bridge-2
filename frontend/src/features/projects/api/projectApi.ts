import { apiBaseUrl } from "../../../api";
import type { Project, ProjectFolder, ProjectDocument, ProjectMember, MembershipRequest, FolderAssignment } from "../types";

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
