import { useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import PageContext from "../../../shared/components/PageContext";
import {
  createProject, getEligibleCoordinators, getProjectTemplates, searchEligibleProjectMembers,
  type CoordinatorOption, type ProjectTemplateOption, type ProjectUserOption,
} from "../api/projectApi";
import "./ProjectCreatePage.css";

export default function ProjectCreatePage({ token, onCreated }: { token: string; onCreated: (projectId: string) => Promise<void> | void }) {
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<ProjectTemplateOption[]>([]);
  const [users, setUsers] = useState<CoordinatorOption[]>([]);
  const [memberQuery, setMemberQuery] = useState("");
  const [memberResults, setMemberResults] = useState<ProjectUserOption[]>([]);
  const [selectedMembers, setSelectedMembers] = useState<ProjectUserOption[]>([]);
  const [loadingMembers, setLoadingMembers] = useState(false);
  const [memberSearchError, setMemberSearchError] = useState("");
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
      .then(([templateItems, userItems]) => {
        if (!active) return;
        const published = templateItems.filter(item => item.is_active && item.versions.some(version => version.status === "PUBLISHED"));
        setTemplates(published);
        setUsers(userItems);
        const firstVersion = published[0]?.versions.find(version => version.status === "PUBLISHED");
        if (firstVersion) setTemplateVersionId(firstVersion.id);
        if (userItems[0]) setCoordinatorId(userItems[0].id);
      })
      .catch(reason => setError(reason instanceof Error ? reason.message : "Could not load project setup options"))
      .finally(() => { if (active) setLoadingOptions(false); });
    return () => { active = false; };
  }, [token]);

  useEffect(() => {
    const term = memberQuery.trim();
    if (term.length < 2) {
      setMemberResults([]);
      setLoadingMembers(false);
      setMemberSearchError("");
      return;
    }
    let active = true;
    const timeout = window.setTimeout(async () => {
      setLoadingMembers(true);
      setMemberSearchError("");
      try {
        const results = await searchEligibleProjectMembers(token, term);
        if (active) setMemberResults(results.filter(person => person.id !== coordinatorId && !selectedMembers.some(selected => selected.id === person.id)));
      } catch (reason) {
        if (active) setMemberSearchError(reason instanceof Error ? reason.message : "Could not search organization users");
      } finally {
        if (active) setLoadingMembers(false);
      }
    }, 300);
    return () => { active = false; window.clearTimeout(timeout); };
  }, [token, memberQuery, coordinatorId, selectedMembers]);

  const selectedTemplate = useMemo(
    () => templates.find(template => template.versions.some(version => version.id === templateVersionId)),
    [templates, templateVersionId],
  );

  function addMember(person: ProjectUserOption) {
    setSelectedMembers(current => current.some(item => item.id === person.id) ? current : [...current, person]);
    setMemberResults(current => current.filter(item => item.id !== person.id));
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!templateVersionId || !coordinatorId || !name.trim() || !projectCode.trim() || !startDate) {
      setError("Complete all required project details before continuing.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const project = await createProject(token, {
        project_code: projectCode.trim(), name: name.trim(), description: description.trim() || null,
        template_version_id: templateVersionId, start_date: startDate, coordinator_user_id: coordinatorId,
        initial_member_user_ids: selectedMembers.map(member => member.id),
      });
      await onCreated(project.id);
      navigate(`/projects/${project.id}`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not create project");
    } finally { setSaving(false); }
  }

  return <section className="page project-create-page">
    <PageContext title="Projects" />
    <Link className="back-link" to="/projects">← Back to projects</Link>
    <div className="page-heading"><div><div className="eyebrow">PROJECT SETUP</div><h1>Create project</h1><p className="muted">Select a published template, enter project details and add the members who will work on this project. The Coordinator will configure roles and schedules after creation.</p></div></div>
    {error && <div className="error-banner">{error}</div>}
    {loadingOptions ? <div className="loading-state">Loading templates and users…</div> : <form className="project-create-form" onSubmit={handleSubmit}>
      <section className="project-create-section">
        <div className="project-create-section-heading"><span>01</span><div><h2>Project details</h2><p>Choose the published template, organization and project ownership.</p></div></div>
        <div className="project-create-fields">
          <label>Published template<select required value={templateVersionId} onChange={event => setTemplateVersionId(event.target.value)}><option value="">Select a template version</option>{templates.flatMap(template => template.versions.filter(version => version.status === "PUBLISHED").map(version => <option key={version.id} value={version.id}>{template.name} · v{version.version_number}</option>))}</select></label>
          <label>Organization<input value="Current organization" readOnly aria-readonly="true" /></label>
          <label>Project Coordinator<select required value={coordinatorId} onChange={event => { setCoordinatorId(event.target.value); setSelectedMembers(current => current.filter(member => member.id !== event.target.value)); }}><option value="">Select a Coordinator</option>{users.map(person => <option key={person.id} value={person.id}>{person.full_name} · {person.email}</option>)}</select></label>
          <label>Project code<input required minLength={2} maxLength={50} value={projectCode} onChange={event => setProjectCode(event.target.value)} placeholder="e.g. BRG-2027-001" /></label>
          <label>Project name<input required minLength={2} maxLength={180} value={name} onChange={event => setName(event.target.value)} placeholder="Enter project name" /></label>
          <label>Project start date<input required type="date" value={startDate} onChange={event => setStartDate(event.target.value)} /></label>
          <label className="project-create-full">Description <span className="optional-label">Optional</span><textarea maxLength={5000} rows={4} value={description} onChange={event => setDescription(event.target.value)} placeholder="Add a short project summary" /></label>
        </div>
        {!templates.length && <p className="project-create-notice">No published templates are available. Complete a template before creating a project.</p>}
        {!users.length && <p className="project-create-notice">No active organization users were found. An active Coordinator is required.</p>}
        {selectedTemplate && <div className="project-create-selection"><strong>{selectedTemplate.name}</strong><span>Selected template</span></div>}
      </section>
      <section className="project-create-section">
        <div className="project-create-section-heading"><span>02</span><div><h2>Project members</h2><p>Choose the active users who will participate in this project. The Coordinator assigns them to work roles later.</p></div></div>
        <label className="project-member-search-label">Search organization users<input type="search" value={memberQuery} onChange={event => setMemberQuery(event.target.value)} placeholder="Enter at least 2 characters from name or email…" disabled={saving} /></label>
        {memberQuery.trim().length === 1 && <p className="user-picker-hint">Enter at least 2 characters to search.</p>}
        {loadingMembers && <p className="user-picker-hint">Searching active users…</p>}
        {memberSearchError && <p className="user-picker-error">{memberSearchError}</p>}
        {!loadingMembers && !memberSearchError && memberQuery.trim().length >= 2 && memberResults.length === 0 && <p className="user-picker-hint">No additional active users found.</p>}
        {memberResults.length > 0 && <div className="project-member-picker">{memberResults.map(person => <button type="button" className="project-member-option" key={person.id} onClick={() => addMember(person)} disabled={saving}>
          <span className="project-member-option-avatar">{person.full_name.slice(0, 1).toUpperCase()}</span><span className="project-member-option-details"><strong>{person.full_name}</strong><small>{person.email}</small></span><span className="project-member-option-check">Add member +</span>
        </button>)}</div>}
        <div className="project-member-picker-summary"><span>Selected members</span><strong>{selectedMembers.length}</strong></div>
        {selectedMembers.length > 0 ? <div className="project-member-picker">{selectedMembers.map(person => <div className="project-member-option selected" key={person.id}>
          <span className="project-member-option-avatar">{person.full_name.slice(0, 1).toUpperCase()}</span><span className="project-member-option-details"><strong>{person.full_name}</strong><small>{person.email}</small></span>
          <button type="button" className="user-picker-clear" onClick={() => setSelectedMembers(current => current.filter(item => item.id !== person.id))} disabled={saving} aria-label={`Remove ${person.full_name}`}>×</button>
        </div>)}</div> : <p className="user-picker-hint">No members selected yet. You can select members now or create the project without them.</p>}
      </section>
      <div className="project-create-footer"><p>New projects are created in <strong>Draft</strong> status. Coordinator setup—including work-role assignments, folder schedules, dependencies and Key Persons—happens after creation.</p><div>
        <Link className="project-create-cancel" to="/projects">Cancel</Link>
        <button className="primary-button project-create-submit" type="submit" disabled={saving || !templates.length || !users.length || !templateVersionId || !coordinatorId}>{saving ? "Creating…" : "Create project"}</button>
      </div></div>
    </form>}
  </section>;
}
