import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import PageContext from "../../../shared/components/PageContext";
import { createProject, getEligibleCoordinators, getProjectTemplates, type CoordinatorOption, type ProjectTemplateOption } from "../api/projectApi";
import "./ProjectCreatePage.css";

export default function ProjectCreatePage({ token, onCreated }: { token: string; onCreated: (projectId: string) => Promise<void> | void }) {
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<ProjectTemplateOption[]>([]);
  const [coordinators, setCoordinators] = useState<CoordinatorOption[]>([]);
  const [projectCode, setProjectCode] = useState("");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [templateVersionId, setTemplateVersionId] = useState("");
  const [startDate, setStartDate] = useState(new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10));
  const [coordinatorId, setCoordinatorId] = useState("");
  const [loadingOptions, setLoadingOptions] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([getProjectTemplates(token), getEligibleCoordinators(token)])
      .then(([templateItems, coordinatorItems]) => {
        if (!active) return;
        const published = templateItems.filter(item => item.is_active && item.versions.some(version => version.status === "PUBLISHED"));
        setTemplates(published);
        setCoordinators(coordinatorItems);
        const firstVersion = published[0]?.versions.find(version => version.status === "PUBLISHED");
        if (firstVersion) setTemplateVersionId(firstVersion.id);
        if (coordinatorItems[0]) setCoordinatorId(coordinatorItems[0].id);
      })
      .catch(reason => setError(reason instanceof Error ? reason.message : "Could not load project setup options"))
      .finally(() => { if (active) setLoadingOptions(false); });
    return () => { active = false; };
  }, [token]);

  const selectedTemplate = useMemo(
    () => templates.find(template => template.versions.some(version => version.id === templateVersionId)),
    [templates, templateVersionId],
  );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    try {
      const project = await createProject(token, {
        project_code: projectCode.trim(),
        name: name.trim(),
        description: description.trim() || null,
        template_version_id: templateVersionId,
        start_date: startDate,
        coordinator_user_id: coordinatorId,
      });
      await onCreated(project.id);
      navigate(`/projects/${project.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create project");
    } finally {
      setSaving(false);
    }
  }

  return <section className="page project-create-page">
    <PageContext title="Projects" />
    <Link className="back-link" to="/projects">← Back to projects</Link>
    <div className="page-heading"><div><div className="eyebrow">PROJECT SETUP</div><h1>Create project</h1><p className="muted">Start a project from a published template and assign its Coordinator.</p></div></div>
    {error && <div className="error-banner">{error}</div>}
    {loadingOptions ? <div className="loading-state">Loading templates and Coordinators…</div> : <form className="project-create-form" onSubmit={handleSubmit}>
      <section className="project-create-section">
        <div className="project-create-section-heading"><span>01</span><div><h2>Project details</h2><p>Enter the project identity and planned start date.</p></div></div>
        <div className="project-create-fields">
          <label>Project code<input required minLength={2} maxLength={50} value={projectCode} onChange={event => setProjectCode(event.target.value)} placeholder="e.g. BRG-2027-001" /></label>
          <label>Project name<input required minLength={2} maxLength={180} value={name} onChange={event => setName(event.target.value)} placeholder="Enter project name" /></label>
          <label className="project-create-full">Description <span className="optional-label">Optional</span><textarea maxLength={5000} rows={4} value={description} onChange={event => setDescription(event.target.value)} placeholder="Add a short project summary" /></label>
          <label>Planned start date<input required type="date" value={startDate} onChange={event => setStartDate(event.target.value)} /></label>
        </div>
      </section>
      <section className="project-create-section">
        <div className="project-create-section-heading"><span>02</span><div><h2>Template and ownership</h2><p>Only published template versions and active organization users are available for Coordinator assignment.</p></div></div>
        <div className="project-create-fields">
          <label>Published template<select required value={templateVersionId} onChange={event => setTemplateVersionId(event.target.value)}><option value="">Select a template version</option>{templates.flatMap(template => template.versions.filter(version => version.status === "PUBLISHED").map(version => <option key={version.id} value={version.id}>{template.name} · v{version.version_number}</option>))}</select></label>
          <label>Project Coordinator<select required value={coordinatorId} onChange={event => setCoordinatorId(event.target.value)}><option value="">Select a Coordinator</option>{coordinators.map(person => <option key={person.id} value={person.id}>{person.full_name} · {person.email}</option>)}</select></label>
        </div>
        {!templates.length && <p className="project-create-notice">No published templates are available. Publish a template before creating a project.</p>}
        {!coordinators.length && <p className="project-create-notice">No active organization users were found. Create an active user before continuing.</p>}
        {selectedTemplate && <div className="project-create-selection"><strong>{selectedTemplate.name}</strong><span>Selected template</span></div>}
      </section>
      <div className="project-create-footer"><p>New projects are created in <strong>Draft</strong> status. Setup validations determine when they can become Active.</p><div><Link className="project-create-cancel" to="/projects">Cancel</Link><button className="primary-button project-create-submit" type="submit" disabled={saving || !templates.length || !coordinators.length || !templateVersionId || !coordinatorId}>{saving ? "Creating…" : "Create project"}</button></div></div>
    </form>}
  </section>;
}
