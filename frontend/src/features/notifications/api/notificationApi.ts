import { apiBaseUrl } from "../../../api";
import type { NotificationItem } from "../types";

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

export async function getNotifications(token: string): Promise<{ items: NotificationItem[]; total: number }> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/notifications?limit=8&offset=0`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  return response.json() as Promise<{ items: NotificationItem[]; total: number }>;
}

export async function getUnreadNotificationCount(token: string): Promise<number> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/notifications/unread-count`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
  const data = await response.json() as { unread_count: number };
  return data.unread_count;
}

export async function markNotificationRead(token: string, notificationId: string): Promise<void> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/notifications/${notificationId}/read`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
}

export async function markAllNotificationsRead(token: string): Promise<void> {
  const response = await fetch(`${apiBaseUrl()}${API_PREFIX}/notifications/mark-all-read`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) throw new Error(await readError(response));
}
