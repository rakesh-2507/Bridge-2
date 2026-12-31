import { useEffect, useState } from "react";
import { searchProjectMemberCandidates } from "../api/projectApi";
import type { ProjectUserOption } from "../api/projectApi";
import "./UserPicker.css";

type Props = {
  token: string;
  projectId: string;
  selectedUser: ProjectUserOption | null;
  onSelect: (user: ProjectUserOption | null) => void;
  disabled?: boolean;
};

export default function UserPicker({ token, projectId, selectedUser, onSelect, disabled = false }: Props) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<ProjectUserOption[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const term = query.trim();
    if (selectedUser || term.length < 2) {
      setResults([]);
      setLoading(false);
      setError("");
      return;
    }

    let active = true;
    const timeout = window.setTimeout(async () => {
      setLoading(true);
      setError("");
      try {
        const candidates = await searchProjectMemberCandidates(token, projectId, term);
        if (active) setResults(candidates);
      } catch (reason) {
        if (active) setError(reason instanceof Error ? reason.message : "Could not search organization users");
      } finally {
        if (active) setLoading(false);
      }
    }, 300);

    return () => {
      active = false;
      window.clearTimeout(timeout);
    };
  }, [token, projectId, query, selectedUser]);

  function choose(user: ProjectUserOption) {
    onSelect(user);
    setQuery("");
    setResults([]);
    setError("");
  }

  return (
    <div className="user-picker">
      {selectedUser ? (
        <div className="user-picker-selected">
          <span className="user-picker-avatar">{selectedUser.full_name.slice(0, 1).toUpperCase()}</span>
          <span className="user-picker-selected-details">
            <strong>{selectedUser.full_name}</strong>
            <small>{selectedUser.email}</small>
          </span>
          <button type="button" className="user-picker-clear" disabled={disabled} onClick={() => onSelect(null)} aria-label="Clear selected user">×</button>
        </div>
      ) : (
        <>
          <input
            type="search"
            aria-label="Search project member"
            placeholder="Search by name or email…"
            value={query}
            disabled={disabled}
            onChange={event => setQuery(event.target.value)}
          />
          {query.trim().length === 1 && <small className="user-picker-hint">Enter at least 2 characters to search.</small>}
          {loading && <small className="user-picker-hint">Searching organization users…</small>}
          {error && <small className="user-picker-error">{error}</small>}
          {!loading && !error && query.trim().length >= 2 && results.length === 0 && <small className="user-picker-hint">No eligible project members found.</small>}
          {results.length > 0 && (
            <div className="user-picker-results" role="listbox" aria-label="Eligible project members">
              {results.map(candidate => (
                <button type="button" role="option" aria-selected="false" className="user-picker-option" key={candidate.id} onClick={() => choose(candidate)}>
                  <span className="user-picker-avatar">{candidate.full_name.slice(0, 1).toUpperCase()}</span>
                  <span><strong>{candidate.full_name}</strong><small>{candidate.email}</small></span>
                </button>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
