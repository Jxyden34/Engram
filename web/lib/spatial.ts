import type { Graph } from "./graph";

export type Position = { x: number; y: number; z: number };
export const homeView = { yaw: 0, pitch: 0, x: 0, y: 0, zoom: 1 };
export type Camera = typeof homeView;

function rotate(p: Position, camera: Camera) {
  const { yaw, pitch } = camera;
  const x = p.x * Math.cos(yaw) + p.z * Math.sin(yaw);
  const back = p.z * Math.cos(yaw) - p.x * Math.sin(yaw);
  const y = p.y * Math.cos(pitch) - back * Math.sin(pitch);
  const z = p.y * Math.sin(pitch) + back * Math.cos(pitch);
  return { x, y, z };
}

/** A shared spiral for each group of memories. A memory orbits its most
 * referenced entity. Unlinked memories group by type without inventing links.
 * Sectors have area proportional to membership, and no pairwise simulation. */
export function arrangeSpace(graph: Graph) {
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const anchors = new Map<string, string>();
  for (const e of graph.edges) {
    if (!e.memoryLink) continue;
    const id = e.from_entity_id,
      next = e.to_entity_id;
    const current = anchors.get(id);
    if (!current || byId.get(next)!.memory_count > byId.get(current)!.memory_count) anchors.set(id, next);
  }
  const groups = new Map<string, string[]>();
  for (const n of graph.nodes) {
    const key = n.memory ? anchors.get(n.id) || "unlinked-" + n.memory.memory_type : n.id;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(n.id);
  }
  const points = new Map<string, Position>();
  if (graph.nodes.length === 1) return points.set(graph.nodes[0].id, { x: 0, y: 0, z: 0 });
  let start = 0,
    group = 0;
  for (const [key, ids] of [...groups.entries()].sort(([a], [b]) => a.localeCompare(b))) {
    ids.sort();
    group++;
    const arc = (2 * Math.PI * ids.length) / graph.nodes.length;
    const centre = start + arc / 2;
    ids.forEach((id, i) => {
      const seed = group * 1.732 + i * 2.39996323;
      const t = (group * 0.61803399 + i * 0.41421356) % 1;
      const r = 0.065 + 0.93 * Math.pow(t, 0.68);
      const theta = centre + (((i * 0.61803399 + 0.5) % 1) - 0.5) * arc * 0.92 + 0.86 * r;
      points.set(id, {
        x: r * Math.cos(theta),
        y: r * Math.sin(theta),
        z: 0.52 * Math.sin(seed) * Math.sqrt(1 - r * r),
      });
    });
    start += arc;
  }
  return points;
}

export function project(p: Position, c: Camera, width: number, height: number, hub = 0) {
  const q = rotate(p, c);
  const dx = q.x,
    dy = q.y;
  const a = Math.atan2(dy, dx),
    d = Math.min(1, Math.hypot(dx, dy));
  const inner = hub ? hub + 12 : 0;
  const rx = Math.max(8, width / 2 - 23 - inner);
  const ry = Math.max(8, height / 2 - 74 - inner);
  return {
    x: width / 2 + c.x + Math.cos(a) * (inner + rx * d * c.zoom),
    y: height / 2 + c.y + Math.sin(a) * (inner + ry * d * c.zoom),
    z: q.z,
  };
}
