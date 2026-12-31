import type { Session } from "../../../api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "http://localhost:8000").replace(/\/$/, "");
const API_PREFIX = "/api/v1";

let refreshRequest: Promise<Session> | null = null;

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

export function apiBaseUrl(): string {
  return API_BASE;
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

export function refreshSession(): Promise<Session> {
  if (refreshRequest) return refreshRequest;

  const request = (async () => {
    const response = await fetch(`${API_BASE}${API_PREFIX}/auth/refresh`, {
      method: "POST",
      credentials: "include",
    });
    if (!response.ok) throw new Error(await readError(response));
    return response.json() as Promise<Session>;
  })();

  refreshRequest = request;
  void request.then(
    () => { if (refreshRequest === request) refreshRequest = null; },
    () => { if (refreshRequest === request) refreshRequest = null; },
  );
  return request;
}

export async function logout(token: string): Promise<void> {
  const response = await fetch(`${API_BASE}${API_PREFIX}/auth/logout`, {
    method: "POST",
    credentials: "include",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok && response.status !== 401) throw new Error(await readError(response));
}
