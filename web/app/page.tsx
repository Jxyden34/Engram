"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import Topbar from "@/components/Topbar";
import GraphPreview from "@/components/GraphPreview";
import Icon from "@/components/Icon";
import { useDisplay } from "@/components/DisplayPreferences";
import { api, dateText } from "@/lib/api";

type Stats = {
  memories: number;
  documents: number;
  pending_deletions: number;
  api_keys: number;
  types: { memory_type: string; count: number }[];
  recent: { id: string; title: string; memory_type: string; importance: number; updated_at: string }[];
};

const metrics = [
  ["memories", "Memories", "memory", "/memories"],
  ["documents", "Documents", "document", "/documents"],
  ["pending_deletions", "Pending approvals", "access", "/approvals"],
  ["api_keys", "Active API keys", "key", "/settings#keys"],
] as const;

export default function Dashboard() {
  const [data, setData] = useState<Stats>();
  const [failed, setFailed] = useState(false);
  const [attempt, retry] = useState(0);
  const display = useDisplay();

  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    api<Stats>("/api/v1/stats", { signal: controller.signal })
      .then(setData)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [attempt]);

  const maxType = Math.max(1, ...(data?.types || []).map((x) => Number(x.count)));
  const preview = display.loaded && display.showGraph;
  const recent = display.loaded && !display.hideRecent;

  return (
    <div className="overview">
      <Topbar eyebrow="Library" title="Overview" />
      {failed && (
        <div className="errorBox" role="alert">
          Couldn’t load project totals.{" "}
          <button className="ghostButton" onClick={() => retry((n) => n + 1)}>
            Try again
          </button>
        </div>
      )}
      {data?.memories === 0 && (
        <section className="panel welcome">
          <h2>Save your first memory</h2>
          <div className="row">
            <Link className="button primary" href="/memories">
              Open memories
            </Link>
            <Link className="ghostButton" href="/documents">
              Import a document
            </Link>
          </div>
        </section>
      )}
      <div className={preview ? "overviewGrid" : "overviewSolo"}>
        {preview && <GraphPreview />}
        <section className="panel totals">
          <h2>Project activity</h2>
          {metrics.map(([key, title, icon, href]) => (
            <Link key={key} href={href}>
              <Icon name={icon} size={20} />
              <span>{title}</span>
              <strong>{data?.[key]?.toLocaleString() ?? "—"}</strong>
              <Icon name="next" size={15} />
            </Link>
          ))}
        </section>
      </div>
      <div className={recent ? "overviewGrid" : "overviewSolo"}>
        {recent && (
          <section className="panel recents">
            <div className="panelHead">
              <h2>Recent memories</h2>
              <Link href="/memories">
                View all <Icon name="arrow" size={16} />
              </Link>
            </div>
            {data?.recent?.map((m) => (
              <Link key={m.id} className="recentItem" href={`/memories/${m.id}`}>
                <span>
                  <strong>{m.title}</strong>
                  <small>
                    {m.memory_type} · Importance {m.importance}/10
                  </small>
                </span>
                <time dateTime={m.updated_at} title={dateText(m.updated_at)}>
                  {new Date(m.updated_at).toLocaleDateString(undefined, {
                    month: "short",
                    day: "numeric",
                    year: "numeric",
                  })}
                </time>
                <Icon name="next" size={15} />
              </Link>
            ))}
            {!data?.recent?.length && (
              <p className="empty">
                {data
                  ? "New memories will appear here."
                  : failed
                    ? "Recent memories unavailable"
                    : "Loading recent memories…"}
              </p>
            )}
          </section>
        )}
        <section className="panel breakdown">
          <h2>Memory types</h2>
          {data?.types?.map((x) => (
            <div className="countBar" key={x.memory_type}>
              <span>{x.memory_type}</span>
              <strong>{x.count.toLocaleString()}</strong>
              <div>
                <i style={{ width: `${(x.count / maxType) * 100}%` }} />
              </div>
            </div>
          ))}
          {!data?.types?.length && (
            <p className="empty">{data ? "No types yet" : failed ? "Types unavailable" : "Loading types…"}</p>
          )}
        </section>
      </div>
    </div>
  );
}
