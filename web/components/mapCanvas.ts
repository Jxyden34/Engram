import { entityColour, matchesEntity, type Entity, type Graph } from "@/lib/graph";
import { project, type Camera, type Position } from "@/lib/spatial";

type Dot = Position & { node: Entity; r: number; colour: string; match: boolean };

export function plot(
  graph: Graph,
  positions: Map<string, Position>,
  camera: Camera,
  w: number,
  h: number,
  hub: number,
  query: string,
) {
  const density = Math.max(0.32, Math.min(1, Math.sqrt((w * h) / Math.max(1, graph.nodes.length)) / 32));
  const scale = Math.sqrt(camera.zoom) * density;
  const dots = graph.nodes.map((node) => {
    const point = project(positions.get(node.id)!, camera, w, h, hub);
    const memory = node.memory;
    const r = memory ? 2.6 + memory.importance * 0.23 : 4 + Math.min(4, Math.log2(node.memory_count + 1));
    return {
      ...point,
      node,
      r: Math.max(1.25, r * scale * (1 + point.z * 0.32)),
      colour: memory
        ? memory.archived
          ? "#adb6cd"
          : memory.mine
            ? "#ff94b5"
            : "#c1c0ff"
        : entityColour(node.entity_type),
      match: !!query.trim() && matchesEntity(node, query),
    };
  });
  const byId = new Map(dots.map((p) => [p.node.id, p]));
  return { dots, byId, w, h, hub, camera, graph };
}
type Scene = ReturnType<typeof plot>;

export function nearest(scene: Scene, x: number, y: number, touch: boolean) {
  let best = "",
    distance = touch ? 22 : 11;
  for (const p of scene.dots) {
    const d = Math.hypot(p.x - x, p.y - y);
    if (d < distance) {
      best = p.node.id;
      distance = d;
    }
  }
  return best;
}

function circle(ctx: CanvasRenderingContext2D, x: number, y: number, r: number) {
  ctx.beginPath();
  ctx.arc(x, y, r, 0, Math.PI * 2);
}

