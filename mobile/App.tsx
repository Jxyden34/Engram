import { colors } from './src/theme';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, AppState, Image, KeyboardAvoidingView, Linking, Platform, Pressable, SafeAreaView, ScrollView, Share, StyleSheet, Text, TextInput, View } from 'react-native';
import { StatusBar } from 'expo-status-bar';
import * as SecureStore from 'expo-secure-store';
import { api, AgentDraft, ApiError, login, Memory, normalizeOrigin, Project, Proposal, ScanRun, Session } from './src/api';
import { assignInbox, CaptureDraft, draftsFor, inboxFor, newDraft, newInboxDraft, readDrafts, removeDraft, saveDraft, updateDraft } from './src/drafts';
import { clearOfflineLibrary, OfflineLibrary, readOfflineLibrary, saveOfflineLibrary, searchOffline, toggleFavorite } from './src/offline';
import MemoryDetail from './src/MemoryDetail';
import Ask from './src/Ask';
import Inbox from './src/Inbox';
import Notifications from './src/Notifications';
import Timeline from './src/TimelineScreen';
import type { TimelineEvent } from './src/timeline';
import { clearOfflineTimeline } from './src/timelineCache';
import PhotoCapture from './src/PhotoCapture';
import VoiceCapture from './src/VoiceCapture';
import { captureTemplates } from './src/memoryTools';
import appConfig from './app.json';

const KEY = 'engram_mobile_session';
const logo = require('./assets/icon.png');
type Tab = 'Capture' | 'Inbox' | 'Memories' | 'Timeline' | 'Search' | 'Ask' | 'Agent' | 'Workspace' | 'Notifications' | 'Settings';
const sections: { title: string; tabs: Tab[] }[] = [
  { title: 'Library', tabs: ['Memories', 'Timeline', 'Search', 'Ask'] },
  { title: 'Workspace', tabs: ['Workspace', 'Agent', 'Notifications'] },
  { title: 'Capture & review', tabs: ['Capture', 'Inbox'] },
  { title: 'System', tabs: ['Settings'] },
];
const workspaceLinks = [
  { title: 'Library', links: [['Overview', '/'], ['Memories', '/memories'], ['Documents', '/documents'], ['Knowledge graph', '/knowledge'], ['Timeline', '/timeline']] },
  { title: 'Workspace', links: [['Intelligence', '/intelligence'], ['Projects', '/projects'], ['Memory Agent', '/agent']] },
  { title: 'Capture & review', links: [['Memory Inbox', '/imports'], ['Connectors', '/connectors'], ['Approvals', '/approvals'], ['Notifications', '/notifications']] },
  { title: 'System', links: [['Health & about', '/system'], ['Observability', '/observability'], ['Disaster Recovery', '/disaster-recovery'], ['Audit trail', '/audit'], ['Personal API Gateway', '/settings']] },
];

