import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { Link, NavLink, Route, Routes, useParams } from "react-router-dom";
import { apiBaseUrl, getProjects, getDashboardSummary, getProjectFolders, getProjectDocuments, getProjectMembers, addProjectMember, getMembershipRequests, decideMembershipRequest, addFolderAssignment, setFolderKeyPerson, revokeFolderAssignment, getNotifications, getUnreadNotificationCount, markNotificationRead, markAllNotificationsRead, login, logout, refreshSession, type DashboardSummary, type NotificationItem, type Project, type ProjectFolder, type ProjectDocument, type ProjectMember, type MembershipRequest, type User } from "./api";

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

function PageContext({ title }: { title: string }) {
  return <div className="page-context">Workspace <span>/</span> <strong>{title}</strong></div>;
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
      <PageContext title="Projects" />
      <div className="page-heading"><div><div className="eyebrow">DELIVERY WORKSPACE</div><h1>Projects</h1><p className="muted">Track project status, ownership and delivery progress.</p></div><div className="heading-count">{projects.length} projects</div></div>
      {error && <div className="error-banner">{error} <button className="text-button" onClick={onRetry}>Retry</button></div>}
      {loading ? <div className="loading-state">Loading projects…</div> : projects.length ? <div className="project-grid">{projects.map(project => <ProjectCard key={project.id} project={project} />)}</div> : !error && <div className="empty-state"><div className="empty-icon">▦</div><h2>No projects yet</h2><p>Projects you can access will appear here.</p></div>}
    </section>
  );
}




function MembershipRequestReview({ request, folders, members, busy, onDecision }: {
  request: MembershipRequest;
  folders: ProjectFolder[];
  members: ProjectMember[];
  busy: boolean;
  onDecision: (requestId: string, decision: "APPROVE" | "REJECT", reviewNote?: string, replacements?: Record<string, string>) => void;
}) {
  const [replacements, setReplacements] = useState<Record<string, string>>({});
  const [reviewNote, setReviewNote] = useState("");
  const requiredFolders = request.request_type === "LEAVE" ? folders.filter(folder =>
    folder.assignments.some(item => item.project_member_id === request.project_member_id && item.is_key_person)
  ) : [];
  const replacementsReady = requiredFolders.every(folder => Boolean(replacements[folder.id]));
  return (
    <div className="membership-request-row">
      <div className="membership-request-info">
        <strong>{request.request_type} request</strong>
        <small>User ID: {request.user_id}</small>
        <p>{request.reason}</p>
        <time>{new Date(request.created_at).toLocaleString()}</time>
        {requiredFolders.length > 0 && <div className="membership-replacements">
          <strong>Replacement Key Person required</strong>
          {requiredFolders.map(folder => <label key={folder.id}>
            <span>{folder.name}</span>
            <select value={replacements[folder.id] ?? ""} onChange={event => setReplacements(current => ({ ...current, [folder.id]: event.target.value }))}>
              <option value="">Choose active assignee</option>
              {folder.assignments.filter(item => item.project_member_id !== request.project_member_id && !item.is_key_person).map(item => {
                const member = members.find(candidate => candidate.id === item.project_member_id);
                return <option key={item.id} value={item.project_member_id}>{member?.user_id ?? item.project_member_id}</option>;
              })}
            </select>
          </label>)}
        </div>}
        <input className="membership-review-note" value={reviewNote} onChange={event => setReviewNote(event.target.value)} placeholder="Review note (required when rejecting)" aria-label="Review note" />
      </div>
      <div className="membership-request-actions">
        <button disabled={busy || !replacementsReady} onClick={() => onDecision(request.id, "APPROVE", undefined, requiredFolders.length ? replacements : undefined)}>Approve</button>
        <button className="reject-button" disabled={busy || reviewNote.trim().length < 3} onClick={() => onDecision(request.id, "REJECT", reviewNote.trim())}>Reject</button>
      </div>
    </div>
  );
}

