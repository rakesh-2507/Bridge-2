import { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes, useNavigate } from "react-router-dom";
import { getDashboardSummary, type DashboardSummary } from "./api";
import NotificationCenter from "./features/notifications/components/NotificationCenter";
import { useAuth } from "./features/auth/AuthProvider";
import { getProjects } from "./features/projects/api/projectApi";
import type { Project } from "./features/projects/types";
import PageContext from "./shared/components/PageContext";
import ProjectsPage from "./features/projects/pages/ProjectsPage";
import ProjectViewPage from "./features/projects/pages/ProjectViewPage";
import ProjectCreatePage from "./features/projects/pages/ProjectCreatePage";
import OverviewPage from "./features/dashboard/pages/OverviewPage";
import LoginPage from "./features/auth/pages/LoginPage";
import UsersPage from "./features/users/pages/UsersPage";
import TemplateLibraryPage from "./features/templates/pages/TemplateLibraryPage";
import TemplateCreatePage from "./features/templates/pages/TemplateCreatePage";
import TemplateViewPage from "./features/templates/pages/TemplateViewPage";
import TemplateCreatePage from "./features/templates/pages/TemplateCreatePage";
import TemplateViewPage from "./features/templates/pages/TemplateViewPage";

const navigation = [
  { label: "Overview", path: "/", icon: "⌂" },
  { label: "Projects", path: "/projects", icon: "▦" },
  { label: "Templates", path: "/templates", icon: "▤", adminOnly: true },
  { label: "Team", path: "/team", icon: "♙", adminOnly: true },
  { label: "Reports", path: "/reports", icon: "▥" },
];

function PlaceholderPage({ title }: { title: string }) {
  return <section className="page"><PageContext title={title} /><div className="eyebrow">BRIDGE WORKSPACE</div><h1>{title}</h1><p className="muted">This module will be connected to its API in the next frontend delivery phase.</p><div className="empty-state"><div className="empty-icon">✦</div><h2>{title} workspace</h2><p>We’re building this module next.</p></div></section>;
}

export default function App() {
  const navigate = useNavigate();
  const { token, user, status: authStatus, login, logout } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [dashboard, setDashboard] = useState<DashboardSummary | null>(null);
  const [dashboardLoading, setDashboardLoading] = useState(true);
  const [dashboardError, setDashboardError] = useState("");
  const [loading, setLoading] = useState(true);
  const [projectsError, setProjectsError] = useState("");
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
    if (!token) return;
    void loadWorkspace(token);
    void loadDashboard(token);
  }, [token, loadWorkspace, loadDashboard]);

  if (authStatus === "loading") return <div className="boot-screen"><div className="brand-mark">B</div><span>Loading Bridge workspace…</span></div>;
  if (!user || !token) return <LoginPage onLogin={login} />;

  return (
    <div className="app-shell">
      <header className="topbar"><div className="topbar-left"><div className="brand topbar-brand" title="Bridge 2.0"><div className="brand-mark">B</div></div></div><div className="topbar-right"><NotificationCenter token={token} /><span className="status-dot" /> <span>Connected</span><span className="topbar-divider" /><span className="topbar-email">{user.email}</span></div></header>
      <div className="workspace-body">
        <aside className="sidebar" aria-label="Main navigation">
          <nav aria-label="Workspace">{navigation.filter(item => !("adminOnly" in item) || !item.adminOnly || user.system_roles.includes("ADMIN")).map(item => <NavLink key={item.path} to={item.path} end={item.path === "/"} title={item.label} aria-label={item.label} className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}><span className="nav-icon" aria-hidden="true">{item.icon}</span><span className="nav-text">{item.label}</span></NavLink>)}</nav>
          <div className="sidebar-bottom"><div className="avatar" title={user.full_name} aria-label={user.full_name}>{user.full_name.slice(0, 1).toUpperCase()}</div><button className="logout-button" onClick={() => { void logout(); setProjects([]); setDashboard(null); setDashboardLoading(true); }} title="Sign out" aria-label="Sign out">↪</button></div>
        </aside>
        <main className="main-area">
        <Routes>
          <Route path="/" element={<OverviewPage user={user} summary={dashboard} loading={dashboardLoading} error={dashboardError} onRetry={() => void loadDashboard(token)} />} />
          <Route path="/projects" element={<ProjectsPage projects={projects} loading={loading} error={projectsError} onRetry={() => void loadWorkspace(token)} isAdmin={user.system_roles.includes("ADMIN")} onCreate={() => navigate("/projects/create")} />} />
          <Route path="/projects/create" element={user.system_roles.includes("ADMIN") ? <ProjectCreatePage token={token} onCreated={async () => { await loadWorkspace(token); }} /> : <PlaceholderPage title="Access restricted" />} />
          <Route path="/projects/:projectId" element={<ProjectViewPage token={token} projects={projects} projectsLoading={loading} user={user} onProjectUpdated={async () => { await loadWorkspace(token); }} />} />
          <Route path="/templates" element={user.system_roles.includes("ADMIN") ? <TemplateLibraryPage token={token} /> : <PlaceholderPage title="Access restricted" />} />
          <Route path="/templates/create" element={user.system_roles.includes("ADMIN") ? <TemplateCreatePage token={token} /> : <PlaceholderPage title="Access restricted" />} />
          <Route path="/templates/:templateId" element={user.system_roles.includes("ADMIN") ? <TemplateViewPage token={token} /> : <PlaceholderPage title="Access restricted" />} />
          <Route path="/team" element={user.system_roles.includes("ADMIN") ? <UsersPage token={token} /> : <PlaceholderPage title="Access restricted" />} />
          <Route path="/reports" element={<PlaceholderPage title="Reports" />} />
          <Route path="*" element={<PlaceholderPage title="Page not found" />} />
        </Routes>
        </main>
      </div>
    </div>
  );
}
