import { useState } from "react";
import { getFolderAssignmentHistory } from "../api/projectApi";
import type { FolderAssignmentHistoryItem } from "../types";

export default function FolderAssignmentHistory({ token, projectId, folderId }: {
  token: string;
  projectId: string;
  folderId: string;
}) {
  const [expanded, setExpanded] = useState(false);
  const [items, setItems] = useState<FolderAssignmentHistoryItem[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  async function loadHistory() {
    setLoading(true);
    setError("");
    try {
      setItems(await getFolderAssignmentHistory(token, projectId, folderId));
      setLoaded(true);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load assignment history");
    } finally {
      setLoading(false);
    }
  }

  async function toggleHistory() {
    const nextExpanded = !expanded;
    setExpanded(nextExpanded);
    if (nextExpanded && !loaded && !loading) await loadHistory();
  }

  function formatDate(value: string | null) {
    if (!value) return "—";
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
  }

  return (
    <div className="folder-assignment-history">
      <button
        type="button"
        className="folder-action-link"
        aria-expanded={expanded}
        aria-controls={`folder-assignment-history-${folderId}`}
        onClick={() => void toggleHistory()}
      >
        {expanded ? "Hide assignment history" : "View assignment history"}
      </button>
      {expanded && (
        <div id={`folder-assignment-history-${folderId}`} className="folder-assignment-history-content">
          {loading && <div className="loading-state">Loading assignment history…</div>}
          {error && (
            <div className="folder-assignment-error">
              {error}{" "}
              <button type="button" className="folder-action-link" disabled={loading} onClick={() => void loadHistory()}>
                Retry
              </button>
            </div>
          )}
          {!loading && !error && items.length === 0 && (
            <div className="folder-assignment-empty">No assignment history is available for this folder.</div>
          )}
          {!loading && items.length > 0 && (
            <div className="folder-assignment-list">
              {items.map(item => (
                <div className="folder-assignment-item" key={item.id}>
                  <span className="folder-assignment-user">{item.member_name || item.member_user_id}</span>
                  <span className={item.status === "ACTIVE" ? "assignment-tag" : "member-status"}>
                    {item.status === "ACTIVE" ? "Active" : "Revoked"}
                  </span>
                  {item.status === "ACTIVE" && item.is_key_person && (
                    <span className="key-person-tag">Current Key Person</span>
                  )}
                  <div className="folder-assignment-history-dates">
                    <small>Assigned: {formatDate(item.assigned_at)}</small>
                    {item.ended_at && <small>Ended: {formatDate(item.ended_at)}</small>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
