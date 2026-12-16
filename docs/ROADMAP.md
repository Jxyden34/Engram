# Engram Roadmap

> A self-hosted personal memory, knowledge and AI context platform.

This roadmap tracks the evolution of Engram from a secure personal memory store into a full personal knowledge operating system.

---

## Status legend

- ✅ Shipped
- 🟢 Current
- 🟡 Planned
- 🔵 Later
- 🧪 Experimental / implemented but not yet qualified in a real provider or on physical devices

**Status rule:** ✅ means the documented functionality has shipped with tests; 🟢 means an active implementation or qualification track, **not** that every bullet is finished. 🧪 identifies preview functionality awaiting live checks. 🟡 and 🔵 remain outstanding. A successful CI build is not proof of a signed mobile app, production integration or recovery drill.

## v3.7 — Personal, Commercial and Dream Lab 🧪

The active development version is `3.7.0-dev-beta.9`. This track adds
signed, installation-bound paid commercial keys, administrator activation and
licence status. Personal Community is free for noncommercial use; Commercial is a
separate build that requires activation. An owner dashboard turns manual payment
confirmation into automatic key issuance and SMTP email. Online checkout is deferred.
See [the development feature guide](DEVELOPMENT-PREVIEWS.md) for the individually versioned additions.
See [commercial licensing setup](COMMERCIAL-LICENSING.md). Stable is v3.0.2;
existing native releases retain their preview channels; v3.7 source uses a separate runtime and channel.

### Built on the draft development branch

These are implemented previews, not a stable release or a promise of production qualification.

