import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import PageContext from "../../../shared/components/PageContext";
import { getTemplates, type ProjectTemplate } from "../api/templatesApi";
import "./TemplatesPage.css";

export default function TemplateLibraryPage({ token }: { token: string }) {
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<ProjectTemplate[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    getTemplates(token)
      .then(items => { if (active) setTemplates(items); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : "Could not load templates"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  return (
    <section className="page templates-page">
      <PageContext title="Templates" />
      <div className="page-heading">
        <div><div className="eyebrow">PROJECT BLUEPRINTS</div><h1>Templates</h1><p className="muted">Manage reusable folder structures and work-role blueprints for new projects.</p></div>
        <button className="primary-button templates-create-trigger" type="button" onClick={() => navigate("/templates/create")}>＋ Create template</button>
      </div>
      {error && <div className="error-banner">{error}</div>}
      {loading ? <div className="loading-state">Loading templates…</div> : !templates.length ? (
        <div className="empty-state"><div className="empty-icon">▤</div><h2>No templates yet</h2><p>Create your first template to define a standard project structure.</p><button className="primary-button" type="button" onClick={() => navigate("/templates/create")}>Create template</button></div>
      ) : (
        <div className="template-library-grid">
          {templates.map(template => {
            const published = template.versions.filter(item => item.status === "PUBLISHED").length;
            const archived = template.versions.filter(item => item.status === "ARCHIVED").length;
            const draft = template.versions.some(item => item.status === "DRAFT");
            return (
              <button type="button" className="template-library-card" key={template.id} onClick={() => navigate("/templates/" + template.id)}>
                <div className="template-library-card-top"><span className="template-card-icon">▤</span><span className={"template-state " + (template.is_active ? "active" : "inactive")}>{template.is_active ? "Active" : "Inactive"}</span></div>
                <h2>{template.name}</h2>
                <p>{template.description || "No description provided."}</p>
                <div className="template-library-card-meta"><span>{published} published</span><span>{archived} archived</span>{draft && <span className="template-draft-label">Draft in progress</span>}</div>
                <div className="template-library-card-footer"><span>Open template</span><span>→</span></div>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
