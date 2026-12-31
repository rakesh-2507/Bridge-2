import { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { getDashboardSummary, getNotifications, getUnreadNotificationCount, markNotificationRead, markAllNotificationsRead, login, logout, refreshSession, type DashboardSummary, type NotificationItem, type User } from "./api";
import { getProjects } from "./features/projects/api/projectApi";
import type { Project } from "./features/projects/types";
import PageContext from "./shared/components/PageContext";
import ProjectsPage from "./features/projects/pages/ProjectsPage";
import ProjectViewPage from "./features/projects/pages/ProjectViewPage";
import ProjectCreatePage from "./features/projects/pages/ProjectCreatePage";
import OverviewPage from "./features/dashboard/pages/OverviewPage";
import LoginPage from "./features/auth/pages/LoginPage";

const navigation = [
  { label: "Overview", path: "/", icon: "⌂" },
  { label: "Projects", path: "/projects", icon: "▦" },
  { label: "Templates", path: "/templates", icon: "▤" },
  { label: "Team", path: "/team", icon: "♙" },
  { label: "Reports", path: "/reports", icon: "▥" },
];

function PlaceholderPage({ title }: { title: string }) {
  return <section className="page"><PageContext title={title} /><div className="eyebrow">BRIDGE WORKSPACE</div><h1>{title}</h1><p className="muted">This module will be connected to its API in the next frontend delivery phase.</p><div className="empty-state"><div className="empty-icon">✦</div><h2>{title} workspace</h2><p>We’re building this module next.</p></div></section>;
}

export default function App() {
  const navigate = useNavigate();
  const [token, setToken] = useState("");
  const [user, setUser] = useState<User | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [dashboardLoading, setDashboardLoading] = useState(true);
  const [dashboardError, setDashboardError] = useState("");
  const [loading, setLoading] = useState(true);
  const [projectsError, setProjectsError] = useState("");
  const [booting, setBooting] = useState(true);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [notificationsError, setNotificationsError] = useState("");
  const acceptSession = useCallback((session: { access_token: string; user: User }) => {
    setToken(session.access_token);
    setUser(session.user);
  }, []);

  const loadDashboard = useCallback(async (accessToken: string) => {
    setDashboardLoading(true);
    setDashboardError("");
    try {
      setDashboard(await getDashboardSummary(accessToken));
    } catch (reason) {
      setDashboardError(reason instanceof Error ? reason.message : "Could not load dashboard");
    } finally {
      setDashboardLoading(false);
    }
  }, []);

  const loadWorkspace = useCallback(async (accessToken: string) => {
    setLoading(true);
    setProjectsError("");
    try {
      setProjects(await getProjects(accessToken));
    } catch (reason) {
      setProjectsError(reason instanceof Error ? reason.message : "Could not load projects");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    refreshSession().then(session => {
      if (!active) return;
      acceptSession(session);
    }).catch(() => {
      if (active) setBooting(false);
    });
    return () => { active = false; };
  }, [acceptSession]);

  const loadNotifications = useCallback(async (accessToken: string) => {
    try {
      const [result, unread] = await Promise.all([
        getNotifications(accessToken),
        getUnreadNotificationCount(accessToken),
      ]);
      setNotifications(result.items);
      setUnreadCount(unread);
      setNotificationsError("");
    } catch (reason) {
      setNotificationsError(reason instanceof Error ? reason.message : "Could not load notifications");
    }
  }, []);

  useEffect(() => {
    if (!token) return;
    setBooting(false);
    void loadWorkspace(token);
    void loadDashboard(token);
    void loadNotifications(token);
  }, [token, loadWorkspace, loadDashboard, loadNotifications]);

  async function handleLogin(email: string, password: string) {
    const session = await login(email, password);
    acceptSession(session);
  }

  async function handleNotificationClick(item: NotificationItem) {
    if (!item.is_read) {
      try {
        await markNotificationRead(token, item.id);
        setNotifications(current => current.map(notification => notification.id === item.id ? { ...notification, is_read: true } : notification));
        setUnreadCount(count => Math.max(0, count - 1));
      } catch (reason) {
        setNotificationsError(reason instanceof Error ? reason.message : "Could not update notification");
      }
    }
  }

  async function handleMarkAllRead() {
    try {
      await markAllNotificationsRead(token);
      setNotifications(current => current.map(item => ({ ...item, is_read: true })));
      setUnreadCount(0);
    } catch (reason) {
      setNotificationsError(reason instanceof Error ? reason.message : "Could not update notifications");
    }
  }

  async function handleLogout() {
    if (token) {
      try { await logout(token); } catch { /* Local sign-out still clears the workspace. */ }
    }
    setToken("");
    setUser(null);
    setProjects([]);
    setDashboard(null);
    setDashboardLoading(true);
    setNotifications([]);
    setUnreadCount(0);
    setNotificationsOpen(false);
  }

  if (booting) return <div className="boot-screen"><div className="brand-mark">B</div><span>Loading Bridge workspace…</span></div>;
  if (!user || !token) return <LoginPage onLogin={handleLogin} />;

  return (
    <div className="app-shell">
      <header className="topbar"><div className="topbar-left"><div className="brand topbar-brand" title="Bridge 2.0"><div className="brand-mark">B</div></div></div><div className="topbar-right"><div className="notification-wrap"><button className={"notification-button" + (notificationsOpen ? " is-open" : "")} onClick={() => { const next = !notificationsOpen; setNotificationsOpen(next); if (next) void loadNotifications(token); }} title="Notifications" aria-label={`Notifications, ${unreadCount} unread`} aria-expanded={notificationsOpen}><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" /></svg>{unreadCount > 0 && <span className="notification-count">{unreadCount > 99 ? "99+" : unreadCount}</span>}</button>{notificationsOpen && <div className="notification-panel"><div className="notification-panel-head"><strong>Notifications</strong>{unreadCount > 0 && <button onClick={() => void handleMarkAllRead()}>Mark all read</button>}</div>{notificationsError && <p className="notification-error">{notificationsError}</p>}{notifications.length ? <div className="notification-list">{notifications.map(item => <button key={item.id} className={"notification-item" + (item.is_read ? "" : " unread")} onClick={() => void handleNotificationClick(item)}><span className="notification-item-title">{item.title}</span><span className="notification-item-message">{item.message}</span><time>{new Date(item.created_at).toLocaleString()}</time></button>)}</div> : !notificationsError && <div className="notification-empty">You’re all caught up.</div>}</div>}</div><span className="status-dot" /> <span>Connected</span><span className="topbar-divider" /><span className="topbar-email">{user.email}</span></div></header>
      <div className="workspace-body">
        <aside className="sidebar" aria-label="Main navigation">
          <nav aria-label="Workspace">{navigation.map(item => <NavLink key={item.path} to={item.path} end={item.path === "/"} title={item.label} aria-label={item.label} className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}><span className="nav-icon" aria-hidden="true">{item.icon}</span><span className="nav-text">{item.label}</span></NavLink>)}</nav>
          <div className="sidebar-bottom"><div className="avatar" title={user.full_name} aria-label={user.full_name}>{user.full_name.slice(0, 1).toUpperCase()}</div><button className="logout-button" onClick={handleLogout} title="Sign out" aria-label="Sign out">↪</button></div>
        </aside>
        <main className="main-area">
        <Routes>
          <Route path="/" element={<OverviewPage user={user} summary={dashboard} loading={dashboardLoading} error={dashboardError} onRetry={() => void loadDashboard(token)} />} />
          <Route path="/projects" element={<ProjectsPage projects={projects} loading={loading} error={projectsError} onRetry={() => void loadWorkspace(token)} isAdmin={user.system_roles.includes("ADMIN")} onCreate={() => navigate("/projects/create")} />} />
          <Route path="/projects/create" element={user.system_roles.includes("ADMIN") ? <ProjectCreatePage token={token} onCreated={async () => { await loadWorkspace(token); }} /> : <PlaceholderPage title="Access restricted" />} />
          <Route path="/projects/:projectId" element={<ProjectViewPage token={token} projects={projects} projectsLoading={loading} user={user} onProjectUpdated={async () => { await loadWorkspace(token); }} />} />
          <Route path="/templates" element={<PlaceholderPage title="Templates" />} />
          <Route path="/team" element={<PlaceholderPage title="Team" />} />
          <Route path="/reports" element={<PlaceholderPage title="Reports" />} />
          <Route path="*" element={<PlaceholderPage title="Page not found" />} />
        </Routes>
        </main>
      </div>
    </div>
  );
}
