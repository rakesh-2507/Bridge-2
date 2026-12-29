import { NavLink, Route, Routes } from "react-router-dom";

const navigation = [{ label: "Overview", path: "/" }, { label: "Projects", path: "/projects" }, { label: "Templates", path: "/templates" }, { label: "Team", path: "/team" }, { label: "Reports", path: "/reports" }];

function PagePlaceholder({ title }: { title: string }) {
  return <section className="page"><div className="eyebrow">BRIDGE WORKSPACE</div><h1>{title}</h1><p className="muted">This workspace is being built. Features will connect to the Bridge API as each backend module is completed.</p><div className="empty-state"><div className="empty-icon">✦</div><h2>{title === "Overview" ? "Your workspace starts here" : title + " workspace"}</h2><p>Project activity, assignments and updates will appear here.</p></div></section>;
}

export default function App() {
  return <div className="app-shell"><aside className="sidebar"><div className="brand"><div className="brand-mark">B</div><div><strong>bridge<span>2.0</span></strong><small>PROJECT WORKSPACE</small></div></div><div className="nav-label">WORKSPACE</div><nav>{navigation.map(item => <NavLink key={item.path} to={item.path} end={item.path === "/"} className={({ isActive }) => "nav-link" + (isActive ? " active" : "")}><span className="nav-dot" />{item.label}</NavLink>)}</nav><div className="sidebar-bottom"><div className="avatar">B</div><div><strong>Bridge account</strong><small>Local development</small></div></div></aside><main className="main-area"><header className="topbar"><div className="breadcrumb">Workspace <span>/</span> <strong>Bridge 2.0</strong></div><div className="topbar-right"><span className="status-dot" /> Development environment</div></header><Routes><Route path="/" element={<PagePlaceholder title="Overview" />} /><Route path="/projects" element={<PagePlaceholder title="Projects" />} /><Route path="/templates" element={<PagePlaceholder title="Templates" />} /><Route path="/team" element={<PagePlaceholder title="Team" />} /><Route path="/reports" element={<PagePlaceholder title="Reports" />} /><Route path="*" element={<PagePlaceholder title="Page not found" />} /></Routes></main></div>;
}
