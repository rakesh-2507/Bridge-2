import { apiBaseUrl } from "../../../api";

const API_PREFIX = "/api/v1";

async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") return body.detail;
    if (body?.detail) return JSON.stringify(body.detail);
  } catch {
    // Use a status fallback for non-JSON errors.
  }
  return `Request failed (${response.status})`;
}

async function request<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(await readError(response));
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export type TemplateVersionSummary = {
  id: string;
  version_number: number;
  status: "DRAFT" | "PUBLISHED" | "ARCHIVED" | string;
  published_at?: string | null;
};

export type ProjectTemplate = {
  id: string;
  name: string;
  description: string | null;
  is_active: boolean;
  versions: TemplateVersionSummary[];
};

export type TemplateFolder = {
  id: string;
  parent_folder_id: string | null;
  name: string;
  description: string | null;
  sort_order: number;
  schedule: { duration_days: number } | null;
  required_roles: Array<{ work_role_id: string; is_required: boolean }>;
};

export type TemplateWorkRole = {
  id: string;
  name: string;
  description: string | null;
};

export type TemplateDependency = {
  predecessor_folder_id: string;
  successor_folder_id: string;
  dependency_type: string;
  lag_days: number;
};

export type TemplateVersionDetail = {
  id: string;
  template_id: string;
  version_number: number;
  status: string;
  published_at: string | null;
  folders: TemplateFolder[];
  work_roles: TemplateWorkRole[];
  dependencies: TemplateDependency[];
};

export function getTemplates(token: string): Promise<ProjectTemplate[]> {
  return request(token, "/templates");
}

export function createTemplate(token: string, payload: { name: string; description: string | null }): Promise<ProjectTemplate> {
  return request(token, "/templates", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function createTemplateVersion(token: string, templateId: string): Promise<TemplateVersionSummary> {
  return request(token, `/templates/${templateId}/versions`, { method: "POST" });
}

export function getTemplateVersion(token: string, templateId: string, versionId: string): Promise<TemplateVersionDetail> {
  return request(token, `/templates/${templateId}/versions/${versionId}`);
}

export function createTemplateFolder(
  token: string,
  templateId: string,
  versionId: string,
  payload: { name: string; description: string | null; parent_folder_id: string | null; sort_order: number },
): Promise<TemplateFolder> {
  return request(token, `/templates/${templateId}/versions/${versionId}/folders`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
}

export function createTemplateWorkRole(
  token: string,
  templateId: string,
  versionId: string,
  payload: { name: string; description: string | null },
): Promise<TemplateWorkRole> {
  return request(token, `/templates/${templateId}/versions/${versionId}/work-roles`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
}

export function saveTemplateFolderSchedule(
  token: string,
  templateId: string,
  versionId: string,
  folderId: string,
  durationDays: number,
): Promise<{ id: string; template_folder_id: string; duration_days: number }> {
  return request(token, `/templates/${templateId}/versions/${versionId}/folders/${folderId}/schedule`, {
    method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ duration_days: durationDays }),
  });
}

export function addTemplateRoleRequirement(
  token: string,
  templateId: string,
  versionId: string,
  folderId: string,
  workRoleId: string,
  isRequired: boolean,
): Promise<{ id: string; template_folder_id: string; template_work_role_id: string; is_required: boolean }> {
  return request(token, `/templates/${templateId}/versions/${versionId}/folders/${folderId}/role-requirements`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ template_work_role_id: workRoleId, is_required: isRequired }),
  });
}

export function addTemplateDependency(
  token: string,
  templateId: string,
  versionId: string,
  payload: { predecessor_folder_id: string; successor_folder_id: string; dependency_type: "FS"; lag_days: number },
): Promise<TemplateDependency> {
  return request(token, `/templates/${templateId}/versions/${versionId}/dependencies`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload),
  });
}

export function publishTemplateVersion(token: string, templateId: string, versionId: string): Promise<TemplateVersionSummary> {
  return request(token, `/templates/${templateId}/versions/${versionId}/publish`, { method: "POST" });
}

export function archiveTemplateVersion(token: string, templateId: string, versionId: string): Promise<TemplateVersionSummary> {
  return request(token, `/templates/${templateId}/versions/${versionId}/archive`, { method: "POST" });
}

export function setTemplateActive(token: string, templateId: string, active: boolean): Promise<ProjectTemplate> {
  return request(token, `/templates/${templateId}/status?active=${active}`, { method: "PATCH" });
}


export function deleteTemplate(token: string, templateId: string): Promise<void> {
  return request(token, `/templates/${templateId}`, { method: "DELETE" });
}
