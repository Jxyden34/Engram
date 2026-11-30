# FORGE operations hardening: phase 1

**Purpose:** improve the existing production pipeline without making an unreviewed
change to Blackwall. This is a proposed PR; it does not itself enable external
alerts, install Grafana, provision a staging VM or change GitHub protection rules.

Track ongoing work in issues
[#173](https://github.com/Jxyden34/Engram/issues/173),
[#174](https://github.com/Jxyden34/Engram/issues/174),
[#175](https://github.com/Jxyden34/Engram/issues/175),
[#176](https://github.com/Jxyden34/Engram/issues/176),
[#177](https://github.com/Jxyden34/Engram/issues/177),
and [#178](https://github.com/Jxyden34/Engram/issues/178).

## 1. Current disaster recovery, not historical assurance

Engram already has `dr-monitor` which checks *both* PostgreSQL and object
archives and performs disposable-database restore tests. The existing
`/disaster-recovery` administrator page shows test results. Start by
checking the live containers on Blackwall:

```sh
cd /opt/memorybank/memorybank
sudo docker compose ps dr-monitor db-backup object-backup
sudo docker compose logs --tail=80 dr-monitor
```

Then open Engram's authenticated **Disaster Recovery** page and review the
latest artifact integrity, restore test, missing-object counts, and off-site
replication status. Click **Run restore test** if the scheduler has not produced
recent evidence. The action queues a test that uses a disposable database;
it is *not* a production database restore. It still consumes temporary CPU
and storage. Do not restore data onto production as a validation exercise.
Historical restoration evidence in `docs/DISASTER-RECOVERY.md` is not proof
of the current backups.

Record current restore result + object availability + off-site copy evidence.
Encrypted files present on Blackwall are not proof of off-site recovery.

## 2. Optional FORGE Telegram build notifications

The `engram-docker.yml` workflow now contains a best-effort post-job step
that calls `ops/notify-telegram.sh` to send the **final FORGE build outcome**.
It is intentionally off until two secrets are configured on the **Forgejo
mirror repository**, *not* on the public GitHub repository:

- `ENGRAM_TELEGRAM_BOT_TOKEN`: dedicated CI bot token
- `ENGRAM_TELEGRAM_CHAT_ID`: numeric chat ID

Do not commit or share either value. The job reports the build outcome,
immutable SHA and FORGE Actions URL. A notification transport failure is
visible in its step but does not turn a successful build into a failed build.
Run a controlled success + failure test before relying on alerts. Even an
`always()` step cannot report runner crashes or outages of Forgejo itself.

**Deployment/rollback alerts are still separate work**: integrate this
sender or a similar trusted notifier into the *private* `forge-gitops`
workflow/controller, after the downstream deployment or rollback completes.
The public GitHub bridge only knows that it dispatched a job; it must not
claim an actual deployment succeeded.

## 3. Production observability

The application already offers administrator `/observability`,
`GET /api/v1/metrics` with a project-scoped `metrics:read` token,
the Grafana dashboard at `ops/observability/engram-grafana.json`, and
baseline rules at `ops/observability/engram-alerts.yml`.

Additional *provisional* Prometheus rules:
`ops/observability/engram-operator-alerts.yml`.
They cover high **approximate** 24-hour API P95, combined HTTP 4xx/5xx error
ratio and failed-document backlog. Tune based on traffic; the rules don't
claim precise P95 or isolate 5xx. No alert routing exists merely by adding
these files.

Operators must provision Prometheus, keep the scrape credential private,
import the dashboard in Grafana and configure Alertmanager/Telegram. Use
private connectivity, and do not expose the metrics endpoint or a bearer
token on a public dashboard. Monitor process/container restarts and host
resource pressure separately using a restricted exporter. Do not mount the
production Docker socket into Engram web.

## 4. Repository protection and dependency audits

`.github/workflows/security-audit.yml` runs weekly and on manual request,
with read-only GitHub permissions, auditing Python requirements plus locked
web/mobile production dependencies. Results are intentionally not a new
blocking PR requirement until baseline findings are reviewed. Existing
CodeQL and Dependabot remain in place.

On GitHub, manually review **Settings > Rules > Rulesets** or branch protection
and require reviewed PRs and successful CI on `main`. Protect the
`production` environment with appropriate reviewer/release restrictions
where available; keep production dispatch PAT in that environment.
Remove force-push/bypass privileges unless genuinely needed. Review
the Forgejo PAT, tagged Tailscale CI identity and restricted Blackwall
deployment user.

Docker image CVE scans, SBOMs and image attestations are not yet implemented.
Do not add mutable third-party scanner action tags without a supplier and
pin review, especially given the March 2026 Trivy supply-chain incident.

## 5. Isolated staging: opt-in post-build deployment

The implementation in [`docs/STAGING.md`](STAGING.md) now includes a
dedicated VM bootstrap, disabled external scheduler/backup profiles, a
restricted forced-command deploy identity, image-SHA smoke tests, and an
optional Forgejo `engram/staging` commit status. A GitHub Release can be gated
on a successful staging status **only after the operator enables the gate**.

A separate VM and independent empty DB/Redis/MinIO volumes are mandatory.
Neither the Calisto staging job nor the production release gate is enabled
just by merging these files.

**Never run staging bootstrap on Blackwall production.** Forgejo Actions
secrets, pinned SSH known_hosts, a stage-only registry reader and a staging VM
must be configured and exercised before the acceptance checklist in
`docs/STAGING.md` is satisfied. The operator must test both success and
failure before enabling the production gate.

## 6. Local deployment dashboard snapshot

`ops/deployment-snapshot.py` is a read-only, local snapshot generator for
Blackwall. It reports exact SHA consistency across four application
containers, running/health states, restart counts, the saved rollback SHA,
API and web health, and timestamps of latest local encrypted backups.
It excludes Docker environment variables and secrets. Missing data is
**UNKNOWN**, not green. This is **not** yet a live, authenticated web
dashboard or a release-history service.

Once this PR is reviewed and the script is available on Blackwall, from
the checkout (or give an explicit absolute path to the script):

```sh
sudo python3 ops/deployment-snapshot.py
umask 077
sudo python3 ops/deployment-snapshot.py --html > "$HOME/engram-deployment.html"
```

Open the HTML file locally; do **not** publish it or host it behind an
unauthenticated public tunnel. A future authenticated dashboard should
ingest deploy events from trusted FORGE GitOps hooks, not Docker socket
access from the web application.

## Production guardrails

- Keep main merges as **build-only**; publish a normal GitHub Release to
  request deployment. Release dispatch is not evidence of downstream success.
- Database schema migrations and backwards compatibility need review for
  each release. Container rollback does not reverse database migrations.
- An encrypted backup passing integrity checks is not a full disaster
  recovery drill. Hold recovery credentials and off-site copies separately.
- Record a real stage deployment, alert delivery, dashboard data and
  independent restore evidence before calling all six upgrades finished.
