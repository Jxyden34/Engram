# Engram roadmap gap audit

Audited: **30 November 2026**, against the source at `main` following published v3.4.0 and the v3.4.1 scanned-PDF OCR candidate. This is an implementation audit, **not** a claim of live provider qualification. Read `docs/ROADMAP.md` for product direction. The feature issue links below carry acceptance criteria and make every known uncompleted feature trackable.

Status: **shipped** = present on a published release with CI coverage; **candidate** = new code in the v3.4.0 PR, not yet proved in production; **preview** = implemented but live/device qualification required; **missing** = roadmap capability not yet implemented. Do not change a status to shipped without evidence.

## Milestone-by-milestone inventory

| Roadmap | Exists in released source | Missing capability or gate | Tracking |
| --- | --- | --- | --- |
| v1.0 Foundation | PostgreSQL/pgvector, FastAPI, web, Redis/RQ, MinIO, local Ollama, API/MCP, authentication, audit, backups, gateway | Operational restoration verification | [#173](https://github.com/Jxyden34/Engram/issues/173) |
| v1.1 Bulk ingestion | Multi-file, folder, ZIP, anti-traversal, size and duplicate handling | Continued malicious-file hardening | [#176](https://github.com/Jxyden34/Engram/issues/176) |
| v1.2 ChatGPT importer | `backend/app/chatgpt_import.py` and candidate review | Provider export regression qualification | [#205](https://github.com/Jxyden34/Engram/issues/205) |
| v1.3 Document memory extraction | Document chunks, local analysis and review | More source media formats and scanned pages | [#197](https://github.com/Jxyden34/Engram/issues/197) |
| v1.4 Unified inbox | Source-aware candidate review, accept/reject | Repeat live provider qualification | [#204](https://github.com/Jxyden34/Engram/issues/204) |
| v2.0 Knowledge core | Entity graph, temporal facts, importance, timeline and health dashboard | Advanced Explorer distinct from core graph | [#198](https://github.com/Jxyden34/Engram/issues/198) |
| v2.1 Connectors | GitHub App integration and browser extension plus framework/scheduler/history | Live webhook/OAuth, Firefox signed distribution | [#204](https://github.com/Jxyden34/Engram/issues/204) |
| v2.2 OAuth & MCP | PKCE, per-client scopes, refresh/revocation, project-bound MCP | Live cross-client permission and consent qualification | [#205](https://github.com/Jxyden34/Engram/issues/205) |
| v2.3 Disaster recovery | DB/object backup, DR monitor, isolated restore tests, dashboard, runbooks | Offsite backup target and full restore proof on deployment | [#173](https://github.com/Jxyden34/Engram/issues/173) |
| v2.4 Gmail | Read-only Gmail connector, bounded sync/backfill, encrypted tokens | Real Google consent and provider sync qualification; attachments outside first scope | [#204](https://github.com/Jxyden34/Engram/issues/204) |
| v2.4 Calendar | ICS and owned Google Calendar read-only source importer | Real provider sync/recurrence/consent checks; Microsoft 365 calendar | [#204](https://github.com/Jxyden34/Engram/issues/204), [#199](https://github.com/Jxyden34/Engram/issues/199) |
| v2.4 Microsoft email | None beyond Gmail | Outlook/Microsoft 365 read-only email | [#199](https://github.com/Jxyden34/Engram/issues/199) |
| v2.4 Cloud storage | Document storage and ingestion primitives only | Google Drive, OneDrive, SharePoint, Dropbox folder selection, delta sync, version/delete handling | [#200](https://github.com/Jxyden34/Engram/issues/200) |
| v2.4 Notes | Existing Markdown/GitHub source ingestion | Notion, OneNote, Obsidian and Markdown repository-specific synchronization | [#201](https://github.com/Jxyden34/Engram/issues/201) |
| v2.5 Intelligence | Hybrid retrieval, query planner, context builder, reviewed contradiction resolution | Keep evaluation and quotations qualified | [#205](https://github.com/Jxyden34/Engram/issues/205) |
| v2.6 Search | Multi-source project search with filters and explanations | Populated source-type search and cross-project audit qualification | [#205](https://github.com/Jxyden34/Engram/issues/205) |
| v2.7 Projects | Project API/RLS, native preview, proposal-only Agent | Device tests, full path isolation and share-sheet verification | [#205](https://github.com/Jxyden34/Engram/issues/205), [#196](https://github.com/Jxyden34/Engram/issues/196) |
| v2.8 Memory lifecycle | Reflection, project briefs, consolidation, ageing, reversible archival, audit | Bounded scheduled observation/reflection loops, still review-only | [#207](https://github.com/Jxyden34/Engram/issues/207) |
| v2.9 Observability | Admin dashboard, Prometheus metrics, Grafana rules/dashboard, service readiness | End-to-end alert delivery and actionable incident verification | [#175](https://github.com/Jxyden34/Engram/issues/175), [#174](https://github.com/Jxyden34/Engram/issues/174) |
| v2.10 Managed readiness | Self-hosted onboarding and operator runbooks, usage metrics | Privacy-safe activation event, quotas/retention/provisioning/support commitments | [#203](https://github.com/Jxyden34/Engram/issues/203) |
| v2.10 Team foundation | Project namespaces and individual permissions | Multi-user membership, roles, shared OAuth/MCP/API governance, SSO/SCIM | [#202](https://github.com/Jxyden34/Engram/issues/202) |
| v3.0 Memory Agent | Human-reviewed proposals, suggested links and consolidation | Scheduled autonomy without silent edits | [#207](https://github.com/Jxyden34/Engram/issues/207) |
| v3.0 Installers | Windows, Linux and macOS packaging and CI | Signing, Microsoft Store acceptance, clean-device qualification | [#206](https://github.com/Jxyden34/Engram/issues/206) |
| v3.1 API Gateway | Project API keys, rotation, OAuth clients/scopes/grants, audits | Live end-to-end OAuth/MCP isolation verification | [#205](https://github.com/Jxyden34/Engram/issues/205) |
| v3.2 Notifications | Web/native notification inboxes, optional Telegram and deduplication | Live delivery, alerts, rollback and actionability | [#174](https://github.com/Jxyden34/Engram/issues/174), [#175](https://github.com/Jxyden34/Engram/issues/175) |
| v3.3 Mobile | Native Timeline, offline favourites, capture, speech transcript review, shares, search, Agent review, notifications | Signed iOS/Android builds, native photo share/camera and physical qualification | [#196](https://github.com/Jxyden34/Engram/issues/196) |
| v3.4 Multimodal | v3.4.0 ships PNG/JPEG photo sources, local OCR, authenticated preview, human review and cached Timeline; **v3.4.1 candidate** adds bounded scanned-PDF OCR | Native image sharing, audio/video, mixed-media PDF processing, provider/device tests | [#197](https://github.com/Jxyden34/Engram/issues/197), [#196](https://github.com/Jxyden34/Engram/issues/196) |
| v3.5 Graph Explorer | Base graph and memory history exist | Clustering, graph timeline, edge confidence, conflict visualisation, source drill-down and project-boundary UI | [#198](https://github.com/Jxyden34/Engram/issues/198) |

## This PR: v3.4.0 deliverables and release gates

- **Photo source upload and image preview on the existing Documents page:** camera/file picker for PNG or JPEG; an authenticated `document:write`, project-scoped endpoint that validates file type and image dimensions, records source metadata and keeps distinct captures. Files remain in the server's source storage.
- **Local OCR and guarded previews:** existing PNG Tesseract path extended to JPEG; read-scope image previews use no-store and nosniff headers; the source stays available for download and recognised text goes to the project-scoped document index and candidate review. Content is never silently accepted as a memory.
- **Offline mobile Timeline:** bounded snapshot (up to 20 events) in device SecureStore, keyed by server/account/project, with explicit stale-cache notice and manual clear. Linked source-memory opening remains disabled when offline.
- **Automated regression gates:** JPEG preflight and photo security tests, existing component tests, mobile timeline cache scope/retention tests and the standard full CI pipeline.
- **Version alignment:** FastAPI, MCP, web/lockfile, Expo package/app metadata, DR monitor and root `VERSION` all `3.4.0`. Device build counters are incremented, but no signing or device qualification is claimed.
- **Not included:** audio/video processing, scanned PDF raster OCR, native camera plugin, storage connectors, advanced graph, team roles or managed deployment. These remain linked issues and are not marked shipped.

Before the release is called production successful, check the published immutable v3.4.0 tag, exact-SHA FORGE API/web images, private Blackwall controller log/healthy API, photo upload/OCR/candidate source review, and native preview on a real device. Installer builds passing do not certify signed app binaries.

## Security and product principles

All imported sources remain scoped to the project, preserve original provenance, and require human review before becoming memories. New media support must bound size, pixels, duration and decompression. Provider OAuth should request the smallest read-only scope and support revocation. Graph and team access must respect database RLS, with explicit auditing of cross-project operations. Activation measurement must not store actual memory text. Never represent planned integrations or untested physical devices as production ready.

## v3.4.1 follow-up

Issue [#197](https://github.com/Jxyden34/Engram/issues/197) is partially addressed by local, bounded scanned-PDF OCR in the v3.4.1 candidate. Selectable-text PDFs remain unchanged; fully scanned PDFs of up to 8 pages / 12 MiB are rasterised at a safe resolution and locally OCRed. Mixed text/scanned pages, audio and video remain unimplemented. Do not close #197 until the rest of its acceptance criteria are met.
