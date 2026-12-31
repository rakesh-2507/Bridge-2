import { useCallback, useEffect, useState } from "react";
import type { Project, ProjectMember, MembershipRequest } from "../types";
import {
  getMyMembershipRequests,
  requestProjectLeave,
  requestProjectRejoin,
  withdrawMyMembershipRequest,
} from "../api/projectApi";

export default function MyMembershipPanel({
  token,
  project,
  membership,
  onRefresh,
}: {
  token: string;
  project: Project;
  membership: ProjectMember;
  onRefresh: () => Promise<void> | void;
}) {
  const [requests, setRequests] = useState<MembershipRequest[]>([]);
  const [reason, setReason] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadRequests = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setRequests(await getMyMembershipRequests(token, project.id));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load your membership history");
    } finally {
      setLoading(false);
    }
  }, [project.id, token]);

  useEffect(() => { void loadRequests(); }, [loadRequests]);

  const pendingRequest = requests.find(request => request.status === "PENDING");
  const isActive = membership.status === "ACTIVE";
  const canLeave = isActive && ["DRAFT", "ACTIVE"].includes(project.status);
  const canRejoin = !isActive && ["ACTIVE", "ON_HOLD"].includes(project.status);
  const requestLabel = isActive ? "Leave project" : "Request to rejoin";

  async function handleSubmit() {
    const normalizedReason = reason.trim();
    if (normalizedReason.length < 5) {
      setError("Please provide a reason of at least five characters.");
      return;
    }
    setBusy(true);
    setError("");
    try {
      if (isActive) await requestProjectLeave(token, project.id, normalizedReason);
      else await requestProjectRejoin(token, project.id, normalizedReason);
      setReason("");
      await loadRequests();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not submit your membership request");
    } finally {
      setBusy(false);
    }
  }

  async function handleWithdraw(requestId: string) {
    setBusy(true);
    setError("");
    try {
      await withdrawMyMembershipRequest(token, project.id, requestId);
      await loadRequests();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not withdraw your request");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="dashboard-panel my-membership-panel">
      <div className="dashboard-panel-heading">
        <div>
          <h2>My project membership</h2>
          <p>Membership status, requests and request history</p>
        </div>
        <div className="membership-heading-actions">
          <span className={`membership-state ${isActive ? "is-active" : "is-inactive"}`}>{membership.status}</span>
          <button type="button" className="text-button" onClick={() => void onRefresh()}>Refresh status</button>
        </div>
      </div>

      {pendingRequest ? (
        <div className="membership-pending">
          <div>
            <strong>{pendingRequest.request_type === "LEAVE" ? "Leave request pending" : "Rejoin request pending"}</strong>
            <p>{pendingRequest.reason}</p>
            <small>Submitted {new Date(pendingRequest.created_at).toLocaleString()}</small>
          </div>
          <button type="button" className="membership-withdraw-button" disabled={busy} onClick={() => void handleWithdraw(pendingRequest.id)}>
            {busy ? "Please wait…" : "Withdraw request"}
          </button>
        </div>
      ) : (
        <div className="membership-request-form">
          <p>{isActive
            ? "You can ask the project Coordinator to approve your departure. Your membership remains active until the request is approved."
            : "You can ask the project Coordinator to restore your membership. Work and folder access will be restored only after approval and new assignments."}</p>
          <label htmlFor="membership-request-reason">Reason</label>
          <textarea
            id="membership-request-reason"
            value={reason}
            onChange={event => setReason(event.target.value)}
            rows={3}
            maxLength={1000}
            placeholder={isActive ? "Explain why you need to leave this project…" : "Explain why you would like to rejoin…"}
            disabled={busy || (!canLeave && !canRejoin)}
          />
          <div className="membership-request-submit-row">
            <small>{!canLeave && !canRejoin
              ? isActive ? "Leave requests are unavailable in the current project state." : "Rejoin requests are available only while the project is Active or On Hold."
              : "Minimum 5 characters · Maximum 1,000 characters"}</small>
            <button type="button" disabled={busy || (!canLeave && !canRejoin) || reason.trim().length < 5} onClick={() => void handleSubmit()}>
              {busy ? "Please wait…" : requestLabel}
            </button>
          </div>
        </div>
      )}

      {error && <div className="error-banner">{error} <button type="button" className="text-button" onClick={() => void loadRequests()}>Retry</button></div>}

      <div className="membership-history">
        <div className="membership-history-heading"><strong>Request history</strong><button type="button" className="text-button" onClick={() => void loadRequests()}>Refresh</button></div>
        {loading ? <div className="panel-empty">Loading membership history…</div> : requests.length ? requests.map(request => (
          <article className="membership-history-row" key={request.id}>
            <div>
              <strong>{request.request_type === "LEAVE" ? "Leave request" : "Rejoin request"}</strong>
              <p>{request.reason}</p>
              {request.review_note && <small>Coordinator note: {request.review_note}</small>}
              <time>{new Date(request.created_at).toLocaleString()}</time>
            </div>
            <span className={`membership-history-status status-${request.status.toLowerCase()}`}>{request.status}</span>
          </article>
        )) : <div className="panel-empty">You have not submitted any membership requests.</div>}
      </div>
    </section>
  );
}