export function paint(
  canvas: HTMLCanvasElement,
  scene: Scene,
  active: Dot | undefined,
  neighbours: Set<string>,
  labels: boolean,
  counts?: Map<string, number>,
) {
  const { w, h, hub, camera, graph, dots, byId } = scene;
  const ctx = canvas.getContext("2d");
  if (!ctx || !w || !h) return;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  if (canvas.width !== Math.round(w * ratio) || canvas.height !== Math.round(h * ratio)) {
    canvas.width = Math.round(w * ratio);
    canvas.height = Math.round(h * ratio);
  }
  ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  ctx.clearRect(0, 0, w, h);
  const cx = w / 2 + camera.x,
    cy = h / 2 + camera.y;
  if (hub) {
    ctx.lineWidth = 1;
    ctx.strokeStyle = "#ffb3c455";
    circle(ctx, cx, cy, hub + 7);
    ctx.stroke();
    ctx.setLineDash([1, 5]);
    circle(ctx, cx, cy, hub + 14);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.strokeStyle = "#ff789f";
    ctx.lineWidth = 0.8;
    ctx.globalAlpha = active ? 0.025 : Math.max(0.012, Math.min(0.18, 56 / dots.length));
    ctx.beginPath();
    for (const p of dots)
      if (p.node.memory?.mine && p !== active) {
        ctx.moveTo(cx, cy);
        ctx.quadraticCurveTo((cx + p.x) / 2 + (p.y - cy) * 0.16, (cy + p.y) / 2 - (p.x - cx) * 0.16, p.x, p.y);
      }
    ctx.stroke();
    if (active?.node.my_memory_count) {
      ctx.globalAlpha = 0.8;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(active.x, active.y);
      ctx.stroke();
    }
  }
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  for (const edge of graph.edges) {
    const a = byId.get(edge.from_entity_id),
      b = byId.get(edge.to_entity_id);
    if (!a || !b || a === b) continue;
    const lit = a === active || b === active;
    ctx.strokeStyle = lit ? "#ffdbe6" : edge.memoryLink ? "#fb9abe" : "#b59cfa";
    ctx.globalAlpha = lit ? 0.82 : active ? 0.025 : Math.max(0.024, Math.min(0.22, 190 / graph.edges.length));
    ctx.lineWidth = lit ? 1.45 : 0.85;
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(b.x, b.y);
    ctx.stroke();
    if (lit && !edge.memoryLink) {
      const angle = Math.atan2(b.y - a.y, b.x - a.x);
      ctx.save();
      ctx.translate(b.x, b.y);
      ctx.rotate(angle);
      ctx.translate(-b.r - 2, 0);
      ctx.fillStyle = "#ffe1ec";
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(-6, -3);
      ctx.lineTo(-6, 3);
      ctx.fill();
      ctx.restore();
      if (camera.zoom > 1.5 || dots.length <= 12) {
        ctx.font = "500 12px system-ui";
        ctx.fillText(edge.relation_type.replaceAll("_", " "), (a.x + b.x) / 2, (a.y + b.y) / 2 - 8);
      }
    }
  }
  const candidates: Dot[] = [];
  for (const p of dots) {
    const { x, y, r, colour, node } = p;
    if (x < -24 || y < -24 || x > w + 24 || y > h + 24) continue;
    const lit = p === active || p.match || neighbours.has(node.id);
    const opacity = lit ? 1 : active ? 0.16 : 0.8 + 0.19 * p.z;
    ctx.fillStyle = colour;
    ctx.strokeStyle = colour;
    ctx.globalAlpha = opacity * 0.09;
    circle(ctx, x, y, 3.2 * r);
    ctx.fill();
    ctx.globalAlpha = opacity * 0.19;
    circle(ctx, x, y, 1.8 * r);
    ctx.fill();
    ctx.globalAlpha = opacity;
    if (node.memory) circle(ctx, x, y, r);
    else {
      ctx.beginPath();
      ctx.moveTo(x, y - r * 1.32);
      ctx.lineTo(x + r * 1.32, y);
      ctx.lineTo(x, y + r * 1.32);
      ctx.lineTo(x - r * 1.32, y);
      ctx.closePath();
    }
    ctx.fill();
    ctx.fillStyle = "#fff8f3";
    circle(ctx, x, y, r * 0.52);
    ctx.fill();
    if (p === active || p.match) {
      ctx.lineWidth = 1.7;
      ctx.strokeStyle = "#fff6f7";
      circle(ctx, x, y, r + 6);
      ctx.stroke();
    }
    const count = counts?.get(node.id);
    if (count) {
      ctx.fillStyle = "#ffe4ae";
      circle(ctx, x + r + 5, y - r - 5, 9);
      ctx.fill();
      ctx.fillStyle = "#281622";
      ctx.font = "bold 11px system-ui";
      ctx.fillText(count > 9 ? "9+" : String(count), x + r + 5, y - r - 5);
    }
    if (p !== active && (lit || (!active && (labels || node.memory_count || dots.length <= 16))))
      candidates.push(p);
  }
  ctx.globalAlpha = 1;
  candidates.sort((a, b) => Number(b.match) - Number(a.match) || b.node.memory_count - a.node.memory_count);
  ctx.font = "600 13px system-ui";
  const boxes: { x: number; y: number; half: number }[] = [];
  const budget = labels ? Math.ceil((w * h) / 4000) : w < 450 ? 3 : 7;
  for (const p of candidates) {
    if (boxes.length >= budget) break;
    const text = p.node.name.length > 22 ? p.node.name.slice(0, 21) + "…" : p.node.name;
    const half = ctx.measureText(text).width / 2 + 7,
      x = p.x,
      y = p.y + p.r + 16;
    if (x - half < 6 || x + half > w - 6 || y < 68 || y > h - 64) continue;
    if (Math.hypot(Math.max(0, Math.abs(x - cx) - half), y - cy) < hub + 18) continue;
    if (boxes.some((b) => Math.abs(b.x - x) < b.half + half + 5 && Math.abs(b.y - y) < 26)) continue;
    boxes.push({ x, y, half });
    ctx.fillStyle = "#140f1ee8";
    ctx.beginPath();
    ctx.roundRect(x - half, y - 11, half * 2, 22, 8);
    ctx.fill();
    ctx.fillStyle = "#fff1f6";
    ctx.fillText(text, x, y);
  }
}
