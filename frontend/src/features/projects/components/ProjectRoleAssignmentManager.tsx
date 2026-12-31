import { useCallback, useEffect, useState } from "react";
import type { ProjectMember } from "../types";
import {
  assignProjectWorkRole,
  getProjectWorkRoles,
  type ProjectRoleAssignmentItem,
  type ProjectWorkRole,
} from "../api/projectApi";

export default function ProjectRoleAssignmentManager({
  token,
  projectId,
  members,
  onChanged,
}: {
  token: string;
  projectId: string;
  members: ProjectMember[];
  onChanged: () => Promise<void> | void;
}) {
  const [roles, setRoles] = useState<ProjectWorkRole[]>([]);
  const [assignments, setAssignments] = useState<ProjectRoleAssignmentItem[]>([]);
  const [memberId, setMemberId] = useState("");
  const [roleId, setRoleId] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await getProjectWorkRoles(token, projectId);
      setRoles(data.roles);
      setAssignments(data.assignments);
      setRoleId(current => data.roles.some(role => role.id === current) ? current : data.roles[0]?.id ?? "");
      setMemberId(current => members.some(member => member.id === current) ? current : members[0]?.id ?? "");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load project work roles");
    } finally {
      setLoading(false);
    }
  }, [members, projectId, token]);

  useEffect(() => { void load(); }, [load]);

  async function handleAssign() {
    if (!memberId || !roleId) return;
    setBusy(true);
    setError("");
    try {
      await assignProjectWorkRole(token, projectId, memberId, roleId);
      await load();
      await onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not assign work role");
    } finally {
      setBusy(false);
    }
  }

  const activeAssignments = assignments.filter(item => item.status === "ACTIVE");

  return (
    <section className="project-role-manager">
      <div className="project-role-manager-heading"><div><strong>Work role assignments</strong><small>Assign template-defined responsibilities to project members. Folder access is generated from the template mappings.</small></div><button type="button" className="text-button" onClick={() => void load()}>Refresh</button></div>
      {error && <div className="folder-assignment-error">{error}</div>}
      {loading ? <div className="panel-empty">Loading work roles…</div> : !roles.length ? <div className="panel-empty">This template has no work roles. Add work roles and folder mappings in Templates before project setup.</div> : (
        <>
          <div className="project-role-assignment-form">
            <select aria-label="Project member" value={memberId} onChange={event => setMemberId(event.target.value)}>
              <option value="">Select member</option>
              {members.map(member => <option key={member.id} value={member.id}>{member.full_name} · {member.email}</option>)}
            </select>
            <select aria-label="Template work role" value={roleId} onChange={event => setRoleId(event.target.value)}>
              {roles.map(role => <option key={role.id} value={role.id}>{role.name}</option>)}
            </select>
            <button type="button" disabled={busy || !memberId || !roleId} onClick={() => void handleAssign()}>{busy ? "Assigning…" : "Assign role"}</button>
          </div>
          {activeAssignments.length ? <div className="project-role-assignment-list">{activeAssignments.map(item => <div key={item.id}><div><strong>{item.member_name}</strong><small>{item.member_email}</small></div><span>{item.work_role_name}</span></div>)}</div> : <div className="panel-empty">No work roles have been assigned yet.</div>}
        </>
      )}
    </section>
  );
}
