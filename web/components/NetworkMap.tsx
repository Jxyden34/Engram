"use client";
import { useEffect, useId, useMemo, useRef, useState, type PointerEvent } from "react";
import { Graph, entityColour, matchesEntity } from "@/lib/graph";
import { arrangeSpace, project, homeView, type Camera } from "@/lib/spatial";
import styles from "./NetworkMap.module.css";

const zoom = (n: number) => Math.min(5, Math.max(0.55, n));
type Gesture = { x: number; y: number; moved: boolean; node: string; pan: boolean };
export default function NetworkMap({
  graph,
  profile,
  mine,
  onToggleMine,
  selectedId,
  query,
  allLabels,
  onSelect,
  onClear,
  eventCounts,
}: {
  graph: Graph;
  profile?: Graph["profile"];
  mine: boolean;
  onToggleMine: () => void;
  selectedId: string;
  query: string;
  allLabels: boolean;
  onSelect: (id: string) => void;
  onClear: () => void;
  eventCounts?: Map<string, number>;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const marker = useId().replaceAll(":", "");
  const [size, setSize] = useState({ w: 740, h: 590 });
  const [camera, setCamera] = useState<Camera>(homeView);
  const [pan, setPan] = useState(false);
  const [spin, setSpin] = useState(false);
  const [hover, setHover] = useState("");
  const [showProfile, setProfile] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [drag, setDrag] = useState(false);
  const contacts = useRef(new Map<number, Gesture>());
  const positions = useMemo(() => arrangeSpace(graph), [graph]);
  const scope = graph.nodes.map((n) => n.id).join(",");
  useEffect(() => {
    setCamera(homeView);
    setHover("");
    setSpin(false);
    contacts.current.clear();
    setDrag(false);
  }, [scope]);
  useEffect(() => {
    const el = frame.current!;
    const watch = new ResizeObserver(([entry]) =>
      setSize({ w: entry.contentRect.width, h: entry.contentRect.height }),
    );
    watch.observe(el);
    function wheel(e: WheelEvent) {
      if (!e.ctrlKey && !expanded) return;
      e.preventDefault();
      setCamera((c) => ({ ...c, zoom: zoom(c.zoom * Math.exp(-e.deltaY * 0.0015)) }));
    }
    el.addEventListener("wheel", wheel, { passive: false });
    return () => {
      watch.disconnect();
      el.removeEventListener("wheel", wheel);
    };
  }, [expanded]);
  useEffect(() => {
    if (!expanded) return;
    const old = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const esc = (e: KeyboardEvent) => {
      if (e.key === "Escape") setExpanded(false);
    };
    window.addEventListener("keydown", esc);
    return () => {
      document.body.style.overflow = old;
      window.removeEventListener("keydown", esc);
    };
  }, [expanded]);
  useEffect(() => {
    if (!spin || hover || drag) return;
    let id = 0,
      previous = performance.now();
    const next = (now: number) => {
      if (now - previous >= 33) {
        const amount = Math.min(60, now - previous) * 0.00016;
        previous = now;
        setCamera((c) => ({ ...c, yaw: c.yaw + amount }));
      }
      id = requestAnimationFrame(next);
    };
    id = requestAnimationFrame(next);
    return () => cancelAnimationFrame(id);
  }, [spin, hover, drag]);

  const centre = project({ x: 0, y: 0, z: 0 }, camera, size.w, size.h);
  const hub = size.w < 430 ? 51 : expanded ? 80 : 65;
  useEffect(() => {
    if (selectedId) setProfile(false);
  }, [selectedId]);
  const projected = graph.nodes.map((node) => {
    const point = project(positions.get(node.id)!, camera, size.w, size.h);
    if (profile) {
      // Reserve space for the account without changing the underlying relationships.
      const dx = point.x - centre.x,
        dy = point.y - centre.y;
      const d = Math.hypot(dx, dy);
      const angle = d === 0 ? 0 : Math.atan2(dy, dx);
      const padding = hub + 21;
      const radius =
        padding + d * (1 - Math.min(0.65, padding / Math.max(1, Math.min(size.w - 42, size.h - 114) / 2)));
      point.x = centre.x + Math.cos(angle) * radius;
      point.y = centre.y + Math.sin(angle) * radius;
    }
    const depth = (point.z + 1) / 2;
    const density = Math.min(1, Math.sqrt(98 / graph.nodes.length));
    const r = Math.max(
      1.55,
      (1.75 + depth * 2.3 + Math.min(3.8, Math.log2(node.memory_count + 1) * 0.68)) *
        density *
        Math.sqrt(camera.zoom),
    );
    return {
      ...point,
      r,
      node,
      depth,
      colour: entityColour(node.entity_type),
      match: !!query.trim() && matchesEntity(node, query),
    };
  });
  const byId = new Map(projected.map((p) => [p.node.id, p]));
  const active = byId.get(hover) || byId.get(selectedId);
  const neighbours = new Set<string>();
  if (active) {
    for (const e of graph.edges) {
      if (e.from_entity_id === active.node.id) neighbours.add(e.to_entity_id);
      if (e.to_entity_id === active.node.id) neighbours.add(e.from_entity_id);
    }
  }
  const labelSet = new Set<string>();
  const boxes: { x: number; y: number; w: number }[] = [];
  if ((!spin || hover) && (graph.nodes.length <= 20 || active || query.trim())) {
    const ranked = [...projected].sort(
      (a, b) =>
        Number(b === active) - Number(a === active) ||
        Number(b.match) - Number(a.match) ||
        b.node.memory_count - a.node.memory_count,
    );
    for (const p of ranked) {
      if (p === active || (active && !neighbours.has(p.node.id))) continue;
      if (!active && graph.nodes.length > 20 && !p.match) continue;
      const w = Math.min(23, p.node.name.length) * 6.7 + 10;
      const y = p.y + p.r + 15;
      if (p.x < w / 2 || p.x > size.w - w / 2 || y < 48 || y > size.h - 58) continue;
      if (
        projected.some(
          (other) => other !== p && Math.abs(other.y - y) < 13 && Math.abs(other.x - p.x) < w / 2 + other.r,
        )
      )
        continue;
      if (boxes.some((b) => Math.abs(b.y - y) < 21 && Math.abs(b.x - p.x) < (b.w + w) / 2)) continue;
      if (!p.match && boxes.length >= (size.w < 450 ? 3 : 6)) continue;
      labelSet.add(p.node.id);
      boxes.push({ x: p.x, y, w });
    }
  }
  function down(e: PointerEvent<SVGSVGElement>) {
    if (e.button !== 0) return;
    const node = (e.target as Element).closest("[data-entity]")?.getAttribute("data-entity") || "";
    const list = contacts.current;
    list.set(e.pointerId, { x: e.clientX, y: e.clientY, moved: false, node, pan: e.shiftKey || pan });
    if (list.size > 1) list.forEach((d) => (d.moved = true));
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag(true);
    setSpin(false);
  }
  function move(e: PointerEvent<SVGSVGElement>) {
    const d = contacts.current.get(e.pointerId);
    if (!d) return;
    const dx = e.clientX - d.x,
      dy = e.clientY - d.y;
    if (!d.moved && Math.hypot(dx, dy) < 4) return;
    d.moved = true;
    setHover("");
    const peer = Array.from(contacts.current.values()).find((other) => other !== d);
    if (peer) {
      const ratio =
        Math.hypot(peer.x - e.clientX, peer.y - e.clientY) / Math.max(1, Math.hypot(peer.x - d.x, peer.y - d.y));
      setCamera((c) => ({ ...c, zoom: zoom(c.zoom * ratio) }));
    } else if (d.pan) setCamera((c) => ({ ...c, x: c.x + dx, y: c.y + dy }));
    else setCamera((c) => ({ ...c, yaw: c.yaw + dx * 0.008, pitch: c.pitch - dy * 0.008 }));
    d.x = e.clientX;
    d.y = e.clientY;
  }
  function up(e: PointerEvent<SVGSVGElement>) {
    const d = contacts.current.get(e.pointerId);
    if (!d) return;
    contacts.current.delete(e.pointerId);
    setDrag(contacts.current.size > 0);
    if (!d.moved && e.type === "pointerup") {
      setHover("");
      setProfile(false);
      d.node ? onSelect(d.node) : onClear();
    }
  }
  function reset() {
    setCamera(homeView);
    setSpin(false);
    setPan(false);
  }
  const { w, h } = size;
  const help = pan ? "Drag to pan" : "Drag to rotate";
  const right = active && active.x < w / 2;
  const tipWidth = Math.min(236, w - 26);
  const tipX = active
    ? Math.max(13, Math.min(w - tipWidth - 13, right ? active.x + 18 : active.x - tipWidth - 18))
    : 0;
  const tipY = active ? Math.max(54, Math.min(h - 184, active.y - (w < 480 ? 128 : 43))) : 0;
  return (
    <div
      className={styles.space + (expanded ? " " + styles.expanded : "")}
      ref={frame}
      onKeyDown={(e) => {
        if (e.key === "Tab" && expanded && frame.current) {
          const items = frame.current.querySelectorAll<HTMLElement>('button:not(:disabled), [tabindex="0"]');
          const first = items[0],
            last = items[items.length - 1];
          if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last?.focus();
          } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first?.focus();
          }
        }
        if (e.key === "Escape") setProfile(false);
        if (e.key === "Escape" && !expanded) {
          setHover("");
          onClear();
        }
        if (e.key.startsWith("Arrow")) {
          e.preventDefault();
          setSpin(false);
          const key = e.key;
          setCamera((c) => ({
            ...c,
            yaw: c.yaw + (key === "ArrowLeft" ? -0.16 : key === "ArrowRight" ? 0.16 : 0),
            pitch: c.pitch + (key === "ArrowUp" ? 0.16 : key === "ArrowDown" ? -0.16 : 0),
          }));
        }
      }}
    >
      <svg
        className={styles.map}
        style={{ cursor: drag ? "grabbing" : "grab" }}
        role="group"
        tabIndex={0}
        aria-label="3D memory graph. Drag or use arrow keys to rotate. Shift and drag to pan. Tab to entities and press Enter to inspect."
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onLostPointerCapture={up}
        onPointerLeave={() => setHover("")}
      >
        <defs>
          <marker id={marker} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="5" markerHeight="5" orient="auto">
            <path d="M0 0L8 4L0 8Z" fill="#ffd0db" />
          </marker>
        </defs>
        {profile && (
          <g pointerEvents="none">
            {projected
              .filter((p) => p.node.my_memory_count)
              .map((p) => (
                <line
                  key={p.node.id}
                  data-owned={p.node.id}
                  x1={centre.x}
                  y1={centre.y}
                  x2={p.x}
                  y2={p.y}
                  stroke="#ff8fac"
                  strokeWidth={active === p ? 1.65 : 0.72}
                  opacity={active === p ? 1 : active ? 0.025 : showProfile ? 0.33 : 0.12}
                />
              ))}
            <circle
              cx={centre.x}
              cy={centre.y}
              r={hub + 10}
              fill="none"
              stroke="#ff9eb5"
              strokeOpacity=".22"
              strokeDasharray="1 6"
            />
          </g>
        )}
        <g pointerEvents="none">
          {graph.edges.map((e) => {
            const a = byId.get(e.from_entity_id),
              b = byId.get(e.to_entity_id);
            if (!a || !b || a === b) return null;
            const lit = active && (a === active || b === active);
            const inset = Math.min(0.4, (b.r + 3) / Math.max(1, Math.hypot(a.x - b.x, a.y - b.y)));
            return (
              <g key={e.id}>
                <line
                  x1={a.x}
                  y1={a.y}
                  x2={b.x + (a.x - b.x) * inset}
                  y2={b.y + (a.y - b.y) * inset}
                  stroke={lit ? b.colour : "#ec9dbf"}
                  opacity={lit ? 0.88 : active ? 0.055 : 0.055 + (a.depth + b.depth) * 0.094}
                  strokeWidth={lit ? 1.2 : 0.74}
                  markerEnd={lit ? "url(#" + marker + ")" : undefined}
                />
                {lit && (camera.zoom > 1.5 || graph.nodes.length <= 12) && (
                  <text className={styles.label} x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 5}>
                    {e.relation_type.replaceAll("_", " ")}
                  </text>
                )}
              </g>
            );
          })}
        </g>

        {projected.map((p) => {
          const { node, r, x, y, colour } = p;
          const count = eventCounts?.get(node.id) || 0;
          const selected = selectedId === node.id;
          const lit = p === active || selected || p.match;
          const dim = active && !lit && !neighbours.has(node.id);
          return (
            <g
              key={node.id}
              data-entity={node.id}
              className={styles.point}
              transform={`translate(${x},${y})`}
              role="button"
              tabIndex={0}
              aria-pressed={selected}
              aria-label={`${node.name}, ${node.entity_type}, ${node.memory_count} linked memories${count ? ", " + count + " timeline events" : ""}`}
              opacity={dim ? 0.19 : lit ? 1 : 0.59 + p.depth * 0.41}
              onPointerEnter={(e) => {
                if (e.pointerType === "mouse" && !contacts.current.size) setHover(node.id);
              }}
              onPointerLeave={() => setHover("")}
              onFocus={() => setHover(node.id)}
              onBlur={() => setHover("")}
              onClick={(e) => {
                if (!e.detail) onSelect(node.id);
              }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  setSpin(false);
                  onSelect(node.id);
                }
              }}
            >
              <circle fill="transparent" r={Math.max(9, r + 4)} />
              <g pointerEvents="none">
                <circle r={r * 4} fill={colour} opacity={lit ? 0.15 : 0.05} />
                <circle r={r * 2.1} fill={colour} opacity=".16" />
                {lit && <circle r={r + 5} fill="none" stroke={colour} strokeWidth="1.6" />}
                <circle r={r} fill={colour} />
                <circle r={r * 0.57} fill="#fff" opacity={lit ? 1 : 0.25 + p.depth * 0.53} />
                {count > 0 && (
                  <>
                    <circle cx={r + 4} cy={-r - 4} r="8" fill="#ffe4ae" />
                    <text textAnchor="middle" fill="#281622" fontSize="10" x={r + 4} y={-r}>
                      {count > 9 ? "9+" : count}
                    </text>
                  </>
                )}
                {(allLabels || labelSet.has(node.id)) && (
                  <text className={styles.label} y={r + 17}>
                    {node.name.length > 23 ? node.name.slice(0, 22) + "…" : node.name}
                  </text>
                )}
              </g>
            </g>
          );
        })}
      </svg>
      {profile && (
        <>
          <button
            type="button"
            className={styles.hub}
            style={{ left: centre.x, top: centre.y, width: 2 * hub, height: 2 * hub }}
            aria-label={`${profile.display_name}, @${profile.username}, your project activity`}
            aria-expanded={showProfile}
            onClick={() => {
              setSpin(false);
              setHover("");
              onClear();
              setProfile((v) => !v);
            }}
          >
            <strong>{profile.display_name}</strong>
            <span>@{profile.username}</span>
            <small>{profile.memories.toLocaleString()} memories</small>
          </button>
          {showProfile && (
            <div className={styles.summary} role="region" aria-label="Your project activity">
              <header>
                <strong>{profile.display_name}</strong>
                <button aria-label="Close profile" onClick={() => setProfile(false)}>
                  ×
                </button>
              </header>
              <span>@{profile.username} · In this project</span>
              <a href="/memories">
                Memories <strong>{profile.memories.toLocaleString()}</strong>
              </a>
              <a href="/documents">
                Documents <strong>{profile.documents.toLocaleString()}</strong>
              </a>
              <a href="/timeline">
                Timeline events <strong>{profile.events.toLocaleString()}</strong>
              </a>
              <div>
                Linked entities <strong>{profile.entities.toLocaleString()}</strong>
              </div>
              <button
                className={styles.showMine}
                onClick={() => {
                  setProfile(false);
                  reset();
                  onToggleMine();
                }}
              >
                {mine ? "Show all project connections" : "Show only my connections"}
              </button>
            </div>
          )}
        </>
      )}
      <div className={styles.top}>
        <button aria-label="Auto rotate" aria-pressed={spin} onClick={() => setSpin(!spin)}>
          {spin ? "Ⅱ Pause" : "▷ Orbit"}
        </button>
        <button aria-pressed={pan} onClick={() => setPan(!pan)}>
          Pan
        </button>
        <button onClick={() => setExpanded(!expanded)}>{expanded ? "Exit full view" : "Full view"}</button>
      </div>
      {active && !drag && !showProfile && (
        <div
          className={styles.card}
          style={{ left: tipX, top: tipY, width: tipWidth, borderColor: active.colour }}
        >
          <small style={{ color: active.colour }}>
            {active.node.entity_type} · {neighbours.size} connections
          </small>
          <strong>{active.node.name}</strong>
          {active.node.description && <p>{active.node.description}</p>}
          <span>
            {active.node.memory_count} linked memories
            {active.node.my_memory_count ? " · " + active.node.my_memory_count + " yours" : ""}
          </span>
        </div>
      )}
      <div className={styles.bottom}>
        <span>{help}</span>
        <div role="group" aria-label="Map view controls">
          <button
            aria-label="Zoom out"
            disabled={camera.zoom <= 0.55}
            onClick={() => setCamera((c) => ({ ...c, zoom: zoom(c.zoom / 1.3) }))}
          >
            −
          </button>
          <output aria-label="Zoom level">{Math.round(camera.zoom * 100)}%</output>
          <button
            aria-label="Zoom in"
            disabled={camera.zoom >= 5}
            onClick={() => setCamera((c) => ({ ...c, zoom: zoom(c.zoom * 1.3) }))}
          >
            +
          </button>
          <button onClick={reset}>Fit map</button>
        </div>
      </div>
    </div>
  );
}
