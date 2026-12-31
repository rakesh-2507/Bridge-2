import { useEffect, useState } from "react";
import {
  getProjectSchedule,
  saveProjectSchedule,
  type ProjectScheduleData,
  type ProjectScheduleDependency,
} from "../api/projectApi";
import "./ProjectScheduleManager.css";

type Props = {
  token: string;
  projectId: string;
  disabled?: boolean;
  onSaved: () => Promise<void> | void;
};

export default function ProjectScheduleManager({ token, projectId, disabled = false, onSaved }: Props) {
  const [schedule, setSchedule] = useState<ProjectScheduleData | null>(null);
  const [dependencies, setDependencies] = useState<ProjectScheduleDependency[]>([]);
  const [predecessorId, setPredecessorId] = useState("");
  const [successorId, setSuccessorId] = useState("");
  const [lagDays, setLagDays] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  async function loadSchedule() {
    setLoading(true);
    setError("");
    try {
      const data = await getProjectSchedule(token, projectId);
      setSchedule({ ...data, folders: data.folders.map(folder => ({ ...folder, duration_days: folder.is_scheduled ? folder.duration_days : 0 })) });
      setDependencies(data.dependencies);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not load project schedule");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { void loadSchedule(); }, [projectId, token]);

  function updateFolder(folderId: string, field: "duration_days" | "planned_start_date", value: string) {
    setSchedule(current => current ? {
      ...current,
      folders: current.folders.map(folder => {
        if (folder.project_folder_id !== folderId) return folder;
        if (field === "duration_days") {
          return { ...folder, duration_days: Math.max(0, Number(value) || 0), is_scheduled: false, planned_end_date: null };
        }
        return { ...folder, planned_start_date: value, is_scheduled: false, planned_end_date: null };
      }),
      calculated_end_date: null,
    } : current);
  }

  function addDependency() {
    if (!predecessorId || !successorId || predecessorId === successorId) return;
    if (dependencies.some(item => item.predecessor_folder_id === predecessorId && item.successor_folder_id === successorId)) {
      setError("This dependency already exists.");
      return;
    }
    setDependencies(current => [...current, {
      predecessor_folder_id: predecessorId,
      successor_folder_id: successorId,
      dependency_type: "FS",
      lag_days: Math.max(0, lagDays),
    }]);
    setPredecessorId("");
    setSuccessorId("");
    setLagDays(0);
    setError("");
  }

  async function handleSave() {
    if (!schedule) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await saveProjectSchedule(token, projectId, {
        folders: schedule.folders.map(folder => ({
          project_folder_id: folder.project_folder_id,
          duration_days: folder.duration_days,
          planned_start_date: folder.planned_start_date || schedule.project_start_date,
        })),
        dependencies,
      });
      await loadSchedule();
      await onSaved();
      setMessage("Project schedule calculated and saved.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not save project schedule");
    } finally {
      setBusy(false);
    }
  }

  const folderName = (id: string) => schedule?.folders.find(folder => folder.project_folder_id === id)?.name ?? "Folder";
  const folderOptions = schedule?.folders ?? [];

  return <section className="dashboard-panel project-schedule-panel">
    <div className="dashboard-panel-heading">
      <div><h2>Project schedule</h2><p>Set folder durations and Finish-to-Start dependencies. Dates are calculated when you save.</p></div>
      {schedule?.calculated_end_date && <span className="member-status">Project finish: {schedule.calculated_end_date}</span>}
    </div>
    {loading ? <div className="loading-state">Loading schedule…</div> : schedule ? <>
      <div className="schedule-folder-list">
        {schedule.folders.map(folder => (
          <div className="schedule-folder-row" key={folder.project_folder_id}>
            <div className="schedule-folder-name"><strong>{folder.name}</strong><small>{folder.parent_folder_id ? "Subfolder" : "Top-level folder"}</small></div>
            <label>Duration (days)
              <input type="number" min="1" max="3650" value={folder.duration_days || ""} disabled={disabled || busy} onChange={event => updateFolder(folder.project_folder_id, "duration_days", event.target.value)} />
            </label>
            <label>Earliest start
              <input type="date" min={schedule.project_start_date} value={folder.planned_start_date} disabled={disabled || busy} onChange={event => updateFolder(folder.project_folder_id, "planned_start_date", event.target.value)} />
            </label>
            <div className="schedule-folder-dates"><small>Calculated finish</small><strong>{folder.planned_end_date ?? "Not calculated"}</strong></div>
          </div>
        ))}
      </div>

      <div className="schedule-dependency-section">
        <div><h3>Finish-to-Start dependencies</h3><p>A successor starts after its predecessor finishes, plus any lag days.</p></div>
        <div className="schedule-dependency-form">
          <label>Predecessor
            <select value={predecessorId} disabled={disabled || busy} onChange={event => setPredecessorId(event.target.value)}>
              <option value="">Select folder</option>
              {folderOptions.map(folder => <option key={folder.project_folder_id} value={folder.project_folder_id}>{folder.name}</option>)}
            </select>
          </label>
          <label>Successor
            <select value={successorId} disabled={disabled || busy} onChange={event => setSuccessorId(event.target.value)}>
              <option value="">Select folder</option>
              {folderOptions.map(folder => <option key={folder.project_folder_id} value={folder.project_folder_id}>{folder.name}</option>)}
            </select>
          </label>
          <label>Lag (days)
            <input type="number" min="0" max="3650" value={lagDays} disabled={disabled || busy} onChange={event => setLagDays(Number(event.target.value))} />
          </label>
          <button type="button" className="secondary-button" disabled={disabled || busy || !predecessorId || !successorId || predecessorId === successorId} onClick={addDependency}>Add dependency</button>
        </div>
        {dependencies.length ? <div className="schedule-dependency-list">{dependencies.map((dependency, index) => (
          <div className="schedule-dependency-row" key={dependency.predecessor_folder_id + dependency.successor_folder_id}>
            <span><strong>{folderName(dependency.predecessor_folder_id)}</strong> → <strong>{folderName(dependency.successor_folder_id)}</strong><small>FS · {dependency.lag_days} lag day(s)</small></span>
            <button type="button" className="text-button" disabled={disabled || busy} onClick={() => setDependencies(current => current.filter((_, itemIndex) => itemIndex !== index))}>Remove</button>
          </div>
        ))}</div> : <div className="panel-empty">No dependencies configured. Folders without predecessors start from their selected earliest date.</div>}
      </div>

      {error && <div className="error-banner">{error}</div>}
      {message && <div className="success-banner">{message}</div>}
      {schedule.folders.some(folder => folder.duration_days < 1) && <p className="muted">Enter a duration greater than zero for every folder before saving the schedule.</p>}
      {!disabled && <div className="schedule-save-row"><span className="muted">Project start: {schedule.project_start_date}</span><button type="button" className="primary-button" disabled={busy || !schedule.folders.length || schedule.folders.some(folder => folder.duration_days < 1)} onClick={() => void handleSave()}>{busy ? "Calculating…" : "Save and calculate schedule"}</button></div>}
    </> : <div className="panel-empty">No official folders are available to schedule.</div>}
  </section>;
}