export default function App() {
  const [ready, setReady] = useState(false);
  const [session, setSession] = useState<Session | null>(null);
  const [server, setServer] = useState('');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [projects, setProjects] = useState<Project[]>([]);
  const [tab, setTab] = useState<Tab>('Capture');
  const section = sections.find(group => group.tabs.includes(tab))!;
  const [memories, setMemories] = useState<Memory[]>([]);
  const [offlineLibrary, setOfflineLibrary] = useState<OfflineLibrary>({ items: [], savedAt: null });
  const [usingOffline, setUsingOffline] = useState(false);
  const [searchIsOffline, setSearchIsOffline] = useState(false);
  const [libraryLoading, setLibraryLoading] = useState(false);
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [memoryType, setMemoryType] = useState('All');
  const activeScope = useRef('');
  const loadSequence = useRef(0);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [reviewed, setReviewed] = useState<Proposal[]>([]);
  const [agentTitle, setAgentTitle] = useState('');
  const [agentContent, setAgentContent] = useState('');
  const [runs, setRuns] = useState<ScanRun[]>([]);
  const [reviewId, setReviewId] = useState<string | null>(null);
  const [reviewSources, setReviewSources] = useState<Memory[]>([]);
  const [selected, setSelected] = useState<Memory | null>(null);
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<Memory[] | null>(null);
  const [title, setTitle] = useState('');
  const [content, setContent] = useState('');
  const composer = useRef({ title: '', content: '' });
  const captureInput = useRef<TextInput>(null);
  const [inboxTitle, setInboxTitle] = useState('');
  const [inboxContent, setInboxContent] = useState('');
  const [sharedPhoto, setSharedPhoto] = useState('');
  const [incomingShare, setIncomingShare] = useState('');
  const inboxComposer = useRef({ title: '', content: '' });
  const editing = useRef<CaptureDraft | null>(null);
  const [editingId, setEditingId] = useState<string | null>(null);
  const clearing = useRef<Promise<void> | null>(null);
  const [drafts, setDrafts] = useState<CaptureDraft[]>([]);
  const [captureMessage, setCaptureMessage] = useState('');
  const [draft, setDraft] = useState<AgentDraft | null>(null);
  const [busy, setBusy] = useState(false);
  const busyNow = useRef(false);
  const [error, setError] = useState('');
  const [scanMessage, setScanMessage] = useState('');

  useEffect(() => {
    if (!session || !['ios', 'android'].includes(Platform.OS)) {
      setIncomingShare(''); setSharedPhoto('');
      return;
    }
    let active = true;
    async function readIncomingShare() {
      try {
        const Sharing = await import('expo-sharing');
        const items = Sharing.getSharedPayloads();
        if (items.length === 1 && items[0].shareType === 'image') {
          const [photo] = await Sharing.getResolvedSharedPayloadsAsync();
          if (active && photo?.contentUri && /^(file|content):/.test(photo.contentUri)) {
            setSharedPhoto(photo.contentUri);
            setTab('Capture');
            setIncomingShare('');
          }
          return;
        }
        const text = items
          .filter(item => item.shareType === 'text' || item.shareType === 'url')
          .map(item => item.value.trim()).filter(Boolean).join('\n');
        if (active) setIncomingShare(text);
      } catch {
        // Older native builds have no incoming share module.
      }
    }
    readIncomingShare();
    const link = Linking.addEventListener('url', readIncomingShare);
    const foreground = AppState.addEventListener('change', state => {
      if (state === 'active') readIncomingShare();
    });
    return () => { active = false; link.remove(); foreground.remove(); };
  }, [session?.token, session?.projectId]);

  function changeTitle(value: string) { composer.current.title = value; setTitle(value); }
  function changeContent(value: string) { composer.current.content = value; setContent(value); }
  function stopEditing() { editing.current = null; setEditingId(null); }
  function changeInboxTitle(value: string) { inboxComposer.current.title = value; setInboxTitle(value); }
  function changeInboxContent(value: string) { inboxComposer.current.content = value; setInboxContent(value); }

  async function queueInbox(current: Session, nextTitle: string, nextContent: string) {
    await saveDraft(SecureStore, newInboxDraft(current, nextTitle, nextContent));
    setDrafts(await readDrafts(SecureStore));
  }

  async function storeComposer(current: Session) {
    const created = newDraft(current, composer.current.title, composer.current.content);
    const previous = editing.current;
    const item = previous ? { ...created, id: previous.id, createdAt: previous.createdAt } : created;
    if (previous) {
      await updateDraft(SecureStore, item);
    } else {
      await saveDraft(SecureStore, item);
    }
    stopEditing(); changeTitle(''); changeContent('');
    setDrafts(await readDrafts(SecureStore));
    return item;
  }

  async function keepComposer(current: Session) {
    if (composer.current.content.trim() || composer.current.title.trim()) await storeComposer(current);
    else { stopEditing(); changeTitle(''); changeContent(''); }
  }

  async function discardIncomingShare() {
    if (!['ios', 'android'].includes(Platform.OS)) return;
    const sharing = await import('expo-sharing');
    sharing.clearSharedPayloads();
    setSharedPhoto('');
    setIncomingShare('');
  }

  async function clearSession(current: Session) {
    if (clearing.current) return clearing.current;
    clearing.current = (async () => {
      if (inboxComposer.current.title.trim() || inboxComposer.current.content.trim()) {
        await queueInbox(current, inboxComposer.current.title, inboxComposer.current.content);
        changeInboxTitle(''); changeInboxContent('');
      }
      await keepComposer(current);
      await discardIncomingShare().catch(() => setError('Could not clear incoming share. Remove it before signing in again.'));
      await SecureStore.deleteItemAsync(KEY);
      activeScope.current = '';
      setSession(null); setProjects([]); setMemories([]); setOfflineLibrary({ items: [], savedAt: null }); setUsingOffline(false); setProposals([]); setReviewed([]); setRuns([]); setReviewId(null); setReviewSources([]); setSelected(null); setResults(null);
    })();
    try { await clearing.current; } finally { clearing.current = null; }
  }

  async function call<T>(current: Session, path: string, method = 'GET', body?: object): Promise<T> {
    try { return await api<T>(current, path, method, body); }
    catch (e) { if (e instanceof ApiError && e.status === 401) await clearSession(current); throw e; }
  }

  async function load(current: Session) {
    const sequence = ++loadSequence.current;
    setLibraryLoading(true);
    try { await loadLibrary(current, sequence); }
    finally { if (sequence === loadSequence.current) setLibraryLoading(false); }
  }

  async function loadLibrary(current: Session, sequence: number) {
    const scope = `${current.origin}\u0000${current.username}\u0000${current.projectId}`;
    const cached = await readOfflineLibrary(SecureStore, current).catch(() => ({ items: [], savedAt: null }));
    if (activeScope.current !== scope || sequence !== loadSequence.current) return;
    setOfflineLibrary(cached);
    if (cached.savedAt) { setMemories(cached.items); setUsingOffline(true); }
    try {
      const nextMemories = await call<Memory[]>(current, '/api/v1/memories?limit=50');
      if (activeScope.current !== scope || sequence !== loadSequence.current) return;
      setMemories(nextMemories); setUsingOffline(false);
      const saved = await saveOfflineLibrary(SecureStore, current, nextMemories).catch(() => null);
      if (saved && activeScope.current === scope && sequence === loadSequence.current) setOfflineLibrary(saved);
      const [nextProposals, nextRuns, nextReviewed] = await Promise.all([
        call<Proposal[]>(current, '/api/v1/agent/proposals?status=pending&limit=50'),
        call<ScanRun[]>(current, '/api/v1/agent/runs?limit=5'),
        call<Proposal[]>(current, '/api/v1/agent/proposals?status=accepted&limit=10'),
      ]);
      if (activeScope.current === scope && sequence === loadSequence.current) { setProposals(nextProposals); setRuns(nextRuns); setReviewed(nextReviewed); }
    } catch (error) {
      if (!cached.savedAt) throw error;
    }
  }

  useEffect(() => {
    (async () => {
      setDrafts(await readDrafts(SecureStore));
      const value = await SecureStore.getItemAsync(KEY);
      if (!value) return;
      const saved = JSON.parse(value) as Session;
      setSession(saved); setServer(saved.origin); setUsername(saved.username);
      api<Project[]>(saved, '/api/v1/projects').then(setProjects).catch(async error => {
        if (error instanceof ApiError && error.status === 401) await clearSession(saved);
      });
    })().catch(error => setError(String(error.message || error))).finally(() => setReady(true));
  }, []);

  useEffect(() => {
    if (!session) return;
    activeScope.current = `${session.origin}\u0000${session.username}\u0000${session.projectId}`;
    setMemories([]); setOfflineLibrary({ items: [], savedAt: null }); setUsingOffline(false); setSearchIsOffline(false); setProposals([]); setRuns([]); setReviewId(null); setReviewSources([]); setSelected(null); setResults(null); setDraft(null);
    setScanMessage('');
    setReviewed([]); setAgentTitle(''); setAgentContent('');
    setFavoritesOnly(false); setMemoryType('All');
    load(session).catch(e => setError(String(e.message || e)));
  }, [session?.token, session?.projectId]);

  async function act(task: () => Promise<void>) {
    if (busyNow.current) return;
    busyNow.current = true; setError(''); setBusy(true);
    try { await task(); } catch (e) { setError(String((e as Error).message || e)); }
    finally { busyNow.current = false; setBusy(false); }
  }

  async function signIn() {
    await act(async () => {
      const origin = normalizeOrigin(server);
      const auth = await login(origin, username.trim(), password);
      const provisional: Session = { origin, token: auth.token, username: auth.username, isAdmin: auth.is_admin, projectId: '' };
      const list = await api<Project[]>(provisional, '/api/v1/projects');
      const chosen = list.find(project => project.slug === 'personal') || list[0];
      const next = { ...provisional, projectId: chosen?.id || '', projectName: chosen?.name || 'Personal' };
      await SecureStore.setItemAsync(KEY, JSON.stringify(next));
      setProjects(list); setSession(next); setPassword('');
    });
  }

  async function switchProject(id: string) {
    if (!session) return;
    await act(async () => {
      await keepComposer(session);
      if (session.projectId !== id) await discardIncomingShare();
      const next = { ...session, projectId: id, projectName: projects.find(project => project.id === id)?.name || '' };
      await SecureStore.setItemAsync(KEY, JSON.stringify(next));
      setSession(next); setTab('Capture'); setCaptureMessage('');
    });
  }

  async function signOut() {
    if (!session) return;
    await act(async () => {
      try { await api(session, '/api/v1/mobile/logout', 'POST'); }
      finally { await clearSession(session); }
    });
  }

  async function deliverDraft(current: Session, item: CaptureDraft) {
    if (item.origin !== current.origin || item.username !== current.username || item.projectId !== current.projectId) {
      throw new Error('Switch to the draft’s original project before sending it.');
    }
    await call(current, '/api/v1/memories', 'POST', { title: item.title, content: item.content, source_type: 'manual' });
    try { await removeDraft(SecureStore, item.id); }
    catch { throw new Error('Sent to Engram, but the local draft could not be removed. Check Memories before sending it again.'); }
    setDrafts(await readDrafts(SecureStore));
    await load(current).catch(() => {});
    if (!projects.length) api<Project[]>(current, '/api/v1/projects').then(setProjects).catch(() => {});
  }

  async function sendInbox(item: CaptureDraft, projectId: string) {
    if (!session || !projects.some(project => project.id === projectId) || !inboxFor(drafts, session).some(draft => draft.id === item.id)) {
      throw new Error('Choose an available project for an Inbox item from this account.');
    }
    const assigned = assignInbox(item, session, projectId);
    // Keep reviewed edits in the Inbox if the destination cannot be reached.
    await updateDraft(SecureStore, item);
    setDrafts(await readDrafts(SecureStore));
    await call({ ...session, projectId }, '/api/v1/memories', 'POST', { title: assigned.title.trim(), content: assigned.content.trim(), source_type: 'manual' });
    try { await removeDraft(SecureStore, item.id); }
    catch { throw new Error('Saved to Engram, but the Inbox copy could not be removed. Check Memories before retrying.'); }
    setDrafts(await readDrafts(SecureStore));
    if (session.projectId === projectId) await load(session).catch(() => {});
  }

  async function capture() {
    if (!session) return;
    await act(async () => {
      const item = await storeComposer(session);
      try { await deliverDraft(session, item); setCaptureMessage('Saved to Engram.'); }
      catch (error) {
        setCaptureMessage(String((error as Error).message || error).startsWith('Sent to Engram') ? 'Sent to Engram; check Memories before trying again.' : 'Saved securely on this device. Check Memories before retrying if the request timed out.');
        setError(String((error as Error).message || error));
      }
    });
  }

  async function runSearch() {
    if (!session || !query.trim()) return;
    await act(async () => {
      try {
        setResults(await call<Memory[]>(session, '/api/v1/search', 'POST', { query: query.trim(), limit: 20, include_documents: false }));
        setSearchIsOffline(false);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) throw error;
        if (!offlineLibrary.savedAt) throw error;
        setResults(searchOffline(offlineLibrary.items, query));
        setSearchIsOffline(true);
      }
    });
  }

  async function seedCapture(nextTitle: string, nextContent: string) {
    if (!session) return;
    await act(async () => {
      await keepComposer(session);
      changeTitle(nextTitle); changeContent(nextContent); setTab('Capture'); setSelected(null);
      setCaptureMessage('Review and edit before saving as a new memory. Shorten long text if it exceeds secure draft storage.');
    });
  }

  async function openReview(proposal: Proposal) {
    if (!session) return;
    await act(async () => {
      const ids = [proposal.memory_id, proposal.related_memory_id].filter((id): id is string => !!id);
      const sources = await Promise.all(ids.map(id => call<Memory>(session, `/api/v1/memories/${id}`)));
      setReviewSources(sources); setReviewId(proposal.id); setDraft(proposal.evidence?.draft || null);
      setAgentTitle(proposal.evidence?.draft?.title || ''); setAgentContent(proposal.evidence?.draft?.content || '');
    });
  }

  async function useAgentDraft(proposal: Proposal, suggestion: AgentDraft) {
    if (!session || !suggestion.safe_to_merge || !suggestion.title || !suggestion.content || proposal.draft_stale) return;
    await act(async () => {
      await keepComposer(session);
      changeTitle(suggestion.title || ''); changeContent(suggestion.content || '');
      setTab('Capture'); setCaptureMessage('Review this draft before saving it as a new memory. The source memories stay unchanged.');
    });
  }

  function confirmDismiss(proposal: Proposal) {
    if (!session) return;
    Alert.alert('Dismiss finding?', 'This removes the finding from the pending review list. It does not change either memory.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Dismiss', style: 'destructive', onPress: () => { void act(async () => {
        await call(session, `/api/v1/agent/proposals/${proposal.id}/dismiss`, 'POST');
        setReviewId(null); setReviewSources([]); setDraft(null); await load(session);
      }); } },
    ]);
  }

  function confirmApprove(proposal: Proposal) {
    if (!session) return;
    const label = proposal.proposal_type === 'duplicate' ? 'Save reviewed memory' : proposal.proposal_type === 'related' ? 'Approve connection' : 'Mark reviewed';
    const explanation = proposal.proposal_type === 'duplicate' ? 'Create a new memory from the edited draft and record this finding as reviewed? The source memories stay unchanged.' : proposal.proposal_type === 'related' ? 'Create a related link between these two memories and record your approval?' : 'Record that you reviewed this finding? This does not edit the memory or resolve its facts automatically.';
    Alert.alert(label + '?', explanation, [{ text: 'Cancel', style: 'cancel' }, { text: label, onPress: () => void act(async () => {
      const source_updated_at = Object.fromEntries(reviewSources.map(source => [source.id, source.updated_at]));
      await call(session, `/api/v1/agent/proposals/${proposal.id}/approve`, 'POST', { source_updated_at, ...(proposal.proposal_type === 'duplicate' ? { title: agentTitle, content: agentContent } : {}) });
      setReviewId(null); setReviewSources([]); setDraft(null); await load(session); setScanMessage(`${label} complete.`);
    }) }]);
  }

  const review = proposals.find(item => item.id === reviewId);
  const favorites = offlineLibrary.items.filter(item => item.favorite);
  const listedMemories = favoritesOnly ? favorites : memories;
  const memoryTypes = ['All', ...new Set(listedMemories.map(item => item.memory_type))];
  const visibleMemories = listedMemories.filter(item => memoryType === 'All' || item.memory_type === memoryType);
  function selectTab(next: Tab) {
    setTab(next);
    setSelected(null);
    setError('');
  }

  const memoryActions = (item: Memory) => <View style={styles.row}>
    <Pressable style={styles.secondary} disabled={busy || libraryLoading} accessibilityRole="button" accessibilityLabel={favorites.some(saved => saved.id === item.id) ? 'Remove favourite' : 'Save favourite'} onPress={() => act(async () => {
      if (!session) return;
      const current = session;
      const scope = activeScope.current;
      const saved = await toggleFavorite(SecureStore, current, item);
      if (activeScope.current === scope) { setOfflineLibrary(saved); if (usingOffline) setMemories(saved.items); }
    })}><Text style={styles.link}>{favorites.some(saved => saved.id === item.id) ? '★ Saved' : '☆ Save favourite'}</Text></Pressable>
    <Pressable style={styles.secondary} disabled={busy} accessibilityRole="button" onPress={() => act(async () => { await Share.share({ title: item.title, message: `${item.title}\n\n${item.content}${item.truncated ? '\n\n[Offline excerpt]' : ''}` }); })}><Text style={styles.link}>Share</Text></Pressable>
  </View>;
  const card = (item: Memory) => <Pressable key={item.id} style={styles.card} onPress={() => setSelected(item)} accessibilityRole="button">
    <Text style={styles.cardTitle}>{item.title}</Text>
    {favorites.some(saved => saved.id === item.id) && <Text style={styles.meta}>★ Favourite on this device</Text>}
    <Text style={styles.meta}>{item.memory_type} · {new Date(item.updated_at).toLocaleDateString()}</Text>
    <Text style={styles.preview} numberOfLines={2}>{item.content}</Text>{item.truncated && <Text style={styles.meta}>Offline excerpt</Text>}
  </Pressable>;

  if (!ready) return <SafeAreaView style={styles.center}><ActivityIndicator color={colors.accent} /></SafeAreaView>;
  if (!session) return <SafeAreaView style={styles.root}><StatusBar style="light" /><KeyboardAvoidingView style={styles.fill} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
    <ScrollView contentContainerStyle={styles.login} keyboardShouldPersistTaps="handled">
      <Image source={logo} style={styles.loginLogo} accessible={false} /><Text style={styles.hero}>Enter Engram</Text>
      <Text style={styles.sub}>v{appConfig.expo.version} · Mobile preview</Text>
      <Text style={styles.label}>Server URL</Text><TextInput style={styles.input} value={server} onChangeText={setServer} placeholder="https://engram.example.com" placeholderTextColor={colors.muted} autoCapitalize="none" keyboardType="url" />
      <Text style={styles.label}>Username</Text><TextInput style={styles.input} value={username} onChangeText={setUsername} autoCapitalize="none" placeholder="Username" placeholderTextColor={colors.muted} />
      <Text style={styles.label}>Password</Text><TextInput style={styles.input} value={password} onChangeText={setPassword} secureTextEntry placeholder="Password" placeholderTextColor={colors.muted} onSubmitEditing={signIn} />
      {!!error && <Text style={styles.error}>{error}</Text>}
      <Pressable style={styles.primary} onPress={signIn} disabled={busy} accessibilityRole="button"><Text style={styles.primaryText}>{busy ? 'Connecting…' : 'Sign in'}</Text></Pressable>
      <Text style={styles.hint}>Use your Engram account. Your session is stored in your device's secure storage.</Text>
    </ScrollView>
  </KeyboardAvoidingView></SafeAreaView>;

  return <SafeAreaView style={styles.root}><StatusBar style="light" />
    <View style={styles.header}>
      <View style={styles.headerTitle}>
        <Image source={logo} style={styles.headerLogo} accessible={false} />
        <Text style={styles.heading}>{tab}</Text>
      </View>
      <Text style={styles.beta}>v{appConfig.expo.version}</Text>
    </View>
    {!!incomingShare && <View style={{ padding: 12 }}>
      <Text style={styles.hint}>Shared text or link is ready for the local Inbox.</Text>
      <Pressable disabled={busy} style={styles.secondary} accessibilityRole="button" onPress={() => void act(async () => {
        await queueInbox(session, 'Shared capture', incomingShare);
        setIncomingShare('');
        setSelected(null); setTab('Inbox');
        try {
          const Sharing = await import('expo-sharing');
          Sharing.clearSharedPayloads();
        } catch {
          setError('Saved to Inbox. The shared item could not be cleared; check Inbox before saving again.');
        }
      })}><Text style={styles.link}>Save to local Inbox</Text></Pressable>
    </View>}
    <View style={styles.navigation}>
      <View style={styles.sectionNav} accessibilityLabel="Engram sections">
        {sections.map(group => <Pressable key={group.title} disabled={busy} accessibilityRole="button"
          accessibilityState={{ selected: section === group }}
          style={[styles.tab, section === group && styles.tabActive]}
          onPress={() => { if (section !== group) selectTab(group.tabs[0]); }}>
          <Text style={[styles.tabText, section === group && styles.tabTextActive]}>{group.title}</Text>
        </Pressable>)}
      </View>
      {section.tabs.length > 1 && <View style={styles.sectionNav} accessibilityLabel={section.title + ' tabs'}>
        {section.tabs.map(item => <Pressable key={item} disabled={busy} accessibilityRole="button"
          accessibilityState={{ selected: tab === item }}
          style={[styles.tab, tab === item && styles.tabActive]} onPress={() => selectTab(item)}>
          <Text style={[styles.tabText, tab === item && styles.tabTextActive]}>
            {item === 'Inbox' ? `Inbox (${inboxFor(drafts, session).length})` : item === 'Agent' ? 'Memory Agent' : item}
          </Text>
        </Pressable>)}
      </View>}
    </View>
    {projects.length > 1 && <ScrollView horizontal style={styles.projectRow} contentContainerStyle={styles.projectContent} showsHorizontalScrollIndicator={false}>
      {projects.map(project => <Pressable key={project.id} style={[styles.chip, session.projectId === project.id && styles.chipActive]} onPress={() => switchProject(project.id)} accessibilityRole="button"><Text style={styles.chipText}>{project.name}</Text></Pressable>)}
    </ScrollView>}
    {!!error && <Text style={styles.errorBanner}>{error}</Text>}
    <ScrollView style={styles.fill} contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
      {tab === 'Capture' && <>
        <Text style={styles.section}>Quick capture</Text>
        <Text style={styles.hint}>Project: {projects.find(project => project.id === session.projectId)?.name || session.projectName || 'Selected project'}</Text>
        {!!editingId && <Text style={styles.hint}>Editing a saved draft</Text>}
        <ScrollView horizontal style={styles.filterRow} contentContainerStyle={styles.filterContent} showsHorizontalScrollIndicator={false}>{captureTemplates.map(template => <Pressable key={template.name} style={styles.chip} disabled={busy} accessibilityRole="button" accessibilityLabel={`${template.name} capture template`} onPress={() => seedCapture(template.title, template.content)}><Text style={styles.chipText}>＋ {template.name}</Text></Pressable>)}</ScrollView>
        <TextInput ref={captureInput} style={[styles.input, styles.multiline]} value={content} onChangeText={value => { changeContent(value); setCaptureMessage(''); }} placeholder="What should Engram remember?" placeholderTextColor={colors.muted} multiline textAlignVertical="top" maxLength={1200} accessibilityLabel="Capture text" />
        <PhotoCapture key={JSON.stringify([session.token, session.projectId, sharedPhoto])}
          project={session.projectName || 'Personal'} disabled={busy} sharedUri={sharedPhoto}
          upload={body => call(session, '/api/v1/documents/photos', 'POST', body)}
          clearShare={() => {
            setSharedPhoto('');
            void import('expo-sharing').then(module => module.clearSharedPayloads()).catch(() => setError('Could not clear the shared photo.'));
          }} />
        <VoiceCapture key={`${session.token}:${session.projectId}`} content={content} onContent={changeContent} onKeyboard={() => captureInput.current?.focus()} disabled={busy} />
        <TextInput style={styles.input} value={title} onChangeText={changeTitle} placeholder="Title (optional)" placeholderTextColor={colors.muted} maxLength={100} accessibilityLabel="Capture title" />
        <Pressable style={styles.primary} disabled={busy || (!content.trim() && !title.trim())} onPress={capture} accessibilityRole="button"><Text style={styles.primaryText}>Save capture</Text></Pressable>
        <Text style={styles.hint}>Saved securely on this device first. Engram sends it now if the server is reachable.</Text>
        {!!captureMessage && <Text style={styles.hint}>{captureMessage}</Text>}
        <Text style={[styles.section, { marginTop: 28 }]}>Saved drafts ({draftsFor(drafts, session).length})</Text>
        {draftsFor(drafts, session).map(item => <View key={item.id} style={styles.card}>
          <Text style={styles.cardTitle}>{item.title}</Text><Text style={styles.preview}>{item.content}</Text>
          <Text style={styles.meta}>{new Date(item.createdAt).toLocaleString()}</Text>
          <View style={styles.row}>
            <Pressable disabled={busy} onPress={() => act(async () => { if (editing.current?.id !== item.id) await keepComposer(session); editing.current = item; setEditingId(item.id); changeTitle(item.title); changeContent(item.content); setCaptureMessage(''); })} accessibilityRole="button"><Text style={styles.link}>Edit</Text></Pressable>
            <Pressable disabled={busy || editingId === item.id} onPress={() => act(async () => { await deliverDraft(session, item); setCaptureMessage('Draft sent to Engram.'); })} accessibilityRole="button"><Text style={styles.link}>Send</Text></Pressable>
            <Pressable disabled={busy} onPress={() => Alert.alert('Delete saved draft?', 'This removes the only local copy.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Delete', style: 'destructive', onPress: () => { void act(async () => { await removeDraft(SecureStore, item.id); if (editing.current?.id === item.id) { stopEditing(); changeTitle(''); changeContent(''); } setDrafts(await readDrafts(SecureStore)); }); } }])} accessibilityRole="button"><Text style={styles.link}>Delete</Text></Pressable>
          </View>
        </View>)}
        {!draftsFor(drafts, session).length && <Text style={styles.empty}>No drafts waiting to send in this project.</Text>}
      </>}
      {tab === 'Inbox' && <Inbox key={session.token} items={inboxFor(drafts, session)} projects={projects} disabled={busy}
        title={inboxTitle} content={inboxContent} onTitle={changeInboxTitle} onContent={changeInboxContent}
        onBusy={value => { busyNow.current = value; setBusy(value); }}
        onQueue={(nextTitle, nextContent) => queueInbox(session, nextTitle, nextContent)} onSend={sendInbox}
        onDelete={async id => { if (!inboxFor(drafts, session).some(item => item.id === id)) throw new Error('Inbox item not found for this account.'); await removeDraft(SecureStore, id); setDrafts(await readDrafts(SecureStore)); }} />}
      {tab === 'Memories' && <>
        {selected ? <><Pressable onPress={() => setSelected(null)}><Text style={styles.link}>← Back to memories</Text></Pressable><MemoryDetail key={`${session.token}:${session.projectId}:${selected.id}`} memory={selected} request={path => call(session, path)} onOpen={setSelected} onCapture={seedCapture} disabled={busy} />{memoryActions(selected)}</> :
          <><View style={styles.row}><Text style={styles.section}>{favoritesOnly ? `${favorites.length} favourites` : `${memories.length} recent memories`}</Text><Pressable onPress={() => setTab('Capture')}><Text style={styles.link}>＋ Capture</Text></Pressable></View>
            {offlineLibrary.savedAt && <Text style={styles.hint}>{usingOffline ? 'Offline library' : 'Saved for offline reading'} · refreshed {new Date(offlineLibrary.savedAt).toLocaleString()} · {offlineLibrary.items.length} copies</Text>}
            <Pressable style={styles.secondary} disabled={busy || libraryLoading} onPress={() => act(async () => load(session))} accessibilityRole="button"><Text style={styles.link}>{libraryLoading ? 'Refreshing…' : 'Refresh from server'}</Text></Pressable>
            <View style={[styles.row, { marginTop: 20 }]}>{[false, true].map(saved => <Pressable key={String(saved)} style={[styles.chip, favoritesOnly === saved && styles.chipActive]} accessibilityRole="button" accessibilityState={{ selected: favoritesOnly === saved }} onPress={() => { setFavoritesOnly(saved); setMemoryType('All'); }}><Text style={styles.chipText}>{saved ? `★ Favourites (${favorites.length})` : 'Recent'}</Text></Pressable>)}</View>
            {favoritesOnly && <Text style={styles.hint}>Up to 10 favourites stay in this device’s offline library. Long memories are excerpts; copies may be older than the server.</Text>}
            <ScrollView horizontal style={styles.filterRow} contentContainerStyle={styles.filterContent} showsHorizontalScrollIndicator={false}>{memoryTypes.map(type => <Pressable key={type} style={[styles.chip, memoryType === type && styles.chipActive]} accessibilityRole="button" accessibilityState={{ selected: memoryType === type }} accessibilityLabel={`Filter ${type} memories`} onPress={() => setMemoryType(type)}><Text style={styles.chipText}>{type.replaceAll('_', ' ')}</Text></Pressable>)}</ScrollView>
            {visibleMemories.map(card)}{!visibleMemories.length && <Text style={styles.empty}>{favoritesOnly && !favorites.length ? 'Open a memory and tap Save favourite to keep it here.' : 'No memories match this filter.'}</Text>}</>}
      </>}
      {tab === 'Timeline' && <Timeline key={`${session.origin}:${session.username}:${session.projectId}`} projectId={session.projectId} session={session} projectName={projects.find(project => project.id === session.projectId)?.name || session.projectName || 'this project'} request={path => call<TimelineEvent[]>(session, path)} onOpenSource={async id => { const sourceScope = activeScope.current; const source = await call<Memory>(session, `/api/v1/memories/${encodeURIComponent(id)}`); if (activeScope.current !== sourceScope) return; setSelected(source); setTab('Memories'); }} />}
      {tab === 'Search' && <><Text style={styles.section}>Search this project</Text><TextInput style={styles.input} value={query} onChangeText={value => { setQuery(value); setResults(null); setSelected(null); setSearchIsOffline(false); }} placeholder="What are you looking for?" placeholderTextColor={colors.muted} returnKeyType="search" onSubmitEditing={runSearch} />
        <Pressable style={styles.primary} disabled={busy || !query.trim()} onPress={runSearch}><Text style={styles.primaryText}>Search</Text></Pressable>
        {searchIsOffline && <Text style={styles.hint}>Offline results from {offlineLibrary.items.length} saved memories, including favourites. Connect for full search.</Text>}
        {results?.map(card)}{results?.length === 0 && <Text style={styles.empty}>No matches found.</Text>}
        {selected && <View style={styles.card}><MemoryDetail key={`${session.token}:${session.projectId}:${selected.id}`} memory={selected} request={path => call(session, path)} onOpen={setSelected} onCapture={seedCapture} disabled={busy} />{memoryActions(selected)}</View>}
      </>}
      {tab === 'Ask' && <Ask key={`${session.token}:${session.projectId}`} projectId={session.projectId} projectName={session.projectName || 'this project'} request={(path, method, body) => call(session, path, method, body)} onOpen={memory => { setSelected(memory); setTab('Memories'); }} onCapture={seedCapture} disabled={busy} />}
      {tab === 'Agent' && <><Text style={styles.section}>Memory agent findings</Text><Text style={styles.hint}>Review source memories before using a suggestion. The agent never changes them automatically.</Text>
        <Pressable style={styles.secondary} disabled={busy} onPress={() => act(async () => { setScanMessage(''); const result = await call<{ total: number }>(session, '/api/v1/agent/scan', 'POST'); await load(session); setScanMessage(result.total ? `Scan complete: ${result.total} new finding${result.total === 1 ? '' : 's'}.` : 'Scan complete: no new findings.'); })}><Text style={styles.link}>Run scan</Text></Pressable>
        {!!scanMessage && <Text style={styles.hint}>{scanMessage}</Text>}
        {review ? <>
          <Pressable onPress={() => { setReviewId(null); setReviewSources([]); setDraft(null); }} accessibilityRole="button"><Text style={styles.link}>← Back to findings</Text></Pressable>
          <Text style={[styles.section, { marginTop: 20 }]}>{review.proposal_type.replaceAll('_', ' ')} review</Text>
          <Text style={styles.preview}>{review.reason}</Text>
          {Object.entries(review.evidence || {}).filter(([key]) => key !== 'draft').map(([key, value]) => <Text key={key} style={styles.meta}>{key.replaceAll('_', ' ')}: {String(value)}</Text>)}
          <Text style={[styles.section, { marginTop: 24 }]}>Source memories</Text>
          {reviewSources.map(source => <View key={source.id} style={styles.card}><Text style={styles.cardTitle}>{source.title}</Text><Text style={styles.content}>{source.content}</Text><Text style={styles.meta}>Updated {new Date(source.updated_at).toLocaleString()}</Text></View>)}
          {review.proposal_type === 'duplicate' && <Pressable style={styles.secondary} disabled={busy} onPress={() => act(async () => { const result = await call<AgentDraft>(session, `/api/v1/agent/proposals/${review.id}/draft`, 'POST'); setDraft(result); setAgentTitle(result.title || ''); setAgentContent(result.content || ''); await load(session); })} accessibilityRole="button"><Text style={styles.link}>{draft ? 'Regenerate draft' : 'Generate consolidation draft'}</Text></Pressable>}
          {draft && <View style={[styles.card, { marginTop: 16 }]}><Text style={styles.cardTitle}>{draft.safe_to_merge ? draft.title : 'Keep these separate'}</Text><Text style={styles.preview}>{draft.reason}</Text>{!!draft.content && <Text style={styles.content}>{draft.content}</Text>}
            {review.draft_stale && <Text style={styles.error}>A source changed since this draft. Regenerate it before use.</Text>}
            {draft.safe_to_merge && !review.draft_stale && <><TextInput style={styles.input} value={agentTitle} onChangeText={setAgentTitle} editable={!busy} maxLength={300} accessibilityLabel="Reviewed Agent title" /><TextInput style={[styles.input, styles.multiline]} value={agentContent} onChangeText={setAgentContent} editable={!busy} multiline maxLength={10000} accessibilityLabel="Reviewed Agent content" /><Pressable style={styles.secondary} disabled={busy || !agentTitle.trim() || !agentContent.trim()} onPress={() => confirmApprove(review)} accessibilityRole="button"><Text style={styles.link}>Save reviewed memory</Text></Pressable></>}
          </View>}
          {review.proposal_type !== 'duplicate' && <Pressable style={styles.secondary} disabled={busy} accessibilityRole="button" onPress={() => confirmApprove(review)}><Text style={styles.link}>{review.proposal_type === 'related' ? 'Approve connection' : 'Mark reviewed'}</Text></Pressable>}
          <Pressable style={styles.secondary} disabled={busy} onPress={() => confirmDismiss(review)} accessibilityRole="button"><Text style={styles.link}>Dismiss finding</Text></Pressable>
        </> : <>
          <Text style={[styles.section, { marginTop: 24 }]}>{proposals.length} pending</Text>
          {proposals.map(proposal => <View key={proposal.id} style={styles.card}><Text style={styles.cardTitle}>{proposal.memory_title || proposal.proposal_type.replaceAll('_', ' ')}</Text><Text style={styles.meta}>{proposal.proposal_type.replaceAll('_', ' ')}{proposal.related_title ? ` · ${proposal.related_title}` : ''}</Text><Text style={styles.preview}>{proposal.reason}</Text><Pressable style={styles.secondary} disabled={busy} onPress={() => openReview(proposal)} accessibilityRole="button"><Text style={styles.link}>Review sources and actions</Text></Pressable></View>)}
        </>}
        {!proposals.length && <Text style={styles.empty}>No pending findings. Run a scan to check this project.</Text>}
        <Text style={[styles.section, { marginTop: 28 }]}>Recently reviewed</Text>
        {reviewed.map(item => <View key={item.id} style={styles.card}><Text style={styles.cardTitle}>{item.memory_title || item.proposal_type}</Text><Text style={styles.meta}>{item.proposal_type} · {item.reviewed_by} · {item.reviewed_at ? new Date(item.reviewed_at).toLocaleString() : ''}</Text>{item.result_memory_id && <Pressable style={styles.secondary} disabled={busy} accessibilityRole="button" onPress={() => act(async () => { setSelected(await call<Memory>(session, `/api/v1/memories/${item.result_memory_id}`)); setTab('Memories'); })}><Text style={styles.link}>Open reviewed memory</Text></Pressable>}</View>)}
        {!reviewed.length && <Text style={styles.empty}>No approved findings yet.</Text>}
        <Text style={[styles.section, { marginTop: 28 }]}>Recent scans</Text>
        {runs.map(run => <View key={run.id} style={styles.card}><Text style={styles.cardTitle}>{run.trigger_type === 'scheduled' ? 'Automatic' : 'Manual'} scan · {run.status}</Text><Text style={styles.meta}>{new Date(run.created_at).toLocaleString()}</Text>{run.result && <Text style={styles.preview}>{run.result.total} new findings</Text>}{!!run.error_message && <Text style={styles.error}>{run.error_message}</Text>}</View>)}
        {!runs.length && <Text style={styles.empty}>No scans yet.</Text>}
      </>}
      {tab === 'Notifications' && <Notifications key={session.token + session.projectId} origin={session.origin} request={(path, method) => call(session, path, method)} />}
      {tab === 'Workspace' && <>
        <Text style={styles.hint}>Tools open in your browser. Sign in there and choose your project if prompted.</Text>
        {workspaceLinks.map(group => <View key={group.title} style={styles.workspaceGroup}>
          <Text style={styles.section} accessibilityRole="header">{group.title}</Text>
          <View style={styles.card}>
            {group.links.map(([label, path], i) => <Pressable key={path} disabled={busy}
              style={[styles.workspaceLink, i > 0 && styles.workspaceDivider]} accessibilityRole="link"
              onPress={() => void act(async () => {
                await Linking.openURL(normalizeOrigin(session.origin) + path);
              })}>
              <Text style={styles.workspaceLabel}>{label}</Text>
              <Text style={styles.link} accessible={false}>↗</Text>
            </Pressable>)}
          </View>
        </View>)}
      </>}

      {tab === 'Settings' && <><Text style={styles.section}>Account</Text><Text style={styles.content}>{session.username}</Text><Text style={styles.meta}>{session.origin}</Text><Text style={styles.hint}>Project: {projects.find(p => p.id === session.projectId)?.name || 'Personal'}</Text>
        <Pressable style={styles.secondary} disabled={busy || libraryLoading} onPress={() => Alert.alert('Clear offline project copies?', 'Remove saved memories, favourites and timeline events for this project from this device? Server data is unaffected.', [{ text: 'Cancel', style: 'cancel' }, { text: 'Clear', style: 'destructive', onPress: () => { void act(async () => { await clearOfflineLibrary(SecureStore, session); await clearOfflineTimeline(SecureStore, session); setOfflineLibrary({ items: [], savedAt: null }); setSelected(null); setResults(null); if (usingOffline) setMemories([]); }); } }])} accessibilityRole="button"><Text style={styles.link}>Clear project offline memories and timeline</Text></Pressable>
        <Pressable style={styles.secondary} onPress={signOut} disabled={busy}><Text style={styles.link}>Sign out and revoke session</Text></Pressable></>}
    </ScrollView>
    {busy && <ActivityIndicator style={styles.spinner} color={colors.accent} />}
  </SafeAreaView>;
}

