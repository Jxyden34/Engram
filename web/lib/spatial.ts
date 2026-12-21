import type { Graph } from "./graph";

export type Position = { x: number; y: number; z: number };
export const homeView = { yaw: 0, pitch: 0, x: 0, y: 0, zoom: 1 };
export type Camera = typeof homeView;

/** Relax a repeatable spherical seed in 3D. Only actual edges attract, and a
 * weak inward force keeps disconnected components in the same volume. */
export function arrangeSpace(graph: Graph) {
  const ids = graph.nodes.map((n) => n.id).sort();
  const index = new Map(ids.map((id, i) => [id, i]));
  const edges = graph.edges.flatMap((e) => {
    const a = index.get(e.from_entity_id),
      b = index.get(e.to_entity_id);
    return a === undefined || b === undefined || a === b ? [] : [[a, b] as const];
  });
  const points = ids.map((_, i) => {
    const y = 1 - (2 * (i + 0.5)) / ids.length;
    const r = Math.sqrt(1 - y * y),
      theta = i * 2.399963229728653;
    return { x: r * Math.cos(theta), y, z: r * Math.sin(theta) };
  });
  const spacing = 1.55 / Math.cbrt(Math.max(ids.length, 2));
  for (let step = 0; step < 85; step++) {
    const delta = points.map((p) => ({ x: -0.045 * p.x, y: -0.045 * p.y, z: -0.045 * p.z }));
    function move(a: number, b: number, link: boolean) {
      const p = points[a],
        q = points[b],
        dx = q.x - p.x,
        dy = q.y - p.y,
        dz = q.z - p.z;
      const distance = Math.max(0.001, Math.sqrt(dx * dx + dy * dy + dz * dz));
      const force = link
        ? 0.042 * Math.max(0, distance - spacing)
        : -Math.min(
            0.2,
            (0.004 * spacing * spacing) / (distance * distance) + 0.23 * Math.max(0, spacing - distance),
          );
      const scale = force / distance;
      delta[a].x += dx * scale;
      delta[a].y += dy * scale;
      delta[a].z += dz * scale;
      delta[b].x -= dx * scale;
      delta[b].y -= dy * scale;
      delta[b].z -= dz * scale;
    }
    points.forEach((_, i) => {
      for (let j = 0; j < i; j++) move(i, j, false);
    });
    for (const [a, b] of edges) move(a, b, true);
    points.forEach((p, i) => {
      const d = delta[i],
        k = (1 - step / 90) * Math.min(1, 0.08 / (Math.hypot(d.x, d.y, d.z) || 1));
      p.x += d.x * k;
      p.y += d.y * k;
      p.z += d.z * k;
    });
  }
  const extent = Math.max(0.001, ...points.map((p) => Math.hypot(p.x, p.y, p.z)));
  return new Map(
    ids.map((id, i) => {
      const p = points[i];
      return [id, ids.length === 1 ? { x: 0, y: 0, z: 0 } : { x: p.x / extent, y: p.y / extent, z: p.z / extent }];
    }),
  );
}

/** Orthographic camera keeps objects on screen at Fit for every rotation. */
export function project(p: Position, camera: Camera, width: number, height: number) {
  const { yaw, pitch, zoom } = camera;
  const x = p.x * Math.cos(yaw) + p.z * Math.sin(yaw);
  const back = p.z * Math.cos(yaw) - p.x * Math.sin(yaw);
  const y = p.y * Math.cos(pitch) - back * Math.sin(pitch);
  const z = p.y * Math.sin(pitch) + back * Math.cos(pitch);
  const radius = Math.max(1, Math.min(width - 54, height - 114) / 2);
  return {
    x: width / 2 + camera.x + x * zoom * Math.min(radius * 1.22, (width - 42) / 2),
    y: height / 2 - 9 + camera.y + y * zoom * radius,
    z,
  };
}
