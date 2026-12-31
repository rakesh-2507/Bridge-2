import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import type { Session, User } from "../../api";
import { login as loginRequest, logout as logoutRequest, refreshSession } from "./api/authApi";

type AuthStatus = "loading" | "authenticated" | "unauthenticated";

type AuthContextValue = {
  token: string;
  user: User | null;
  status: AuthStatus;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");

  useEffect(() => {
    let active = true;
    refreshSession()
      .then(restored => {
        if (!active) return;
        setSession(restored);
        setStatus("authenticated");
      })
      .catch(() => {
        if (!active) return;
        setSession(null);
        setStatus("unauthenticated");
      });

    return () => { active = false; };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const nextSession = await loginRequest(email, password);
    setSession(nextSession);
    setStatus("authenticated");
  }, []);

  const logout = useCallback(async () => {
    const currentToken = session?.access_token;
    if (currentToken) {
      try {
        await logoutRequest(currentToken);
      } catch {
        // Local sign-out still clears the workspace if the API is unavailable.
      }
    }
    setSession(null);
    setStatus("unauthenticated");
  }, [session?.access_token]);

  const value = useMemo<AuthContextValue>(() => ({
    token: session?.access_token ?? "",
    user: session?.user ?? null,
    status,
    login,
    logout,
  }), [session, status, login, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within an AuthProvider");
  return context;
}