const styles = StyleSheet.create({
  filterRow: { flexGrow: 0, marginVertical: 16 }, filterContent: { gap: 8 },
  root: { flex: 1, backgroundColor: colors.background }, fill: { flex: 1 }, center: { flex: 1, backgroundColor: colors.background, justifyContent: 'center' },
  login: { flexGrow: 1, padding: 28, justifyContent: 'center' }, loginLogo: { width: 56, height: 56, borderRadius: 13 }, hero: { color: colors.text, fontSize: 34, fontWeight: '800', marginTop: 22 }, sub: { color: colors.muted, marginTop: 8, marginBottom: 34 },
  label: { color: colors.body, fontWeight: '700', marginBottom: 8, marginTop: 16 }, input: { backgroundColor: colors.input, color: colors.text, borderWidth: 1, borderColor: colors.controlBorder, borderRadius: 14, padding: 15, fontSize: 16, marginBottom: 6 }, multiline: { minHeight: 180 },
  primary: { backgroundColor: colors.accent, padding: 16, borderRadius: 14, alignItems: 'center', marginTop: 20 }, primaryText: { color: colors.onAccent, fontWeight: '800', fontSize: 16 }, secondary: { padding: 14, borderRadius: 13, borderWidth: 1, borderColor: colors.controlBorder, marginTop: 16, alignItems: 'center' },
  hint: { color: colors.muted, lineHeight: 20, marginTop: 14 }, error: { color: colors.danger, marginTop: 12 }, errorBanner: { color: colors.danger, backgroundColor: colors.dangerSurface, padding: 10 },
  header: { paddingHorizontal: 20, paddingTop: 18, paddingBottom: 12, flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }, heading: { color: colors.text, fontSize: 26, fontWeight: '800', marginTop: 4, marginBottom: 10 }, beta: { color: colors.accent, fontSize: 11, fontWeight: '800' },
  headerTitle: { flexDirection: 'row', alignItems: 'center', gap: 10, flexShrink: 1 },
  headerLogo: { width: 32, height: 32, borderRadius: 8 },
  projectRow: { flexGrow: 0, maxHeight: 55 }, projectContent: { paddingHorizontal: 20, paddingBottom: 12, gap: 8 }, chip: { paddingHorizontal: 14, paddingVertical: 7, backgroundColor: colors.input, borderRadius: 20 }, chipActive: { backgroundColor: colors.selected }, chipText: { color: colors.text, fontWeight: '700' },
  body: { padding: 20, paddingBottom: 40 }, section: { color: colors.body, fontSize: 18, fontWeight: '800', marginBottom: 14 }, row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: 16, marginBottom: 8 }, link: { color: colors.accent, fontWeight: '800' },
  card: { backgroundColor: colors.panel, borderWidth: 1, borderColor: colors.border, borderRadius: 16, padding: 17, marginBottom: 12 }, cardTitle: { color: colors.text, fontSize: 17, fontWeight: '800', marginBottom: 7 }, meta: { color: colors.muted, fontSize: 12, marginBottom: 7 }, preview: { color: colors.body, lineHeight: 21 }, content: { color: colors.body, fontSize: 16, lineHeight: 25, marginVertical: 14 }, empty: { color: colors.muted, marginTop: 28, textAlign: 'center' },
  navigation: { paddingHorizontal: 16, paddingBottom: 8, borderBottomWidth: 1, borderBottomColor: colors.border },
  sectionNav: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 6 },
  tab: { minHeight: 44, paddingHorizontal: 9, justifyContent: 'center', borderRadius: 9, borderColor: colors.border, borderWidth: 1 },
  tabActive: { backgroundColor: colors.selected, borderColor: colors.selectedBorder },
  tabText: { color: colors.muted, fontSize: 12, fontWeight: '600' },
  tabTextActive: { color: colors.accent, fontWeight: '700' },
  workspaceGroup: { marginTop: 20 },
  workspaceLink: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', minHeight: 48, gap: 12 },
  workspaceDivider: { borderTopWidth: 1, borderTopColor: colors.border },
  workspaceLabel: { flex: 1, color: colors.text, fontSize: 15 },
  spinner: { position: 'absolute', right: 18, bottom: 24 },
});