function FolderAssignmentManager({ token, projectId, folder, members, onChanged }: {
  token: string;
  projectId: string;
  folder: ProjectFolder;
  members: ProjectMember[];
  onChanged: () => Promise<void>;
}) {
  const [selectedMemberId, setSelectedMemberId] = useState("");
  const [replacementMemberId, setReplacementMemberId] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const assignedIds = new Set(folder.assignments.map(item => item.project_member_id));
  const availableMembers = members.filter(member => !assignedIds.has(member.id));
  const activeAssignments = folder.assignments;
  const currentKeyPerson = activeAssignments.find(item => item.is_key_person);
  const replacementOptions = activeAssignments.filter(item => !item.is_key_person);

  async function runAction(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
      setSelectedMemberId("");
      setReplacementMemberId("");
      await onChanged();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not update folder assignments");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="folder-assignment-manager">
      <div className="folder-assignment-list">
        {activeAssignments.map(assignment => {
          const member = members.find(item => item.id === assignment.project_member_id);
          return (
            <div className="folder-assignment-item" key={assignment.id}>
              <span className="folder-assignment-user">{member?.user_id ?? assignment.project_member_id}</span>
              {assignment.is_key_person ? <span className="key-person-tag">Key Person</span> : <span className="assignment-tag">Assignee</span>}
              {!assignment.is_key_person && folder.folder_source === "TEMPLATE" && (
                <button className="folder-action-link" disabled={busy} onClick={() => void runAction(() => setFolderKeyPerson(token, projectId, folder.id, assignment.project_member_id))}>Make Key Person</button>
              )}
              {assignment.is_key_person && replacementOptions.length > 0 && (
                <select aria-label={"Replacement Key Person for " + folder.name} value={replacementMemberId} onChange={event => setReplacementMemberId(event.target.value)}>
                  <option value="">Select replacement</option>
                  {replacementOptions.map(option => {
                    const replacement = members.find(item => item.id === option.project_member_id);
                    return <option key={option.id} value={option.project_member_id}>{replacement?.user_id ?? option.project_member_id}</option>;
                  })}
                </select>
              )}
              <button className="folder-action-link danger" disabled={busy || (assignment.is_key_person && !replacementMemberId)} onClick={() => void runAction(() => revokeFolderAssignment(token, projectId, folder.id, assignment.id, assignment.is_key_person ? replacementMemberId : undefined))}>Remove</button>
            </div>
          );
        })}
        {!activeAssignments.length && <span className="folder-assignment-empty">No active direct assignees.</span>}
      </div>
      {availableMembers.length > 0 && (
        <form className="folder-add-assignment" onSubmit={event => {
          event.preventDefault();
          const memberId = selectedMemberId || availableMembers[0]?.id;
          if (memberId) void runAction(() => addFolderAssignment(token, projectId, folder.id, memberId));
        }}>
          <select aria-label={"Select member for " + folder.name} value={selectedMemberId || availableMembers[0]?.id || ""} onChange={event => setSelectedMemberId(event.target.value)}>
            {availableMembers.map(member => <option key={member.id} value={member.id}>{member.user_id}</option>)}
          </select>
          <button type="submit" disabled={busy}>{busy ? "Saving…" : "Assign member"}</button>
        </form>
      )}
      {folder.folder_source === "TEMPLATE" && !currentKeyPerson && activeAssignments.length > 0 && <small className="key-person-warning">Select a Key Person for this official folder.</small>}
      {error && <div className="folder-assignment-error">{error}</div>}
    </div>
  );
}

