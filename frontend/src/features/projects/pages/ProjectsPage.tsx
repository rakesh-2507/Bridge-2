import { useState } from "react";
import type { Project } from "../types";
import PageContext from "../../../shared/components/PageContext";
import StatusPill from "../../../shared/components/StatusPill";
import { Link } from "react-router-dom";

function ProjectCard({ project, isAdmin, deleting, onRequestDelete }: { project: Project; isAdmin: boolean; deleting: boolean; onRequestDelete: () => void }) {
  const progress = project.progress_percentage;
  return (
    <article className="project-card">
      <div className="project-card-top"><span className="project-code">{project.project_code}</span><StatusPill status={project.status} /></div>
      <h3><Link className="project-title-link" to={`/projects/${project.id}`}>{project.name}</Link></h3>
      <p>{project.description || "No project description has been added."}</p>
      <div className="project-meta"><span>Start date</span><strong>{new Date(`${project.start_date}T00:00:00`).toLocaleDateString()}</strong></div>
      <div className="progress-heading"><span>Overall progress</span><strong>{progress === null ? "Not available" : `${progress}%`}</strong></div>
      <div className="progress-track"><div className="progress-value" style={{ width: `${progress ?? 0}%` }} /></div>
      {isAdmin && project.status === "DRAFT" && (
        <div className="project-card-actions">
          <button type="button" className="project-delete-trigger" onClick={onRequestDelete} disabled={deleting}>
            <span aria-hidden="true">⌫</span> Delete draft
          </button>
          {deleting && <span className="project-delete-pending">Deleting…</span>}
        </div>
      )}
    </article>
  );
}

export default function ProjectsPage({ projects, loading, error, onRetry, isAdmin, onCreate, onDelete }: { projects: Project[]; loading: boolean; error: string; onRetry: () => void; isAdmin: boolean; onCreate: () => void; onDelete: (projectId: string) => Promise<void> }) {
  const [confirmProject, setConfirmProject] = useState<Project | null>(null);
  const [deletingId, setDeletingId] = useState("");
  const [deleteError, setDeleteError] = useState("");

  async function confirmDeletion() {
    if (!confirmProject) return;
    setDeletingId(confirmProject.id);
    setDeleteError("");
    try {
      await onDelete(confirmProject.id);
      setConfirmProject(null);
    } catch (cause) {
      setDeleteError(cause instanceof Error ? cause.message : "Could not delete this draft project.");
    } finally {
      setDeletingId("");
    }
  }

  return (
    <section className="page">
      <PageContext title="Projects" />
      <div className="page-heading"><div><div className="eyebrow">DELIVERY WORKSPACE</div><h1>Projects</h1><p className="muted">Track project status, ownership and delivery progress.</p></div><div className="projects-heading-actions">{isAdmin && <button className="primary-button projects-create-button" onClick={onCreate}>＋ Create project</button>}<div className="heading-count">{projects.length} projects</div></div></div>
      {error && <div className="error-banner">{error} <button className="text-button" onClick={onRetry}>Retry</button></div>}
      {deleteError && <div className="error-banner">{deleteError}</div>}
      {confirmProject && (
        <div className="project-delete-backdrop" role="presentation" onMouseDown={event => { if (event.target === event.currentTarget && !deletingId) setConfirmProject(null); }}>
          <section className="project-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-project-title">
            <div className="project-delete-icon" aria-hidden="true">!</div>
            <h2 id="delete-project-title">Delete draft project?</h2>
            <p><strong>{confirmProject.name}</strong> ({confirmProject.project_code}) will be permanently deleted, including its generated folder structure, draft schedule and selected members.</p>
            <p className="project-delete-note">This action cannot be undone. Projects with documents or recorded work activity cannot be deleted.</p>
            {deleteError && <div className="error-banner">{deleteError}</div>}
            <div className="project-delete-dialog-actions">
              <button type="button" className="secondary-button" onClick={() => setConfirmProject(null)} disabled={!!deletingId}>Keep project</button>
              <button type="button" className="danger-button" onClick={() => void confirmDeletion()} disabled={!!deletingId}>{deletingId ? "Deleting…" : "Delete permanently"}</button>
            </div>
          </section>
        </div>
      )}
      {loading ? <div className="loading-state">Loading projects…</div> : projects.length ? <div className="project-grid">{projects.map(project => <ProjectCard key={project.id} project={project} isAdmin={isAdmin} deleting={deletingId === project.id} onRequestDelete={() => { setDeleteError(""); setConfirmProject(project); }} />)}</div> : !error && <div className="empty-state"><div className="empty-icon">▦</div><h2>No projects yet</h2><p>Projects you can access will appear here.</p>{isAdmin && <button className="primary-button projects-create-button" onClick={onCreate}>Create your first project</button>}</div>}
    </section>
  );
}
