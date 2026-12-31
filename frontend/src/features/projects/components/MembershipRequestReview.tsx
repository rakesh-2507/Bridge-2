import { useState } from "react";
import type { ProjectFolder, ProjectMember, MembershipRequest } from "../types";

export default function MembershipRequestReview({ request, folders, members, busy, onDecision }: {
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
  const requestedMember = members.find(member => member.user_id === request.user_id);
  const replacementsReady = requiredFolders.every(folder => Boolean(replacements[folder.id]));
  return (
    <div className="membership-request-row">
      <div className="membership-request-info">
        <strong>{request.request_type} request</strong>
        <small>{requestedMember ? `${requestedMember.full_name} · ${requestedMember.email}` : `User ID: ${request.user_id}`}</small>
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
                return <option key={item.id} value={item.project_member_id}>{member?.full_name ?? item.project_member_id}</option>;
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