function ProjectDetailPage({ token, projects, projectsLoading, user }: { token: string; projects: Project[]; projectsLoading: boolean; user: User }) {
  const { projectId = "" } = useParams();
  const project = projects.find(item => item.id === projectId);
  const [folders, setFolders] = useState<ProjectFolder[]>([]);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [membershipRequests, setMembershipRequests] = useState<MembershipRequest[]>([]);
  const [newMemberId, setNewMemberId] = useState("");
  const [memberActionError, setMemberActionError] = useState("");
  const [memberActionBusy, setMemberActionBusy] = useState(false);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadDetails = useCallback(async () => {
    if (!projectId) return;
    setLoading(true);
    setError("");
    try {
      const [folderItems, documentItems] = await Promise.all([
        getProjectFolders(token, projectId),
        getProjectDocuments(token, projectId),
      ]);
      setFolders(folderItems);
      setDocuments(documentItems);
      const [memberItems, requestItems] = await Promise.allSettled([
        getProjectMembers(token, projectId),
        getMembershipRequests(token, projectId),
      ]);
      setMembers(memberItems.status === "fulfilled" ? memberItems.value : []);
      setMembershipRequests(requestItems.status === "fulfilled" ? requestItems.value : []);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load project workspace");
    } finally {
      setLoading(false);
    }
  }, [projectId, token]);

  useEffect(() => { void loadDetails(); }, [loadDetails]);


  async function handleAddMember() {
    const userId = newMemberId.trim();
    if (!userId) return;
    setMemberActionBusy(true);
    setMemberActionError("");
    try {
      await addProjectMember(token, projectId, userId);
      setNewMemberId("");
      setMembers(await getProjectMembers(token, projectId));
    } catch (reason) {
      setMemberActionError(reason instanceof Error ? reason.message : "Could not add project member");
    } finally {
      setMemberActionBusy(false);
    }
  }

  async function handleMembershipDecision(requestId: string, decision: "APPROVE" | "REJECT", reviewNote?: string, replacements?: Record<string, string>) {
    setMemberActionBusy(true);
    setMemberActionError("");
    try {
      await decideMembershipRequest(token, projectId, requestId, decision, reviewNote, replacements);
      setMembershipRequests(await getMembershipRequests(token, projectId));
      setMembers(await getProjectMembers(token, projectId));
      setFolders(await getProjectFolders(token, projectId));
    } catch (reason) {
      setMemberActionError(reason instanceof Error ? reason.message : "Could not review membership request");
    } finally {
      setMemberActionBusy(false);
    }
  }

  const folderById = new Map(folders.map(folder => [folder.id, folder]));
  const folderDepth = (folder: ProjectFolder): number => {
    let depth = 0;
    let parentId = folder.parent_folder_id;
    const visited = new Set<string>([folder.id]);
    while (parentId && folderById.has(parentId) && !visited.has(parentId)) {
      visited.add(parentId);
      depth += 1;
      parentId = folderById.get(parentId)?.parent_folder_id ?? null;
    }
    return depth;
  };
  const totalDocuments = documents.length;
  const activeAssignments = folders.reduce((total, folder) => total + folder.assignments.length, 0);

  if (!project && projectsLoading) return <section className="page"><PageContext title="Project workspace" /><div className="loading-state">Loading project details…</div></section>;
  if (!project) return <section className="page"><PageContext title="Project workspace" /><div className="error-banner">This project is not available in your current project list. <Link to="/projects">Return to Projects</Link></div></section>;

  return <section className="page">
    <PageContext title="Projects" />
    <Link className="back-link" to="/projects">← Back to projects</Link>
    <div className="project-detail-heading">
      <div><div className="eyebrow">{project.project_code} · PROJECT WORKSPACE</div><h1>{project.name}</h1><p className="muted">{project.description || "Project overview, folder structure and shared documents."}</p></div>
      <StatusPill status={project.status} />
    </div>
    <div className="project-detail-metrics">
      <div className="metric-card"><span>Project progress</span><strong>{project.progress_percentage === null ? "—" : `${project.progress_percentage}%`}</strong><small>Calculated from official folder progress</small></div>
      <div className="metric-card"><span>Planned start</span><strong className="metric-date">{new Date(`${project.start_date}T00:00:00`).toLocaleDateString()}</strong><small>Project baseline</small></div>
      <div className="metric-card"><span>Planned finish</span><strong className="metric-date">{project.calculated_end_date ? new Date(`${project.calculated_end_date}T00:00:00`).toLocaleDateString() : "Not scheduled"}</strong><small>Current calculated end date</small></div>
      <div className="metric-card"><span>Documents</span><strong>{loading ? "—" : totalDocuments}</strong><small>{activeAssignments} active folder assignments</small></div>
    </div>
    {error && <div className="error-banner">{error} <button className="text-button" onClick={() => void loadDetails()}>Retry</button></div>}
    {loading ? <div className="loading-state">Loading project workspace…</div> : <div className="project-detail-grid">
      <section className="dashboard-panel project-folders-panel">
        <div className="dashboard-panel-heading"><div><h2>Folder structure</h2><p>{folders.length} folders in this project</p></div></div>

        {folders.length ? <div className="folder-table">
          {folders.map(folder => <div className="folder-entry" key={folder.id}>
            <div className="folder-row" style={{ paddingLeft: String(12 + folderDepth(folder) * 22) + "px" }}>
              <span className="folder-symbol">{folder.parent_folder_id ? "↳" : "▰"}</span>
              <div className="folder-main"><strong>{folder.name}</strong><small>{folder.folder_source === "TEMPLATE" ? "Official folder" : "Project folder"} · {folder.assignments.length} assignment{folder.assignments.length === 1 ? "" : "s"}{folder.assignments.some(item => item.is_key_person) ? " · Key Person assigned" : ""}</small></div>
              <div className="folder-progress"><strong>{folder.schedule ? String(folder.schedule.progress_percentage) + "%" : "—"}</strong>{folder.schedule && <div className="progress-track"><div className="progress-value" style={{ width: String(folder.schedule.progress_percentage) + "%" }} /></div>}</div>
            </div>
            {project.coordinator_user_id === user.id && <FolderAssignmentManager token={token} projectId={projectId} folder={folder} members={members} onChanged={async () => { setFolders(await getProjectFolders(token, projectId)); }} />}
          </div>)}
        </div> : <div className="panel-empty">No folders are available in this project.</div>}
      </section>
      
      {project.coordinator_user_id === user.id && <section className="dashboard-panel project-members-panel">
        <div className="dashboard-panel-heading"><div><h2>Project members</h2><p>{members.length} active members · Coordinator management</p></div></div>
        <form className="add-member-form" onSubmit={event => { event.preventDefault(); void handleAddMember(); }}>
          <input aria-label="Organization user ID" value={newMemberId} onChange={event => setNewMemberId(event.target.value)} placeholder="Enter organization user ID" />
          <button type="submit" disabled={memberActionBusy || !newMemberId.trim()}>{memberActionBusy ? "Please wait…" : "Add member"}</button>
        </form>
        {memberActionError && <div className="error-banner">{memberActionError}</div>}
        {members.length ? <div className="member-list">{members.map(member => <div className="member-row" key={member.id}><span className="member-avatar">{member.user_id.slice(0,1).toUpperCase()}</span><div><strong>{member.user_id}</strong><small>Project member · {member.status.toLowerCase()}</small></div><span className="member-status">{member.status}</span></div>)}</div> : <div className="panel-empty">No active members have been added yet.</div>}
      </section>}
      {project.coordinator_user_id === user.id && membershipRequests.length > 0 && <section className="dashboard-panel membership-requests-panel">
        <div className="dashboard-panel-heading"><div><h2>Membership requests</h2><p>Leave and rejoin requests awaiting review</p></div><span className="approval-count">{membershipRequests.length}</span></div>
        <div className="member-list">{membershipRequests.map(request => <MembershipRequestReview key={request.id} request={request} folders={folders} members={members} busy={memberActionBusy} onDecision={handleMembershipDecision} />)}</div>
      </section>}
<section className="dashboard-panel project-documents-panel">
        <div className="dashboard-panel-heading"><div><h2>Documents</h2><p>Files shared in accessible project folders</p></div></div>
        {documents.length ? <div className="document-list">{documents.map(document => {
          const currentVersion = document.versions.find(version => version.is_current);
          return <div className="document-row" key={document.id}><span className="document-icon">▤</span><div className="document-main"><strong>{document.display_name}</strong><small>{folderById.get(document.folder_id)?.name ?? "Project folder"} · {currentVersion ? `v${currentVersion.version_number}` : "No version"} · {currentVersion?.scan_status ?? "Unknown scan status"}</small></div><span className={currentVersion?.bytes_available ? "document-state available" : "document-state"}>{currentVersion?.bytes_available ? "Available" : "Unavailable"}</span></div>;
        })}</div> : <div className="panel-empty">No documents have been uploaded to this project yet.</div>}
      </section>
    </div>}
  </section>;
}

