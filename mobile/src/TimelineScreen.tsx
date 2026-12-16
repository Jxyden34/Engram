import { useEffect, useState } from 'react';
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';
import { colors } from './theme';
import * as SecureStore from 'expo-secure-store';
import type { Session } from './api';
import { readOfflineTimeline, saveOfflineTimeline } from './timelineCache';
import { eventDateLabel, filterTimeline, TimelineEvent, timelineTypes } from './timeline';

type Props = {
  projectId: string;
  projectName: string;
  session: Session;
  request: (path: string) => Promise<TimelineEvent[]>;
  onOpenSource: (id: string) => Promise<void>;
};

export default function Timeline({ projectId, projectName, session, request, onOpenSource }: Props) {
  const [events, setEvents] = useState<TimelineEvent[]>([]);
  const [kind, setKind] = useState('All');
  const [query, setQuery] = useState('');
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [updatedAt, setUpdatedAt] = useState<string | null>(null);
  const [usingOffline, setUsingOffline] = useState(false);
  const [cacheMessage, setCacheMessage] = useState('');
  const [opening, setOpening] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setEvents([]);
    setKind('All');
    setQuery('');
    setLoading(true);
    setError('');
    setCacheMessage('');
    setUsingOffline(false);
    setUpdatedAt(null);

    async function refreshTimeline() {
      let hasCache = false;
      try {
        const cached = await readOfflineTimeline(SecureStore, session);
        if (!active) return;
        if (cached.savedAt) {
          hasCache = true;
          setEvents(cached.events);
          setUpdatedAt(cached.savedAt);
          setUsingOffline(true);
        }
      } catch {
        // The server path still works if device storage is unavailable.
      }
      try {
        const rows = await request('/api/v1/timeline/events?limit=200');
        if (!active) return;
        setEvents(rows);
        setUpdatedAt(new Date().toISOString());
        setUsingOffline(false);
        setError('');
        // Cache failures cannot invalidate an otherwise successful live read.
        try { await saveOfflineTimeline(SecureStore, session, rows); }
        catch { if (active) setCacheMessage('Offline timeline could not be refreshed on this device.'); }
      } catch (err) {
        if (!active) return;
        if (hasCache) setCacheMessage('Connection unavailable. Showing saved events from this device; reconnect for the latest timeline.');
        else setError(String((err as Error)?.message || err));
      } finally { if (active) setLoading(false); }
    }
    void refreshTimeline();
    return () => { active = false; };
  }, [session.origin, session.username, session.projectId, projectId, refresh]);

  const visible = filterTimeline(events, kind, query);

  async function openSource(id: string) {
    if (opening) return;
    setOpening(id);
    setError('');
    try { await onOpenSource(id); }
    catch (err) { setError(String((err as Error).message || err)); }
    finally { setOpening(null); }
  }

  return <View>
    <View style={styles.headingRow}>
      <View style={styles.headingCopy}>
        <Text style={styles.heading}>Project timeline</Text>
        <Text style={styles.hint}>Read-only events from {projectName}. Linked source memories open in the same project.</Text>
      </View>
      <Pressable style={styles.refresh} accessibilityRole="button" accessibilityLabel="Refresh timeline" disabled={loading} onPress={() => setRefresh(value => value + 1)}>
        <Text style={styles.actionText}>{loading ? 'Loading…' : 'Refresh'}</Text>
      </Pressable>
    </View>
    {updatedAt && <Text style={styles.meta}>{events.length} ${usingOffline ? 'saved offline' : 'live'} events · ${usingOffline ? 'cached' : 'checked'} {new Date(updatedAt).toLocaleString()}</Text>}
    {!!cacheMessage && <Text style={styles.hint} accessibilityRole="alert">{cacheMessage}</Text>}
    <TextInput style={styles.search} value={query} onChangeText={setQuery} placeholder="Find an event or entity…" placeholderTextColor={colors.muted} accessibilityLabel="Search timeline events" />
    <ScrollView horizontal contentContainerStyle={styles.filters} showsHorizontalScrollIndicator={false}>
      {timelineTypes(events).map(type => <Pressable key={type} style={[styles.chip, kind === type && styles.chipActive]} accessibilityRole="button" accessibilityState={{ selected: kind === type }} onPress={() => setKind(type)}>
        <Text style={[styles.chipText, kind === type && styles.selectedText]}>{type.replaceAll('_', ' ')}</Text>
      </Pressable>)}
    </ScrollView>
    {loading && <ActivityIndicator style={styles.loader} color={colors.accent} accessibilityLabel="Loading timeline" />}
    {!!error && <Text style={styles.error} accessibilityRole="alert">{error}</Text>}
    {!loading && !error && !events.length && <Text style={styles.empty}>No events in this project yet. Add events from the web Timeline page.</Text>}
    {!loading && !error && !!events.length && !visible.length && <Text style={styles.empty}>No events match these filters.</Text>}
    {!loading && visible.map(event => <View key={event.id} style={styles.eventCard}>
      <Text style={styles.date}>{eventDateLabel(event.occurred_at)}</Text>
      <View style={styles.eventHeader}>
        <Text style={styles.eventType}>{event.event_type.replaceAll('_', ' ')}</Text>
        {typeof event.importance === 'number' && <Text style={styles.meta}>Importance {event.importance}/10</Text>}
      </View>
      <Text style={styles.eventTitle}>{event.title}</Text>
      {!!event.description && <Text style={styles.description}>{event.description}</Text>}
      {!!event.entities?.length && <Text style={styles.meta}>Related: {event.entities.join(', ')}</Text>}
      {!!event.source_memory_id && <Pressable accessibilityRole="button" disabled={!!opening || usingOffline} accessibilityState={{ disabled: !!opening || usingOffline }} onPress={() => void openSource(event.source_memory_id!)}>
        <Text style={styles.actionText}>{usingOffline ? 'Reconnect to open source memory' : opening === event.source_memory_id ? 'Opening…' : 'Open source memory ›'}</Text>
      </Pressable>}
    </View>)}
  </View>;
}

