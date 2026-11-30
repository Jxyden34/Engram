export type TimelineEvent = {
  id: string;
  title: string;
  description?: string | null;
  event_type: string;
  occurred_at?: string | null;
  ended_at?: string | null;
  created_at?: string | null;
  importance?: number | null;
  confidence?: number | null;
  entities?: string[];
  source_memory_id?: string | null;
};

export function eventDateLabel(value?: string | null): string {
  if (!value) return 'Date unknown';
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return 'Date unknown';
  return date.toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

export function timelineTypes(events: TimelineEvent[]): string[] {
  return ['All', ...Array.from(new Set(events.map(event => event.event_type).filter(Boolean))).sort((a, b) => a.localeCompare(b))];
}

export function filterTimeline(events: TimelineEvent[], kind: string, query: string): TimelineEvent[] {
  const words = query.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  return events.filter(event => {
    if (kind !== 'All' && event.event_type !== kind) return false;
    const searchable = [event.title, event.description || '', event.event_type, ...(event.entities || [])].join(' ').toLocaleLowerCase();
    return words.every(word => searchable.includes(word));
  });
}
