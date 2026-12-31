import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import PageContext from "../../../shared/components/PageContext";
import { archiveTemplateVersion, deleteTemplate, getTemplateVersion, getTemplates, setTemplateActive, type ProjectTemplate, type TemplateFolder, type TemplateVersionDetail } from "../api/templatesApi";
import "./TemplatesPage.css";

function buildFolderTree(folders: TemplateFolder[]) {
  const children = new Map<string | null, TemplateFolder[]>();
  folders.forEach(folder => {
    const parentId = folder.parent_folder_id && folders.some(item => item.id === folder.parent_folder_id)
      ? folder.parent_folder_id : null;
    children.set(parentId, [...(children.get(parentId) ?? []), folder]);
  });
  children.forEach(items => items.sort((a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name)));
  const result: Array<{ folder: TemplateFolder; depth: number; hasChildren: boolean }> = [];
  const visited = new Set<string>();
  const walk = (parentId: string | null, depth: number) => {
    (children.get(parentId) ?? []).forEach(folder => {
      if (visited.has(folder.id)) return;
      visited.add(folder.id);
      result.push({ folder, depth, hasChildren: (children.get(folder.id) ?? []).length > 0 });
      walk(folder.id, depth + 1);
    });
  };
  walk(null, 0);
  folders.forEach(folder => {
    if (!visited.has(folder.id)) {
      result.push({ folder, depth: 0, hasChildren: (children.get(folder.id) ?? []).length > 0 });
      walk(folder.id, 1);
    }
  });
  return result;
}

export default function TemplateViewPage({ token }: { token: string }) {
  const { templateId = "" } = useParams();
  const navigate = useNavigate();
  const [template, setTemplate] = useState<ProjectTemplate | null>(null);
  const [version, setVersion] = useState<TemplateVersionDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const folders = useMemo(() => buildFolderTree(version?.folders ?? []), [version]);

  const reload = useCallback(async () => {
    const items = await getTemplates(token);
    const current = items.find(item => item.id === templateId) ?? null;
    if (!current) throw new Error("Template not found.");
    setTemplate(current);
    const selected = current.versions.find(item => item.status === "DRAFT")
      ?? current.versions.find(item => item.status === "PUBLISHED")
      ?? current.versions[0];
    setVersion(selected ? await getTemplateVersion(token, current.id, selected.id) : null);
  }, [templateId, token]);

  useEffect(() => {
    let active = true;
    setLoading(true);
    reload()
      .catch(cause => { if (active) setError(cause instanceof Error ? cause.message : "Could not load template"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [reload]);

  async function handleDeleteTemplate() {
    if (!template) return;
    const confirmed = window.confirm(
      `Permanently delete "${template.name}" and all of its template versions, folders, subfolders, work roles, schedules and mappings? This cannot be undone. Templates already used by projects cannot be deleted.`,
    );
    if (!confirmed) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await deleteTemplate(token, template.id);
      navigate("/templates", { replace: true });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The template could not be deleted");
    } finally {
      setBusy(false);
    }
  }

  async function runAction(action: () => Promise<unknown>, message: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
      await reload();
      setNotice(message);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The operation could not be completed");
    } finally {
      setBusy(false);
    }
  }

  if (loading) return <section className="page templates-page"><PageContext title="Template" /><div className="loading-state">Loading template…</div></section>;
  if (!template) return <section className="page templates-page"><PageContext title="Template" /><div className="error-banner">{error || "Template not found."}<button className="text-button" type="button" onClick={() => navigate("/templates")}>Back to templates</button></div></section>;

  return (
    <section className="page templates-page">
      <PageContext title="Templates" />
      <button type="button" className="back-link" onClick={() => navigate("/templates")}>← Back to templates</button>
      {error && <div className="error-banner">{error}</div>}
      {notice && <div className="templates-notice">{notice}</div>}
      <section className="dashboard-panel template-view-header">
        <div className="template-view-heading">
          <div><div className="eyebrow">PROJECT BLUEPRINT</div><h1>{template.name}</h1><p className="muted">{template.description || "No description provided."}</p></div>
          <span className={"template-state " + (template.is_active ? "active" : "inactive")}>{template.is_active ? "Active" : "Inactive"}</span>
        </div>
        <div className="template-view-actions">
          <span className="template-version-summary">{version?.status === "DRAFT" ? "Draft setup" : version?.status === "ARCHIVED" ? "Archived version" : "Published template"}</span>
          <button type="button" className="templates-secondary-button" disabled={busy || (!template.is_active && !template.versions.some(item => item.status === "PUBLISHED"))} title={!template.is_active && !template.versions.some(item => item.status === "PUBLISHED") ? "Finish creating the template before activating it." : undefined} onClick={() => void runAction(() => setTemplateActive(token, template.id, !template.is_active), template.is_active ? "Template deactivated." : "Template activated.")}>{template.is_active ? "Deactivate" : "Activate"}</button>
          <button type="button" className="templates-secondary-button template-delete-button" disabled={busy || template.is_active} title={template.is_active ? "Deactivate the template before deleting it." : "Permanently delete this unused template"} onClick={() => void handleDeleteTemplate()}>Delete</button>
          {version?.status === "PUBLISHED" && <button type="button" className="templates-secondary-button template-archive-button" disabled={busy || template.is_active} title={template.is_active ? "Deactivate the template before archiving it." : "Archive the currently published version"} onClick={() => void runAction(() => archiveTemplateVersion(token, template.id, version.id), "Published template version archived.")}>Archive</button>}
        </div>
      </section>
      {version && <div className="template-view-grid">
        <section className="dashboard-panel template-view-folders">
          <div className="dashboard-panel-heading"><div><h2>Folder hierarchy</h2><p>{version.folders.length} folders · {version.work_roles.length} work roles</p></div></div>
          {folders.length ? <div className="template-folder-tree">
            {folders.map(({ folder, depth, hasChildren }) => {
              return <article key={folder.id} className={"template-tree-row template-tree-card " + (depth ? "is-child" : "is-parent")} style={{ marginLeft: depth * 18 }}>
                <span className="template-tree-branch">{depth ? "↳" : "▰"}</span>
                <div className="template-tree-details"><strong>{folder.name}</strong><small>{folder.description || (depth ? "Subfolder" : "Top-level folder")}</small></div>
                <span className="template-tree-kind">{depth ? "Subfolder" : "Parent folder"}</span>
                {hasChildren && <span className="template-tree-count">Contains subfolders</span>}
                <div className="template-folder-tags">{folder.required_roles.map(item => <span key={item.work_role_id}>{version.work_roles.find(role => role.id === item.work_role_id)?.name ?? "Work role"} · {item.is_required ? "Required" : "Optional"}</span>)}</div>
              </article>;
            })}
          </div> : <div className="panel-empty">No folders are defined in this template.</div>}
        </section>
        <section className="dashboard-panel template-view-roles">
          <div className="dashboard-panel-heading"><div><h2>Work roles</h2><p>Responsibilities mapped to folders</p></div></div>
          {version.work_roles.length ? <div className="template-role-list">{version.work_roles.map(role => <div key={role.id}><strong>{role.name}</strong><small>{role.description || "No description provided."}</small></div>)}</div> : <div className="panel-empty">No work roles defined.</div>}
        </section>
      </div>}
    </section>
  );
}
