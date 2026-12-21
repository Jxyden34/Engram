# Engram Upgrading

Use this procedure when upgrading an existing Engram deployment.

The goal is simple:

```text
backup
pause ingestion
migrate
rebuild
verify
resume
```

---

## 1. Enter the project

```bash
cd /opt/memorybank/memorybank
```

---

## 2. Back up PostgreSQL

Create a PostgreSQL custom-format backup:

```bash
sudo docker compose exec db sh -lc   'pg_dump -Fc -U "$POSTGRES_USER" -d "$POSTGRES_DB" -f /tmp/memorybank-pre-upgrade.dump'
```

Validate that the archive is readable:

```bash
sudo docker compose exec db   pg_restore --list /tmp/memorybank-pre-upgrade.dump | head -30
```

Copy it out of the container:

```bash
sudo docker compose cp   db:/tmp/memorybank-pre-upgrade.dump   /home/jayden/memorybank-pre-upgrade.dump
```

Verify:

```bash
ls -lh /home/jayden/memorybank-pre-upgrade.dump
```

Do not continue if the backup cannot be validated.

---

## 3. Pause background ingestion

```bash
sudo docker compose stop worker connector-scheduler 2>/dev/null || true
```

This prevents document and connector jobs from changing data during schema migration.

---

## 4. Update the source

If using Git:

```bash
git pull
```

If using an upgrade patch:

```bash
cd /opt/memorybank

sudo unzip -o   /home/jayden/memorybank-UPGRADE-PATCH.zip   -d /opt/memorybank
```

Return to the project:

```bash
cd /opt/memorybank/memorybank
```

---

## 5. Apply migrations

Migrations live under:

```text
db/migrations/
```

Apply only migrations that have not previously been applied.

For v3.1.0, apply `020_project_retention.sql` after the existing migrations
through `017_lifecycle_undo.sql`. Existing projects start with retention review
disabled. The migration adds a nullable policy field and does not update memories.

Example:

```bash
sudo docker compose exec -T db sh -lc   'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'   < db/migrations/005_ingestion_mesh.sql
```

`ON_ERROR_STOP=1` ensures the command fails immediately if PostgreSQL encounters a migration error.

---

## 6. Rebuild services

For application changes:

```bash
sudo docker compose build --no-cache api worker web connector-scheduler
```

---

## 7. Recreate services

```bash
sudo docker compose up -d   --force-recreate   api worker web gateway connector-scheduler
```

---

## 8. Check container status

```bash
sudo docker compose ps
```

All required services should be running.

---

## 9. Check logs

```bash
sudo docker compose logs api --tail=100
sudo docker compose logs worker --tail=100
sudo docker compose logs web --tail=100
sudo docker compose logs connector-scheduler --tail=100
```

---

## 10. Health check

```bash
curl http://127.0.0.1:8080/health
```

---

## 11. Verify routes

Example:

```bash
sudo docker compose exec api python -c 'from app.main import app; print([r.path for r in app.routes])'
```

Use this when confirming that a newly-added API area was loaded.

---

## 12. Resume ingestion

If the worker was not recreated automatically:

```bash
sudo docker compose up -d worker connector-scheduler
```

---

# Current migration history

Typical Engram migrations include:

```text
001  initial schema
002  ChatGPT importer
003  document Memory Inbox
004  Knowledge Core
005  Ingestion Mesh
006  Identity & MCP
```

Never modify an already-deployed migration file.

Create a new numbered migration instead.

---

# Rollback strategy

If a deployment fails before schema migration:

```bash
git checkout <previous-version>
sudo docker compose build
sudo docker compose up -d
```

If the database migration itself must be rolled back, restore the validated pre-upgrade backup into a clean database.

Do not blindly overwrite the only production copy without first preserving the failed state for inspection.

---

# Safe upgrade rules

1. Always back up before schema changes.
2. Validate the backup.
3. Pause ingestion during migration.
4. Use `ON_ERROR_STOP=1`.
5. Never edit old migrations.
6. Rebuild only after migrations succeed.
7. Check logs before declaring success.
8. Keep secrets outside Git.


## v3.2.2

This patch adds a non-sensitive `uptime_seconds` field to `/health`. No database migration is required. Confirm existing verified backups, then use the approved exact-SHA FORGE workflow. Verify Blackwall's four application services use the new tag, `/health` reports `3.2.2` with nonnegative uptime, and the private deployment job has succeeded. Native binaries still require independent qualification.

## v3.2.1

This patch adds the read-only **Memory Time Capsule** panel to the Memories page and
updates release/version metadata. **No new database migration is required** from
v3.2.0. Confirm recent encrypted PostgreSQL and object backups, then deploy the
approved `forge-<full commit SHA>` API/web images through the existing FORGE
GitOps release process. Validate `/health` reports `3.2.1`, the web **Health &
about** page reports the new version, and the Memories Time Capsule panel loads
a project-scoped memory (or a clear empty state). Keep production secrets and
volumes unchanged. Mobile source metadata is updated, but native binary
qualification remains independent.

## v3.2.0

Back up PostgreSQL and source storage before upgrading. Apply
`db/migrations/021_notifications.sql` to an existing v3.1.0 database using
`psql -v ON_ERROR_STOP=1`, then replace the API, worker, scheduler and web images.
The migration adds notification tables and project policies. Notification receipts
track each administrator independently. Previous server images can run with the
new tables present. Keep the previous image tags and Compose files for rollback.


## v3.2.3

Small read-only UI release: the Health & about installation panel now has a **Copy version** button. The button copies the running server version when available, otherwise the web version. No database migration is required. Check that the API reports `3.2.3`, the web displays `v3.2.3`, and the FORGE deployment controller completed a healthy update to Blackwall.

## v3.3.0

