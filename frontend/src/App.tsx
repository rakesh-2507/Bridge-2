import { useCallback, useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import { NavLink, Route, Routes, useLocation } from "react-router-dom";
import { apiBaseUrl, getProjects, login, logout, refreshSession, type Project, type User } from "./api";

const navigation = [
  { label: "Overview", path: "/", icon: "⌂" },
  { label: "Projects", path: "/projects", icon: "▦" },
  { label: "Templates", path: "/templates", icon: "▤" },
  { label: "Team", path: "/team", icon: "♙" },
  { label: "Reports", path: "/reports", icon: "▥" },
];

function LoginScreen({ onLogin }: { onLogin: (email: string, password: string) => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await onLogin(email, password);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to sign in");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <div className="brand login-brand"><div className="brand-mark">B</div><div><strong>bridge<span>2.0</span></strong><small>PROJECT WORKSPACE</small></div></div>
        <div className="eyebrow">WELCOME BACK</div>
        <h1>Sign in to Bridge</h1>
        <p className="muted">Manage projects, assignments and delivery from one workspace.</p>
        <form onSubmit={submit} className="login-form">
          <label htmlFor="email">Email address</label>
          <input id="email" type="email" autoComplete="username" value={email} onChange={event => setEmail(event.target.value)} placeholder="you@company.com" required />
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} placeholder="Enter your password" required />
          {error && <div className="error-banner" role="alert">{error}</div>}
          <button className="primary-button" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"} <span>→</span></button>
        </form>
        <div className="login-foot">Secure organization access · API: {apiBaseUrl()}</div>
      </section>
    </main>
  );
}

function StatusPill({ status }: { status: string }) {
  return <span className={`status-pill status-${status.toLowerCase()}`}>{status.replaceAll("_", " ")}</span>;
}

function ProjectCard({ project }: { project: Project }) {
  const progress = project.progress_percentage;
  return (
    <article className="project-card">
      <div className="project-card-top"><span className="project-code">{project.project_code}</span><StatusPill status={project.status} /></div>
      <h3>{project.name}</h3>
      <p>{project.description || "No project description has been added."}</p>
      <div className="project-meta"><span>Start date</span><strong>{new Date(`${project.start_date}T00:00:00`).toLocaleDateString()}</strong></div>
      <div className="progress-heading"><span>Overall progress</span><strong>{progress === null ? "Not available" : `${progress}%`}</strong></div>
      <div className="progress-track"><div className="progress-value" style={{ width: `${progress ?? 0}%` }} /></div>
    </article>
  );
}

function ProjectsPage({ projects, loading, error, onRetry }: { projects: Project[]; loading: boolean; error: string; onRetry: () => void }) {
  return (
    <section className="page">
      <div className="page-heading"><div><div className="eyebrow">DELIVERY WORKSPACE</div><h1>Projects</h1><p className="muted">Track project status, ownership and delivery progress.</p></div><div className="heading-count">{projects.length} projects</div></div>
      {error && <div className="error-banner">{error} <button className="text-button" onClick={onRetry}>Retry</button></div>}
      {loading ? <div className="loading-state">Loading projects…</div> : projects.length ? <div className="project-grid">{projects.map(project => <ProjectCard key={project.id} project={project} />)}</div> : !error && <div className="empty-state"><div className="empty-icon">▦</div><h2>No projects yet</h2><p>Projects you can access will appear here.</p></div>}
    </section>
  );
}

