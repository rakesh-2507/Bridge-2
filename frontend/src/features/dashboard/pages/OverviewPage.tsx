import { useState } from "react";
import type { DashboardSummary } from "../../../api";
import type { User } from "../../auth/types";
import PageContext from "../../../shared/components/PageContext";
import StatusPill from "../../../shared/components/StatusPill";

export default function OverviewPage({ user, summary, loading, error, onRetry }: { user: User; summary: DashboardSummary | null; loading: boolean; error: string; onRetry: () => void }) {
  const [workProjectFilter, setWorkProjectFilter] = useState("ALL");
  const [projectSearch, setProjectSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const projects = summary?.projects ?? [];
  const filteredProjects = projects.filter(project => {
    const query = projectSearch.trim().toLocaleLowerCase();
    const matchesSearch = !query || project.name.toLocaleLowerCase().includes(query) || project.project_code.toLocaleLowerCase().includes(query);
    const matchesStatus = statusFilter === "ALL" || project.status === statusFilter;
    return matchesSearch && matchesStatus;
  });
  const visibleWork = (summary?.assigned_work ?? []).filter(item => workProjectFilter === "ALL" || item.project_id === workProjectFilter);
  const visibleOverdue = (summary?.overdue_work ?? []).filter(item => workProjectFilter === "ALL" || item.project_id === workProjectFilter);
  const visibleUpcoming = (summary?.upcoming_work ?? []).filter(item => workProjectFilter === "ALL" || item.project_id === workProjectFilter);
  const active = summary?.project_status_counts.ACTIVE ?? 0;
  const pending = (summary?.counts.pending_membership_requests ?? 0) + (summary?.counts.pending_delay_requests ?? 0);
  const pendingMembershipRequests = summary?.pending_membership_requests ?? [];
  const pendingDelayRequests = summary?.pending_delay_requests ?? [];
  return (
    <section className="page">
      <PageContext title="Overview" />
      <div className="page-heading"><div><div className="eyebrow">{summary?.is_admin ? "ORGANIZATION WORKSPACE" : "YOUR WORKSPACE"}</div><h1>Good to see you, {user.full_name.split(" ")[0]}</h1><p className="muted">Your project responsibilities, work and delivery deadlines in one place.</p></div><StatusPill status="CONNECTED" /></div>
      {error && <div className="error-banner">{error} <button className="text-button" onClick={onRetry}>Retry</button></div>}
      <div className="metric-grid">
        <div className="metric-card"><span>All projects</span><strong>{loading ? "—" : summary?.project_count ?? 0}</strong><small>{summary?.is_admin ? "Across the organization" : "Projects you can access"}</small></div>
        <div className="metric-card"><span>Active</span><strong>{loading ? "—" : active}</strong><small>Currently in delivery</small></div>
        <div className="metric-card"><span>Overdue folders</span><strong>{loading ? "—" : summary?.counts.overdue_folders ?? 0}</strong><small>Assigned work past its deadline</small></div>
        <div className="metric-card"><span>Pending actions</span><strong>{loading ? "—" : pending}</strong><small>Membership and delay requests</small></div>
      </div>
      <div className="dashboard-toolbar"><div><h2>My Workspace</h2><p>Project roles and assigned delivery work</p></div><div className="dashboard-project-controls"><input className="dashboard-project-search" type="search" aria-label="Search projects by name or code" placeholder="Search projects..." value={projectSearch} onChange={event => setProjectSearch(event.target.value)} /><select className="dashboard-status-filter" aria-label="Filter projects by status" value={statusFilter} onChange={event => setStatusFilter(event.target.value)}><option value="ALL">All statuses</option><option value="DRAFT">Draft</option><option value="ACTIVE">Active</option><option value="ON_HOLD">On Hold</option><option value="COMPLETED">Completed</option><option value="CANCELLED">Cancelled</option></select></div></div>
      {loading ? <div className="loading-state">Loading dashboard…</div> : <>
        <div className="dashboard-project-list">
          {filteredProjects.map(project => <article className="dashboard-project" key={project.id}>
            <div className="dashboard-project-main"><span className="project-code">{project.project_code}</span><h3>{project.name}</h3><div className="role-list">{project.roles.map(role => <span className="role-chip" key={role}>{role.replaceAll("_", " ")}</span>)}</div></div>
            <div className="dashboard-project-progress"><StatusPill status={project.status} /><strong>{project.progress_percentage === null ? "—" : `${project.progress_percentage}%`}</strong><div className="progress-track"><div className="progress-value" style={{ width: `${project.progress_percentage ?? 0}%` }} /></div></div>
          </article>)}
          {!projects.length && <div className="empty-state compact"><div className="empty-icon">✦</div><h2>Your workspace is ready</h2><p>When you’re assigned to a project, it will show up here.</p></div>}
          {projects.length > 0 && !filteredProjects.length && <div className="empty-state compact"><div className="empty-icon">⌕</div><h2>No matching projects</h2><p>Try a different project name, code or status.</p></div>}
        </div>
        <div className="dashboard-work-grid">
          <section className="dashboard-panel"><div className="dashboard-panel-heading"><div><h2>Assigned folders</h2><p>{visibleWork.length} folders in your scope</p></div><label className="dashboard-work-project-filter">Project <select value={workProjectFilter} onChange={event => setWorkProjectFilter(event.target.value)}><option value="ALL">All projects</option>{projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label></div>
            {visibleWork.length ? <div className="dashboard-work-list">{visibleWork.slice(0, 6).map(item => <div className="dashboard-work-item" key={item.folder_id}><div><strong>{item.folder_name}</strong><small>{item.project_name}{item.is_key_person ? " · Key Person" : ""}</small></div><div className="work-progress"><strong>{item.progress_percentage}%</strong><div className="progress-track"><div className="progress-value" style={{ width: `${item.progress_percentage}%` }} /></div><small>Due {new Date(`${item.planned_end_date}T00:00:00`).toLocaleDateString()}</small></div></div>)}</div> : <div className="panel-empty">No assigned folders for this project filter.</div>}
          </section>
          <section className="dashboard-panel"><div className="dashboard-panel-heading"><div><h2>Needs attention</h2><p>Overdue and upcoming deadlines</p></div></div>
            {visibleOverdue.length || visibleUpcoming.length ? <div className="dashboard-work-list">{[...visibleOverdue.slice(0, 4).map(item => ({ ...item, urgency: "OVERDUE" })), ...visibleUpcoming.slice(0, 4).map(item => ({ ...item, urgency: "DUE SOON" }))].map(item => <div className="attention-item" key={item.folder_id}><span className={item.urgency === "OVERDUE" ? "attention-dot overdue" : "attention-dot"} /><div><strong>{item.folder_name}</strong><small>{item.project_name} · {item.urgency}</small></div><time>{new Date(`${item.planned_end_date}T00:00:00`).toLocaleDateString()}</time></div>)}</div> : <div className="panel-empty">No overdue or upcoming deadlines in this project filter.</div>}
          </section>
        </div>
        {(pendingMembershipRequests.length || pendingDelayRequests.length) ? <section className="dashboard-panel approvals-panel"><div className="dashboard-panel-heading"><div><h2>Pending approvals</h2><p>Requests awaiting your Coordinator review</p></div><span className="approval-count">{pending}</span></div>
          {pendingMembershipRequests.filter(item => workProjectFilter === "ALL" || item.project_id === workProjectFilter).map(item => <div className="approval-row" key={item.id}><strong>{item.request_type} request</strong><span>{item.project_name}</span><small>{item.reason}</small></div>)}
          {pendingDelayRequests.filter(item => workProjectFilter === "ALL" || item.project_id === workProjectFilter).map(item => <div className="approval-row" key={item.id}><strong>Delay request · {item.folder_name}</strong><span>{item.project_name}</span><small>{item.explanation}</small></div>)}
        </section> : null}
      </>}
    </section>
  );
}
