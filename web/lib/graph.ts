export type Entity = {
  id: string; name: string; entity_type: string; description?: string;
  memory?: MapMemory;
  aliases?: string[]; memory_count: number; relation_count?: number; my_memory_count?: number;
};
export type Relation = {
  id: string; from_entity_id: string; to_entity_id: string;
  relation_type: string; confidence: number; source_memory_id?: string; memoryLink?: boolean;
};
export type MapMemory = {
  id: string; title: string; memory_type: string; updated_at: string; importance: number;
  mine: boolean; archived: boolean; entity_ids: string[];
};
export type MapEntity = Omit<Entity, 'memory_count'>;
export type GraphProfile = {username:string;display_name:string;memories:number;documents:number;events:number;entities:number};
export type Graph = { profile?: GraphProfile; nodes: Entity[]; edges: Relation[]; has_more?: boolean };
export type Point = { x: number; y: number };

export const typeColours: Record<string, string> = {
  person: '#ffbd7a', server: '#ffceb7', device: '#dfabff', project: '#ff9eb5',
  company: '#d5a2ff', software: '#adaeff', place: '#79dbc0',
  organisation: '#f1a7d2', concept: '#f0d77c', other: '#a1aab8',
};
export const entityColour = (type: string) => typeColours[type] || typeColours.other;
export const nodeRadius = (node: Entity) => 13 + Math.min(12, Math.sqrt(Math.max(0, node.memory_count)) * 2);
export const matchesEntity = (entity: Entity, query: string) =>
  [entity.name, entity.description || '', ...(entity.aliases || [])].join(' ').toLowerCase().includes(query.trim().toLowerCase());

type MapPage<T> = { rows: T[]; next: string | null; profile?: GraphProfile };
export async function loadMap(request: <T>(url: string) => Promise<MapPage<T>>, archived: boolean, progress: (n: number) => void) {
  let loaded = 0;
  let profile: GraphProfile | undefined;
  async function read<T>(section: string) {
    const rows: T[] = [];
    let after = '';
    do {
      const url = '/api/v1/knowledge/map/' + section + '?include_archived=' + archived;
      const page = await request<T>(url + (after ? '&after=' + encodeURIComponent(after) : ''));
      if (page.profile) profile = page.profile;
      for (const row of page.rows) rows.push(row);
      if (section !== 'relations') progress(loaded += page.rows.length);
      if (page.next && page.next <= after) throw new Error("Map loading stalled. Please retry.");
      after = page.next || '';
    } while (after);
    return rows;
  }
  const [memories, entities, relations] = await Promise.all([read<MapMemory>('memories'), read<MapEntity>('entities'), read<Relation>('relations')]);
  return {profile, memories, entities, relations};
}

export type MapData = Awaited<ReturnType<typeof loadMap>>;
// Namespace memory IDs so even identical UUIDs from different tables stay distinct.
export function buildMap(data: MapData, mine: boolean, type: string): Graph {
  const directory = new Map(data.entities.filter(e => !type || e.entity_type === type)
    .map(e => [e.id, { ...e, memory_count: 0, my_memory_count: 0 }]));
  const nodes: Entity[] = [], edges: Relation[] = [];
  const owned = new Set<string>();
  for (const m of data.memories) {
    if (mine && !m.mine) continue;
    const id = 'memory-' + m.id;
    if (m.mine) owned.add(m.id);
    let count = 0;
    for (const target of m.entity_ids) {
      const entity = directory.get(target);
      if (!entity) continue;
      entity.memory_count++;
      if (m.mine) entity.my_memory_count++;
      count++;
      edges.push({id: id + '-' + target, from_entity_id:id, to_entity_id:target, memoryLink:true, relation_type:'linked', confidence:1});
    }
    if (type && !count) continue;
    nodes.push({id, memory:m, name:m.title || 'Untitled memory', entity_type:'memory', memory_count:0, relation_count:count, my_memory_count:Number(m.mine)});
  }
  for (const [id,e] of directory) {
    if (mine && !e.my_memory_count) directory.delete(id);
    else nodes.push(e);
  }
  for (const r of data.relations) {
    if (mine && (!r.source_memory_id || !owned.has(r.source_memory_id))) continue;
    if (directory.has(r.from_entity_id) && directory.has(r.to_entity_id)) edges.push(r);
  }
  return {nodes, edges, profile:data.profile};
}

