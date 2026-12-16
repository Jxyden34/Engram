"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Project = { id: string; name: string; role?: string };
type Member = { username: string; role: string; accepted_at: string | null };
const path = "/api/v1/project/members";

export default function ProjectAccess({ current, site, open }: {
  current?: Project; site: boolean; open: (id: string) => void;
}) {
  const [invites, setInvites] = useState<Project[]>([]);
  const [members, setMembers] = useState<Member[]>([]);
  const [username, setUsername] = useState("");
  const [role, setRole] = useState("viewer");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const manage = current && (site || ["admin", "owner"].includes(current.role || ""));
  useEffect(() => {
    const controller = new AbortController();
    const opts = { signal: controller.signal };
    api<Project[]>("/api/v1/invitations", opts).then(setInvites).catch(e => {
      if (!controller.signal.aborted) setError(e.message);
    });
    if (manage) api<Member[]>(path, opts).then(setMembers).catch(e => {
      if (!controller.signal.aborted) setError(e.message);
    });
    return () => controller.abort();
  }, [current?.id, manage]);

  async function change(task: () => Promise<void>) {
    setBusy(true); setError("");
    try { await task(); }
    catch (e) { setError(e instanceof Error ? e.message : "Unable to update access"); }
    finally { setBusy(false); }
  }

  async function update(user: string, remove = false) {
    if (localStorage.getItem("engram_project_id") && localStorage.getItem("engram_project_id") !== current?.id) {
      setError("The active project changed. Reload before managing access."); return;
    }
    if (remove && !window.confirm(`Revoke ${user}’s access to ${current?.name} and invalidate their project credentials?`)) return;
    await change(async () => {
      if (remove) await api(path + "?username=" + encodeURIComponent(user), { method: "DELETE" });
      else await api(path, { method: "PUT", body: JSON.stringify({ username: user, role }) });
      setUsername(""); setRole("viewer"); setMembers(await api<Member[]>(path));
    });
  }

  return <>
    {error && <div className="errorBox" role="alert">{error}</div>}
    {invites.length > 0 && <section className="panel">
      <h2>Project invitations</h2>
      {invites.map(invite => <div key={invite.id} className="healthMemory">
        <strong>{invite.name}</strong><span className="badge">{invite.role}</span>
        <button className="button" disabled={busy} onClick={() => change(async () => {
          await api("/api/v1/invitations?project_id=" + invite.id, { method: "POST" });
          open(invite.id);
        })}>Accept and open</button>
      </div>)}
    </section>}
    {manage && current && <section className="panel">
      <h2>Access to {current.name}</h2>
      <p className="meta">Invite an existing account for seven days. Changing a role revokes that member’s project keys and OAuth grants.</p>
      <form className="row" onSubmit={e => { e.preventDefault(); void update(username.trim()); }}>
        <input className="input" aria-label="Account username" placeholder="Username" required maxLength={128} value={username} onChange={e => setUsername(e.target.value)} />
        <select className="input" aria-label="Project role" value={role} onChange={e => setRole(e.target.value)}>
          <option value="viewer">Viewer</option><option value="editor">Editor</option>
          {(site || current.role === "owner") && <option value="admin">Admin</option>}
          {site && <option value="owner">Owner</option>}
        </select>
        <button className="button" disabled={busy || !username.trim()}>{members.some(m => m.username === username.trim()) ? "Update role" : "Invite"}</button>
      </form>
      {members.map(m => <div className="healthMemory" key={m.username}>
        <strong>{m.username}</strong><span className="badge">{m.role}</span>{!m.accepted_at && <span className="meta">Pending</span>}
        <button className="ghostButton" disabled={busy} onClick={() => setUsername(m.username)}>Change role</button>
        <button className="ghostButton" disabled={busy} onClick={() => update(m.username, true)}>Revoke</button>
      </div>)}
    </section>}
  </>;
}