const styles = StyleSheet.create({
  headingRow: { flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 },
  headingCopy: { flex: 1 },
  heading: { color: colors.text, fontSize: 21, fontWeight: '800' },
  hint: { color: colors.muted, lineHeight: 20, marginTop: 6, marginBottom: 12 },
  refresh: { borderColor: colors.controlBorder, borderWidth: 1, borderRadius: 9, padding: 10 },
  actionText: { color: colors.accent, fontWeight: '700' },
  meta: { color: colors.muted, fontSize: 12, lineHeight: 19 },
  search: { backgroundColor: colors.input, borderColor: colors.controlBorder, borderWidth: 1, borderRadius: 12, padding: 13, color: colors.text, marginTop: 14 },
  filters: { gap: 8, paddingVertical: 15 },
  chip: { backgroundColor: colors.surface, borderColor: colors.controlBorder, borderWidth: 1, paddingHorizontal: 12, paddingVertical: 8, borderRadius: 20 },
  chipActive: { backgroundColor: colors.selected, borderColor: colors.selectedBorder },
  chipText: { color: colors.body, fontWeight: '600' },
  selectedText: { color: colors.accent },
  loader: { marginVertical: 22 },
  error: { backgroundColor: colors.dangerSurface, color: colors.danger, padding: 12, borderRadius: 10, marginVertical: 12 },
  empty: { color: colors.muted, textAlign: 'center', lineHeight: 22, marginTop: 22 },
  eventCard: { backgroundColor: colors.panel, borderColor: colors.border, borderWidth: 1, borderRadius: 15, padding: 16, marginTop: 12, gap: 9 },
  date: { color: colors.accent, fontSize: 12, fontWeight: '700' },
  eventHeader: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 10 },
  eventType: { color: colors.body, fontSize: 12, fontWeight: '700', textTransform: 'capitalize' },
  eventTitle: { color: colors.text, fontSize: 17, fontWeight: '800' },
  description: { color: colors.body, fontSize: 14, lineHeight: 21 },
});