/** Filters never introduce edges whose endpoints are outside the visible map. */
export function filterGraph(graph: Graph, query: string, type: string, confidence: number, focusId = ''): Graph {
  const candidates = graph.nodes.filter(n => !type || n.entity_type === type);
  const candidateIds = new Set(candidates.map(n => n.id));
  const edges = graph.edges.filter(e => e.confidence >= confidence && candidateIds.has(e.from_entity_id) && candidateIds.has(e.to_entity_id));
  let ids = candidateIds;
  if (query.trim() || focusId) {
    const matches = new Set(candidates.filter(n => focusId ? n.id === focusId : matchesEntity(n, query)).map(n => n.id));
    ids = new Set(matches);
    for (const edge of edges) {
      if (matches.has(edge.from_entity_id) || matches.has(edge.to_entity_id)) {
        ids.add(edge.from_entity_id); ids.add(edge.to_entity_id);
      }
    }
  }
  return { nodes: candidates.filter(n => ids.has(n.id)), edges: edges.filter(e => ids.has(e.from_entity_id) && ids.has(e.to_entity_id)) };
}

/** Deterministic, bounded force layout. Calculated once per dataset, never animated. */
export function layoutGraph(graph: Graph): Map<string, Point> {
  const nodes = [...graph.nodes].sort((a, b) => a.id.localeCompare(b.id));
  const index = new Map(nodes.map((n, i) => [n.id, i]));
  const links = graph.edges.filter(e => e.from_entity_id !== e.to_entity_id && index.has(e.from_entity_id) && index.has(e.to_entity_id))
    .sort((a, b) => a.id.localeCompare(b.id));
  const degree = new Map<string, number>();
  for (const edge of links) {
    degree.set(edge.from_entity_id, (degree.get(edge.from_entity_id) || 0) + 1);
    degree.set(edge.to_entity_id, (degree.get(edge.to_entity_id) || 0) + 1);
  }
  const positions = nodes.map((_, i) => {
    const angle = i * 2.399963229728653;
    const radius = Math.sqrt((i + .5) / Math.max(1, nodes.length)) * 270;
    return { x: Math.cos(angle) * radius, y: Math.sin(angle) * radius };
  });
  for (let step = 0; step < 220; step++) {
    const forces = nodes.map(() => ({ x: 0, y: 0 }));
    for (let i = 0; i < nodes.length; i++) {
      for (let j = i + 1; j < nodes.length; j++) {
        const dx = positions[i].x - positions[j].x, dy = positions[i].y - positions[j].y;
        const distance = Math.max(1, Math.hypot(dx, dy));
        const clearance = nodeRadius(nodes[i]) + nodeRadius(nodes[j]) + 26;
        const force = 1500 / (distance * distance) + Math.max(0, clearance - distance) * .65;
        const x = dx / distance * force, y = dy / distance * force;
        forces[i].x += x; forces[i].y += y; forces[j].x -= x; forces[j].y -= y;
      }
    }
    for (const edge of links) {
      const a = index.get(edge.from_entity_id)!, b = index.get(edge.to_entity_id)!;
      const dx = positions[b].x - positions[a].x, dy = positions[b].y - positions[a].y;
      const distance = Math.max(1, Math.hypot(dx, dy));
      // Dense hubs and repeated relationships should not collapse their neighbours.
      const strength = .09 / Math.sqrt(Math.min(degree.get(edge.from_entity_id)!, degree.get(edge.to_entity_id)!));
      const force = (distance - 90) * strength;
      const x = dx / distance * force, y = dy / distance * force;
      forces[a].x += x; forces[a].y += y; forces[b].x -= x; forces[b].y -= y;
    }
    const cooling = 1 - step / 260;
    positions.forEach((p, i) => {
      p.x += Math.max(-8, Math.min(8, forces[i].x - p.x * .002)) * cooling;
      p.y += Math.max(-8, Math.min(8, forces[i].y - p.y * .002)) * cooling;
    });
  }
  return new Map(nodes.map((node, i) => [node.id, positions[i]]));
}

/** Room for node labels is included when fitting both wide and narrow screens. */
export function graphBounds(nodes: Entity[], positions: Map<string, Point>) {
  if (!nodes.length) return { x: -400, y: -280, width: 800, height: 560 };
  const points = nodes.map(n => positions.get(n.id)).filter((p): p is Point => !!p);
  if (!points.length) return { x: -400, y: -280, width: 800, height: 560 };
  const left = Math.min(...points.map(p => p.x)) - 100, top = Math.min(...points.map(p => p.y)) - 65;
  return { x: left, y: top, width: Math.max(220, Math.max(...points.map(p => p.x)) + 100 - left), height: Math.max(180, Math.max(...points.map(p => p.y)) + 65 - top) };
}

