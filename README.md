# <img src="docs/favicon.png" width="42" alt=""> Engram

> Your knowledge. Your context. Your server.

Stop rebuilding context from scattered documents, saved pages and old conversations.
Engram brings them into a personal memory platform you host yourself, with local
Ollama processing, source-aware search and controlled access for your AI clients.

**[Explore Engram](https://jxyden34.github.io/Engram/)** ·
**[Set up your server](docs/DEPLOYMENT.md)** ·
**[Connect an MCP client](https://jxyden34.github.io/Engram/mcp.html)** ·
**[Report feedback](https://github.com/Jxyden34/Engram/issues/new/choose)**

[![Engram v3.5.2 personal knowledge graph showing sample connections](docs/graph.png)](https://jxyden34.github.io/Engram/)

**[Download the latest release](https://github.com/Jxyden34/Engram/releases/latest)** · [Preview display settings](docs/display.png) · [Upgrade from v3.4.1](docs/UPGRADING.md#v350-upgrade-from-v341)

**Editions** — Personal Community is free for noncommercial use. Commercial
is a separate paid build activated with a licence key. See the [license](LICENSE)
and [usage guide](docs/LICENSING.md).

## Why Engram?

| When you need to… | Engram gives you… |
| --- | --- |
| Remember the reasoning behind a decision | Source provenance, versioned memories and an event timeline. |
| Bring documents and conversations together | File ingestion, ChatGPT export import and a browser capture extension. |
| Keep extracted facts under your control | A Memory Inbox and human-reviewed agent proposals. |
| Give an AI client useful context | Project-scoped retrieval through MCP and the REST API. |
| Keep personal AI processing on your infrastructure | Local embeddings and extraction through Ollama. |
| Recover your knowledge after a server failure | Encrypted backups and documented, isolated restore testing. |

Built for technically comfortable personal users running Linux and Docker Compose.
The [deployment guide](docs/DEPLOYMENT.md) recommends 4 CPU cores and 8 GB RAM
(16 GB+ preferred), plus storage for your data, models and backups.
v3.0.2 reduces the sidebar to four main sections with related page subtabs inside each one. **Health & about** shows the live server and web versions, service readiness and project memory quality. New installer packages include the Memory Quality fix.

The setup wizard bundles prebuilt Engram application images, generates private
configuration and independent secrets, creates your administrator and opens the login
page after checking health. You do not need Python or a local application build.
Docker must already be installed and running; third-party service images and optional
AI models download during setup. Existing installations are preserved.

| Platform | Package | Status |
| --- | --- | --- |
| Windows x64 | ZIP with a compiled setup EXE | Direct download remains unsigned; requires Docker Desktop with Linux containers |
| Windows Store x64 | MSIX plus Store identity metadata | Unsigned submission candidate with a preview identity until Partner Center is configured |
| Linux x64 / ARM64 | Separate tar.gz archives | Signed Sigstore build provenance and verification bundles; requires Docker Engine and Compose 2.24.4+ |
| macOS Intel / Apple Silicon | Separate DMG installers | Unsigned previews; requires Docker Desktop; Apple signing/notarization pending |

Get release packages from [GitHub Releases](https://github.com/Jxyden34/Engram/releases).
Development builds remain available from the **v3 Installer Packages** workflow run
linked from [installer PR #98](https://github.com/Jxyden34/Engram/pull/98). The pipeline exercises
fresh Linux installations, compiles and self-tests five native packages, validates
the MSIX with Microsoft's SDK and verifies Linux provenance. Desktop Docker setup
still needs device qualification; CI checks do not establish Store acceptance.

For Windows Store distribution, register a free individual developer account and
provide Partner Center's three identity values. Microsoft signs accepted Store
submissions; the direct-download EXE remains unsigned. On Linux, download the archive
and matching `.sigstore.json` bundle and follow the recorded GitHub CLI verification
command before running the installer.

See the [installer guide](docs/V3-INSTALLERS.md) for requirements, Store variables,
Linux verification and the Ubuntu/Debian one-line bootstrap. A matching v3 tag attaches
the packages, checksums and Linux provenance to a draft GitHub release for review
before publication. New Linux hosts can use:

```sh
curl -fsSL https://raw.githubusercontent.com/Jxyden34/Engram/main/install.sh | sudo bash
```

This permanent top-level launcher selects the latest stable package automatically;
the command does not change for each release. A deployed instance can also serve it
at `/install.sh`. Use `ENGRAM_INSTALL_VERSION` only when deliberately pinning a release.
This requires an interactive terminal and a published package. Existing deployments
must follow the [upgrade guide](docs/UPGRADING.md), not the fresh-install wizard.

The [selected sources preview](docs/SELECTED-SOURCES.md) covers read-only Microsoft, Google Drive, Dropbox, Notion, OneNote and local Markdown imports. Live account qualification is pending.

Engram 2.8 adds source-cited reflection, reviewed project briefs, memory lifecycle controls, pinning and audited undo. Its shared iOS and Android companion supports project-scoped memories, search, human review and a secure offline library. Native mobile builds remain on their documented preview channel; see [mobile setup](docs/MOBILE.md).

**New on main** — [Desktop preview](docs/memory-map-desktop.png) · [Phone preview](docs/memory-map-phone.png)

The web **Knowledge graph** places every active memory from the selected project on one map, including memories without entity links. Circles represent memories and diamonds represent entities. Search by title, entity name or alias. Select a point or use the directory to open a memory. **Map options → Include archived** adds archived memories. Deleted memories stay off the map. The overview remains a compact sample.

In v3.5.2, open **Knowledge graph** to rotate a 3D map of your project. Select your name at the centre to see your totals and filter the map to connections from memories you own. See the [latest published release](https://github.com/Jxyden34/Engram/releases/latest) and [upgrade notes](docs/UPGRADING.md) before installing.

The v3.7.2 roadmap tracks [Dream Lab](docs/DREAM-LAB.md), [commercial workspaces](docs/COMMERCIAL-LICENSING.md) and [read-only sources](docs/SELECTED-SOURCES.md).
**Recommended deployment:** Linux + Docker Compose + host-managed Cloudflare Tunnel

**v3.0 distribution:** [Native Windows, Linux and macOS setup packages](docs/V3-INSTALLERS.md),
Windows Store packaging and Linux build-provenance verification. Desktop packages
retain the signing and device-qualification limits documented below.

The v2.7.0 release promoted the projects and Memory Agent preview to `main`
and returns to the 2.x release numbering after v6.5.0. It retains the stable
security updates, dependency maintenance and Memory Intelligence features.
See the [changelog](CHANGELOG.md).
The v2.4.0 release added the read-only Gmail connector preview and restored
the Memory Inbox review page; see [Gmail setup](docs/GMAIL.md).

v3.2 adds project notifications for failed connectors and backups, important
conflicts and updates, stale credential documentation, and candidates waiting
for review. Read and dismiss state is personal to each administrator.
[Notification behavior and thresholds](docs/NOTIFICATIONS.md).

Google Calendar sync imports an owned calendar through read-only OAuth and
bounded polling. [Configure Google Calendar](docs/GOOGLE-CALENDAR.md).

## Highlights

- PostgreSQL + pgvector memory store
- Hybrid semantic + full-text retrieval
- Query planning, graph-aware ranking and source-labelled context previews
- Human-reviewed contradiction resolution that preserves historical facts
- Local Ollama embeddings and local Qwen extraction
- Secure browser sessions and scoped API keys
- REST API + MCP
- Versioned memories and soft-delete approval workflow
- Bulk files, folders and safe ZIP ingestion
- PDF, DOCX, TXT, Markdown, CSV, JSON, YAML and log extraction
- ChatGPT export importer
- Unified candidate Memory Inbox
- Duplicate, related, update and conflict classification
- Entity graph
- Temporal / superseding memories
- Dynamic memory scoring
- Event timeline
- Memory health checks
- GitHub App continuous connector
- Browser page / selection / link / note capture
- Scheduled ingestion mesh with source provenance
- OAuth authorization for MCP with PKCE and rotating refresh tokens
- Client ID Metadata Documents and Protected Resource Metadata
- Automated disaster-recovery restore testing
- Backup integrity, retention and off-site replication monitoring
- Administrator observability dashboard for project activity, latency and service readiness
- MinIO source-document storage
- Redis/RQ background workers
- Caddy local gateway
- Encrypted PostgreSQL and MinIO backup jobs
- No direct public database, Redis, Ollama or MinIO ports

## Architecture

```text
                         INTERNET
                            |
                    Cloudflare HTTPS/WAF
                            |
                 host cloudflared service
                            |
                    127.0.0.1:8080
                            |
                      Caddy Gateway
                       /         \
                      /           \
               Next.js Web     FastAPI
                                  |
              +-------------------+-------------------+
              |          |             |              |
          PostgreSQL    Redis         Ollama          MinIO
          + pgvector     RQ       embeddings/Qwen   documents
```

`backend` is an internal Docker network. Ollama also joins a dedicated `egress`
network so models can be pulled without exposing Ollama publicly.

## CI/CD: builds, releases and deployment

Engram has a working **GitHub → Tailscale → Forgejo (FORGE) → Calisto →
Blackwall** delivery pipeline. GitHub is the source of truth for application
code and tests; Forgejo runs the self-hosted container build and private GitOps
deployment. **A merge builds images but does not automatically deploy
production.** Publishing a non-prerelease GitHub Release is the explicit
production deployment approval.

```text
Pull request / push to GitHub main
  |
  +--> GitHub Actions: CI (tests, checks, CodeQL)
  |       |
  |       +--> successful main push
  |               |
  |               v
  |       GitHub FORGE bridge (ephemeral Tailscale node)
  |               |
  |               v
  |       Forgejo private API --> Engram-git-mirror
  |                               |
  |                               v
  |                    Calisto: FORGE Actions runner
  |                               |
  |                               v
  |                    Build API + web Docker images
  |                               |
  |                               v
  |                    Forgejo OCI container registry
  |
  +--> Publish a normal GitHub Release for a CI-tested main commit
                  |
                  v
       GitHub FORGE bridge (Tailscale)
                  |
                  v
       Private forge-gitops deploy workflow
                  |
                  v
       Restricted deployment SSH --> Blackwall
                  |
                  v
       Verify images --> Docker Compose release switch
                  |
                  v
       API / web health checks + recorded rollback target
```

### Components and repositories

| Role | Location | Purpose |
| --- | --- | --- |
| Main source repository | [GitHub: Jxyden34/Engram](https://github.com/Jxyden34/Engram) | Pull requests, CI, releases and source history |
| GitHub CI | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Backend, web, mobile, DR and Docker validation |
| GitHub-to-FORGE bridge | [`.github/workflows/forge-bridge.yml`](.github/workflows/forge-bridge.yml) | Dispatches exact CI-tested commit SHAs to private FORGE |
| Forgejo pull mirror | `jxyden34/Engram-git-mirror` on `git.hindley.tech` | Mirrors source and hosts the image-build workflow |
| Forgejo image build | [`.forgejo/workflows/engram-docker.yml`](.forgejo/workflows/engram-docker.yml) | Runs on the **Calisto** runner, builds and publishes OCI images |
| Private GitOps repository | `jxyden34/forge-gitops` on Forgejo | Contains the restricted production-deploy workflow |
| Production host | **Blackwall** | Runs Engram with Docker Compose and local gateway health checks |

The immutable release tag convention is `forge-<40-character Git commit SHA>`.
The build publishes these images to the Forgejo registry:

```text
git.hindley.tech/jxyden34/engram-api:forge-<SHA>
git.hindley.tech/jxyden34/engram-web:forge-<SHA>
```

The API image also runs the background worker and connector scheduler. The
production deployment updates those four containers together to the approved SHA.

### What triggers a build or deployment?

| Action | Result |
| --- | --- |
| Open or update a pull request | GitHub CI/tests; **no production deployment** |
| Push or merge to `main` with successful CI | GitHub bridge requests a Forgejo Docker image build on Calisto |
| Create a GitHub Release draft | No production deployment |
| Publish a prerelease | No production deployment |
| **Publish a normal GitHub Release** | Checks the release's commit is on `main` and has successful push CI, then asks private `forge-gitops` to deploy that exact SHA |
| Run private FORGE GitOps manually | Deploy a reviewed, explicitly pinned SHA |
| Request the same SHA already running | Safe no-op: `Release already configured` |

A GitHub Actions **dispatch success** means Forgejo accepted the request; it does
not prove the downstream build or deployment completed. Check both the GitHub
Actions run and the final private Forgejo Actions run.

### Private connectivity and release security

- GitHub-hosted runners use the official Tailscale GitHub Action with ephemeral
  nodes tagged `tag:engram-ci` to reach the Forgejo VM's private API on
  TCP/3000. The tag must be restricted to Forgejo, not the rest of the tailnet.
- **Cloudflare protection stays enabled** on the public `git.hindley.tech`
  hostname. Forgejo's API is not publicly opened on port 3000.
- The GitHub Actions repository secrets `TS_OAUTH_CLIENT_ID`,
  `TS_OAUTH_SECRET` and `FORGEJO_BUILD_DISPATCH_TOKEN` grant build-path access.
  The repository variable `FORGEJO_TAILNET_URL` selects the private API URL.
- `FORGEJO_PROD_DISPATCH_TOKEN` belongs in the GitHub **production environment**,
  separate from the build token. Blackwall deploys are initiated by the
  **private** Forgejo `forge-gitops` workflow using a limited SSH identity
  and privileged, validated deployment controller.
- Never commit deployment credentials, Telegram tokens, registry tokens,
  SSH keys or private `.env` files. Protect `main` with required CI and
  review GitHub production-environment approval rules.

### Production checks, rollback and disaster recovery

Blackwall checks both API and web image tags **before** changing production,
then verifies the local API health endpoint and website:

```sh
curl -fsS http://127.0.0.1:8080/health
curl -fsS -o /dev/null -w 'Web HTTP %{http_code}\n' http://127.0.0.1:8080/
```

The restricted deployment controller supports release verification, status,
deployment and rollback. A normal production rollout stores the previous
container-image configuration for rollback. A real release changeover and
manual rollback were verified on 30 November 2026; the GitHub Release trigger
was also verified against an already-running release, resulting in a no-op.

Engram additionally has encrypted PostgreSQL and MinIO object backups,
an automated DR monitor and isolated restore testing. On 29 November 2026,
the latest checked restore test passed for PostgreSQL, MinIO objects and
pgvector, with zero missing object references. On 30 November 2026 the latest
five off-site replication records reported successful encrypted PostgreSQL and
object copies to a separate host. These checks are **not** a substitute for a
clean-host disaster recovery drill.

**Important:** The deployment controller does not automatically apply or
reverse database migrations. Review migration compatibility, backup age and
restore evidence before publishing each release. Container rollback does not
reverse schema changes.

See [FORGE deployment details](docs/forge-deployment.md),
[disaster recovery](docs/DISASTER-RECOVERY.md),
[observability](docs/OBSERVABILITY.md), and
[upgrading](docs/UPGRADING.md).

### Optional isolated staging environment

After Calisto publishes a successful image build, FORGE can automatically
deploy the exact commit to an **independent staging VM**, run API/web checks,
and record an `engram/staging` result against that SHA. This feature is
**opt-in**, requires separately provisioned staging credentials and has no
connection to Blackwall's production database or volumes. Once tested, the
GitHub Release bridge can require a successful stage status before promoting
a release, without removing explicit production approval. See the
[staging guide](docs/STAGING.md) and [issue #177](https://github.com/Jxyden34/Engram/issues/177).
Do not treat the staging recipe as a deployed environment until its first
independent staging VM smoke test is recorded.

### Kubernetes status

**Engram production currently deploys using Docker Compose, not Kubernetes.**
The GitHub/Forgejo build pipeline produces OCI images that could be deployed to
Kubernetes later, but this repository does **not** currently include a
production-verified Kubernetes manifest set, Helm chart, Argo CD application,
or cluster deployment workflow. Do not describe the existing Blackwall release
pipeline as a Kubernetes deployment. Any future K3s/Kubernetes rollout will
need isolated configuration, secrets, persistent volumes, ingress, health
probes, migrations, rollback and recovery testing before it is called supported.

## Quick start

```bash
git clone https://github.com/Jxyden34/Engram.git
cd Engram

cp .env.example .env
nano .env
```

Generate independent secrets:

```bash
openssl rand -hex 32
openssl rand -hex 32
openssl rand -hex 32
openssl rand -hex 32
```

Use those values for PostgreSQL, Redis, MinIO and backup encryption. Keep matching
credentials consistent inside `DATABASE_URL`, `REDIS_URL` and MinIO settings.

Start the stack:

```bash
docker compose up -d --build
```

Pull local models:

```bash
docker compose exec ollama ollama pull all-minilm
docker compose exec ollama ollama pull qwen3:4b
```

Create an administrator:

```bash
docker compose exec -it api python scripts/create_admin.py
```

Health check:

```bash
curl http://127.0.0.1:8080/health
```

v3.0.2 reduces the sidebar to four main sections with related page subtabs inside each one. **Health & about** shows the live server and web versions, service readiness and project memory quality. New installer packages include the Memory Quality fix.

## Cloudflare Tunnel

Engram intentionally does **not** include a `cloudflared` container.

Run your existing host-level `cloudflared` service and configure a published
hostname to:

```text
http://127.0.0.1:8080
```

That keeps the tunnel lifecycle separate from the application stack and avoids
putting the tunnel token in this repository.

## Upgrading an existing deployment

Database migrations live in `db/migrations/`.

Example:

```bash
sudo docker compose exec -T db sh -lc \
  'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
  < db/migrations/004_knowledge_core.sql
```

See [`docs/UPGRADING.md`](docs/UPGRADING.md) before applying migrations.

## Repository layout

```text
backend/              FastAPI, MCP, workers and knowledge logic
web/                  Next.js dashboard
db/                   bootstrap schema and migrations
gateway/              Caddy configuration
ops/                  encrypted backup containers
docs/                 architecture, deployment and operations docs
.github/               CI, Dependabot and contribution templates
docker-compose.yml    production stack
.env.example          safe configuration template
```

## Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Deployment](docs/DEPLOYMENT.md)
- [Native installers, Windows Store setup and Linux verification](docs/V3-INSTALLERS.md)
- [Upgrading](docs/UPGRADING.md)
- [Backup and restore](docs/BACKUP-RESTORE.md)
- [Operations](docs/OPERATIONS.md)
- [Roadmap](docs/ROADMAP.md)
- [Projects and Memory Agent beta](docs/PROJECTS-AGENT.md)
- [Portfolio & engineering evidence](docs/PORTFOLIO.md)
- [Security policy](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Security

This application can contain extremely sensitive personal information.

Never commit:

- `.env`
- API keys
- Cloudflare tunnel tokens
- database dumps
- MinIO backups
- ChatGPT exports
- uploaded documents
- production logs containing credentials

See [SECURITY.md](SECURITY.md).

## License

The v3.7 Personal Community build is source-available and free for personal, noncommercial use. Business and commercial use require a paid key. The separate
Commercial build and owner licensing service use [commercial terms](LICENSE-COMMERCIAL).
These changes are on the v3.7 development branch; existing releases retain their licence notices.
See [LICENSE](LICENSE) and the [usage guide](docs/LICENSING.md).
