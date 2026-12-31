import { useState } from "react";
import type { FormEvent } from "react";
import { apiBaseUrl } from "../api/authApi";

export default function LoginPage({ onLogin }: { onLogin: (email: string, password: string) => Promise<void> }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setBusy(true);
    try {
      await onLogin(email, password);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Unable to sign in");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="login-page">
      <section className="login-card">
        <div className="brand login-brand"><div className="brand-mark">B</div><div><strong>bridge<span>2.0</span></strong><small>PROJECT WORKSPACE</small></div></div>
        <div className="eyebrow">WELCOME BACK</div>
        <h1>Sign in to Bridge</h1>
        <p className="muted">Manage projects, assignments and delivery from one workspace.</p>
        <form onSubmit={submit} className="login-form">
          <label htmlFor="email">Email address</label>
          <input id="email" type="email" autoComplete="username" value={email} onChange={event => setEmail(event.target.value)} placeholder="you@company.com" required />
          <label htmlFor="password">Password</label>
          <input id="password" type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} placeholder="Enter your password" required />
          {error && <div className="error-banner" role="alert">{error}</div>}
          <button className="primary-button" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"} <span>→</span></button>
        </form>
        <div className="login-foot">Secure organization access · API: {apiBaseUrl()}</div>
      </section>
    </main>
  );
}
