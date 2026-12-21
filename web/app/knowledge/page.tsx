"use client";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { useDisplay } from "@/components/DisplayPreferences";
import Topbar from "@/components/Topbar";
import Modal from "@/components/Modal";
import NetworkMap from "@/components/NetworkMap";
import { api, dateText } from "@/lib/api";
import { Entity, Graph, GraphEvent, entityColour, eventsForEntity, graphClusters, filterGraph, matchesEntity, timelineEventCounts, timelineEventPage, GRAPH_TIMELINE_SAMPLE_LIMIT } from "@/lib/graph";

type Detail = Entity & {
  relations: { id: string; relation_type: string; from_name: string; to_name: string; confidence: number; source_memory_id?: string; source_title?: string }[];
  memories: { id: string; title: string; memory_type: string; importance: number; source_type: string; versions: number; conflicts: number }[];
  has_more: boolean;
};

function TimelineEventList({ events }: { events: GraphEvent[] }) {
  const [requestedPage, setRequestedPage] = useState(0);
  const { events: rows, page, pageCount, total, first, last } = timelineEventPage(events, requestedPage);

  if (!total) return <p className="meta">No events explicitly linked to this entity in the current project sample.</p>;

  return <>
    <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
      <p className="meta" role="status">Showing {first}–{last} of {total} linked events.</p>
      {pageCount > 1 && <div className="row" role="group" aria-label="Timeline event pages">
        <button type="button" className="ghostButton" aria-controls="graph-timeline-results" disabled={page === 0} onClick={() => setRequestedPage(page - 1)}>Previous</button>
        <button type="button" className="ghostButton" aria-controls="graph-timeline-results" disabled={page === pageCount - 1} onClick={() => setRequestedPage(page + 1)}>Next</button>
      </div>}
    </div>
    <div id="graph-timeline-results">
      {rows.map(event => <article className="knowledgeTimelineEvent" key={event.id}>
        <span className="meta">{event.occurred_at ? dateText(event.occurred_at) : "Date unknown"} · {event.event_type.replaceAll("_", " ")}</span>
        <strong>{event.title}</strong>
        {event.description && <p className="meta">{event.description}</p>}
        {event.source_memory_id && <a className="ghostButton" href={'/memories/' + encodeURIComponent(event.source_memory_id)}>Open source memory</a>}
      </article>)}
    </div>
  </>;
}

