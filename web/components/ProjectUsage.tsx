"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Usage = { memories:number; mine:number; consent:boolean; activated:boolean; memory_limit:number|null; user_limit:number|null };

export default function ProjectUsage({ site, name, projectId }: { site:boolean; name:string; projectId:string }) {
  const [usage, setUsage] = useState<Usage>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<Usage>("/api/v1/project/usage", { signal:controller.signal }).then(setUsage).catch(e => {
      if (!controller.signal.aborted) setError(e.message);
    });
    return () => controller.abort();
  }, [projectId]);

  async function update(path:string, body?:object) {
    if ((localStorage.getItem("engram_project_id") || "00000000-0000-0000-0000-000000000001") !== projectId) {
      setError("Reload to manage the active project."); return;
    }
    setBusy(true); setSaved(false); setError("");
    try {
      setUsage(await api<Usage>("/api/v1/project/" + path,{ method:"PUT", body:JSON.stringify(body) }));
      setSaved(true);
    } catch (e:any) { setError(e.message); }
    finally { setBusy(false); }
  }

  return <section className="panel">
    <h2>Usage in {name}</h2>
    {error && <div role="alert" className="errorBox">{error}</div>}
    {usage && <>
      <p>{usage.memories} project memories{usage.memory_limit && " of " + usage.memory_limit} · {usage.mine} yours{usage.user_limit && " of " + usage.user_limit}</p>
      {site && <form className="row" onSubmit={e => {
        e.preventDefault();
        const data = new FormData(e.currentTarget);
        void update("limits", { memory_limit:Number(data.get("total")) || null, user_limit:Number(data.get("each")) || null });
      }}>
        <label>Project limit<input className="input" name="total" type="number" min={1} max={100000000} defaultValue={usage.memory_limit ?? ""} placeholder="Unlimited" /></label>
        <label>Per account<input className="input" name="each" type="number" min={1} max={100000000} defaultValue={usage.user_limit ?? ""} placeholder="Unlimited" /></label>
        <button className="button" disabled={busy}>Save limits</button>
      </form>}
      <p className="meta">Optional usage tracking saves the time you first retrieve a memory you added after opting in. It stores no query, memory ID or content. Project metrics show an aggregate count. Turning it off removes your record.</p>
      <label><input type="checkbox" checked={usage.consent} disabled={busy} onChange={e => update("activation?enabled=" + e.target.checked)} /> Share my first successful retrieval</label>
      {usage.activated && <span className="badge">Retrieval recorded</span>}
      {saved && <p className="meta" role="status">Saved</p>}
    </>}
  </section>;
}
