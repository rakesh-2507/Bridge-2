import { apiBaseUrl } from "../../../api";

const API_PREFIX = "/api/v1";

async function readError(response: Response): Promise<string> {
  try {
    const body = await response.json();
    if (typeof body?.detail === "string") return body.detail;
    if (body?.detail) return JSON.stringify(body.detail);
  } catch {
    // Use the status fallback for non-JSON errors.
  }
  return `Request failed (${response.status})`;
}

async function adminRequest<T>(token: string, path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/admin${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(await readError(response));
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export type AdminUser = {
  id: string;
  full_name: string;
  email: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  system_roles: string[];
};

export type AdminUserList = {
  items: AdminUser[];
  total: number;
  page: number;
  page_size: number;
};

export type SystemRole = {
  code: string;
  name: string;
  description: string | null;
  permissions: string[];
};

export function getAdminUsers(
  token: string,
  options: { query?: string; isActive?: boolean; page?: number; pageSize?: number } = {},
): Promise<AdminUserList> {
  const params = new URLSearchParams({
    page: String(options.page ?? 1),
    page_size: String(options.pageSize ?? 100),
  });
  if (options.query?.trim()) params.set("q", options.query.trim());
  if (options.isActive !== undefined) params.set("is_active", String(options.isActive));
  return adminRequest(token, `/users?${params.toString()}`);
}

export function getSystemRoles(token: string): Promise<SystemRole[]> {
  return adminRequest(token, "/system-roles");
}

export function createAdminUser(
  token: string,
  payload: { full_name: string; email: string; password: string },
): Promise<AdminUser> {
  return adminRequest(token, "/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateAdminUserRoles(
  token: string,
  userId: string,
  systemRoles: string[],
): Promise<AdminUser> {
  return adminRequest(token, `/users/${userId}/system-roles`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ system_roles: systemRoles }),
  });
}

export function updateAdminUser(
  token: string,
  userId: string,
  payload: { full_name: string; email: string },
): Promise<AdminUser> {
  return adminRequest(token, `/users/${userId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deactivateAdminUser(token: string, userId: string, reason: string): Promise<{ user: AdminUser; action: string }> {
  return adminRequest(token, `/users/${userId}/deactivate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason, coordinator_replacements: {}, key_person_replacements: {} }),
  });
}

export function reactivateAdminUser(token: string, userId: string, reason: string): Promise<{ user: AdminUser; action: string }> {
  return adminRequest(token, `/users/${userId}/reactivate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ reason }),
  });
}