export default function KnowledgePage() {
  const [graph, setGraph] = useState<Graph>({ nodes: [], edges: [] });
  const [entities, setEntities] = useState<Entity[]>([]);
  const [mapPage, setMapPage] = useState(0);
  const [detailPage, setDetailPage] = useState(0);
  const [relationQuery, setRelationQuery] = useState("");
  const [limit, setLimit] = useState(240);
  const [query, setQuery] = useState("");
  const [type, setType] = useState("");
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [mine, setMine] = useState(false);
  const [confidence, setConfidence] = useState(0);
  const [focus, setFocus] = useState(false);
  const display = useDisplay();
  const [labelsOverride, setLabels] = useState<boolean | null>(null);
  const labels = labelsOverride ?? display.labels;
  const [showTimeline, setShowTimeline] = useState(false);
  const [timelineEvents, setTimelineEvents] = useState<GraphEvent[]>([]);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [timelineError, setTimelineError] = useState("");
  const [selectedId, setSelectedId] = useState("");
  useEffect(() => {
    const id = new URLSearchParams(window.location.search).get("entity");
    if (id && /^[a-f0-9-]{36}$/i.test(id)) setSelectedId(id);
  }, []);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [detailError, setDetailError] = useState("");
  const [showAdd, setShowAdd] = useState(false);
  const [saving, setSaving] = useState(false);
  const [addError, setAddError] = useState("");
  const [enriching, setEnriching] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    Promise.all([
      api<Graph>(`/api/v1/knowledge/graph?include_profile=true&only_mine=${mine}&limit=${limit}&offset=${mapPage * limit}&entity_type=${encodeURIComponent(type)}`, { signal: controller.signal }),
      api<Entity[]>("/api/v1/knowledge/entities?limit=250", { signal: controller.signal }),
    ]).then(([next, list]) => {
      if (controller.signal.aborted) return;
      const directory = new Map(list.map(entity => [entity.id, entity]));
      setGraph({ ...next, nodes: next.nodes.map(node => ({ ...directory.get(node.id), ...node })) });
      setEntities(mine ? next.nodes : list); setLoaded(true);
    }).catch(e => { if (!controller.signal.aborted) { setError(e.message); setGraph({ nodes: [], edges: [] }); setLoaded(false); } })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [limit, mapPage, revision, type, mine]);

  useEffect(() => {
    setDetail(null); setDetailError("");
    if (!selectedId) return;
    const controller = new AbortController();
    api<Detail>(`/api/v1/knowledge/entities/${selectedId}?limit=25&offset=${detailPage * 25}`, { signal: controller.signal })
      .then(value => { if (!controller.signal.aborted) setDetail(value); })
      .catch(e => { if (!controller.signal.aborted) setDetailError(e.message); });
    return () => controller.abort();
  }, [selectedId, detailPage, revision]);

  useEffect(() => {
    if (!showTimeline) {
      setTimelineEvents([]); setTimelineError(""); setTimelineLoading(false);
      return;
    }
    const controller = new AbortController();
    setTimelineEvents([]); setTimelineError(""); setTimelineLoading(true);
    // Same authenticated, project-scoped API as the native companion Timeline.
    api<GraphEvent[]>("/api/v1/timeline/events?limit=" + GRAPH_TIMELINE_SAMPLE_LIMIT, { signal: controller.signal })
      .then(rows => { if (!controller.signal.aborted) setTimelineEvents(rows); })
      .catch(error => { if (!controller.signal.aborted) setTimelineError(String(error.message || error)); })
      .finally(() => { if (!controller.signal.aborted) setTimelineLoading(false); });
    return () => controller.abort();
  }, [showTimeline, revision]);

  const visible = useMemo(() => filterGraph(graph, query, type, confidence, focus ? selectedId : ""), [graph, query, type, confidence, focus, selectedId]);
  const types = useMemo(() => [...new Set([...graph.nodes, ...entities].map(n => n.entity_type))].sort(), [graph, entities]);
  const connectedGroups = useMemo(() => graphClusters(visible).filter(group => group.entityIds.length > 1), [visible]);
  const list = entities.filter(n => (!type || n.entity_type === type) && matchesEntity(n, query));
  const selected = (detail?.id === selectedId ? detail : null) || entities.find(n => n.id === selectedId) || graph.nodes.find(n => n.id === selectedId);
  const inMap = graph.nodes.some(n => n.id === selectedId);
  const hiddenSelection = selectedId && !visible.nodes.some(n => n.id === selectedId);
  const eventCounts = useMemo(
    () => showTimeline ? timelineEventCounts(timelineEvents, graph.nodes) : new Map<string, number>(),
    [showTimeline, timelineEvents, graph.nodes],
  );
  const selectedTimeline = useMemo(
    () => showTimeline ? eventsForEntity(timelineEvents, selected) : [],
    [showTimeline, timelineEvents, selected],
  );

  useEffect(() => { setDetailPage(0); setRelationQuery(""); }, [selectedId]);

  function clearSelection() { setSelectedId(""); setFocus(false); }
  function resetFilters() { setMine(false); setMapPage(0); setQuery(""); setType(""); setConfidence(0); setFocus(false); }

  async function enrich() {
    setEnriching(true); setError("");
    try {
      const result = await api<{ queued: number }>("/api/v1/knowledge/enrich-all", { method: "POST" });
      setNotice(`Queued ${result.queued} memories for enrichment. Refresh the map after processing finishes.`);
    } catch (e: any) { setError(e.message); }
    finally { setEnriching(false); }
  }

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget);
    setSaving(true); setAddError("");
    try {
      await api("/api/v1/knowledge/entities", { method: "POST", body: JSON.stringify({
        name: form.get("name"), entity_type: form.get("entity_type") || "other", description: form.get("description"),
        aliases: String(form.get("aliases") || "").split(",").map(x => x.trim()).filter(Boolean),
      }) });
      setShowAdd(false); setRevision(v => v + 1);
    } catch (e: any) { setAddError(e.message); }
    finally { setSaving(false); }
  }

  return <>
    <Topbar eyebrow="Library" title="Knowledge graph" />
    {error && <div className="errorBox" role="alert">{error} <button className="ghostButton" onClick={() => setRevision(v => v + 1)}>Retry</button></div>}
    {notice && <div className="successBox" role="status">{notice}</div>}
    <div className="graphBar">
      <input aria-label="Search loaded entities" className="input" type="search" placeholder="Find a name, idea or alias…" value={query} onChange={e => { setQuery(e.target.value); setFocus(false); }} />
      <div className="row">
        <button type="button" className="ghostButton" aria-expanded={filtersOpen} aria-controls="map-filters" onClick={()=>setFiltersOpen(v=>!v)}>Filters{type||confidence||mine?" •":""}</button>
        <button className="ghostButton" disabled={loading} onClick={() => setRevision(v => v + 1)}>{loading ? "Loading…" : "Refresh"}</button>
        <button className="ghostButton" onClick={() => { setAddError(""); setShowAdd(true); }}>+ Entity</button>
        <button className="button primary" disabled={enriching} onClick={enrich}>{enriching ? "Queuing…" : "Enrich memories"}</button>
      </div>
    </div>
    <section hidden={!filtersOpen} id="map-filters" className="knowledgeFilters" aria-label="Graph filters">
      <label><span id="graph-type-label">Entity type</span><select aria-labelledby="graph-type-label" className="input" value={type} onChange={e => { clearSelection(); setMapPage(0); setType(e.target.value); }}><option value="">All types</option>{types.map(t => <option key={t} value={t}>{t}</option>)}</select></label>
      <label><span id="graph-confidence-label">Relationship confidence</span><select aria-labelledby="graph-confidence-label" className="input" value={confidence} onChange={e => setConfidence(Number(e.target.value))}><option value={0}>All relationships</option><option value={.7}>70% and above</option><option value={.9}>90% and above</option></select></label>
      <label><span id="graph-size-label">Map size</span><select aria-labelledby="graph-size-label" className="input" value={limit} disabled={loading} onChange={e => { setMapPage(0); setLimit(Number(e.target.value)); }}>{[40, 80, 120, 240].map(n => <option key={n} value={n}>Up to {n} entities</option>)}</select></label>
    </section>
    <div className="knowledgeExplorer">
      <section className="panel knowledgeMapPanel" aria-label="Relationship map" aria-busy={loading}>
        <div className="panelHead"><div><h2>{mine ? "My connections" : "Connections"}</h2><span className="meta" aria-live="polite">{visible.nodes.length} entities · {visible.edges.length} relationships{query.trim() && " · matches + neighbours"}{focus && " · focused connections"}{showTimeline && ` · ${timelineLoading ? "loading timeline" : `${timelineEvents.length} timeline events`}`}</span></div><div className="row" style={{ flexWrap: "wrap", justifyContent: "flex-end" }}><button type="button" className="ghostButton" aria-pressed={showTimeline} onClick={() => setShowTimeline(on => !on)}>{showTimeline ? "✓ Timeline overlay" : "Timeline overlay"}</button><label className="knowledgeCheck"><input type="checkbox" checked={labels} onChange={e => setLabels(e.target.checked)} />All labels</label></div></div>
        {(mapPage > 0 || graph.has_more) && <div className="row" role="group" aria-label="Map pages">
          <button className="ghostButton" disabled={loading || !mapPage} onClick={() => { clearSelection(); setMapPage(mapPage - 1); }}>Previous map</button>
          <span className="meta" aria-live="polite">Page {mapPage + 1}</span>
          <button className="ghostButton" disabled={loading || !graph.has_more} onClick={() => { clearSelection(); setMapPage(mapPage + 1); }}>Next map</button>
        </div>}
        {loading && !loaded ? <div className="networkEmpty" role="status">Building your map…</div> : (visible.nodes.length || (graph.profile && !graph.nodes.length && !query && !type && !mapPage)) ?
          <NetworkMap profile={graph.profile} mine={mine} onToggleMine={()=>{ clearSelection(); resetFilters(); setMine(!mine); }} graph={visible} selectedId={selectedId} query={query} allLabels={labels} eventCounts={eventCounts} onSelect={setSelectedId} onClear={clearSelection} /> :
          <div className="networkEmpty"><span className="networkEmptyIcon" aria-hidden="true">◎</span><h3>{error && !loaded ? "Map unavailable" : graph.nodes.length ? "No entities match these filters" : "Your connections start here"}</h3><p>{error && !loaded ? "Retry loading the map above." : graph.nodes.length ? "Try a broader search or show all entity types." : "Enrich your memories to discover entities and their relationships, or add an entity yourself."}</p>{graph.nodes.length > 0 && <button className="ghostButton" onClick={resetFilters}>Clear filters</button>}</div>}
        {selectedId && <button className="ghostButton knowledgeMobileDetails" aria-controls="graph-inspector" onClick={() => document.getElementById("graph-inspector")?.focus()}>View entity details ↓</button>}
        <div className="knowledgeLegend">{[...new Set(visible.nodes.map(n => n.entity_type))].sort().map(t => <button key={t} className="knowledgeType" onClick={() => { clearSelection(); setMapPage(0); setType(type === t ? "" : t); }} aria-pressed={type === t}><i style={{ background: entityColour(t) }} />{t}</button>)}<span className="meta">{graph.profile ? "Pink spokes connect your memories" : "Size reflects memory count and depth"}</span></div>
        <div className="knowledgeClusters" aria-label="Connected entity groups">
          <div className="row" style={{ marginTop: 12, flexWrap: "wrap" }}><strong className="meta">Connected groups</strong><span className="meta">{connectedGroups.length} groups with 2+ entities, within this filtered project map</span></div>
          <div className="row" style={{ flexWrap: "wrap", justifyContent: "flex-start", gap: 8 }}>
            {connectedGroups.slice(0, 8).map(group => <button key={group.id} type="button" className="ghostButton" onClick={() => { setSelectedId(group.id); setFocus(true); setQuery(""); }} aria-label={`Inspect ${group.label} group with ${group.entityIds.length} linked entities`}>{group.label} · {group.entityIds.length}</button>)}
            {!connectedGroups.length && <span className="meta">No connected groups match the current filters.</span>}
            {connectedGroups.length > 8 && <span className="meta">Showing 8 of {connectedGroups.length} groups</span>}
          </div>
        </div>
        <p className="knowledgeScope">Map shows up to {limit} of the most connected entities. Search covers the {entities.length} loaded directory entries; matching map entities include their direct neighbours. <button onClick={resetFilters}>Clear filters</button></p>
      </section>
      <aside id="graph-inspector" tabIndex={-1} className="panel knowledgeInspector" aria-label={selectedId ? "Entity details" : "Entity directory"}>
        {selectedId ? <>
          <div className="panelHead"><button className="ghostButton" onClick={clearSelection}>← All entities</button><span className="meta">Entity details</span></div>
          <div className="knowledgeDetail" aria-live="polite">
            {selected && <><span className="knowledgeType"><i style={{ background: entityColour(selected.entity_type) }} />{selected.entity_type}</span><h2>{selected.name}</h2></>}
            {detailError ? <div className="errorBox" role="alert">{detailError}<button className="ghostButton" onClick={() => setRevision(v => v + 1)}>Retry</button></div> : !detail || detail.id !== selectedId ? <p className="meta" role="status">Loading entity…</p> : <>
              {detail.description && <p className="knowledgeDescription">{detail.description}</p>}
              {!!detail.aliases?.length && <p className="meta">Also known as {detail.aliases.join(", ")}</p>}
              <div className="knowledgeDetailStats"><span><strong>{detail.memories.length}</strong> memories shown</span><span><strong>{detail.relations.length}</strong> relationships shown</span></div>
              <button className="ghostButton knowledgeFocus" disabled={!inMap} aria-pressed={focus} onClick={() => { setFocus(v => !v); setQuery(""); }}>{focus ? "Show full map" : "Focus connections"}</button>
              {(!inMap || hiddenSelection) && <p className="meta">{!inMap ? "This entity is outside the current map sample. Increase the map size to explore more connections." : "Current filters hide this entity."}</p>}
              <h3>Relationships</h3>{!detail.relations.length && <p className="meta">No relationships yet.</p>}
              {(detailPage > 0 || detail.has_more) && <div className="row" role="group" aria-label="Entity evidence pages">
                <button className="ghostButton" disabled={!detailPage} onClick={() => setDetailPage(detailPage - 1)}>Previous</button>
                <span className="meta" aria-live="polite">Page {detailPage + 1}</span>
                <button className="ghostButton" disabled={!detail.has_more} onClick={() => setDetailPage(detailPage + 1)}>Next</button>
              </div>}
              {detail.relations.length > 0 && <input className="input" type="search" aria-label="Filter relationships on this page"
                placeholder="Filter connections on this page" value={relationQuery} onChange={e => setRelationQuery(e.target.value)} />}
              {detail.relations.filter(r => [r.from_name, r.relation_type.replaceAll("_", " "), r.to_name]
                .join(" ").toLowerCase().includes(relationQuery.trim().toLowerCase())).map(r => <div key={r.id}>
                <div className="knowledgeRelation"><span>{r.from_name}</span><small>{r.relation_type.replaceAll("_", " ")} → <span>{Math.round(r.confidence * 100)}%</span></small><span>{r.to_name}</span></div>
                {r.source_memory_id && <a className="meta" href={`/memories/${r.source_memory_id}`}>Source · {r.source_title}</a>}
              </div>)}
              {showTimeline && <section aria-label="Entity-linked timeline events">
                <h3>Timeline connections</h3>
                {timelineLoading && <p role="status" className="meta">Loading project events…</p>}
                {!!timelineError && <div className="errorBox" role="alert">Timeline unavailable: {timelineError} <button className="ghostButton" onClick={() => setRevision(v => v + 1)}>Retry</button></div>}
                {!timelineLoading && !timelineError && <>
                  <p className="meta">This overlay checks up to {GRAPH_TIMELINE_SAMPLE_LIMIT} project events; it is not the full timeline.</p>
                  <TimelineEventList key={selectedId + ":" + revision} events={selectedTimeline} />
                </>}
              </section>}
              <h3>Linked memories</h3>{!detail.memories.length && <p className="meta">No linked memories yet.</p>}
              {detail.memories.map(m => <div key={m.id}>
                <a className="entityMemory" href={`/memories/${m.id}`}><strong>{m.title}</strong><span>{m.source_type} · {m.importance}/10</span></a>
                <div className="row" style={{flexWrap: "wrap", gap: 8}}>{m.conflicts > 0 && <a className="badge pending" href="/imports">{m.conflicts} pending {m.conflicts === 1 ? "conflict" : "conflicts"} · Review</a>}
                {m.versions > 0 && <a className="meta" href={`/memories/${m.id}#history`}>View history · {m.versions} prior {m.versions === 1 ? "version" : "versions"}</a>}</div>
              </div>)}
            </>}
          </div>
        </> : <>
          <div className="panelHead"><div><h2>Explore entities</h2><span className="meta">{list.length} of {entities.length} loaded</span></div></div>
          <p className="knowledgeDirectoryHint">Select a point or a name to inspect its memories.</p>
          <div className="knowledgeDirectory">{list.map(n => <button className="knowledgeEntity" key={n.id} onClick={() => setSelectedId(n.id)}><i style={{ background: entityColour(n.entity_type) }} /><span><strong>{n.name}</strong><small>{n.entity_type}</small></span><span className="knowledgeCount" title="Linked memories">{n.memory_count}</span></button>)}{!list.length && <p className="empty">{loading ? "Loading entities…" : "No loaded entities match."}</p>}</div>
        </>}
      </aside>
    </div>
    {showAdd && <Modal title="Create entity" onClose={() => { if (!saving) setShowAdd(false); }}><form className="formGrid" onSubmit={add}>{addError && <div className="errorBox field full" role="alert">{addError}</div>}<div className="field full"><label htmlFor="entity-name">Name</label><input id="entity-name" className="input" name="name" required /></div><div className="field"><label htmlFor="entity-type">Type</label><input id="entity-type" className="input" name="entity_type" defaultValue="other" /></div><div className="field"><label htmlFor="entity-aliases">Aliases, comma separated</label><input id="entity-aliases" className="input" name="aliases" /></div><div className="field full"><label htmlFor="entity-description">Description</label><textarea id="entity-description" className="textarea" name="description" /></div><div className="field full row" style={{ justifyContent: "flex-end" }}><button className="button primary" disabled={saving}>{saving ? "Creating…" : "Create"}</button></div></form></Modal>}
  </>;
}
