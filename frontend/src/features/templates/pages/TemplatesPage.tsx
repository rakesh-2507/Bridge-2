import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import PageContext from "../../../shared/components/PageContext";
import {
  addTemplateDependency,
  addTemplateRoleRequirement,
  archiveTemplateVersion,
  createTemplate,
  createTemplateFolder,
  createTemplateVersion,
  createTemplateWorkRole,
  getTemplateVersion,
  getTemplates,
  publishTemplateVersion,
  saveTemplateFolderSchedule,
  setTemplateActive,
  type ProjectTemplate,
  type TemplateFolder,
  type TemplateVersionDetail,
} from "../api/templatesApi";
import "./TemplatesPage.css";

export default function TemplatesPage({ token }: { token: string }) {
  const [templates, setTemplates] = useState<ProjectTemplate[]>([]);
  const [selectedTemplateId, setSelectedTemplateId] = useState("");
  const [selectedVersionId, setSelectedVersionId] = useState("");
  const [version, setVersion] = useState<TemplateVersionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [wizardStep, setWizardStep] = useState<1 | 2 | 3>(1);
  const [templateName, setTemplateName] = useState("");
  const [templateDescription, setTemplateDescription] = useState("");
  const [folderName, setFolderName] = useState("");
  const [folderDescription, setFolderDescription] = useState("");
  const [folderParentId, setFolderParentId] = useState("");
  const [workRoleName, setWorkRoleName] = useState("");
  const [workRoleDescription, setWorkRoleDescription] = useState("");
  const [durations, setDurations] = useState<Record<string, string>>({});
  const [requirementRoles, setRequirementRoles] = useState<Record<string, string>>({});
  const [requirementRequired, setRequirementRequired] = useState<Record<string, boolean>>({});
  const [predecessorId, setPredecessorId] = useState("");
  const [successorId, setSuccessorId] = useState("");
  const [lagDays, setLagDays] = useState("0");

  const selectedTemplate = templates.find(item => item.id === selectedTemplateId) ?? null;

  const loadTemplates = useCallback(async (preferredTemplateId?: string) => {
    const items = await getTemplates(token);
    setTemplates(items);
    const nextTemplateId = preferredTemplateId && items.some(item => item.id === preferredTemplateId)
      ? preferredTemplateId
      : selectedTemplateId && items.some(item => item.id === selectedTemplateId)
        ? selectedTemplateId
        : items[0]?.id ?? "";
    setSelectedTemplateId(nextTemplateId);
    const nextTemplate = items.find(item => item.id === nextTemplateId);
    const nextVersion = nextTemplate?.versions.find(item => item.status === "DRAFT")
      ?? nextTemplate?.versions.find(item => item.status === "PUBLISHED")
      ?? nextTemplate?.versions[0];
    setSelectedVersionId(nextVersion?.id ?? "");
  }, [selectedTemplateId, token]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    getTemplates(token)
      .then(items => {
        if (!active) return;
        setTemplates(items);
        const first = items[0];
        setSelectedTemplateId(first?.id ?? "");
        const selected = first?.versions.find(item => item.status === "DRAFT")
          ?? first?.versions.find(item => item.status === "PUBLISHED")
          ?? first?.versions[0];
        setSelectedVersionId(selected?.id ?? "");
      })
      .catch(cause => setError(cause instanceof Error ? cause.message : "Could not load templates"))
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [token]);

  useEffect(() => {
    let active = true;
    if (!selectedTemplateId || !selectedVersionId) {
      setVersion(null);
      return;
    }
    setLoading(true);
    getTemplateVersion(token, selectedTemplateId, selectedVersionId)
      .then(detail => { if (active) { setVersion(detail); setDurations(Object.fromEntries(detail.folders.map(folder => [folder.id, String(folder.schedule?.duration_days ?? "")]))); } })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : "Could not load template version"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [selectedTemplateId, selectedVersionId, token]);

  async function refreshVersion() {
    await loadTemplates(selectedTemplateId);
    if (selectedTemplateId && selectedVersionId) {
      const detail = await getTemplateVersion(token, selectedTemplateId, selectedVersionId);
      setVersion(detail);
      setDurations(Object.fromEntries(detail.folders.map(folder => [folder.id, String(folder.schedule?.duration_days ?? "")])));
    }
  }

  async function runAction(action: () => Promise<unknown>, successMessage: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      await refreshVersion();
      setNotice(successMessage);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The operation could not be completed");
    } finally {
      setBusy(false);
    }
  }

  function handleSelectTemplate(template: ProjectTemplate) {
    setSelectedTemplateId(template.id);
    const nextVersion = template.versions.find(item => item.status === "DRAFT")
      ?? template.versions.find(item => item.status === "PUBLISHED")
      ?? template.versions[0];
    setSelectedVersionId(nextVersion?.id ?? "");
  }

  async function handleCreateTemplate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const created = await createTemplate(token, { name: templateName.trim(), description: templateDescription.trim() || null });
      setTemplateName("");
      setTemplateDescription("");
      setWizardStep(2);
      await loadTemplates(created.id);
      const draft = created.versions.find(item => item.status === "DRAFT");
      if (draft) setSelectedVersionId(draft.id);
      setNotice("Step 1 complete. Add the folder and subfolder structure.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create template");
    } finally {
      setBusy(false);
    }
  }

  async function handleCreateVersion() {
    if (!selectedTemplate) return;
    setBusy(true);
    setError("");
    try {
      const created = await createTemplateVersion(token, selectedTemplate.id);
      await loadTemplates(selectedTemplate.id);
      setSelectedVersionId(created.id);
      setNotice(`Draft version ${created.version_number} created.`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create template version");
    } finally {
      setBusy(false);
    }
  }

  async function handleAddFolder(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedTemplate || !version) return;
    await runAction(async () => {
      await createTemplateFolder(token, selectedTemplate.id, version.id, {
        name: folderName.trim(),
        description: folderDescription.trim() || null,
        parent_folder_id: folderParentId || null,
        sort_order: version.folders.length,
      });
      setFolderName("");
      setFolderDescription("");
      setFolderParentId("");
    }, "Folder added to the draft template.");
  }

  async function handleAddRole(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedTemplate || !version) return;
    await runAction(async () => {
      await createTemplateWorkRole(token, selectedTemplate.id, version.id, {
        name: workRoleName.trim(),
        description: workRoleDescription.trim() || null,
      });
      setWorkRoleName("");
      setWorkRoleDescription("");
    }, "Work role added to the draft template.");
  }

  async function handleSaveDuration(folder: TemplateFolder) {
    if (!selectedTemplate || !version) return;
    const duration = Number(durations[folder.id]);
    if (!Number.isInteger(duration) || duration <= 0) {
      setError("Schedule duration must be a positive whole number of days.");
      return;
    }
    await runAction(
      () => saveTemplateFolderSchedule(token, selectedTemplate.id, version.id, folder.id, duration),
      `Schedule saved for ${folder.name}.`,
    );
  }

  async function handleAddRequirement(folder: TemplateFolder) {
    if (!selectedTemplate || !version) return;
    const roleId = requirementRoles[folder.id];
    if (!roleId) {
      setError("Select a work role before adding a folder requirement.");
      return;
    }
    await runAction(
      () => addTemplateRoleRequirement(token, selectedTemplate.id, version.id, folder.id, roleId, requirementRequired[folder.id] ?? true),
      `Role requirement added to ${folder.name}.`,
    );
  }

  async function handleAddDependency(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedTemplate || !version) return;
    await runAction(
      () => addTemplateDependency(token, selectedTemplate.id, version.id, {
        predecessor_folder_id: predecessorId,
        successor_folder_id: successorId,
        dependency_type: "FS",
        lag_days: Number(lagDays),
      }),
      "Finish-to-Start dependency added.",
    );
    setPredecessorId("");
    setSuccessorId("");
    setLagDays("0");
  }

  const folderDepths = useMemo(() => {
    if (!version) return new Map<string, number>();
    const byId = new Map(version.folders.map(folder => [folder.id, folder]));
    const result = new Map<string, number>();
    for (const folder of version.folders) {
      let depth = 0;
      let parentId = folder.parent_folder_id;
      const seen = new Set<string>([folder.id]);
      while (parentId && byId.has(parentId) && !seen.has(parentId)) {
        seen.add(parentId);
        depth += 1;
        parentId = byId.get(parentId)?.parent_folder_id ?? null;
      }
      result.set(folder.id, depth);
    }
    return result;
  }, [version]);

  return (
    <section className="page templates-page">
      <PageContext title="Templates" />
      <div className="page-heading">
        <div><div className="eyebrow">PROJECT BLUEPRINTS</div><h1>Templates</h1><p className="muted">Define reusable folder structures, work roles, schedules and dependencies before creating projects.</p></div>
        <button className="primary-button templates-create-trigger" type="button" onClick={() => setShowCreate(value => !value)}>{showCreate ? "Close form" : "＋ New template"}</button>
      </div>
      {error && <div className="error-banner">{error} <button className="text-button" type="button" onClick={() => void refreshVersion()}>Retry</button></div>}
      {notice && <div className="templates-notice">{notice}</div>}
      {showCreate && <section className="dashboard-panel templates-create-form templates-wizard">
        <div className="templates-wizard-progress">
          {[["1", "Template details"], ["2", "Folders"], ["3", "Work roles"]].map(([number, label], index) => <div key={number} className={wizardStep === index + 1 ? "templates-wizard-step active" : wizardStep > index + 1 ? "templates-wizard-step complete" : "templates-wizard-step"}><span>{number}</span><strong>{label}</strong></div>)}
        </div>
        {wizardStep === 1 && <form onSubmit={handleCreateTemplate}>
          <div className="templates-inline-fields"><label>Template name<input required minLength={2} maxLength={180} value={templateName} onChange={event => setTemplateName(event.target.value)} placeholder="e.g. Website Delivery" /></label><label>Description<input maxLength={5000} value={templateDescription} onChange={event => setTemplateDescription(event.target.value)} placeholder="What projects use this template?" /></label><button className="primary-button" type="submit" disabled={busy}>{busy ? "Creating…" : "Continue to folders"}</button></div>
        </form>}
        {wizardStep === 2 && <div className="templates-wizard-content">
          <div><h3>Step 2 · Create folders and subfolders</h3><p>Add root folders first, then choose a parent to create nested subfolders.</p></div>
          {version && <form className="templates-add-form" onSubmit={handleAddFolder}>
            <input required value={folderName} onChange={event => setFolderName(event.target.value)} placeholder="Folder or subfolder name" maxLength={180} />
            <select value={folderParentId} onChange={event => setFolderParentId(event.target.value)}><option value="">Root folder</option>{version.folders.map(folder => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select>
            <input value={folderDescription} onChange={event => setFolderDescription(event.target.value)} placeholder="Description (optional)" maxLength={5000} />
            <button type="submit" disabled={busy}>Add folder</button>
          </form>}
          <div className="templates-wizard-folder-list">{version?.folders.map(folder => <div key={folder.id} style={{ paddingLeft: folder.parent_folder_id ? 20 : 0 }}>↳ {folder.name}{folder.parent_folder_id ? " · Subfolder" : " · Root"}</div>)}</div>
          <div className="templates-wizard-actions"><button type="button" className="templates-secondary-button" onClick={() => setWizardStep(1)}>Back</button><button type="button" className="primary-button" disabled={!version?.folders.length} onClick={() => setWizardStep(3)}>Continue to roles</button></div>
        </div>}
        {wizardStep === 3 && <div className="templates-wizard-content">
          <div><h3>Step 3 · Define work roles and map them to folders</h3><p>Create the work roles, then assign one or more roles to each folder as required or optional.</p></div>
          {version && <>
            <form className="templates-role-form" onSubmit={handleAddRole}><input required value={workRoleName} onChange={event => setWorkRoleName(event.target.value)} placeholder="Work role name" maxLength={120} /><input value={workRoleDescription} onChange={event => setWorkRoleDescription(event.target.value)} placeholder="Description (optional)" maxLength={5000} /><button type="submit" disabled={busy}>Add role</button></form>
            <div className="templates-wizard-role-list">{version.work_roles.map(role => <span key={role.id}>{role.name}</span>)}</div>
            {version.work_roles.length > 0 && version.folders.map(folder => <div className="templates-wizard-map-row" key={folder.id}><strong>{folder.name}</strong><select value={requirementRoles[folder.id] ?? ""} onChange={event => setRequirementRoles(current => ({ ...current, [folder.id]: event.target.value }))}><option value="">Select work role</option>{version.work_roles.map(role => <option key={role.id} value={role.id}>{role.name}</option>)}</select><label><input type="checkbox" checked={requirementRequired[folder.id] ?? true} onChange={event => setRequirementRequired(current => ({ ...current, [folder.id]: event.target.checked }))} /> Required</label><button type="button" className="templates-small-button" disabled={busy || !requirementRoles[folder.id]} onClick={() => void handleAddRequirement(folder)}>Map role</button><small>{folder.required_roles.map(item => version.work_roles.find(role => role.id === item.work_role_id)?.name).filter(Boolean).join(", ") || "No roles mapped yet"}</small></div>)}
          </>}
          <div className="templates-wizard-actions"><button type="button" className="templates-secondary-button" onClick={() => setWizardStep(2)}>Back</button><button type="button" className="primary-button" disabled={!version?.work_roles.length} onClick={() => { setShowCreate(false); setWizardStep(1); setNotice("Template structure and work-role setup saved as a draft. Review and publish the version when ready."); }}>Finish template setup</button></div>
        </div>}
      </section>}

      {loading && !templates.length ? <div className="loading-state">Loading templates…</div> : !templates.length ? <div className="empty-state"><div className="empty-icon">▤</div><h2>No templates yet</h2><p>Create a template to define the standard project folder and role structure.</p></div> : (
        <div className="templates-workspace">
          <aside className="dashboard-panel templates-sidebar">
            <div className="dashboard-panel-heading"><div><h2>Template library</h2><p>{templates.length} templates</p></div></div>
            <div className="templates-library-list">{templates.map(template => <button key={template.id} type="button" className={selectedTemplateId === template.id ? "template-library-item selected" : "template-library-item"} onClick={() => handleSelectTemplate(template)}><span><strong>{template.name}</strong><small>{template.versions.length} versions · {template.is_active ? "Available" : "Inactive"}</small></span><span className="template-library-arrow">›</span></button>)}</div>
          </aside>

          <div className="templates-editor">
            {selectedTemplate && <>
              <section className="dashboard-panel templates-editor-header">
                <div className="templates-editor-title"><div><div className="eyebrow">TEMPLATE</div><h2>{selectedTemplate.name}</h2><p>{selectedTemplate.description || "No description provided."}</p></div><span className={selectedTemplate.is_active ? "template-state active" : "template-state inactive"}>{selectedTemplate.is_active ? "Active" : "Inactive"}</span></div>
                <div className="templates-version-controls"><label>Version<select value={selectedVersionId} onChange={event => setSelectedVersionId(event.target.value)}>{selectedTemplate.versions.map(item => <option key={item.id} value={item.id}>v{item.version_number} · {item.status}</option>)}</select></label><button type="button" className="templates-secondary-button" disabled={busy} onClick={() => void handleCreateVersion()}>＋ New version</button><button type="button" className="templates-secondary-button" disabled={busy} onClick={() => void runAction(() => setTemplateActive(token, selectedTemplate.id, !selectedTemplate.is_active), selectedTemplate.is_active ? "Template deactivated." : "Template activated.")}>{selectedTemplate.is_active ? "Deactivate" : "Activate"}</button></div>
              </section>

              {version && <div className="templates-version-body">
                <div className="templates-section-heading"><div><h2>Version {version.version_number}</h2><p>{version.status === "DRAFT" ? "Draft versions can be edited. Published versions are immutable." : "Published versions are immutable and can be selected when creating projects."}</p></div><div className="templates-version-actions">{version.status === "DRAFT" && <button className="primary-button" type="button" disabled={busy} onClick={() => void runAction(() => publishTemplateVersion(token, selectedTemplate.id, version.id), "Template version published.")}>Publish version</button>}{version.status === "PUBLISHED" && <button className="templates-secondary-button" type="button" disabled={busy} onClick={() => void runAction(() => archiveTemplateVersion(token, selectedTemplate.id, version.id), "Template version archived.")}>Archive version</button>}</div></div>
                {version.status === "DRAFT" && <div className="templates-builder-grid">
                  <section className="dashboard-panel templates-builder-panel templates-folders-panel">
                    <div className="dashboard-panel-heading"><div><h3>Folder hierarchy</h3><p>{version.folders.length} folders · nested structure</p></div></div>
                    <form className="templates-add-form" onSubmit={handleAddFolder}>
                      <input required value={folderName} onChange={event => setFolderName(event.target.value)} placeholder="New folder name" maxLength={180} />
                      <select value={folderParentId} onChange={event => setFolderParentId(event.target.value)}><option value="">Root folder</option>{version.folders.map(folder => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select>
                      <input value={folderDescription} onChange={event => setFolderDescription(event.target.value)} placeholder="Description (optional)" maxLength={5000} />
                      <button type="submit" disabled={busy}>Add folder</button>
                    </form>
                    {version.folders.length ? <div className="template-folder-list">{version.folders.map(folder => <article className="template-folder-item" key={folder.id}>
                      <div className="template-folder-title" style={{ paddingLeft: `${(folderDepths.get(folder.id) ?? 0) * 17}px` }}><span className="folder-symbol">{folder.parent_folder_id ? "↳" : "▰"}</span><div><strong>{folder.name}</strong><small>{folder.description || "No description"}</small></div></div>
                      <div className="template-folder-config">
                        <label>Duration (days)<input type="number" min="1" max="36500" value={durations[folder.id] ?? ""} onChange={event => setDurations(current => ({ ...current, [folder.id]: event.target.value }))} /></label><button type="button" className="templates-small-button" disabled={busy} onClick={() => void handleSaveDuration(folder)}>Save</button>
                        <label>Work role<select value={requirementRoles[folder.id] ?? ""} onChange={event => setRequirementRoles(current => ({ ...current, [folder.id]: event.target.value }))}><option value="">Select role</option>{version.work_roles.map(role => <option key={role.id} value={role.id}>{role.name}</option>)}</select></label><label className="template-required-toggle"><input type="checkbox" checked={requirementRequired[folder.id] ?? true} onChange={event => setRequirementRequired(current => ({ ...current, [folder.id]: event.target.checked }))} /> Required</label><button type="button" className="templates-small-button" disabled={busy || !version.work_roles.length} onClick={() => void handleAddRequirement(folder)}>Map role</button>
                      </div>
                      <div className="template-folder-tags">{folder.schedule ? <span>{folder.schedule.duration_days} days</span> : <span className="missing">Schedule missing</span>}{folder.required_roles.map(item => <span key={item.work_role_id}>{version.work_roles.find(role => role.id === item.work_role_id)?.name ?? "Work role"} · {item.is_required ? "Required" : "Optional"}</span>)}</div>
                    </article>)}</div> : <div className="panel-empty">Add at least one folder to this template version.</div>}
                  </section>

                  <div className="templates-builder-side">
                    <section className="dashboard-panel templates-builder-panel">
                      <div className="dashboard-panel-heading"><div><h3>Work roles</h3><p>Responsibilities assigned to project members</p></div></div>
                      <form className="templates-role-form" onSubmit={handleAddRole}><input required value={workRoleName} onChange={event => setWorkRoleName(event.target.value)} placeholder="Role name" maxLength={120} /><input value={workRoleDescription} onChange={event => setWorkRoleDescription(event.target.value)} placeholder="Description (optional)" maxLength={5000} /><button type="submit" disabled={busy}>Add role</button></form>
                      {version.work_roles.length ? <div className="template-role-list">{version.work_roles.map(role => <div key={role.id}><strong>{role.name}</strong><small>{role.description || "No description"}</small></div>)}</div> : <div className="panel-empty">No work roles defined yet.</div>}
                    </section>

                    <section className="dashboard-panel templates-builder-panel">
                      <div className="dashboard-panel-heading"><div><h3>Folder dependencies</h3><p>Finish-to-Start only in the first release</p></div></div>
                      <form className="templates-dependency-form" onSubmit={handleAddDependency}>
                        <label>Predecessor<select required value={predecessorId} onChange={event => setPredecessorId(event.target.value)}><option value="">Select folder</option>{version.folders.map(folder => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select></label>
                        <label>Successor<select required value={successorId} onChange={event => setSuccessorId(event.target.value)}><option value="">Select folder</option>{version.folders.map(folder => <option key={folder.id} value={folder.id}>{folder.name}</option>)}</select></label>
                        <label>Lag (days)<input type="number" min="0" max="36500" value={lagDays} onChange={event => setLagDays(event.target.value)} /></label>
                        <button type="submit" disabled={busy || !version.folders.length || predecessorId === successorId}>Add dependency</button>
                      </form>
                      {version.dependencies.length ? <div className="template-dependency-list">{version.dependencies.map((dependency, index) => <div key={`${dependency.predecessor_folder_id}-${dependency.successor_folder_id}-${index}`}><strong>{version.folders.find(folder => folder.id === dependency.predecessor_folder_id)?.name ?? "Folder"}</strong><span>→</span><strong>{version.folders.find(folder => folder.id === dependency.successor_folder_id)?.name ?? "Folder"}</strong><small>FS · {dependency.lag_days} day lag</small></div>)}</div> : <div className="panel-empty">No dependencies configured.</div>}
                    </section>
                  </div>
                </div>}
                {version.status !== "DRAFT" && <div className="dashboard-panel templates-readonly-panel"><div className="dashboard-panel-heading"><div><h3>Published structure</h3><p>{version.folders.length} folders · {version.work_roles.length} work roles · {version.dependencies.length} dependencies</p></div></div><div className="template-folder-list">{version.folders.map(folder => <div className="template-folder-item" key={folder.id}><div className="template-folder-title" style={{ paddingLeft: `${(folderDepths.get(folder.id) ?? 0) * 17}px` }}><span className="folder-symbol">▰</span><div><strong>{folder.name}</strong><small>{folder.schedule?.duration_days ?? "No"} day schedule</small></div></div><div className="template-folder-tags">{folder.required_roles.map(item => <span key={item.work_role_id}>{version.work_roles.find(role => role.id === item.work_role_id)?.name ?? "Role"} · {item.is_required ? "Required" : "Optional"}</span>)}</div></div>)}</div></div>}
              </div>}
            </>}
          </div>
        </div>
      )}
    </section>
  );
}
