import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import PageContext from "../../../shared/components/PageContext";
import { createAdminUser, getAdminUsers, type AdminUser } from "../api/adminUsersApi";
import "./UsersPage.css";

export default function UsersPage({ token }: { token: string }) {
  const [users, setUsers] = useState<AdminUser[]>([]);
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

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const result = await getAdminUsers(token, {
        query,
        isActive: showInactive ? undefined : true,
        page: 1,
        pageSize: 100,
      });
      setUsers(result.items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load users");
    } finally {
      setLoading(false);
    }
  }, [query, showInactive, token]);

  useEffect(() => { void load(); }, [load]);

  const activeCount = useMemo(() => users.filter(user => user.is_active).length, [users]);

  async function handleCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSaving(true);
    setError("");
    setSuccess("");
    try {
      await createAdminUser(token, {
        full_name: fullName.trim(),
        email: email.trim(),
        password,
      });
      setFullName("");
      setEmail("");
      setPassword("");
      setShowCreate(false);
      setSuccess("User created successfully. Project responsibilities can be assigned later.");
      await load();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not create user");
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="page users-page">
      <PageContext title="Team" />
      <div className="page-heading">
        <div><div className="eyebrow">ORGANIZATION ADMINISTRATION</div><h1>Users</h1><p className="muted">Create and manage organization accounts. Project responsibilities are assigned within each project.</p></div>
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
          <div className="users-form-footer"><small>No system or project role is assigned during account creation.</small><button className="primary-button" type="submit" disabled={saving}>{saving ? "Creating…" : "Create user"}</button></div>
        </form>
      )}

      <div className="users-toolbar">
        <label className="users-search"><span>⌕</span><input value={query} onChange={event => setQuery(event.target.value)} placeholder="Search by name or email" /></label>
        <label className="users-inactive-toggle"><input type="checkbox" checked={showInactive} onChange={event => setShowInactive(event.target.checked)} /> Include inactive users</label>
        <button type="button" className="text-button" onClick={() => void load()}>Refresh</button>
      </div>

      <section className="dashboard-panel users-table-panel">
        <div className="dashboard-panel-heading"><div><h2>Organization users</h2><p>Choose users as Coordinator or project members during project setup.</p></div><span className="heading-count">{users.length} users</span></div>
        {loading ? <div className="panel-empty">Loading users…</div> : users.length ? <div className="users-list">
          {users.map(user => <article className="users-row" key={user.id}>
            <div className="users-avatar">{user.full_name.trim().slice(0, 1).toUpperCase()}</div>
            <div className="users-main"><strong>{user.full_name}</strong><small>{user.email}</small>{user.system_roles.includes("ADMIN") && <div className="users-role-chips"><span>ADMIN</span></div>}</div>
            <div className="users-row-actions"><span className={user.is_active ? "users-status active" : "users-status inactive"}>{user.is_active ? "Active" : "Inactive"}</span></div>
          </article>)}
        </div> : <div className="panel-empty">No users match this filter.</div>}
      </section>
    </section>
  );
}
