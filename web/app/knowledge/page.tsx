"use client";
import { FormEvent, useEffect, useMemo, useState } from "react";
import { useDisplay } from "@/components/DisplayPreferences";
import Icon from "@/components/Icon";
import "./map.css";
import Topbar from "@/components/Topbar";
import Modal from "@/components/Modal";
import NetworkMap from "@/components/NetworkMap";
import { api, dateText } from "@/lib/api";
import {
  buildMap,
  loadMap,
  MapData,
  Entity,
  GraphEvent,
  entityColour,
  eventsForEntity,
  graphClusters,
  filterGraph,
  matchesEntity,
  timelineEventCounts,
  timelineEventPage,
  GRAPH_TIMELINE_SAMPLE_LIMIT,
} from "@/lib/graph";

type Detail = Entity & {
  relations: {
    id: string;
    relation_type: string;
    from_name: string;
    to_name: string;
    confidence: number;
    source_memory_id?: string;
    source_title?: string;
  }[];
  memories: {
    id: string;
    title: string;
    memory_type: string;
    importance: number;
    source_type: string;
    versions: number;
    conflicts: number;
  }[];
  has_more: boolean;
};

function TimelineEventList({ events }: { events: GraphEvent[] }) {
  const [requestedPage, setRequestedPage] = useState(0);
  const { events: rows, page, pageCount, total, first, last } = timelineEventPage(events, requestedPage);

  if (!total)
    return <p className="meta">No events explicitly linked to this entity in the current project sample.</p>;

  return (
    <>
      <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
        <p className="meta" role="status">
          Showing {first}–{last} of {total} linked events.
        </p>
        {pageCount > 1 && (
          <div className="row" role="group" aria-label="Timeline event pages">
            <button
              type="button"
              className="ghostButton"
              aria-controls="graph-timeline-results"
              disabled={page === 0}
              onClick={() => setRequestedPage(page - 1)}
            >
              Previous
            </button>
            <button
              type="button"
              className="ghostButton"
              aria-controls="graph-timeline-results"
              disabled={page === pageCount - 1}
              onClick={() => setRequestedPage(page + 1)}
            >
              Next
            </button>
          </div>
        )}
      </div>
      <div id="graph-timeline-results">
        {rows.map((event) => (
          <article className="knowledgeTimelineEvent" key={event.id}>
            <span className="meta">
              {event.occurred_at ? dateText(event.occurred_at) : "Date unknown"} ·{" "}
              {event.event_type.replaceAll("_", " ")}
            </span>
            <strong>{event.title}</strong>
            {event.description && <p className="meta">{event.description}</p>}
            {event.source_memory_id && (
              <a className="ghostButton" href={"/memories/" + encodeURIComponent(event.source_memory_id)}>
                Open source memory
              </a>
            )}
          </article>
        ))}
      </div>
    </>
  );
}

