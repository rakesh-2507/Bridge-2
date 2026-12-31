import { useState } from "react";
import type { ProjectFolder, ProjectMember } from "../types";
import { addFolderAssignment, setFolderKeyPerson, revokeFolderAssignment } from "../api/projectApi";

export default function FolderAssignmentManager({ token, projectId, folder, members, onChanged }: {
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
              <span className="folder-assignment-user">{member?.full_name ?? assignment.project_member_id}</span>
              {assignment.is_key_person ? <span className="key-person-tag">Key Person</span> : <span className="assignment-tag">Assignee</span>}
              {!assignment.is_key_person && folder.folder_source === "TEMPLATE" && (
                <button className="folder-action-link" disabled={busy} onClick={() => void runAction(() => setFolderKeyPerson(token, projectId, folder.id, assignment.project_member_id))}>Make Key Person</button>
              )}
              {assignment.is_key_person && replacementOptions.length > 0 && (
                <select aria-label={"Replacement Key Person for " + folder.name} value={replacementMemberId} onChange={event => setReplacementMemberId(event.target.value)}>
                  <option value="">Select replacement</option>
                  {replacementOptions.map(option => {
                    const replacement = members.find(item => item.id === option.project_member_id);
                    return <option key={option.id} value={option.project_member_id}>{replacement?.full_name ?? option.project_member_id}</option>;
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
            {availableMembers.map(member => <option key={member.id} value={member.id}>{member.full_name} · {member.email}</option>)}
          </select>
          <button type="submit" disabled={busy}>{busy ? "Saving…" : "Assign member"}</button>
        </form>
      )}
      {folder.folder_source === "TEMPLATE" && !currentKeyPerson && activeAssignments.length > 0 && <small className="key-person-warning">Select a Key Person for this official folder.</small>}
      {error && <div className="folder-assignment-error">{error}</div>}
    </div>
  );
}