/** Project-scoped timeline context attached by canonical/alias entity names.
 * Only explicit event entity links count. A title containing the entity name
 * is never enough to create an inferred relationship.
 */
export type GraphEvent = {
  id: string; title: string; event_type: string;
  occurred_at?: string | null; description?: string | null;
  entities?: string[]; source_memory_id?: string | null;
};
const canonicalEntityName = (value: string) =>
  value.normalize('NFKC').trim().replace(/\s+/g, ' ').toLocaleLowerCase();

export const GRAPH_TIMELINE_SAMPLE_LIMIT = 200;
const TIMELINE_PAGE_SIZE = 15;

export function eventsForEntity(events: GraphEvent[], entity: Entity | null | undefined): GraphEvent[] {
  if (!entity) return [];
  const names = new Set([entity.name, ...(entity.aliases || [])].map(canonicalEntityName).filter(Boolean));
  return events.filter(event => (event.entities || []).some(name => typeof name === 'string' && names.has(canonicalEntityName(name))))
    .sort((a, b) => (b.occurred_at || '').localeCompare(a.occurred_at || '') || a.id.localeCompare(b.id));
}

export function timelineEventPage(events: GraphEvent[], requestedPage: number) {
  const total = events.length;
  const pageCount = Math.ceil(total / TIMELINE_PAGE_SIZE);
  const page = Math.max(0, Math.min(Math.trunc(requestedPage) || 0, pageCount - 1));
  const start = page * TIMELINE_PAGE_SIZE;
  const end = Math.min(start + TIMELINE_PAGE_SIZE, total);
  return { events: events.slice(start, end), page, pageCount, total, first: total ? start + 1 : 0, last: end };
}

export function timelineEventCounts(events: GraphEvent[], entities: Entity[]): Map<string, number> {
  const result = new Map<string, number>();
  for (const entity of entities) {
    // Match every linked event in the same bounded sample as the inspector.
    const names = new Set([entity.name, ...(entity.aliases || [])].map(canonicalEntityName).filter(Boolean));
    const count = events.filter(event => (event.entities || []).some(name => typeof name === 'string' && names.has(canonicalEntityName(name)))).length;
    if (count) result.set(entity.id, count);
  }
  return result;
}

/** A connected group is inferred solely from explicitly stored graph edges.
 * This operates on the already project-scoped and filtered API sample.
 */
export type GraphCluster = { id: string; entityIds: string[]; label: string; edgeCount: number };
export function graphClusters(graph: Graph): GraphCluster[] {
  const nodes = [...graph.nodes].sort((a, b) => a.id.localeCompare(b.id));
  const parent = new Map(nodes.map(node => [node.id, node.id]));
  const root = (id: string): string => {
    let current = id;
    while (parent.get(current) !== current) current = parent.get(current)!;
    while (id !== current) { const next = parent.get(id)!; parent.set(id, current); id = next; }
    return current;
  };
  for (const edge of graph.edges) {
    if (!parent.has(edge.from_entity_id) || !parent.has(edge.to_entity_id)) continue;
    const left = root(edge.from_entity_id), right = root(edge.to_entity_id);
    if (left !== right) parent.set(right, left);
  }
  const grouped = new Map<string, Entity[]>();
  for (const node of nodes) {
    const id = root(node.id);
    if (!grouped.has(id)) grouped.set(id, []);
    grouped.get(id)!.push(node);
  }
  const counts = new Map<string, number>();
  for (const edge of graph.edges) {
    if (!parent.has(edge.from_entity_id) || !parent.has(edge.to_entity_id)) continue;
    const id = root(edge.from_entity_id);
    counts.set(id, (counts.get(id) || 0) + 1);
  }
  return [...grouped.entries()].map(([id, members]) => {
    const leader = [...members].sort((a, b) =>
      b.memory_count - a.memory_count || a.name.localeCompare(b.name) || a.id.localeCompare(b.id))[0];
    return {
      id: leader.id,
      entityIds: members.map(node => node.id),
      label: leader.name,
      edgeCount: counts.get(id) || 0,
    };
  }).sort((a, b) => b.entityIds.length - a.entityIds.length || a.label.localeCompare(b.label) || a.id.localeCompare(b.id));
}
