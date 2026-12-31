import { useCallback, useEffect, useState } from "react";
import type { Project } from "../types";
import {
  activateProject,
  completeProject,
  getProjectLifecycleHistory,
  holdProject,
  resumeProject,
  type ProjectLifecycleAuditItem,
} from "../api/projectApi";
import "./ProjectLifecyclePanel.css";

function formatDate(value: string) {
  return new Date(value).toLocaleString();
}

export default function ProjectLifecyclePanel({ token, project, canActivate, onUpdated }: {
  token: string;
  project: Project;
  canActivate: boolean;
  onUpdated: () => Promise<void> | void;
}) {
  const [history, setHistory] = useState<ProjectLifecycleAuditItem[]>([]);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyLoading, setHistoryLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadHistory = useCallback(async () => {
    setHistoryLoading(true);
    setError("");
    try {
      setHistory(await getProjectLifecycleHistory(token, project.id));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load lifecycle history");
    } finally {
      setHistoryLoading(false);
    }
  }, [project.id, token]);

  useEffect(() => {
    if (historyOpen) void loadHistory();
  }, [historyOpen, loadHistory]);

  async function runAction(action: () => Promise<Project>) {
    setBusy(true);
    setError("");
    try {
      await action();
      await onUpdated();
      if (historyOpen) await loadHistory();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Project status could not be changed");
    } finally {
      setBusy(false);
    }
  }

  const isDraft = project.status === "DRAFT";
  const isActive = project.status === "ACTIVE";
  const isOnHold = project.status === "ON_HOLD";
  const canComplete = project.progress_percentage === 100;

  return <section className="project-lifecycle-panel">
    <div className="project-lifecycle-copy">
      <div><span className="eyebrow">PROJECT LIFECYCLE</span><h2>Project controls</h2></div>
      <p>{isDraft ? (canActivate ? "Complete work-role assignments, folder schedules, dependencies and Key Person assignments before activating this project." : "The project has been created. The assigned Coordinator will configure work roles, folder schedules, dependencies and Key Persons before activation.") : isActive ? "The project is active and its schedule is running." : isOnHold ? "The project is paused. Resume when work can continue." : "This project is in a terminal state."}</p>
    </div>
    <div className="project-lifecycle-actions">
      {isDraft && canActivate && <button className="primary-button" disabled={busy} onClick={() => void runAction(() => activateProject(token, project.id))}>{busy ? "Please wait…" : "Activate project"}</button>}
      {isActive && <><button className="secondary-button" disabled={busy} onClick={() => void runAction(() => holdProject(token, project.id))}>Put on hold</button><button className="primary-button" disabled={busy || !canComplete} title={!canComplete ? "Calculated project progress must reach 100%" : "Complete project"} onClick={() => void runAction(() => completeProject(token, project.id))}>Complete project</button></>}
      {isOnHold && <button className="primary-button" disabled={busy} onClick={() => void runAction(() => resumeProject(token, project.id))}>Resume project</button>}
      <button className="lifecycle-history-toggle" onClick={() => setHistoryOpen(value => !value)}>{historyOpen ? "Hide history" : "View history"}</button>
    </div>
    {error && <div className="error-banner project-lifecycle-error">{error}</div>}
    {historyOpen && <div className="project-lifecycle-history">
      {historyLoading ? <p className="muted">Loading lifecycle history…</p> : history.length ? history.map(item => <div className="lifecycle-history-row" key={item.id}><div><strong>{item.from_status.replaceAll("_", " ")} → {item.to_status.replaceAll("_", " ")}</strong>{item.reason && <p>{item.reason}</p>}</div><time>{formatDate(item.occurred_at)}</time></div>) : <p className="muted">No lifecycle transitions have been recorded yet.</p>}
      {!historyLoading && <button className="text-button" onClick={() => void loadHistory()}>Refresh history</button>}
    </div>}
  </section>;
}