function OverviewPage({ user, summary, loading, error, onRetry }: { user: User; summary: DashboardSummary | null; loading: boolean; error: string; onRetry: () => void }) {
  const [projectFilter, setProjectFilter] = useState("ALL");
  const projects = summary?.projects ?? [];
  const visibleWork = (summary?.assigned_work ?? []).filter(item => projectFilter === "ALL" || item.project_id === projectFilter);
  const visibleOverdue = (summary?.overdue_work ?? []).filter(item => projectFilter === "ALL" || item.project_id === projectFilter);
  const visibleUpcoming = (summary?.upcoming_work ?? []).filter(item => projectFilter === "ALL" || item.project_id === projectFilter);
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
      <div className="dashboard-toolbar"><div><h2>My workspace</h2><p>Project roles and assigned delivery work</p></div><label className="project-filter-label">Project <select value={projectFilter} onChange={event => setProjectFilter(event.target.value)}><option value="ALL">All projects</option>{projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}</select></label></div>
      {loading ? <div className="loading-state">Loading dashboard…</div> : <>
        <div className="dashboard-project-list">
          {projects.filter(project => projectFilter === "ALL" || project.id === projectFilter).map(project => <article className="dashboard-project" key={project.id}>
            <div className="dashboard-project-main"><span className="project-code">{project.project_code}</span><h3>{project.name}</h3><div className="role-list">{project.roles.map(role => <span className="role-chip" key={role}>{role.replaceAll("_", " ")}</span>)}</div></div>
            <div className="dashboard-project-progress"><StatusPill status={project.status} /><strong>{project.progress_percentage === null ? "—" : `${project.progress_percentage}%`}</strong><div className="progress-track"><div className="progress-value" style={{ width: `${project.progress_percentage ?? 0}%` }} /></div></div>
          </article>)}
          {!projects.length && <div className="empty-state compact"><div className="empty-icon">✦</div><h2>Your workspace is ready</h2><p>When you’re assigned to a project, it will show up here.</p></div>}
        </div>
        <div className="dashboard-work-grid">
          <section className="dashboard-panel"><div className="dashboard-panel-heading"><div><h2>Assigned folders</h2><p>{visibleWork.length} folders in your scope</p></div></div>
            {visibleWork.length ? <div className="dashboard-work-list">{visibleWork.slice(0, 6).map(item => <div className="dashboard-work-item" key={item.folder_id}><div><strong>{item.folder_name}</strong><small>{item.project_name}{item.is_key_person ? " · Key Person" : ""}</small></div><div className="work-progress"><strong>{item.progress_percentage}%</strong><div className="progress-track"><div className="progress-value" style={{ width: `${item.progress_percentage}%` }} /></div><small>Due {new Date(`${item.planned_end_date}T00:00:00`).toLocaleDateString()}</small></div></div>)}</div> : <div className="panel-empty">No assigned folders for this project filter.</div>}
          </section>
          <section className="dashboard-panel"><div className="dashboard-panel-heading"><div><h2>Needs attention</h2><p>Overdue and upcoming deadlines</p></div></div>
            {visibleOverdue.length || visibleUpcoming.length ? <div className="dashboard-work-list">{[...visibleOverdue.slice(0, 4).map(item => ({ ...item, urgency: "OVERDUE" })), ...visibleUpcoming.slice(0, 4).map(item => ({ ...item, urgency: "DUE SOON" }))].map(item => <div className="attention-item" key={item.folder_id}><span className={item.urgency === "OVERDUE" ? "attention-dot overdue" : "attention-dot"} /><div><strong>{item.folder_name}</strong><small>{item.project_name} · {item.urgency}</small></div><time>{new Date(`${item.planned_end_date}T00:00:00`).toLocaleDateString()}</time></div>)}</div> : <div className="panel-empty">No overdue or upcoming deadlines in this project filter.</div>}
          </section>
        </div>
        {(pendingMembershipRequests.length || pendingDelayRequests.length) ? <section className="dashboard-panel approvals-panel"><div className="dashboard-panel-heading"><div><h2>Pending approvals</h2><p>Requests awaiting your Coordinator review</p></div><span className="approval-count">{pending}</span></div>
          {pendingMembershipRequests.filter(item => projectFilter === "ALL" || item.project_id === projectFilter).map(item => <div className="approval-row" key={item.id}><strong>{item.request_type} request</strong><span>{item.project_name}</span><small>{item.reason}</small></div>)}
          {pendingDelayRequests.filter(item => projectFilter === "ALL" || item.project_id === projectFilter).map(item => <div className="approval-row" key={item.id}><strong>Delay request · {item.folder_name}</strong><span>{item.project_name}</span><small>{item.explanation}</small></div>)}
        </section> : null}
      </>}
    </section>
  );
}

function PlaceholderPage({ title }: { title: string }) {
  return <section className="page"><PageContext title={title} /><div className="eyebrow">BRIDGE WORKSPACE</div><h1>{title}</h1><p className="muted">This module will be connected to its API in the next frontend delivery phase.</p><div className="empty-state"><div className="empty-icon">✦</div><h2>{title} workspace</h2><p>We’re building this module next.</p></div></section>;
}

export default function App() {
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
  if (!user || !token) return <LoginScreen onLogin={handleLogin} />;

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
          <Route path="/projects" element={<ProjectsPage projects={projects} loading={loading} error={projectsError} onRetry={() => void loadWorkspace(token)} />} />
          <Route path="/projects/:projectId" element={<ProjectDetailPage token={token} projects={projects} projectsLoading={loading} user={user} />} />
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