function OverviewPage({ user, projects, loading }: { user: User; projects: Project[]; loading: boolean }) {
  const active = projects.filter(project => project.status === "ACTIVE").length;
  const onHold = projects.filter(project => project.status === "ON_HOLD").length;
  const completed = projects.filter(project => project.status === "COMPLETED").length;
  const recent = projects.slice(0, 3);
  return (
    <section className="page">
      <div className="page-heading"><div><div className="eyebrow">YOUR WORKSPACE</div><h1>Good to see you, {user.full_name.split(" ")[0]}</h1><p className="muted">Here’s the current delivery snapshot across the projects you can access.</p></div><StatusPill status="CONNECTED" /></div>
      <div className="metric-grid">
        <div className="metric-card"><span>All projects</span><strong>{loading ? "—" : projects.length}</strong><small>Projects in your workspace</small></div>
        <div className="metric-card"><span>Active</span><strong>{loading ? "—" : active}</strong><small>Currently in delivery</small></div>
        <div className="metric-card"><span>On hold</span><strong>{loading ? "—" : onHold}</strong><small>Temporarily paused</small></div>
        <div className="metric-card"><span>Completed</span><strong>{loading ? "—" : completed}</strong><small>Successfully completed</small></div>
      </div>
      <div className="section-heading"><div><h2>Recently updated projects</h2><p>Projects available to your account</p></div><NavLink to="/projects" className="subtle-link">View all projects →</NavLink></div>
      {loading ? <div className="loading-state">Loading workspace…</div> : recent.length ? <div className="project-grid">{recent.map(project => <ProjectCard key={project.id} project={project} />)}</div> : <div className="empty-state compact"><div className="empty-icon">✦</div><h2>Your workspace is ready</h2><p>When you’re assigned to a project, it will show up here.</p></div>}
    </section>
  );
}

function PlaceholderPage({ title }: { title: string }) {
  return <section className="page"><div className="eyebrow">BRIDGE WORKSPACE</div><h1>{title}</h1><p className="muted">This module will be connected to its API in the next frontend delivery phase.</p><div className="empty-state"><div className="empty-icon">✦</div><h2>{title} workspace</h2><p>We’re building this module next.</p></div></section>;
}

export default function App() {
  const [token, setToken] = useState("");
  const [user, setUser] = useState<User | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [projectsError, setProjectsError] = useState("");
  const [booting, setBooting] = useState(true);
  const location = useLocation();

  const acceptSession = useCallback((session: { access_token: string; user: User }) => {
    setToken(session.access_token);
    setUser(session.user);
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

  useEffect(() => {
    if (!token) return;
    setBooting(false);
    void loadWorkspace(token);
  }, [token, loadWorkspace]);

  async function handleLogin(email: string, password: string) {
    const session = await login(email, password);
    acceptSession(session);
  }

  async function handleLogout() {
    if (token) {
      try { await logout(token); } catch { /* Local sign-out still clears the workspace. */ }
    }
    setToken("");
    setUser(null);
    setProjects([]);
  }

  const pageTitle = useMemo(() => navigation.find(item => item.path === location.pathname)?.label || "Workspace", [location.pathname]);

  if (booting) return <div className="boot-screen"><div className="brand-mark">B</div><span>Loading Bridge workspace…</span></div>;
  if (!user || !token) return <LoginScreen onLogin={handleLogin} />;

  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Main navigation">
        <div className="sidebar-brand-space" aria-hidden="true" />
        <nav aria-label="Workspace">{navigation.map(item => <NavLink key={item.path} to={item.path} end={item.path === "/"} title={item.label} aria-label={item.label} className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}><span className="nav-icon" aria-hidden="true">{item.icon}</span><span className="nav-text">{item.label}</span></NavLink>)}</nav>
        <div className="sidebar-bottom"><div className="avatar" title={user.full_name} aria-label={user.full_name}>{user.full_name.slice(0, 1).toUpperCase()}</div><button className="logout-button" onClick={handleLogout} title="Sign out" aria-label="Sign out">↪</button></div>
      </aside>
      <main className="main-area">
        <header className="topbar"><div className="topbar-left"><div className="brand topbar-brand" title="Bridge 2.0"><div className="brand-mark">B</div></div><div className="breadcrumb">Workspace <span>/</span> <strong>{pageTitle}</strong></div></div><div className="topbar-right"><span className="status-dot" /> Connected <span className="topbar-divider" /> {user.email}</div></header>
        <Routes>
          <Route path="/" element={<OverviewPage user={user} projects={projects} loading={loading} />} />
          <Route path="/projects" element={<ProjectsPage projects={projects} loading={loading} error={projectsError} onRetry={() => void loadWorkspace(token)} />} />
          <Route path="/templates" element={<PlaceholderPage title="Templates" />} />
          <Route path="/team" element={<PlaceholderPage title="Team" />} />
          <Route path="/reports" element={<PlaceholderPage title="Reports" />} />
          <Route path="*" element={<PlaceholderPage title="Page not found" />} />
        </Routes>
      </main>
    </div>
  );
}
