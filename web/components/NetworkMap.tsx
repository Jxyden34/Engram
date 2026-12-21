"use client";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import type { Graph } from "@/lib/graph";
import { arrangeSpace, homeView, type Camera } from "@/lib/spatial";
import { plot, paint, nearest } from "./mapCanvas";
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
  const canvas = useRef<HTMLCanvasElement>(null);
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

  useEffect(() => {
    setCamera(homeView);
    setHover("");
    setSpin(false);
    contacts.current.clear();
    setDrag(false);
  }, [graph]);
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

  const centre = { x: size.w / 2 + camera.x, y: size.h / 2 + camera.y };
  const hub = profile ? (size.w < 430 ? 51 : expanded ? 80 : 65) : 0;
  useEffect(() => {
    if (selectedId) setProfile(false);
  }, [selectedId]);
  const scene = useMemo(
    () => plot(graph, positions, camera, size.w, size.h, hub, query),
    [graph, positions, camera, size, hub, query],
  );
  const active = scene.byId.get(hover) || scene.byId.get(selectedId);
  const selectedMemory = scene.byId.get(selectedId)?.node.memory;
  const neighbours = useMemo(() => {
    const ids = new Set<string>();
    if (active)
      for (const e of graph.edges) {
        if (e.from_entity_id === active.node.id) ids.add(e.to_entity_id);
        if (e.to_entity_id === active.node.id) ids.add(e.from_entity_id);
      }
    return ids;
  }, [graph, active]);
  useLayoutEffect(() => {
    if (canvas.current) paint(canvas.current, scene, active, neighbours, allLabels, eventCounts);
  }, [scene, active, neighbours, allLabels, eventCounts]);
  function hit(e: PointerEvent<HTMLCanvasElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    return nearest(scene, e.clientX - rect.left, e.clientY - rect.top, e.pointerType !== "mouse");
  }
  function down(e: PointerEvent<HTMLCanvasElement>) {
    if (e.button !== 0) return;
    const node = hit(e);
    const list = contacts.current;
    list.set(e.pointerId, { x: e.clientX, y: e.clientY, moved: false, node, pan: e.shiftKey || pan });
    if (list.size > 1) list.forEach((d) => (d.moved = true));
    e.currentTarget.setPointerCapture(e.pointerId);
    setDrag(true);
    setSpin(false);
  }
  function move(e: PointerEvent<HTMLCanvasElement>) {
    const d = contacts.current.get(e.pointerId);
    if (!d) {
      if (e.pointerType === "mouse" && !contacts.current.size) setHover(hit(e));
      return;
    }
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
  function up(e: PointerEvent<HTMLCanvasElement>) {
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
          const items = frame.current.querySelectorAll<HTMLElement>(
            'button:not(:disabled), a[href], [tabindex="0"]',
          );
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
      <canvas
        ref={canvas}
        className={styles.map}
        style={{ cursor: drag ? "grabbing" : hover ? "pointer" : "grab" }}
        tabIndex={0}
        role="group"
        aria-label="3D memory map. Arrow keys rotate. Use Page Up and Page Down to browse points, Enter to inspect, or use the searchable list."
        onKeyDown={(e) => {
          if (e.key === "PageUp" || e.key === "PageDown") {
            e.preventDefault();
            setSpin(false);
            const index = scene.dots.findIndex((p) => p === active),
              n = scene.dots.length;
            const next = e.key === "PageDown" ? index + 1 : Math.max(0, index) - 1;
            if (n) setHover(scene.dots[(next + n) % n].node.id);
          }
          if (e.key === "Enter" && active) {
            e.preventDefault();
            onSelect(active.node.id);
            setHover("");
          }
        }}
        onBlur={() => setHover("")}
        onPointerDown={down}
        onPointerMove={move}
        onPointerUp={up}
        onPointerCancel={up}
        onLostPointerCapture={up}
        onPointerLeave={() => setHover("")}
      />
      <span className={styles.sr} aria-live="polite">
        {active?.node.name}
      </span>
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
                Active memories <strong>{profile.memories.toLocaleString()}</strong>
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
          <svg
            aria-hidden="true"
            width="17"
            height="17"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.6"
          >
            <ellipse cx="12" cy="12" rx="11" ry="5" transform="rotate(-32 12 12)" />
            <circle cx="12" cy="12" r="2" />
          </svg>
          {spin ? "Pause" : "Orbit"}
        </button>
        <button aria-pressed={pan} onClick={() => setPan(!pan)}>
          Pan
        </button>
        <button
          onClick={() => {
            setExpanded(!expanded);
            setHover("");
          }}
        >
          {expanded ? "Exit full view" : "Full view"}
        </button>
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
          {active.node.memory ? (
            <span>
              {active.node.memory.memory_type} ·{" "}
              {active.node.memory.archived ? "Archived" : active.node.memory.mine ? "Yours" : "Project memory"}
            </span>
          ) : (
            <span>
              {active.node.memory_count} linked memories
              {active.node.my_memory_count ? " · " + active.node.my_memory_count + " yours" : ""}
            </span>
          )}
        </div>
      )}
      <div className={styles.bottom}>
        {selectedMemory ? (
          <a className={styles.open} href={"/memories/" + encodeURIComponent(selectedMemory.id)}>
            Open memory
          </a>
        ) : (
          <span>{help}</span>
        )}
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
