import type { Session } from './api';
import type { TimelineEvent } from './timeline';

type Store = {
  getItemAsync(key: string): Promise<string | null>;
  setItemAsync(key: string, value: string): Promise<void>;
  deleteItemAsync(key: string): Promise<void>;
};

export type OfflineTimeline = { events: TimelineEvent[]; savedAt: string | null };

const PREFIX = 'engram_timeline_v1_';
const MAX_EVENTS = 20;
const MAX_ENCODED_LENGTH = 1800;

function scope(session: Session): string {
  return `${session.origin}\u0000${session.username}\u0000${session.projectId}`;
}

function scopeId(session: Session): string {
  const value = scope(session);
  let first = 2166136261;
  let second = 5381;
  for (let index = 0; index < value.length; index++) {
    first = Math.imul(first ^ value.charCodeAt(index), 16777619);
    second = Math.imul(second, 33) ^ value.charCodeAt(index);
  }
  return `${(first >>> 0).toString(16).padStart(8, '0')}${(second >>> 0).toString(16).padStart(8, '0')}`;
}

function indexKey(session: Session): string { return PREFIX + scopeId(session) + '_index'; }
function eventKey(session: Session, id: string): string { return PREFIX + scopeId(session) + '_' + id; }

function compact(event: TimelineEvent): TimelineEvent | null {
  if (!event || typeof event.id !== 'string' || !/^[a-zA-Z0-9_-]{1,100}$/.test(event.id) ||
      typeof event.title !== 'string' || !event.title.trim() || typeof event.event_type !== 'string') return null;
  const base: TimelineEvent = {
    id: event.id,
    title: event.title.slice(0, 180),
    event_type: event.event_type.slice(0, 64),
    occurred_at: typeof event.occurred_at === 'string' ? event.occurred_at.slice(0, 80) : null,
    source_memory_id: typeof event.source_memory_id === 'string' ? event.source_memory_id.slice(0, 100) : null,
    ...(typeof event.importance === 'number' && Number.isFinite(event.importance) ? { importance: event.importance } : {}),
    entities: (Array.isArray(event.entities) ? event.entities : [])
      .filter((name): name is string => typeof name === 'string').slice(0, 6).map(name => name.slice(0, 60)),
    description: typeof event.description === 'string' ? event.description : null,
  };
  if (encodeURIComponent(JSON.stringify(base)).length <= MAX_ENCODED_LENGTH) return base;

  // SecureStore accepts small values. Prefer a marked description excerpt, never
  // silently drop an event's title or change its source identifier.
  const chars = Array.from(base.description || '');
  let low = 0, high = chars.length;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    const proposed = { ...base, description: chars.slice(0, middle).join('') + '… [offline excerpt]' };
    if (encodeURIComponent(JSON.stringify(proposed)).length <= MAX_ENCODED_LENGTH) low = middle;
    else high = middle - 1;
  }
  const reduced = { ...base, description: chars.slice(0, low).join('') + '… [offline excerpt]' };
  if (encodeURIComponent(JSON.stringify(reduced)).length > MAX_ENCODED_LENGTH) return null;
  return reduced;
}

export async function readOfflineTimeline(store: Store, session: Session): Promise<OfflineTimeline> {
  const raw = await store.getItemAsync(indexKey(session));
  if (!raw) return { events: [], savedAt: null };
  let index: { scope: string; ids: string[]; savedAt: string };
  try { index = JSON.parse(raw) as typeof index; }
  catch { return { events: [], savedAt: null }; }
  if (index.scope !== scope(session) || !Array.isArray(index.ids) || index.ids.length > MAX_EVENTS ||
      typeof index.savedAt !== 'string' ||
      index.ids.some(id => typeof id !== 'string' || !/^[a-zA-Z0-9_-]{1,100}$/.test(id)) ||
      new Set(index.ids).size !== index.ids.length) return { events: [], savedAt: null };
  const values = await Promise.all(index.ids.map(id => store.getItemAsync(eventKey(session, id))));
  const events = values.flatMap((value, position) => {
    try {
      const item = value ? JSON.parse(value) as TimelineEvent : null;
      return item?.id === index.ids[position] && typeof item.title === 'string' && typeof item.event_type === 'string' ? [item] : [];
    } catch { return []; }
  });
  return { events, savedAt: index.savedAt };
}

export async function saveOfflineTimeline(store: Store, session: Session, events: TimelineEvent[]): Promise<OfflineTimeline> {
  const previous = await readOfflineTimeline(store, session);
  const compacted: TimelineEvent[] = [];
  const seen = new Set<string>();
  for (const event of events) {
    if (compacted.length >= MAX_EVENTS) break;
    const item = compact(event);
    if (item && !seen.has(item.id)) { compacted.push(item); seen.add(item.id); }
  }
  for (const event of compacted) await store.setItemAsync(eventKey(session, event.id), JSON.stringify(event));
  const savedAt = new Date().toISOString();
  // Commit the new index last, then prune outdated entries. A failed write keeps
  // the previous index so a partial refresh does not replace a working snapshot.
  await store.setItemAsync(indexKey(session), JSON.stringify({ scope: scope(session), ids: compacted.map(event => event.id), savedAt }));
  for (const event of previous.events) if (!seen.has(event.id)) await store.deleteItemAsync(eventKey(session, event.id));
  return { events: compacted, savedAt };
}

export async function clearOfflineTimeline(store: Store, session: Session): Promise<void> {
  const previous = await readOfflineTimeline(store, session);
  await store.deleteItemAsync(indexKey(session));
  for (const event of previous.events) await store.deleteItemAsync(eventKey(session, event.id));
}
