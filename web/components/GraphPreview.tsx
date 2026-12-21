"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { layoutGraph, type Graph } from "@/lib/graph";
import Icon from "./Icon";

export default function GraphPreview() {
  const [data, setData] = useState<Graph>();
  const [failed, setFailed] = useState(false);
  const [attempt, retry] = useState(0);
  const [index, select] = useState(0);
  const [hover, peek] = useState<number | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    api<Graph>("/api/v1/knowledge/graph?limit=80", { signal: controller.signal })
      .then(setData)
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [attempt]);

  const positions = useMemo(() => {
    if (!data?.nodes.length) return new Map<string, { x: number; y: number }>();
    const points = layoutGraph(data);
    const xs = Array.from(points.values(), (p) => p.x);
    const ys = Array.from(points.values(), (p) => p.y);
    const left = Math.min(...xs),
      top = Math.min(...ys);
    const width = Math.max(...xs) - left,
      height = Math.max(...ys) - top;
    for (const p of points.values()) {
      p.x = 350 + (p.x - left - width / 2) * Math.min(2.6, 630 / Math.max(width, 1));
      p.y = 120 + (p.y - top - height / 2) * Math.min(1, 202 / Math.max(height, 1));
    }
    return points;
  }, [data]);

  const active = data?.nodes[hover ?? index];
  const count = data?.nodes.length || 0;
  const target = active ? "/knowledge?entity=" + encodeURIComponent(active.id) : "/knowledge";
  return (
    <section className="sky panel" aria-label="Knowledge graph preview">
      <div className="skyHeader">
        <h2>Knowledge graph</h2>
        <Link href="/knowledge">
          Explore graph <Icon name="arrow" size={16} />
        </Link>
      </div>
      {data && active ? (
        <>
          <svg className="starMap" aria-hidden="true" onMouseLeave={() => peek(null)}>
            {data.edges.map((edge) => {
              const a = positions.get(edge.from_entity_id),
                b = positions.get(edge.to_entity_id);
              const lit = edge.from_entity_id === active.id || edge.to_entity_id === active.id;
              return (
                a &&
                b && (
                  <line
                    key={edge.id}
                    x1={a.x / 7 + "%"}
                    y1={a.y / 2.4 + "%"}
                    x2={b.x / 7 + "%"}
                    y2={b.y / 2.4 + "%"}
                    className={lit ? "lit" : ""}
                  />
                )
              );
            })}
            {data.nodes.map((node, i) => {
              const p = positions.get(node.id)!;
              const radius = 2.7 + Math.min(5, Math.sqrt(node.memory_count || 0) * 0.9);
              const center = { cx: p.x / 7 + "%", cy: p.y / 2.4 + "%" };
              return (
                <g
                  key={node.id}
                  className={node.id === active.id ? "picked" : ""}
                  onMouseEnter={() => peek(i)}
                  onClick={() => {
                    select(i);
                    peek(null);
                  }}
                >
                  <circle {...center} r={13} fill="transparent" />
                  <circle {...center} r={radius + 5} className="halo" />
                  <circle {...center} r={radius} className="star" />
                </g>
              );
            })}
          </svg>
          <div className="peekRow">
            <button
              aria-label="Previous entity"
              disabled={count === 1}
              onClick={() => select((index + count - 1) % count)}
            >
              <Icon name="back" />
            </button>
            <Link href={target} aria-live="polite">
              <strong>{active.name}</strong>
              <small>
                {active.entity_type} · {active.memory_count} {active.memory_count === 1 ? "memory" : "memories"} ·{" "}
                {active.relation_count ?? 0} links
              </small>
            </Link>
            <button aria-label="Next entity" disabled={count === 1} onClick={() => select((index + 1) % count)}>
              <Icon name="next" />
            </button>
          </div>
        </>
      ) : (
        <div className="skyEmpty" role="status">
          <Icon name="graph" size={40} />
          {failed ? (
            <>
              Graph unavailable <button onClick={() => retry((n) => n + 1)}>Retry</button>
            </>
          ) : data ? (
            <Link href="/knowledge">Add your first entity to start a graph</Link>
          ) : (
            "Loading connections…"
          )}
        </div>
      )}
    </section>
  );
}
