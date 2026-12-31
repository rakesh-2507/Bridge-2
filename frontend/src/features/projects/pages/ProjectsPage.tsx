import type { Project } from "../types";
import PageContext from "../../../shared/components/PageContext";
import StatusPill from "../../../shared/components/StatusPill";
import { Link } from "react-router-dom";

function ProjectCard({ project }: { project: Project }) {
  const progress = project.progress_percentage;
  return (
    <article className="project-card">
      <div className="project-card-top"><span className="project-code">{project.project_code}</span><StatusPill status={project.status} /></div>
      <h3><Link className="project-title-link" to={`/projects/${project.id}`}>{project.name}</Link></h3>
      <p>{project.description || "No project description has been added."}</p>
      <div className="project-meta"><span>Start date</span><strong>{new Date(`${project.start_date}T00:00:00`).toLocaleDateString()}</strong></div>
      <div className="progress-heading"><span>Overall progress</span><strong>{progress === null ? "Not available" : `${progress}%`}</strong></div>
      <div className="progress-track"><div className="progress-value" style={{ width: `${progress ?? 0}%` }} /></div>
    </article>
  );
}

export default function ProjectsPage({ projects, loading, error, onRetry, isAdmin, onCreate }: { projects: Project[]; loading: boolean; error: string; onRetry: () => void; isAdmin: boolean; onCreate: () => void }) {
  return (
    <section className="page">
      <PageContext title="Projects" />
      <div className="page-heading"><div><div className="eyebrow">DELIVERY WORKSPACE</div><h1>Projects</h1><p className="muted">Track project status, ownership and delivery progress.</p></div><div className="projects-heading-actions">{isAdmin && <button className="primary-button projects-create-button" onClick={onCreate}>＋ Create project</button>}<div className="heading-count">{projects.length} projects</div></div></div>
      {error && <div className="error-banner">{error} <button className="text-button" onClick={onRetry}>Retry</button></div>}
      {loading ? <div className="loading-state">Loading projects…</div> : projects.length ? <div className="project-grid">{projects.map(project => <ProjectCard key={project.id} project={project} />)}</div> : !error && <div className="empty-state"><div className="empty-icon">▦</div><h2>No projects yet</h2><p>Projects you can access will appear here.</p>{isAdmin && <button className="primary-button projects-create-button" onClick={onCreate}>Create your first project</button>}</div>}
    </section>
  );
}