export default function KnowledgePage() {
  const [data, setData] = useState<MapData>({ profile: undefined, memories: [], entities: [], relations: [] });
  const [archived, setArchived] = useState(false);
  const [progress, setProgress] = useState(0);
  const [directory, setDirectory] = useState<"memories" | "entities">("memories");
  const [directoryLimit, setDirectoryLimit] = useState(50);
  const [detailPage, setDetailPage] = useState(0);
  const [relationQuery, setRelationQuery] = useState("");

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
    setLoading(true);
    setError("");
    setProgress(0);
    const project = localStorage.getItem("engram_project_id");
    loadMap(
      (url) => {
        if (localStorage.getItem("engram_project_id") !== project)
          throw new Error("Project changed. Refresh the map.");
        return api(url, { signal: controller.signal });
      },
      archived,
      (n) => {
        if (!controller.signal.aborted) setProgress(n);
      },
    )
      .then((next) => {
        if (controller.signal.aborted) return;
        next.memories.sort((a, b) => b.updated_at.localeCompare(a.updated_at));
        setData(next);
        setLoaded(true);
      })
      .catch((e) => {
        if (controller.signal.aborted) return;
        setSelectedId("");
        setError(e.message);
        setLoaded(false);
        setData({ profile: undefined, memories: [], entities: [], relations: [] });
        setLoading(false);
        controller.abort();
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [revision, archived]);

  useEffect(() => {
    setDetail(null);
    setDetailError("");
    if (!selectedId || selectedId.startsWith("memory-")) return;
    const controller = new AbortController();
    api<Detail>(`/api/v1/knowledge/entities/${selectedId}?limit=25&offset=${detailPage * 25}`, {
      signal: controller.signal,
    })
      .then((value) => {
        if (!controller.signal.aborted) setDetail(value);
      })
      .catch((e) => {
        if (!controller.signal.aborted) setDetailError(e.message);
      });
    return () => controller.abort();
  }, [selectedId, detailPage, revision]);

  useEffect(() => {
    if (!showTimeline) {
      setTimelineEvents([]);
      setTimelineError("");
      setTimelineLoading(false);
      return;
    }
    const controller = new AbortController();
    setTimelineEvents([]);
    setTimelineError("");
    setTimelineLoading(true);
    // Same authenticated, project-scoped API as the native companion Timeline.
    api<GraphEvent[]>("/api/v1/timeline/events?limit=" + GRAPH_TIMELINE_SAMPLE_LIMIT, {
      signal: controller.signal,
    })
      .then((rows) => {
        if (!controller.signal.aborted) setTimelineEvents(rows);
      })
      .catch((error) => {
        if (!controller.signal.aborted) setTimelineError(String(error.message || error));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTimelineLoading(false);
      });
    return () => controller.abort();
  }, [showTimeline, revision]);

  const graph = useMemo(() => buildMap(data, mine, type), [data, mine, type]);
  const visible = useMemo(
    () => filterGraph(graph, query, "", confidence, focus ? selectedId : ""),
    [graph, query, confidence, focus, selectedId],
  );
  const types = useMemo(() => [...new Set(data.entities.map((n) => n.entity_type))].sort(), [data]);
  const entities = useMemo(() => visible.nodes.filter((n) => !n.memory), [visible]);
  const memoryCount = visible.nodes.length - entities.length;
  const connectedGroups = useMemo(
    () =>
      graphClusters({ nodes: entities, edges: visible.edges.filter((e) => !e.memoryLink) }).filter(
        (group) => group.entityIds.length > 1,
      ),
    [visible, entities],
  );
  const results = useMemo(() => visible.nodes.filter((n) => matchesEntity(n, query)), [visible, query]);
  const memoryResults = results.filter((n) => n.memory);
  const entityResults = results
    .filter((n) => !n.memory)
    .sort((a, b) => b.memory_count - a.memory_count || a.name.localeCompare(b.name));
  const tab =
    memoryResults.length && !entityResults.length
      ? "memories"
      : entityResults.length && !memoryResults.length
        ? "entities"
        : directory;
  const list = tab === "memories" ? memoryResults : entityResults;
  const selected = (detail?.id === selectedId ? detail : null) || graph.nodes.find((n) => n.id === selectedId);
  const memory = selected?.memory;
  const linked = useMemo(() => {
    const ids = new Set(memory?.entity_ids);
    return graph.nodes.filter((n) => ids.has(n.id));
  }, [memory, graph]);
  const inMap = graph.nodes.some((n) => n.id === selectedId);
  const hiddenSelection = selectedId && !visible.nodes.some((n) => n.id === selectedId);
  const eventCounts = useMemo(
    () => (showTimeline ? timelineEventCounts(timelineEvents, entities) : new Map<string, number>()),
    [showTimeline, timelineEvents, entities],
  );
  const selectedTimeline = useMemo(
    () => (showTimeline ? eventsForEntity(timelineEvents, selected) : []),
    [showTimeline, timelineEvents, selected],
  );

  useEffect(() => {
    setDetailPage(0);
    setRelationQuery("");
  }, [selectedId]);

  useEffect(() => {
    setDirectoryLimit(50);
  }, [tab, query, type, mine, archived]);
  useEffect(() => {
    if (!loading && selectedId.startsWith("memory-") && !inMap) setSelectedId("");
  }, [loading, selectedId, inMap]);
  function select(id: string) {
    setFocus(false);
    setSelectedId(id);
  }
  function clearSelection() {
    setSelectedId("");
    setFocus(false);
  }
  function resetFilters() {
    setMine(false);
    setQuery("");
    setType("");
    setConfidence(0);
    setFocus(false);
  }

  async function enrich() {
    setEnriching(true);
    setError("");
    try {
      const result = await api<{ queued: number }>("/api/v1/knowledge/enrich-all", { method: "POST" });
      setNotice(`Queued ${result.queued} memories for enrichment. Refresh the map after processing finishes.`);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setEnriching(false);
    }
  }

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setSaving(true);
    setAddError("");
    try {
      await api("/api/v1/knowledge/entities", {
        method: "POST",
        body: JSON.stringify({
          name: form.get("name"),
          entity_type: form.get("entity_type") || "other",
          description: form.get("description"),
          aliases: String(form.get("aliases") || "")
            .split(",")
            .map((x) => x.trim())
            .filter(Boolean),
        }),
      });
      setShowAdd(false);
      setRevision((v) => v + 1);
    } catch (e: any) {
      setAddError(e.message);
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <div className="mapPage">
        <Topbar eyebrow="Library" title="Knowledge graph" />
        {error && (
          <div className="errorBox" role="alert">
            {error}{" "}
            <button className="ghostButton" onClick={() => setRevision((v) => v + 1)}>
              Retry
            </button>
          </div>
        )}
        {notice && (
          <div className="successBox" role="status">
            {notice}
          </div>
        )}
        <div className="mapTools">
          <input
            aria-label="Search memories and entities"
            className="input"
            type="search"
            placeholder="Find memories, names or aliases…"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              clearSelection();
            }}
          />
          <button
            className="ghostButton"
            aria-expanded={filtersOpen}
            aria-controls="map-filters"
            onClick={() => setFiltersOpen((v) => !v)}
          >
            <Icon name="settings" /> Map options
            {type || confidence || mine || archived || showTimeline ? " •" : ""}
          </button>
          <button
            className="ghostButton"
            aria-label="Refresh map"
            title="Refresh map"
            disabled={loading}
            onClick={() => setRevision((v) => v + 1)}
          >
            <svg
              width="18"
              height="18"
              viewBox="0 0 24 24"
              aria-hidden="true"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
            >
              <path d="M20 10a8 8 0 1 0-1 7M20 4v6h-6" />
            </svg>
          </button>
        </div>
        <section hidden={!filtersOpen} id="map-filters" className="mapOptions" aria-label="Graph filters">
          <label>
            <span id="graph-type-label">Entity type</span>
            <select
              aria-labelledby="graph-type-label"
              className="input"
              value={type}
              onChange={(e) => {
                clearSelection();
                setType(e.target.value);
              }}
            >
              <option value="">All types</option>
              {types.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span id="graph-confidence-label">Relationship confidence</span>
            <select
              aria-labelledby="graph-confidence-label"
              className="input"
              value={confidence}
              onChange={(e) => setConfidence(Number(e.target.value))}
            >
              <option value={0}>All relationships</option>
              <option value={0.7}>70% and above</option>
              <option value={0.9}>90% and above</option>
            </select>
          </label>
          <label className="knowledgeCheck">
            <input
              type="checkbox"
              checked={archived}
              onChange={(e) => {
                clearSelection();
                setArchived(e.target.checked);
              }}
            />
            Include archived
          </label>
          <label className="knowledgeCheck">
            <input type="checkbox" checked={labels} onChange={(e) => setLabels(e.target.checked)} />
            More labels
          </label>
          <label className="knowledgeCheck">
            <input type="checkbox" checked={showTimeline} onChange={(e) => setShowTimeline(e.target.checked)} />
            Timeline overlay
          </label>
          <button
            className="ghostButton"
            onClick={() => {
              setAddError("");
              setShowAdd(true);
            }}
          >
            + Entity
          </button>
          <button className="ghostButton" disabled={enriching} onClick={enrich}>
            {enriching ? "Queuing…" : "Enrich memories"}
          </button>
        </section>
        <div className="knowledgeExplorer">
          <section className="panel knowledgeMapPanel" aria-label="Memory map" aria-busy={loading}>
            <div className="mapStatus" role="status">
              <span>
                <i /> {memoryCount.toLocaleString()} memories
              </span>
              <span>
                <i /> {entities.length.toLocaleString()} entities
              </span>
              <span>{visible.edges.length.toLocaleString()} links</span>
              {showTimeline && (
                <span>{timelineLoading ? "Loading timeline…" : timelineEvents.length + " timeline events"}</span>
              )}
              {mine && <span>Mine</span>}
              {loaded && loading && <span>Updating…</span>}
              {(mine || focus || query || type || confidence > 0) && (
                <button
                  onClick={() => {
                    clearSelection();
                    resetFilters();
                  }}
                >
                  Clear filters
                </button>
              )}
            </div>
            {loading && !loaded ? (
              <div className="networkEmpty" role="status">
                Building your map… {progress ? progress.toLocaleString() + " points loaded" : ""}
              </div>
            ) : visible.nodes.length || (graph.profile && !query && !type && !graph.nodes.length) ? (
              <NetworkMap
                profile={graph.profile}
                mine={mine}
                onToggleMine={() => {
                  clearSelection();
                  resetFilters();
                  setMine(!mine);
                }}
                graph={visible}
                selectedId={selectedId}
                query={query}
                allLabels={labels}
                eventCounts={eventCounts}
                onSelect={select}
                onClear={clearSelection}
              />
            ) : (
              <div className="networkEmpty">
                <span className="networkEmptyIcon" aria-hidden="true">
                  ◎
                </span>
                <h3>
                  {error && !loaded
                    ? "Map unavailable"
                    : graph.nodes.length
                      ? "No matches"
                      : "Your connections start here"}
                </h3>
                <p>
                  {error && !loaded
                    ? "Retry loading the map above."
                    : graph.nodes.length
                      ? "Try a broader search or show all types."
                      : "Add a memory to start your map."}
                </p>
                {graph.nodes.length > 0 && (
                  <button className="ghostButton" onClick={resetFilters}>
                    Clear filters
                  </button>
                )}
              </div>
            )}
            {selectedId && (
              <button
                className="ghostButton knowledgeMobileDetails"
                aria-controls="graph-inspector"
                onClick={() => document.getElementById("graph-inspector")?.focus()}
              >
                View details ↓
              </button>
            )}
            <details className="mapKey">
              <summary>Map guide &amp; connected groups</summary>
              <p>
                Circles are memories. Diamonds are entities. Pink curves connect your memories to you. Select a
                point to see its direct links.
              </p>
              <div className="knowledgeLegend">
                {types.map((t) => (
                  <button
                    key={t}
                    className="knowledgeType"
                    onClick={() => {
                      clearSelection();
                      setType(type === t ? "" : t);
                    }}
                    aria-pressed={type === t}
                  >
                    <i style={{ background: entityColour(t) }} />
                    {t}
                  </button>
                ))}
              </div>
              <div className="knowledgeClusters" aria-label="Connected entity groups">
                <div className="row" style={{ marginTop: 12, flexWrap: "wrap" }}>
                  <strong className="meta">Connected groups</strong>
                  <span className="meta">
                    {connectedGroups.length} groups with 2+ entities, within this filtered project map
                  </span>
                </div>
                <div className="row" style={{ flexWrap: "wrap", justifyContent: "flex-start", gap: 8 }}>
                  {connectedGroups.slice(0, 8).map((group) => (
                    <button
                      key={group.id}
                      type="button"
                      className="ghostButton"
                      onClick={() => {
                        setSelectedId(group.id);
                        setFocus(true);
                        setQuery("");
                      }}
                      aria-label={`Inspect ${group.label} group with ${group.entityIds.length} linked entities`}
                    >
                      {group.label} · {group.entityIds.length}
                    </button>
                  ))}
                  {!connectedGroups.length && (
                    <span className="meta">No connected groups match the current filters.</span>
                  )}
                  {connectedGroups.length > 8 && (
                    <span className="meta">Showing 8 of {connectedGroups.length} groups</span>
                  )}
                </div>
              </div>
            </details>
          </section>
          <aside
            id="graph-inspector"
            tabIndex={-1}
            className="panel knowledgeInspector"
            aria-label={selectedId ? "Point details" : "Map directory"}
          >
            {memory ? (
              <>
                <div className="panelHead">
                  <button className="ghostButton" onClick={clearSelection}>
                    ← Directory
                  </button>
                  <span className="meta">Memory</span>
                </div>
                <div className="knowledgeDetail" aria-live="polite">
                  <span className="meta">
                    {memory.memory_type} · {memory.importance}/10{memory.archived ? " · Archived" : ""}
                  </span>
                  <h2>{memory.title}</h2>
                  <p className="meta">Updated {dateText(memory.updated_at)}</p>
                  <a className="button primary" href={"/memories/" + encodeURIComponent(memory.id)}>
                    Open memory <Icon name="arrow" />
                  </a>
                  <h3>Linked entities</h3>
                  {!linked.length && <p className="meta">No linked entities yet.</p>}
                  {linked.map((e) => (
                    <button key={e.id} className="knowledgeEntity" onClick={() => select(e.id)}>
                      <span>
                        <strong>{e.name}</strong>
                        <small>{e.entity_type}</small>
                      </span>
                      <Icon name="next" />
                    </button>
                  ))}
                </div>
              </>
            ) : selectedId ? (
              <>
                <div className="panelHead">
                  <button className="ghostButton" onClick={clearSelection}>
                    ← Directory
                  </button>
                  <span className="meta">Entity details</span>
                </div>
                <div className="knowledgeDetail" aria-live="polite">
                  {selected && (
                    <>
                      <span className="knowledgeType">
                        <i style={{ background: entityColour(selected.entity_type) }} />
                        {selected.entity_type}
                      </span>
                      <h2>{selected.name}</h2>
                    </>
                  )}
                  {detailError ? (
                    <div className="errorBox" role="alert">
                      {detailError}
                      <button className="ghostButton" onClick={() => setRevision((v) => v + 1)}>
                        Retry
                      </button>
                    </div>
                  ) : !detail || detail.id !== selectedId ? (
                    <p className="meta" role="status">
                      Loading entity…
                    </p>
                  ) : (
                    <>
                      {detail.description && <p className="knowledgeDescription">{detail.description}</p>}
                      {!!detail.aliases?.length && (
                        <p className="meta">Also known as {detail.aliases.join(", ")}</p>
                      )}
                      <div className="knowledgeDetailStats">
                        <span>
                          <strong>{detail.memories.length}</strong> memories shown
                        </span>
                        <span>
                          <strong>{detail.relations.length}</strong> relationships shown
                        </span>
                      </div>
                      <button
                        className="ghostButton knowledgeFocus"
                        disabled={!inMap}
                        aria-pressed={focus}
                        onClick={() => {
                          setFocus((v) => !v);
                          setQuery("");
                        }}
                      >
                        {focus ? "Show full map" : "Focus connections"}
                      </button>
                      {(!inMap || hiddenSelection) && (
                        <p className="meta">
                          {!inMap
                            ? "This entity is outside the current filters."
                            : "Current filters hide this entity."}
                        </p>
                      )}
                      <h3>Relationships</h3>
                      {!detail.relations.length && <p className="meta">No relationships yet.</p>}
                      {(detailPage > 0 || detail.has_more) && (
                        <div className="row" role="group" aria-label="Entity evidence pages">
                          <button
                            className="ghostButton"
                            disabled={!detailPage}
                            onClick={() => setDetailPage(detailPage - 1)}
                          >
                            Previous
                          </button>
                          <span className="meta" aria-live="polite">
                            Page {detailPage + 1}
                          </span>
                          <button
                            className="ghostButton"
                            disabled={!detail.has_more}
                            onClick={() => setDetailPage(detailPage + 1)}
                          >
                            Next
                          </button>
                        </div>
                      )}
                      {detail.relations.length > 0 && (
                        <input
                          className="input"
                          type="search"
                          aria-label="Filter relationships on this page"
                          placeholder="Filter connections on this page"
                          value={relationQuery}
                          onChange={(e) => setRelationQuery(e.target.value)}
                        />
                      )}
                      {detail.relations
                        .filter((r) =>
                          [r.from_name, r.relation_type.replaceAll("_", " "), r.to_name]
                            .join(" ")
                            .toLowerCase()
                            .includes(relationQuery.trim().toLowerCase()),
                        )
                        .map((r) => (
                          <div key={r.id}>
                            <div className="knowledgeRelation">
                              <span>{r.from_name}</span>
                              <small>
                                {r.relation_type.replaceAll("_", " ")} →{" "}
                                <span>{Math.round(r.confidence * 100)}%</span>
                              </small>
                              <span>{r.to_name}</span>
                            </div>
                            {r.source_memory_id && (
                              <a className="meta" href={`/memories/${r.source_memory_id}`}>
                                Source · {r.source_title}
                              </a>
                            )}
                          </div>
                        ))}
                      {showTimeline && (
                        <section aria-label="Entity-linked timeline events">
                          <h3>Timeline connections</h3>
                          {timelineLoading && (
                            <p role="status" className="meta">
                              Loading project events…
                            </p>
                          )}
                          {!!timelineError && (
                            <div className="errorBox" role="alert">
                              Timeline unavailable: {timelineError}{" "}
                              <button className="ghostButton" onClick={() => setRevision((v) => v + 1)}>
                                Retry
                              </button>
                            </div>
                          )}
                          {!timelineLoading && !timelineError && (
                            <>
                              <p className="meta">
                                This overlay checks up to {GRAPH_TIMELINE_SAMPLE_LIMIT} project events; it is not
                                the full timeline.
                              </p>
                              <TimelineEventList key={selectedId + ":" + revision} events={selectedTimeline} />
                            </>
                          )}
                        </section>
                      )}
                      <h3>Linked memories</h3>
                      {!detail.memories.length && <p className="meta">No linked memories yet.</p>}
                      {detail.memories.map((m) => (
                        <div key={m.id}>
                          <a className="entityMemory" href={`/memories/${m.id}`}>
                            <strong>{m.title}</strong>
                            <span>
                              {m.source_type} · {m.importance}/10
                            </span>
                          </a>
                          <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
                            {m.conflicts > 0 && (
                              <a className="badge pending" href="/imports">
                                {m.conflicts} pending {m.conflicts === 1 ? "conflict" : "conflicts"} · Review
                              </a>
                            )}
                            {m.versions > 0 && (
                              <a className="meta" href={`/memories/${m.id}#history`}>
                                View history · {m.versions} prior {m.versions === 1 ? "version" : "versions"}
                              </a>
                            )}
                          </div>
                        </div>
                      ))}
                    </>
                  )}
                </div>
              </>
            ) : (
              <>
                <div className="mapTabs" role="group" aria-label="Browse map">
                  <button
                    aria-pressed={tab === "memories"}
                    onClick={() => setDirectory("memories")}
                    disabled={!memoryResults.length}
                  >
                    Memories
                  </button>
                  <button
                    aria-pressed={tab === "entities"}
                    onClick={() => setDirectory("entities")}
                    disabled={!entityResults.length}
                  >
                    Entities
                  </button>
                </div>
                <div className="knowledgeDirectory" key={tab + query}>
                  {list.slice(0, directoryLimit).map((n) => (
                    <button className="knowledgeEntity" key={n.id} onClick={() => select(n.id)}>
                      <span className="mapGlyph" data-memory={!!n.memory}>
                        {n.memory ? <Icon name="memory" /> : <Icon name="graph" />}
                      </span>
                      <span>
                        <strong>{n.name}</strong>
                        <small>
                          {n.memory
                            ? n.memory.memory_type + (n.memory.archived ? " · Archived" : "")
                            : n.entity_type}{" "}
                          ·{" "}
                          {n.memory
                            ? n.relation_count + (n.relation_count === 1 ? " entity" : " entities")
                            : n.memory_count + (n.memory_count === 1 ? " memory" : " memories")}
                        </small>
                      </span>
                      <Icon name="next" size={14} />
                    </button>
                  ))}
                  {list.length > directoryLimit && (
                    <button
                      className="ghostButton knowledgeFocus"
                      onClick={() => setDirectoryLimit((n) => n + 50)}
                    >
                      Show more ({list.length - directoryLimit} left)
                    </button>
                  )}
                  {!list.length && <p className="empty">{loading ? "Loading…" : "No matching " + tab + "."}</p>}
                </div>
              </>
            )}
          </aside>
        </div>
      </div>
      {showAdd && (
        <Modal
          title="Create entity"
          onClose={() => {
            if (!saving) setShowAdd(false);
          }}
        >
          <form className="formGrid" onSubmit={add}>
            {addError && (
              <div className="errorBox field full" role="alert">
                {addError}
              </div>
            )}
            <div className="field full">
              <label htmlFor="entity-name">Name</label>
              <input id="entity-name" className="input" name="name" required />
            </div>
            <div className="field">
              <label htmlFor="entity-type">Type</label>
              <input id="entity-type" className="input" name="entity_type" defaultValue="other" />
            </div>
            <div className="field">
              <label htmlFor="entity-aliases">Aliases, comma separated</label>
              <input id="entity-aliases" className="input" name="aliases" />
            </div>
            <div className="field full">
              <label htmlFor="entity-description">Description</label>
              <textarea id="entity-description" className="textarea" name="description" />
            </div>
            <div className="field full row" style={{ justifyContent: "flex-end" }}>
              <button className="button primary" disabled={saving}>
                {saving ? "Creating…" : "Create"}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </>
  );
}
