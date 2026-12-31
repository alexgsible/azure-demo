import { useEffect, useState } from "react";

export const points = (value) => (value ?? 0).toFixed(1);
export const count = (value) => (value ?? 0).toLocaleString("en-US");

const PAGES = [
  ["/", "Stats"],
  ["/projections/", "Projections"],
];

export function Links() {
  return (
    <nav aria-label="Site">
      {PAGES.map(([path, label]) => (
        <a key={path} href={path} aria-current={window.location.pathname === path ? "page" : undefined}>
          {label}
        </a>
      ))}
    </nav>
  );
}

export function Select({ label, value, onChange, children }) {
  return (
    <label>
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        {children}
      </select>
    </label>
  );
}

export function Search({ value, onChange }) {
  const [typed, setTyped] = useState(value);

  // Wait for a pause in typing before searching.
  useEffect(() => {
    if (typed.trim() === value) return;
    const timer = setTimeout(() => onChange(typed.trim()), 300);
    return () => clearTimeout(timer);
  }, [typed, value]);

  return (
    <label className="search">
      <span>Player</span>
      <input type="search" placeholder="Search by name" value={typed} maxLength={50} onChange={(event) => setTyped(event.target.value)} />
    </label>
  );
}

export function Pages({ data, loading, onChange }) {
  const pages = Math.max(Math.ceil(data.total / data.page_size), 1);
  return (
    <nav className="pages" aria-label="Pages">
      <button disabled={data.page <= 1 || loading} onClick={() => onChange(data.page - 1)}>Previous</button>
      <span>
        Page {data.page} of {pages}, {count(data.total)} players
      </span>
      <button disabled={data.page >= pages || loading} onClick={() => onChange(data.page + 1)}>Next</button>
    </nav>
  );
}

export function Status({ error, retry }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(timer);
  }, []);
  if (error)
    return (
      <p className="status" role="alert">
        The stats could not be loaded. <button onClick={retry}>Try again</button>
      </p>
    );
  return (
    <p className="status" role="status">
      {slow ? "Waking up the database. This can take a minute after a quiet spell." : "Loading stats…"}
    </p>
  );
}