| Dev version | Addition | Current boundary |
| --- | --- | --- |
| beta.1 | Personal/Commercial split, paid keys and owner email issuance | Manual payment confirmation; no checkout provider. |
| beta.2 | Team workspaces | Project roles, invitations and access checks. |
| beta.3 | Company branding | Commercial workspace identity. |
| beta.4 | Licence renewal | Offline signed-key renewal; original key retains its existing expiry. |
| beta.5 | Project handover packs | Bounded, source-linked project exports. |
| beta.6 | Guided first-run setup | Account, licence and local model configuration. |
| beta.7 | Memory reminders | In-app reminders; no OS push. |
| beta.8 | Installer moved | Host setup and native distribution continue separately in v3.0 (PR #98). |
| beta.9 | **Dream Lab** | Evidence-linked offline inventions, disposable browser previews, keep/evolve/destroy and opt-in nightly generation. |

### Dream Lab: current scope

Dream Lab combines memories into something interactive using trusted building
blocks: calculators, checklists and searchable boards. Model-generated data is
validated before a sandbox renders it. It does not execute generated server code,
connect services, change source memories or promote prototypes automatically.
See [Dream Lab](DREAM-LAB.md) for limits, migration and testing boundaries.

### Next v3.7 work, in order

1. **Qualify beta.9:** real-model usefulness, isolation, browser interaction,
   stale evidence, worker recovery, overnight operation and 2 GB VM stability.
2. **User-directed prototype export/promotion:** agree how a kept dream becomes
   something maintainable; retain review, sources and rollback. No automatic deployment.
3. **Native Dream Lab review:** show inspiration, reports and review controls on
   iPhone/Android, with separate build/runtime and physical-device qualification.
4. **Preproduction gate:** repeat fresh-host installation, edition/key behaviour,
   database upgrade and restore checks. Keep the commercial draft until qualified.

Later feature additions each receive their own development version. No version is
allocated to the next items until scope is agreed. Gmail remains unqualified;
payment-provider setup remains deferred. Stable/mobile tracks below retain their
independent qualification requirements.

## Alpha1 — mobile review and filtered Ask 🧪

These server features are promoted to v2.7.0 on `main` through PR #36. Patched native-device qualification is in progress. Beta4 remains available at commit `9f34cd1` and Android build 6 for rollback:

- **Ask filters:** choose memory type and a date range before retrieval. Apply filters on the server inside the active project's RLS scope; display the filters used with each answer. Keep Ollama as the answer provider and preserve checked source quotations.
- **Suggested memory connections:** propose related memories within the active project, show both sources and the reason, and create a link only after explicit approval. Exclude deleted memories and existing links; reject links across projects.
- **Richer mobile Agent review:** approve or dismiss findings, edit proposed memory text before saving, check for stale sources, and record the human action. Keep source memories unchanged unless a separate explicit action permits an edit.

Before qualifying Alpha1, validate populated findings/links, stale-source handling, project isolation, retries and review actions on both physical devices. The version is `2.7.0-alpha1` and the separate update channel is `alpha1`; keep beta4 available for rollback.

---

## Active release tracks

PR #36's server features were approved for promotion on October 8. Native
companion distribution keeps its preview channel and recorded device gates.

| Track | Current position | Scope |
| --- | --- | --- |
| Stable server | **[v3.4.0](https://github.com/Jxyden34/Engram/releases/tag/v3.4.0)** (last confirmed published release before this candidate) | Web photo upload, validated local PNG/JPEG OCR, authenticated image previews, and offline mobile Timeline snapshots. |
| Native companion | **v3.3.0 source / `alpha1` runtime preview** | Native Timeline, offline favourites, text share, capture and review exist in source. Signed iOS/Android binaries and physical-device qualification are still outstanding. |

v2.7.0 returns to the 2.x numbering by user approval after v6.5.0. Earlier
feature milestones and release entries retain their historical version numbers.
Memory Intelligence from v2.5.5 and the v2.4.5 S3-compatible storage change
remain part of stable.

---

# v1 — Foundation

## v1.0 — Core Memory Platform ✅

Core platform and security model.

### Shipped

- PostgreSQL + pgvector as the source of truth
- FastAPI backend
- Next.js web interface
- Redis + RQ background jobs
- MinIO source document storage
- Ollama local AI
- `all-minilm` embeddings
- REST API
- MCP endpoint
- Browser authentication
- API keys with scoped permissions
- Audit logging
- Soft-delete approval workflow
- Encrypted backups
- Caddy local gateway
- Host-managed Cloudflare Tunnel
- Internal Docker network isolation

## v1.1 — Bulk Ingestion ✅

- Multi-file uploads
- Folder uploads
- ZIP ingestion
- ZIP path traversal protection
- ZIP symlink rejection
- Compression-ratio safety checks
- Expanded-size limits
- Duplicate detection using SHA-256
- PDF, DOCX, TXT, Markdown, CSV, JSON, YAML and log support

## v1.2 — ChatGPT Importer ✅

- ChatGPT export ingestion
- `conversations.json` support
- Conversation parsing
- Candidate memory extraction
- Local Qwen analysis
- Confidence scoring
- Existing-memory comparison
- `new`, `duplicate`, `related`, `updates`, `conflicts`
- Conversation provenance
- Candidate review interface
- Safe bulk acceptance

## v1.3 — Document Memory Extraction ✅

- Candidate memory extraction from uploaded documents
- Document chunk analysis
- Source excerpts
- Provenance tracking
- Candidate acceptance workflow

## v1.4 — Unified Memory Inbox ✅

- One Memory Inbox for all candidate memories
- ChatGPT candidates
- Document candidates
- Unified filtering and acceptance
- `Analyse everything`
- Automatic duplicate/update/conflict checks

---

# v2 — Knowledge Operating System

## v2.0 — Knowledge Core ✅

### Entity Graph

- Entity extraction
- Entity storage
- Entity relationships
- Entity-to-memory linking
- Graph API
- Knowledge Graph UI

### Temporal Memories

- `valid_from`
- `valid_to`
- superseding memories
- preserved historical facts
- current-fact resolution

### Memory Importance

Dynamic score based on:

- explicit importance
- confidence
- source trust
- age
- retrieval frequency
- recency
- relationship density

### Event Timeline

- Date-aware memories
- Extracted events
- Chronological timeline
- Event provenance

### Memory Health

- duplicate detection
- conflict detection
- stale facts
- low-confidence memories
- orphan memories
- missing provenance
- health summary dashboard

---

## v2.1 — Ingestion Mesh ✅

Continuous ingestion from external systems.

### Connector Framework ✅

- Connector database model
- Scheduled sync service
- Sync history
- Connector status
- Source hashing
- Change detection
- Source provenance
- Unified Memory Inbox integration

### GitHub Connector ✅

Uses a GitHub App instead of a personal access token.

Supported ingestion:

- Repository metadata
- README files
- Documentation
- Issues
- Pull requests
- Source code optionally

GitHub connector capabilities in v3.1.0

- 🧪 Signed GitHub App webhooks queue matching connectors in v3.1.0. Live provider verification is pending.
- ✅ Optional commit and published-release ingestion in v3.1.0. Both share the connector's existing sync budget.
- ✅ Optional discussion post ingestion in v3.1.0. It requires GitHub App Discussions read access.
- ✅ Per-repository branch overrides, file ignore patterns, and source extension filters in v3.1.0.
- ✅ Per-repository content filters override connector defaults in v3.1.0.
- ✅ Sync history shows error counts, failure details, and completion times in v3.1.0.

### Browser Capture ✅

Chrome / Edge Manifest V3 extension.

Supported:

- Capture page
- Capture selected text
- Capture links
- Quick notes
- Right-click capture menu
- Dedicated `capture:write` API scope
- Source provenance
- Automatic candidate-memory analysis

Available in v3.1.0 and the companion previews

- ✅ Reader view extracts the main article or content landmark in v3.1.0.
- ✅ Capture the visible web page as a PNG and save it as a project source in v3.1.0.
- 🧪 Local English-language OCR indexes text in PNG sources. Browser capture and OCR qualification are pending.
- ✅ Capture tags are saved with the source document in v3.1.0.
- ✅ Browser captures can specify the target project ID and require a key bound to that project.
- 🧪 Mobile share-sheet support for text and links, with explicit saving to the device-local Inbox. Native device qualification is pending.
- 🧪 Firefox extension support in v3.1.0. Browser installation and signed distribution are pending.

---

## v2.2 — Identity & MCP ✅

Modernize how external AI tools authenticate to Engram.

**Status:** Shipped in v2.2.0 with PKCE, protected-resource discovery, CIMD, rotating refresh tokens, resource-bound access tokens, consent and client/grant revocation.

### OAuth / OIDC

- OAuth 2.1
- OIDC support
- PKCE
- short-lived access tokens
- refresh tokens
- client registration
- token revocation
- per-client scopes
- per-client audit trail

### MCP Authorization

Example scopes:

```text
memory:read
memory:write
memory:delete_request
document:read
capture:write
mcp:use
```

### Client Management UI

- authorized clients
- granted scopes
- last-used timestamp
- revoke client
- rotate credentials
- access history

---

## v2.3 — Disaster Recovery ✅

### Backup Dashboard

Show:

- latest PostgreSQL backup
- latest MinIO backup
- backup sizes
- backup duration
- encryption status
- retention status
- off-site copy status
- last restore test

### Automated Restore Testing

Regularly:

1. create isolated restore environment
2. restore PostgreSQL
3. validate schema
4. validate row counts
5. verify pgvector
6. verify source-object references
7. destroy test environment
8. publish result to dashboard

### Backup Replication

Targets:

- secondary Linux host
- NAS
- encrypted cloud object storage
- off-site server

### Recovery Documentation

Cover:

- database loss
- MinIO loss
- full-host loss
- accidental deletion
- broken migration
- corrupted Docker volume

---

## v2.4 — Expanded Connectors 🟢

Start with the read-only Gmail connector. Keep later sources out of the first
release until sync, credential storage and source deletion behavior are proven.
The initial Gmail scope imports selected mail as source documents and candidate
memories; it does not send, modify, delete messages or import attachments.

### Email

Potential sources:

- Gmail
- Microsoft 365

Ingest:

- selected mailboxes
- starred messages
- labels/folders
- attachments
- important threads

#### First release: Gmail (🧪 implemented preview)

- 🧪 Read-only OAuth `gmail.readonly` with user-selected query, label and sync limit.
- 🧪 Scheduled bounded idempotent ingestion, up to 500 matches per run, plus a manual bounded backfill.
- 🧪 Encrypted token refresh, account disconnect/revocation and message provenance.
- 🧪 Search indexing and human-reviewed candidate memories.
- ✅ No compose/send/modify/delete/attachment or mailbox-wide default sync.
- 🟡 **Still needed:** real Google consent, selected-label sync, credential expiry/revocation, retry and project-isolation qualification ([#204](https://github.com/Jxyden34/Engram/issues/204)).

### Calendar

✅ Calendar export import indexes selected `.ics` files as source documents.
Event times, locations, attendees, recurrence rules, and notes are searchable.
Recurring exports retain their rules and exceptions. Google Calendar sync adds read-only polling of one owned calendar, including recurring
occurrences in a bounded date window. Live OAuth and provider sync qualification
are pending. Microsoft 365 sync remains planned.

Potential sources:

- Google Calendar
- Microsoft 365

Extract:

- meetings
- appointments
- attendees
- locations
- recurring events
- event notes

### Cloud Storage

Potential sources:

- Google Drive
- OneDrive
- SharePoint
- Dropbox

Features:

- folder selection
- incremental sync
- file version detection
- deleted-source handling
- provenance preservation

### Notes / Knowledge Systems

Potential connectors:

- Notion
- Obsidian
- OneNote
- Markdown repositories

---

## v2.5 — Memory Intelligence ✅

**Stable milestone:** v2.5.5 is separate from the v2.7 preview line.

### Hybrid Retrieval

Combine:

- vector similarity
- PostgreSQL full-text search
- entity relationships
- temporal relevance
- memory importance
- source trust
- recency
- retrieval history
- explain why a result ranked highly

### Query Planner

Classify incoming questions before retrieval.

### Context Builder

Build compact, high-quality AI context automatically.

Goals:

- reduce irrelevant memories
- reduce token usage
- preserve provenance
- prioritize current facts
- include useful history when needed
- provide a bounded context preview before an AI client uses it

### Contradiction Resolution

Compare:

- confidence
- date
- provenance
- source authority

Nothing should be silently deleted.

Shipped in v2.5.5: the Intelligence page exposes a bounded context preview,
retrieval explanations, similar-pair review and an explicit resolution action.
Choosing a current fact retains the other as historical and records its previous
version, provenance and the resolution decision. This release does not include
Projects, the memory agent, Ask Engram or mobile features planned separately
for v2.7.

---

## v2.6 — Personal Search Engine 🟢

✅ v3.1.0 expands project search in Memories to include entity and
event results alongside memories and document excerpts. Results include a match
explanation. Project selection scopes the search, with filters for source,
date, result type, linked entity, memory importance, and confidence.

One search interface across:

- memories
- documents
- browser captures
- GitHub
- ChatGPT history
- events
- entities
- source excerpts

Filters:

- source
- date
- entity
- importance
- project
- content type
- confidence

Search results should explain why they matched.

---

## v2.7 — Projects, Mobile & Proposal Agent 🟢

**Preview milestone:** `v2.7.0-dev` is the separate pre-release line. It is
not part of v2.5.5 or any other stable release until its qualification gates
are met.

Examples:

- Personal
- Work
- Engram
- Home Lab
- Cosmopod
- Career
- Travel

Features:

- ✅ namespace-specific memories and project switching
- ✅ project context propagated through the API and MCP
- ✅ project-scoped connector and candidate-memory boundaries
- 🧪 Project API keys are bound to one project and support scoped issue, rotate, and revoke. An optional inactivity policy lists eligible memories for manual archival review.
- 🧪 Cross-project search accepts explicitly selected projects, checks administrator access, and records an audit event. CI covers project boundaries.
- 🟡 isolation testing across memory, document, connector, OAuth callback and
  import paths

### Mobile companion preview

- ✅ capture templates, memory creation, search, Ask with source links and
  project switching tested online on iPhone through Expo Go
- ✅ native sharing, Agent scan completion, and empty history/connection states
  tested online
- 🟡 favourites and offline access in a standalone signed build
- 🟡 populated version-history and connection navigation
- 🟡 beta4 voice capture with transcript review (requires a rebuilt native app;
  keyboard dictation remains the Expo Go fallback)
- 🟡 beta4 device-local Inbox for rough captures before organising them

### Memory Agent preview

The Agent remains proposal-only: it must not silently rewrite memories or cross
project boundaries.

- ✅ scan and proposal workflow
- 🧪 Alpha1 Ask filters for source, memory type, and date range in v3.1.0. Native device qualification is pending.
- 🧪 Alpha1 implements suggested memory links with explicit approval. Populated device qualification is pending.
- 🧪 Alpha1 implements mobile review, editable consolidation drafts, approval, and dismissal. Populated device qualification is pending.

---

## v2.8 — Memory Lifecycle ✅

### Hindsight-inspired reflection and project briefs

Stable v2.8.0 delivers the qualified memory lifecycle and reflection increments. See [Reflection and project briefs](REFLECTION-BRIEFS.md).

- Bounded, current-project Reflect answers with quick/standard/deep evidence budgets.
- Multiple exact source excerpts per claim, checked before displaying an answer.
- Explicitly saved project briefs inspired by Hindsight mental models.
- Freshness checks cover supporting edits/deletions and new project memories.
- Changed supporting evidence hides the previous generated answer; rebuild and
  review create a new snapshot. Original memories are never rewritten.
- Existing local Ollama and PostgreSQL/RLS remain the implementation; no Hindsight
  runtime or new model dependency is required.

The dedicated v2.8 prerelease track adds reviewed consolidation, explainable decay,
reversible searchable archival and explicit brief refresh for review. See
[the feature increments](MEMORY-LIFECYCLE.md) and [qualification/promotion gate](V2.8-PRERELEASES.md).
Stable qualification includes migration/restore checks and cumulative tests. Autonomous
reflection loops, automatic observations and background brief refresh remain future work.

### Decay

Reduce retrieval priority for memories that are:

- never retrieved
- low confidence
- low importance
- outdated
- superseded
- weakly sourced

### Consolidation

Create human-reviewed pairwise summaries with checked quotations and provenance
links, preserving original memories. Reviewed groups of 3–10 memories are also supported.

### Archival

Move cold memories into archival state while keeping them searchable.

---

## v2.9 — Observability 🟢

The first development increment adds an administrator dashboard for project-scoped
API/model timing, ingestion, candidate review and connector totals, with separately
labelled deployment-wide queue and service readiness. It uses bounded Redis aggregates
and existing PostgreSQL/RLS; no new monitoring stack is required. The dashboard and metrics were subsequently included in stable v3 releases; this
historical v2.9 design milestone is not a separate release. See [measurement boundaries and follow-ups](OBSERVABILITY.md).

Metrics for:

- API latency
- ingestion rate
- queue depth
- failed jobs
- embedding latency
- Qwen processing time
- PostgreSQL health
- MinIO health
- Redis health
- connector sync status
- candidate acceptance rate

Metrics and alerts

- ✅ Authenticated Prometheus project metrics in v3.1.0
- ✅ Importable Grafana dashboard and Prometheus alert rules
- 🟡 End-to-end alert delivery qualification
- health notifications

---

## v2.10 — Managed Service Readiness 🔵

Prepare a managed Engram offering without weakening the self-hosted product or
promising enterprise operations before they are proven.

### Activation and product operations

- ✅ v3.1.0 guides empty projects to capture or import and search their first memory.
- ✅ Observability shows project memory, document, source storage, and connector usage and links to backup status.
- ✅ [Managed-hosting boundaries](MANAGED-READINESS.md) for upgrades, backups, recovery, and support.
- privacy-respecting activation measurement: first captured or imported memory
  successfully retrieved

### Team and deployment foundations

- multi-user membership and project roles
- advanced RBAC and shared MCP/API governance
- SSO / SCIM only after team administration is proven
- managed deployment provisioning, upgrades, backup verification and recovery
  runbooks
- quota, retention and support controls before any paid plan is offered

### Validation gate

Before billing or a public managed launch: validate willingness to pay with
customer interviews, demonstrate a repeatable recovery, and define the actual
uptime, support and data-handling commitments. This is a readiness milestone,
not a promise of a hosted service date.

---

# v3 — Personal Knowledge OS 🟢

## v3.0 — Memory Agent ✅

### Native installation packages

The v3.0 distribution track shipped compiled Windows/Linux/macOS setup packages,
prebuilt application images, the host installer moved from draft PR #85, and a
native build and packaging pipeline. Platform signing and device qualification
remain pending for the Windows and macOS previews.
See [native installation packages](V3-INSTALLERS.md).

A controlled autonomous maintenance agent.

Responsibilities:

- detect duplicates
- identify conflicts
- discover stale memories
- suggest consolidation
- propose entity relationships
- improve provenance
- suggest missing facts

The agent proposes changes. It does not silently rewrite personal history.

## v3.1 — Personal API Gateway ✅

v3.1.0 brings project-bound API keys, OAuth clients and grants into
the Personal API Gateway settings. New API keys start with memory read access,
with additional permissions selected explicitly. Rotation issues a replacement
with the same project and scopes and revokes the previous key in one transaction.

Unified permission layer for:

- ChatGPT
- local LLMs
- scripts
- home automation
- mobile apps
- developer tools
- dashboards

## v3.2 — Notifications ✅

v3.2.0 adds project notification inboxes in the web and native
mobile interfaces. Admin users can review sources, mark items read, and dismiss
them. Optional Telegram delivery sends generic notifications to a configured chat.
Scheduled checks deduplicate active issues and reopen recovered issues
if they recur. Backup alerts appear in Personal because backups cover the server.

Notify on:

- connector failure
- important memory conflict
- backup failure
- meaningful updates to important facts
- stale credential documentation
- unresolved candidate memories

## v3.3 — Mobile Companion Expansion 🟢

**Released in v3.3.0:** Native project-scoped Timeline with date, entity/type/text filtering and linked-memory drill-down. Existing companion preview includes secure offline favourites, quick capture, voice transcript review, device Inbox, text/URL sharing, project search, Agent approvals and notifications.

**Included in the v3.4.0 candidate:** A bounded offline cache of up to 20 Timeline events per server/account/project, clearly labelled as cached. The user can explicitly remove it in Settings. It does not make the mobile app signed or device-qualified.

**Outstanding:** 🟡 Native photo camera and image share-sheet, signed iOS/Android binaries, physical-device and permissions qualification for voice, sharing, notifications, offline data and project isolation. [Follow-up #196](https://github.com/Jxyden34/Engram/issues/196).

## v3.4 — Multimodal Memory 🟢

**Already shipped:** PNG screenshots and project source documents, local Tesseract OCR for PNG, and preservation of original uploaded files.

**v3.4.0 candidate:** Dedicated browser photo capture/upload with validated PNG/JPEG size and dimensions, source and capture provenance, authenticated no-cache image previews, local Tesseract OCR of JPEG photos and images, and the existing human-reviewed candidate Memory Inbox. OCR text is not silently accepted as a permanent memory. Bounded, project-scoped offline Timeline events from the v3.3 companion track are included in the same release.

**v3.4.1 candidate:** Local scanned PDF OCR fallback (up to 8 pages and 12 MiB when no selectable text is present), preserving the original source and human review.

**Outstanding:** 🟡 Local audio transcription, video frame/audio processing, mixed text/image PDF extraction beyond bounded fallback, multimodal search and retention, plus device qualification of photo capture. [Follow-up #197](https://github.com/Jxyden34/Engram/issues/197).

## v3.5 — Personal Knowledge Graph Explorer 🔵

Outstanding: 🟡 Entity clusters, timeline overlay, relationship confidence, source drill-down, memory history, conflict visualization and project boundaries in the interactive explorer. Existing knowledge graph and memory history are useful foundations, **not** proof the complete v3.5 explorer exists. [Follow-up #198](https://github.com/Jxyden34/Engram/issues/198).

---

# Principles

1. PostgreSQL remains the source of truth.
2. Preserve provenance.
3. Never silently rewrite history.
4. AI proposes, humans control.
5. Local AI first.
6. Least privilege everywhere.
7. Sources are not automatically permanent memories.
8. Backups must be tested by restoring them.
9. Avoid vendor lock-in.
10. Security beats convenience.

---

# Active gaps, implementation and qualification

The [audited implementation matrix](ROADMAP-AUDIT.md) lists evidence, missing scope and exact GitHub issues. No unfinished capability is marked as shipped.

1. 🟢 **v3.4 multimodal photo/OCR and offline Timeline:** finish PR CI, release and live smoke checks; keep audio/video/scanned-PDF processing in [#197](https://github.com/Jxyden34/Engram/issues/197).
2. 🟡 **Mobile qualification and signing:** [#196](https://github.com/Jxyden34/Engram/issues/196).
3. 🟡 **Microsoft 365, cloud files and notes:** [#199](https://github.com/Jxyden34/Engram/issues/199), [#200](https://github.com/Jxyden34/Engram/issues/200), [#201](https://github.com/Jxyden34/Engram/issues/201).
4. 🧪 **Live connector and browser/mobile share verification:** [#204](https://github.com/Jxyden34/Engram/issues/204).
5. 🧪 **Cross-project, OAuth, MCP and review isolation qualification:** [#205](https://github.com/Jxyden34/Engram/issues/205).
6. 🔵 **Knowledge graph explorer:** [#198](https://github.com/Jxyden34/Engram/issues/198).
7. 🔵 **Team governance and SSO/SCIM:** [#202](https://github.com/Jxyden34/Engram/issues/202).
8. 🔵 **Managed readiness, quotas and privacy-respecting activation:** [#203](https://github.com/Jxyden34/Engram/issues/203).
9. 🟡 **Desktop signing and reproducible package qualification:** [#206](https://github.com/Jxyden34/Engram/issues/206).
10. 🟡 **Scheduled Agent observations with explicit human review:** [#207](https://github.com/Jxyden34/Engram/issues/207).
11. 🟡 **Production proof:** current issues [#173](https://github.com/Jxyden34/Engram/issues/173) disaster recovery, [#174](https://github.com/Jxyden34/Engram/issues/174) build/deploy notifications, [#175](https://github.com/Jxyden34/Engram/issues/175) alert delivery, and [#176](https://github.com/Jxyden34/Engram/issues/176) supply-chain/release security.

---

# North Star

Engram should eventually answer:

> **What do I know, where did I learn it, when was it true, how confident am I, what has changed, and which parts are relevant right now?**

Without handing ownership of that knowledge to someone else's cloud.
