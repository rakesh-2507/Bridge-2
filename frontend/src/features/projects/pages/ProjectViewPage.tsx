import { useCallback, useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import type { Project, ProjectFolder, ProjectDocument, ProjectMember, MembershipRequest } from "../types";
import type { User } from "../../auth/types";
import {
  getProjectFolders,
  getProjectDocuments,
  getProjectMembers,
  addProjectMember,
  getMembershipRequests,
  decideMembershipRequest,
  getMyProjectMembership,
} from "../api/projectApi";
import type { ProjectUserOption } from "../api/projectApi";
import UserPicker from "../components/UserPicker";
import MyMembershipPanel from "../components/MyMembershipPanel";
import PageContext from "../../../shared/components/PageContext";
import StatusPill from "../../../shared/components/StatusPill";
import FolderAssignmentManager from "../components/FolderAssignmentManager";
import FolderAssignmentHistory from "../components/FolderAssignmentHistory";
import MembershipRequestReview from "../components/MembershipRequestReview";
import ProjectLifecyclePanel from "../components/ProjectLifecyclePanel";
import ProjectRoleAssignmentManager from "../components/ProjectRoleAssignmentManager";
import ProjectScheduleManager from "../components/ProjectScheduleManager";

type Props = {
  token: string;
  projects: Project[];
  projectsLoading: boolean;
  user: User;
  onProjectUpdated: () => Promise<void> | void;
};

export default function ProjectViewPage({ token, projects, projectsLoading, user, onProjectUpdated }: Props) {
  const { projectId = "" } = useParams();
  const project = projects.find(item => item.id === projectId);
  const isAdmin = user.system_roles.includes("ADMIN");
  const isCoordinator = project?.coordinator_user_id === user.id;
  const canManageProject = isAdmin || isCoordinator;

  const [folders, setFolders] = useState<ProjectFolder[]>([]);
  const [expandedFolderIds, setExpandedFolderIds] = useState<Set<string>>(new Set());
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [members, setMembers] = useState<ProjectMember[]>([]);
  const [membershipRequests, setMembershipRequests] = useState<MembershipRequest[]>([]);
  const [myMembership, setMyMembership] = useState<ProjectMember | null>(null);
  const [selectedMember, setSelectedMember] = useState<ProjectUserOption | null>(null);
  const [memberActionError, setMemberActionError] = useState("");
  const [memberActionBusy, setMemberActionBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const loadDetails = useCallback(async () => {
    if (!projectId || projectsLoading || !project) return;
    setLoading(true);
    setError("");
    try {
      if (canManageProject) {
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
        setMyMembership(null);
      } else {
        const membership = await getMyProjectMembership(token, projectId);
        setMyMembership(membership);
        if (membership.status === "ACTIVE") {
          const [folderItems, documentItems] = await Promise.all([
            getProjectFolders(token, projectId),
            getProjectDocuments(token, projectId),
          ]);
          setFolders(folderItems);
          setDocuments(documentItems);
        } else {
          setFolders([]);
          setDocuments([]);
        }
        setMembers([]);
        setMembershipRequests([]);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load project workspace");
    } finally {
      setLoading(false);
    }
  }, [canManageProject, project, projectId, projectsLoading, token]);

  useEffect(() => { void loadDetails(); }, [loadDetails]);
  useEffect(() => {
    setExpandedFolderIds(new Set(
      folders.filter(folder => folders.some(child => child.parent_folder_id === folder.id)).map(folder => folder.id),
    ));
  }, [folders]);

  async function handleAddMember() {
    if (!selectedMember) return;
    setMemberActionBusy(true);
    setMemberActionError("");
    try {
      await addProjectMember(token, projectId, selectedMember.id);
      setSelectedMember(null);
      setMembers(await getProjectMembers(token, projectId));
    } catch (cause) {
      setMemberActionError(cause instanceof Error ? cause.message : "Could not add project member");
    } finally {
      setMemberActionBusy(false);
    }
  }

  async function handleMembershipDecision(
    requestId: string,
    decision: "APPROVE" | "REJECT",
    reviewNote?: string,
    replacements?: Record<string, string>,
  ) {
    setMemberActionBusy(true);
    setMemberActionError("");
    try {
      await decideMembershipRequest(token, projectId, requestId, decision, reviewNote, replacements);
      setMembershipRequests(await getMembershipRequests(token, projectId));
      setMembers(await getProjectMembers(token, projectId));
      setFolders(await getProjectFolders(token, projectId));
    } catch (cause) {
      setMemberActionError(cause instanceof Error ? cause.message : "Could not review membership request");
    } finally {
      setMemberActionBusy(false);
    }
  }

  const folderById = new Map(folders.map(folder => [folder.id, folder]));
  const folderChildren = new Map<string, ProjectFolder[]>();
  folders.forEach(folder => {
    if (!folder.parent_folder_id || !folderById.has(folder.parent_folder_id)) return;
    const siblings = folderChildren.get(folder.parent_folder_id) ?? [];
    siblings.push(folder);
    folderChildren.set(folder.parent_folder_id, siblings);
  });
  const rootFolders = folders.filter(folder => !folder.parent_folder_id || !folderById.has(folder.parent_folder_id));
  const toggleFolder = (folderId: string) => {
    setExpandedFolderIds(current => {
      const next = new Set(current);
      if (next.has(folderId)) next.delete(folderId);
      else next.add(folderId);
      return next;
    });
  };
  const renderFolder = (folder: ProjectFolder, depth = 0, ancestors = new Set<string>()): ReactNode => {
    if (ancestors.has(folder.id)) return null;
    const nextAncestors = new Set(ancestors);
    nextAncestors.add(folder.id);
    const children = folderChildren.get(folder.id) ?? [];
    const hasChildren = children.length > 0;
    const isExpanded = expandedFolderIds.has(folder.id);
    return (
      <div className={`folder-tree-node ${depth > 0 ? "is-nested" : "is-root"}`} key={folder.id}>
        <div className={`folder-entry ${hasChildren ? "has-children" : ""}`}>
          <div className="folder-row">
            <span className="folder-tree-indent" style={{ width: `${depth * 22}px` }} aria-hidden="true" />
            {hasChildren ? (
              <button
                type="button"
                className={`folder-expand-button ${isExpanded ? "is-expanded" : ""}`}
                onClick={() => toggleFolder(folder.id)}
                aria-label={`${isExpanded ? "Collapse" : "Expand"} ${folder.name}`}
                aria-expanded={isExpanded}
              >
                <span />
              </button>
            ) : <span className="folder-expand-spacer" />}
            <span className={`folder-type-icon ${hasChildren ? "folder-type-parent" : "folder-type-child"}`} aria-hidden="true">
              {hasChildren ? "▰" : "▱"}
            </span>
            <div className="folder-main">
              <strong>{folder.name}</strong>
              <small>
                {folder.folder_source === "TEMPLATE" ? "Official folder" : "Project folder"}
                {" · "}{folder.assignments.length} assignment{folder.assignments.length === 1 ? "" : "s"}
                {folder.assignments.some(item => item.is_key_person) ? " · Key Person assigned" : ""}
              </small>
            </div>
            <div className="folder-progress">
              <strong>{folder.schedule ? `${folder.schedule.progress_percentage}%` : "—"}</strong>
              {folder.schedule && <div className="progress-track"><div className="progress-value" style={{ width: `${folder.schedule.progress_percentage}%` }} /></div>}
            </div>
          </div>
          {isCoordinator && (
            <>
              <FolderAssignmentManager token={token} projectId={projectId} folder={folder} members={members} onChanged={async () => { setFolders(await getProjectFolders(token, projectId)); }} />
              <FolderAssignmentHistory token={token} projectId={projectId} folderId={folder.id} />
            </>
          )}
        </div>
        {hasChildren && isExpanded && (
          <div className="folder-tree-children">
            {children.map(child => renderFolder(child, depth + 1, nextAncestors))}
          </div>
        )}
      </div>
    );
  };
  const totalDocuments = documents.length;
  const activeAssignments = folders.reduce((total, folder) => total + folder.assignments.length, 0);
  const canViewWorkspace = canManageProject || myMembership?.status === "ACTIVE";

  if (!project && projectsLoading) return <section className="page"><PageContext title="Project workspace" /><div className="loading-state">Loading project details…</div></section>;
  if (!project) return <section className="page"><PageContext title="Project workspace" /><div className="error-banner">This project is not available in your current project list. <Link to="/projects">Return to Projects</Link></div></section>;

  return (
    <section className="page">
      <PageContext title="Projects" />
      <Link className="back-link" to="/projects">← Back to projects</Link>
      <div className="project-detail-heading">
        <div>
          <div className="eyebrow">{project.project_code} · PROJECT WORKSPACE</div>
          <h1>{project.name}</h1>
          <p className="muted">{project.description || "Project overview, folder structure and shared documents."}</p>
        </div>
        <StatusPill status={project.status} />
      </div>

      <div className="project-detail-metrics">
        <div className="metric-card"><span>Project progress</span><strong>{project.progress_percentage === null ? "—" : `${project.progress_percentage}%`}</strong><small>Calculated from official folder progress</small></div>
        <div className="metric-card"><span>Planned start</span><strong className="metric-date">{new Date(`${project.start_date}T00:00:00`).toLocaleDateString()}</strong><small>Project baseline</small></div>
        <div className="metric-card"><span>Planned finish</span><strong className="metric-date">{project.calculated_end_date ? new Date(`${project.calculated_end_date}T00:00:00`).toLocaleDateString() : "Not scheduled"}</strong><small>Current calculated end date</small></div>
        <div className="metric-card"><span>Documents</span><strong>{loading ? "—" : totalDocuments}</strong><small>{activeAssignments} active folder assignments</small></div>
      </div>

      {canManageProject && <ProjectLifecyclePanel token={token} project={project} canActivate={isCoordinator} onUpdated={onProjectUpdated} />}
      {isCoordinator && project.status === "DRAFT" && <ProjectScheduleManager token={token} projectId={projectId} onSaved={async () => { setFolders(await getProjectFolders(token, projectId)); await onProjectUpdated(); }} />}
      {error && <div className="error-banner">{error} <button type="button" className="text-button" onClick={() => void loadDetails()}>Retry</button></div>}

      {!canManageProject && myMembership && !loading && (
        <MyMembershipPanel token={token} project={project} membership={myMembership} onRefresh={loadDetails} />
      )}

      {loading ? <div className="loading-state">Loading project workspace…</div> : canViewWorkspace ? (
        <div className="project-detail-grid">
          <section className="dashboard-panel project-folders-panel">
            <div className="dashboard-panel-heading"><div><h2>Folder structure</h2><p>{folders.length} folders in this project</p></div></div>
            {folders.length ? <div className="folder-table folder-tree">
              {rootFolders.map(folder => renderFolder(folder))}
            </div> : <div className="panel-empty">No folders are available in this project.</div>}
          </section>

          {(isAdmin || isCoordinator) && (
            <section className="dashboard-panel project-members-panel">
              <div className="dashboard-panel-heading"><div><h2>Project members</h2><p>{members.length} active members · {isAdmin ? "Admin-managed membership" : "Members available for role assignment"}</p></div></div>
              {isAdmin && project.status === "DRAFT" && (
                <>
                  <div className="add-member-form">
                    <UserPicker token={token} projectId={projectId} selectedUser={selectedMember} onSelect={setSelectedMember} disabled={memberActionBusy} />
                    <button type="button" onClick={() => void handleAddMember()} disabled={memberActionBusy || !selectedMember}>
                      {memberActionBusy ? "Please wait…" : "Add member"}
                    </button>
                  </div>
                  <p className="project-create-notice">Add active organization users here. The Coordinator can then assign them to the template work roles.</p>
                </>
              )}
              {memberActionError && isAdmin && <div className="error-banner">{memberActionError}</div>}
              {members.length ? <div className="member-list">{members.map(member => (
                <div className="member-row" key={member.id}>
                  <span className="member-avatar">{member.full_name.trim().slice(0, 1).toUpperCase()}</span>
                  <div><strong>{member.full_name}</strong><small>{member.email} · Project member</small></div>
                  <span className="member-status">{member.status}</span>
                </div>
              ))}</div> : <div className="panel-empty">{isAdmin ? "No project members have been added yet. Add members when the project team is ready." : "The Admin has not added project members yet."}</div>}
              {isCoordinator && project.status === "DRAFT" && <ProjectRoleAssignmentManager token={token} projectId={projectId} members={members} onChanged={async () => { setFolders(await getProjectFolders(token, projectId)); }} />}
            </section>
          )}

          {isCoordinator && membershipRequests.length > 0 && (
            <section className="dashboard-panel membership-requests-panel">
              <div className="dashboard-panel-heading"><div><h2>Membership requests</h2><p>Leave and rejoin requests awaiting review</p></div><span className="approval-count">{membershipRequests.length}</span></div>
              <div className="member-list">{membershipRequests.map(request => (
                <MembershipRequestReview key={request.id} request={request} folders={folders} members={members} busy={memberActionBusy} onDecision={handleMembershipDecision} />
              ))}</div>
            </section>
          )}

          <section className="dashboard-panel project-documents-panel">
            <div className="dashboard-panel-heading"><div><h2>Documents</h2><p>Files shared in accessible project folders</p></div></div>
            {documents.length ? <div className="document-list">{documents.map(document => {
              const currentVersion = document.versions.find(version => version.is_current);
              return (
                <div className="document-row" key={document.id}>
                  <span className="document-icon">▤</span>
                  <div className="document-main">
                    <strong>{document.display_name}</strong>
                    <small>{folderById.get(document.folder_id)?.name ?? "Project folder"} · {currentVersion ? `v${currentVersion.version_number}` : "No version"} · {currentVersion?.scan_status ?? "Unknown scan status"}</small>
                  </div>
                  <span className={currentVersion?.bytes_available ? "document-state available" : "document-state"}>{currentVersion?.bytes_available ? "Available" : "Unavailable"}</span>
                </div>
              );
            })}</div> : <div className="panel-empty">No documents have been uploaded to this project yet.</div>}
          </section>
        </div>
      ) : !loading && !error ? (
        <div className="panel-empty former-member-notice">Your previous membership is retained for history. Project folders and documents are hidden until a rejoin request is approved and the Coordinator assigns your work again.</div>
      ) : null}
    </section>
  );
}
