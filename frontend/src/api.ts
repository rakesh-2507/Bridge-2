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