This release adds a read-only native Timeline screen and synchronizes component metadata. No database migration is required. The timeline uses existing project-scoped `GET /api/v1/timeline/events` and source memory APIs.

Confirm that:
- `/health` reports `3.3.0`.
- The web interface reports `3.3.0`.
- Both API and web images resolve to the exact published v3.3.0 commit, and FORGE's Blackwall deployment job completed successfully.
- Mobile CI passes the new timeline filter tests. A native application is not considered signed or device-qualified until that separate check is complete.


## v3.4.0

This milestone adds project-scoped photo sources, JPEG local OCR and offline native Timeline copies. No database migration or external image-AI provider is required. The FastAPI image upload endpoint is `POST /api/v1/documents/photos` with a `document:write` credential, multipart `file` field, and PNG/JPEG content. The existing background document worker performs local Tesseract OCR and queues recognisable text for project-scoped human review.

Check:
1. `/health` and web report `3.4.0` from exact release-SHA Docker images.
2. The private FORGE production deployment succeeded and the API container is healthy; do not infer this from GitHub dispatch alone.
3. A small PNG/JPEG upload completes, is listed as a `photo` source, can be previewed with `document:read`, remains downloadable, and recognised text appears for review without creating an accepted memory automatically.
4. Spoofed image files, huge JPEG dimensions and unsupported extensions are rejected; the existing maximum upload size remains enforced.
5. Mobile Timeline falls back to labelled local snapshots on network failure and removes only current-project snapshots when cleared.

Mobile app signing and native/device qualification remain separate. Audio/video and scanned PDF OCR are not part of this release.


## v3.4.1 scanned PDF OCR

The backend/worker image adds `poppler-utils` so scanned documents can be rasterised locally, then processed by the existing `tesseract-ocr`. No new environment variable or database migration is required.

Upload a 1-page scanned PDF and verify it reaches **ready**, with searchable OCR text and a reviewable source document. Ordinary searchable PDFs should retain text without OCR. An encrypted PDF, an unreadable/blank scan or a scanned PDF above the **8-page / 12 MiB** OCR cap must show a clear document error and must not invent facts.

The original file stays available under document permissions; candidate memory creation remains a separate human approval. A PDF containing some selectable text uses the existing text extraction and does not OCR its remaining image-only pages in this increment. Larger mixed-media PDFs require follow-up work tracked in [#197](https://github.com/Jxyden34/Engram/issues/197).

## v3.5.0 upgrade from v3.4.1

This source includes the preview database changes documented below. Follow the full project membership and limits sequence, including the named 014–019 migrations, before starting the updated services. Check applied filenames against your existing installation. The visual refresh itself requires no extra database changes.

### Scheduled observations

Apply `db/migrations/022_agent_observations.sql` after migration 021, before
restarting the API, scheduler and workers. The existing project schedule controls
observations. Each scheduled run checks up to 100 active memories, resumes after
the previous batch and starts over once the project has been covered. Review
source or model changes in **Agent → Scans & schedule**. Refreshing enrichment
requires an explicit action and uses the configured model. To roll back, pause
schedules and restore the previous application images. The additional column,
index and notification types can remain in place.

### Project membership and preview migrations

Stop API and workers and verify a restorable database backup. First apply the
six named preview migrations from the v3.7 branch in this order.

1. 014_commercial_license.sql
2. 015_team_workspaces.sql
3. 016_branding.sql
4. 017_setup.sql
5. 018_reminders.sql
6. 019_dream_lab.sql

These are additional to the original 014–017 lifecycle migrations. Check
the full filenames. Apply 020 through 022, then 023_memberships.sql.
Existing preview roles are copied into the common membership table once.
Team-only accounts receive no default project access. Existing non-admin accounts keep their default
project access once. Reapplying the migration never invites newer accounts.
Review legacy memberships, credentials and site administrators before allowing
team use. Site administrators retain all-project access. Keys created without
an owner are service credentials and require separate operator review.

Open the target project, then Projects → Access. Site administrators assign
owners, owners assign project admins, and admins can manage editors and viewers.
Use an existing account name. The recipient accepts on Projects within seven
days. Membership changes revoke project-bound keys, consent, pending codes and
access and refresh tokens. New requests check role membership on every call.
A viewer can read memories and documents, including through scoped MCP.
An editor can also write and request deletion. Admins can review project metrics
and audit records. Owners can additionally approve deletion. Project roles
never confer site administration, key administration or connector management.

For rollback, keep the site offline and restore the pre-change database and
compatible application together. Older binaries lack membership enforcement.
Reconcile any revocations since the backup before enabling access.
Federation and directory provisioning remain disabled pending isolation review.

### Photo capture

Build a new iOS or Android preview with the native picker and image manipulator
before testing images. The new runtime identifier separates these previews from
old installations. Do not send this bundle to an older runtime. Verify camera
denial, library, incoming shares, target project, cancellation, upload and OCR
review on both platforms. Roll back using the preceding native build.

### Project limits and retrieval consent

Apply 024_project_limits.sql after 023. Both limits default to unlimited.
On Projects, site administrators can set a project-wide memory limit and a
per-account limit within that project. All non-deleted memories count,
including archived memories. Unowned rows only count towards the project
limit. Reducing a limit preserves existing data. Clear the limit to restore
unlimited writes. The database also enforces limits on workers and restores.
For rollback, save an export, remove limits in Projects and roll back together
with the matching schema backup.

Tracking is off by default. Each user opts in independently per project.
Their consent time and first successful retrieval time are the only event
data. The eligible memory must belong to that account, have been created
after consent, and be returned from a signed-in get or search. No query,
memory identifier or content is retained by this feature. Revoking permission
or removing membership deletes that record. Project metrics expose counts
and configured limits without usernames.
