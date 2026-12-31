import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import PageContext from "../../../shared/components/PageContext";
import {
  createAdminUser,
  getAdminUsers,
  getSystemRoles,
  updateAdminUserRoles,
  type AdminUser,
  type SystemRole,
} from "../api/adminUsersApi";
import "./UsersPage.css";

export default function UsersPage({ token }: { token: string }) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [roles, setRoles] = useState<SystemRole[]>([]);
  const [query, setQuery] = useState("");
  const [showInactive, setShowInactive] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [selectedRoles, setSelectedRoles] = useState<string[]>(["PROJECT_MEMBER"]);
  const [editingUserId, setEditingUserId] = useState<string | null>(null);
  const [editingRoles, setEditingRoles] = useState<string[]>([]);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [userResult, roleResult] = await Promise.all([
        getAdminUsers(token, { query, isActive: showInactive ? undefined : true, page: 1, pageSize: 100 }),
        getSystemRoles(token),
      ]);
      setUsers(userResult.items);
      setRoles(roleResult);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load users");
    } finally {
      setLoading(false);
    }
  }, [query, showInactive, token]);

  useEffect(() => { void load(); }, [load]);

  const activeCount = useMemo(() => users.filter(user => user.is_active).length, [users]);

  function toggleRole(roleCode: string, selected: string[], setSelected: (next: string[]) => void) {
    setSelected(selected.includes(roleCode)
      ? selected.filter(item => item !== roleCode)
      : [...selected, roleCode]);
  }

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedRoles.length) {
      setError("Select at least one system role.");
      return;
    }
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      await createAdminUser(token, {
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        system_roles: selectedRoles,
      });
      setFullName("");
      setEmail("");
      setPassword("");
      setSelectedRoles(["PROJECT_MEMBER"]);
      setShowCreate(false);
      setSuccess("User created successfully.");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create user");
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveRoles(userId: string) {
    if (!editingRoles.length) {
      setError("A user must have at least one system role.");
      return;
    }
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      const updated = await updateAdminUserRoles(token, userId, editingRoles);
      setUsers(current => current.map(user => user.id === userId ? updated : user));
      setEditingUserId(null);
      setSuccess("System roles updated.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not update system roles");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="page users-page">
      <PageContext title="Team" />
      <div className="page-heading">
        <div><div className="eyebrow">ORGANIZATION ADMINISTRATION</div><h1>Users</h1><p className="muted">Create organization users and manage their system-level access.</p></div>
        <div className="users-heading-actions"><span className="heading-count">{users.length} shown · {activeCount} active</span><button className="primary-button users-create-trigger" type="button" onClick={() => setShowCreate(value => !value)}>{showCreate ? "Close form" : "＋ Add user"}</button></div>
      </div>

      {error && <div className="error-banner">{error} <button className="text-button" type="button" onClick={() => void load()}>Retry</button></div>}
      {success && <div className="users-success">{success}</div>}

      {showCreate && (
        <form className="dashboard-panel users-create-panel" onSubmit={handleCreate}>
          <div className="dashboard-panel-heading"><div><h2>Create organization user</h2><p>New accounts are active immediately. Passwords must contain at least 12 characters.</p></div></div>
          <div className="users-create-fields">
            <label>Full name<input required minLength={1} maxLength={160} value={fullName} onChange={event => setFullName(event.target.value)} placeholder="Enter full name" /></label>
            <label>Email address<input required type="email" maxLength={255} value={email} onChange={event => setEmail(event.target.value)} placeholder="name@company.com" /></label>
            <label>Password<input required type="password" minLength={12} maxLength={256} value={password} onChange={event => setPassword(event.target.value)} placeholder="At least 12 characters" /></label>
          </div>
          <div className="users-role-picker"><strong>System roles</strong><p>These roles grant organization-level permissions. Project Coordinator and member assignments remain project-specific.</p><div className="users-role-options">
            {roles.map(role => <label key={role.code}><input type="checkbox" checked={selectedRoles.includes(role.code)} onChange={() => toggleRole(role.code, selectedRoles, setSelectedRoles)} /><span><strong>{role.name}</strong><small>{role.description || role.code}</small></span></label>)}
          </div></div>
          <div className="users-form-footer"><small>At least one system role is required.</small><button className="primary-button" type="submit" disabled={saving || !selectedRoles.length}>{saving ? "Creating…" : "Create user"}</button></div>
        </form>
      )}

      <div className="users-toolbar">
        <label className="users-search"><span>⌕</span><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search by name or email" /></label>
        <label className="users-inactive-toggle"><input type="checkbox" checked={showInactive} onChange={event => setShowInactive(event.target.checked)} /> Include inactive users</label>
        <button type="button" className="text-button" onClick={() => void load()}>Refresh</button>
      </div>

      <section className="dashboard-panel users-table-panel">
        <div className="dashboard-panel-heading"><div><h2>Organization users</h2><p>System roles are independent of project work roles.</p></div><span className="heading-count">{users.length} users</span></div>
        {loading ? <div className="panel-empty">Loading users…</div> : users.length ? <div className="users-list">
          {users.map(user => {
            const isEditing = editingUserId === user.id;
            const roleSelection = isEditing ? editingRoles : user.system_roles;
            return <article className="users-row" key={user.id}>
              <div className="users-avatar">{user.full_name.trim().slice(0, 1).toUpperCase()}</div>
              <div className="users-main"><strong>{user.full_name}</strong><small>{user.email}</small><div className="users-role-chips">{user.system_roles.map(role => <span key={role}>{role.replaceAll("_", " ")}</span>)}</div>
                {isEditing && <div className="users-edit-roles">{roles.map(role => <label key={role.code}><input type="checkbox" checked={roleSelection.includes(role.code)} onChange={() => toggleRole(role.code, roleSelection, setEditingRoles)} />{role.name}</label>)}</div>}
              </div>
              <div className="users-row-actions">
                <span className={user.is_active ? "users-status active" : "users-status inactive"}>{user.is_active ? "Active" : "Inactive"}</span>
                {isEditing ? <><button type="button" className="users-action-save" disabled={saving || !editingRoles.length} onClick={() => void handleSaveRoles(user.id)}>Save</button><button type="button" className="users-action-cancel" onClick={() => setEditingUserId(null)}>Cancel</button></> : <button type="button" className="users-action-edit" onClick={() => { setEditingUserId(user.id); setEditingRoles([...user.system_roles]); }}>Edit roles</button>}
              </div>
            </article>;
          })}
        </div> : <div className="panel-empty">No users match this filter.</div>}
      </section>
    </section>
  );
}
