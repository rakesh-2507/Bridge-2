import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import PageContext from "../../../shared/components/PageContext";
import {
  addTemplateRoleRequirement,
  archiveTemplateVersion,
  createTemplate,
  createTemplateFolder,
  createTemplateVersion,
  createTemplateWorkRole,
  getTemplateVersion,
  getTemplates,
  publishTemplateVersion,
  setTemplateActive,
  type ProjectTemplate,
  type TemplateFolder,
  type TemplateVersionDetail,
} from "../api/templatesApi";
import "./TemplatesPage.css";

export default function TemplatesPage({ token }: { token: string }) {
  const navigate = useNavigate();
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
  const [createdTemplateReady, setCreatedTemplateReady] = useState(false);
  const [templateName, setTemplateName] = useState("");
  const [templateDescription, setTemplateDescription] = useState("");
  const [folderName, setFolderName] = useState("");
  const [folderDescription, setFolderDescription] = useState("");
  const [folderParentId, setFolderParentId] = useState("");
  const [workRoleName, setWorkRoleName] = useState("");
  const [workRoleDescription, setWorkRoleDescription] = useState("");
  const [requirementRoles, setRequirementRoles] = useState<Record<string, string>>({});
  const [requirementRequired, setRequirementRequired] = useState<Record<string, boolean>>({});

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
      .then(detail => { if (active) setVersion(detail); })
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : "Could not load template version"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [selectedTemplateId, selectedVersionId, token]);

  async function refreshVersion() {
    await loadTemplates(selectedTemplateId);
    if (selectedTemplateId && selectedVersionId) {
      const detail = await getTemplateVersion(token, selectedTemplateId, selectedVersionId);
      setVersion(detail);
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

  async function handleFinishTemplate() {
    if (!selectedTemplate || !version) return;
    if (!version.folders.length) {
      setError("Add at least one folder before finishing the template.");
      return;
    }
    if (!version.work_roles.length) {
      setError("Add at least one work role before finishing the template.");
      return;
    }
    if (!version.folders.some(folder => folder.required_roles.length > 0)) {
      setError("Map at least one work role to a folder before finishing the template.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await publishTemplateVersion(token, selectedTemplate.id, version.id);
      await loadTemplates(selectedTemplate.id);
      const detail = await getTemplateVersion(token, selectedTemplate.id, version.id);
      setVersion(detail);
      setShowCreate(false);
      setWizardStep(1);
      setCreatedTemplateReady(true);
      setNotice("Template created successfully.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not finish template creation");
    } finally {
      setBusy(false);
    }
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
        <div><div className="eyebrow">PROJECT BLUEPRINTS</div><h1>Templates</h1><p className="muted">Define reusable folder structures and work roles before creating projects.</p></div>
        <button className="primary-button templates-create-trigger" type="button" onClick={() => { setCreatedTemplateReady(false); setShowCreate(value => !value); }}>{showCreate ? "Close form" : "＋ New template"}</button>
      </div>
      {error && <div className="error-banner">{error} <button className="text-button" type="button" onClick={() => void refreshVersion()}>Retry</button></div>}
      {notice && <div className="templates-notice">{notice}{createdTemplateReady && <button type="button" className="primary-button" onClick={() => navigate("/projects/create")}>Continue to project setup</button>}</div>}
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
          <div className="templates-wizard-actions"><button type="button" className="templates-secondary-button" onClick={() => setWizardStep(2)}>Back</button><button type="button" className="primary-button" disabled={!version?.work_roles.length} onClick={() => void handleFinishTemplate()} disabled={busy}>Finish and create template</button></div>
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
                <div className="templates-section-heading"><div><h2>Version {version.version_number}</h2><p>{version.status === "DRAFT" ? "Template setup is completed in the creation wizard." : "Created templates are available for project setup."}</p></div><div className="templates-version-actions">{version.status === "PUBLISHED" && <button className="templates-secondary-button" type="button" disabled={busy} onClick={() => void runAction(() => archiveTemplateVersion(token, selectedTemplate.id, version.id), "Template version archived.")}>Archive version</button>}</div></div>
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
                        <label>Work role<select value={requirementRoles[folder.id] ?? ""} onChange={event => setRequirementRoles(current => ({ ...current, [folder.id]: event.target.value }))}><option value="">Select role</option>{version.work_roles.map(role => <option key={role.id} value={role.id}>{role.name}</option>)}</select></label><label className="template-required-toggle"><input type="checkbox" checked={requirementRequired[folder.id] ?? true} onChange={event => setRequirementRequired(current => ({ ...current, [folder.id]: event.target.checked }))} /> Required</label><button type="button" className="templates-small-button" disabled={busy || !version.work_roles.length} onClick={() => void handleAddRequirement(folder)}>Map role</button>
                      </div>
                      <div className="template-folder-tags">{folder.required_roles.map(item => <span key={item.work_role_id}>{version.work_roles.find(role => role.id === item.work_role_id)?.name ?? "Work role"} · {item.is_required ? "Required" : "Optional"}</span>)}</div>
                    </article>)}</div> : <div className="panel-empty">Add at least one folder to this template version.</div>}
                  </section>

                  <div className="templates-builder-side">
                    <section className="dashboard-panel templates-builder-panel">
                      <div className="dashboard-panel-heading"><div><h3>Work roles</h3><p>Responsibilities assigned to project members</p></div></div>
                      <form className="templates-role-form" onSubmit={handleAddRole}><input required value={workRoleName} onChange={event => setWorkRoleName(event.target.value)} placeholder="Role name" maxLength={120} /><input value={workRoleDescription} onChange={event => setWorkRoleDescription(event.target.value)} placeholder="Description (optional)" maxLength={5000} /><button type="submit" disabled={busy}>Add role</button></form>
                      {version.work_roles.length ? <div className="template-role-list">{version.work_roles.map(role => <div key={role.id}><strong>{role.name}</strong><small>{role.description || "No description"}</small></div>)}</div> : <div className="panel-empty">No work roles defined yet.</div>}
                    </section>

                  </div>
                </div>}
                {version.status !== "DRAFT" && <div className="dashboard-panel templates-readonly-panel"><div className="dashboard-panel-heading"><div><h3>Published structure</h3><p>{version.folders.length} folders · {version.work_roles.length} work roles</p></div></div><div className="template-folder-list">{version.folders.map(folder => <div className="template-folder-item" key={folder.id}><div className="template-folder-title" style={{ paddingLeft: `${(folderDepths.get(folder.id) ?? 0) * 17}px` }}><span className="folder-symbol">▰</span><div><strong>{folder.name}</strong><small>Folder structure</small></div></div><div className="template-folder-tags">{folder.required_roles.map(item => <span key={item.work_role_id}>{version.work_roles.find(role => role.id === item.work_role_id)?.name ?? "Role"} · {item.is_required ? "Required" : "Optional"}</span>)}</div></div>)}</div></div>}
              </div>}
            </>}
          </div>
        </div>
      )}
    </section>
  );
}
