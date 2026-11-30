# Engram isolated staging pipeline

Related: [issue #177](https://github.com/Jxyden34/Engram/issues/177).

## Current scope

The existing production path remains **Docker Compose on Blackwall**, approved
only by publishing a normal GitHub Release. This feature adds an **opt-in**
automatic deployment to a *separate staging VM* after FORGE successfully builds
both container images on Calisto. Forgejo records a per-SHA status
`engram/staging` after the staging health checks.

The GitHub Release bridge can optionally require that status before requesting
a production deployment. It is **OFF by default** to avoid breaking the
currently working production pipeline before staging is ready.

```text
GitHub main + passing CI
           |
           v
Forgejo pull mirror --> Calisto build --> OCI images (forge-<SHA>)
                                         |
                                         v
                            dedicated staging VM (opt-in)
                        separate PostgreSQL/Redis/MinIO volumes
                        no production credentials or data
                                         |
                                         v
                           API / web / image SHA smoke test
                                         |
                                         v
                       Forgejo status: engram/staging=success
                                         |
                                  explicit GitHub Release
                                         |
                               staging status gate (opt-in)
                                         |
                                         v
                         Existing Blackwall production GitOps
```

## Isolation and security boundaries

- Use a **new KVM/Ubuntu staging VM**, preferably on a different hypervisor
  from the production service. A separate Compose project **on Blackwall
  production** is *not* the recommended isolation boundary.
- This does **not** use K3s/Kubernetes. Existing Calisto image builds stay
  unchanged; only the deployment target differs from Blackwall.
- Staging VM uses `/srv/engram-staging/Engram`, independent `.env`,
  PostgreSQL/Redis/MinIO Docker volumes prefixed `engram-staging`, an empty
  staging-only `secrets/` directory and an isolated `engram_stage` DB.
- No production database exports, copied volumes, OAuth/App credentials,
  backup keys, registry *write* tokens, Cloudflare tunnel secrets or genuine
  user data. Staging begins with blank synthetic data.
- The production Compose file is combined with
  `ops/staging/images.yml` only **inside this dedicated VM**.
  `connector-scheduler`, backup jobs and DR replication are in disabled
  Compose profiles; the automatic path never enables them.
  The worker stays running against the empty staging-only Redis queue.
  Do not import real connector schedules into staging.
- Staging gateway is reachable **only on its own loopback** at
  `127.0.0.1:8080`. To view it from an operator workstation, use an SSH
  local port forward to the staging VM; do not open a public hostname.
- API/worker containers have the egress granted by Engram's base Compose
  configuration; this isolation chiefly relies on dedicated VM boundaries
  and **absent production credentials**. Treat enabling external integrations
  in staging as a separate security review.
- Compose includes memory limits to reduce staging blast radius. Use
  staging-only resource budgets, for example 4 vCPU, 8 GiB RAM and a
  disposable 60+ GiB disk, adjusting to app/container requirements.

## One-time provisioning on the NEW staging VM

1. Install Ubuntu, Docker Engine + Docker Compose plugin, Git, Python 3,
   OpenSSH server, curl, util-linux (`flock`), and sudo. Join Tailscale on
   the **staging VM** so Calisto can reach it privately. Verify the staging
   host identity before trusting its SSH host key.
2. Clone public Engram source **without any production .env**:

   ```sh
   sudo mkdir -p /srv/engram-staging
   sudo git clone https://github.com/Jxyden34/Engram.git /srv/engram-staging/Engram
   cd /srv/engram-staging/Engram
   # After merging the staging PR and pulling the latest main:
   sudo ENGRAM_STAGING_CONFIRM_ISOLATED_VM=yes sh ops/staging/bootstrap.sh
   ```

   The bootstrap refuses pre-existing `.env` or nonempty `secrets/`, creates
   fresh independent staging credentials, a root-owned VM marker and
   restricted SSH deployment account. Review the script before executing;
   **never run it on production Blackwall**.

3. Create a **separate read-only Forgejo package registry credential**, scoped
   to pulling Engram images. Store it only on this staging VM in
   `/etc/engram-staging/registry.env` (root-owned, mode 600):

   ```dotenv
   STAGING_REGISTRY_USER=your-forgejo-stage-reader
   STAGING_REGISTRY_TOKEN=PUT_THE_DEDICATED_READ_ONLY_TOKEN_HERE
   ```

   Do not paste a real token into GitHub, documentation, chat or logs. Never
   use Blackwall's production registry credentials.

4. Generate a **dedicated** Ed25519 SSH keypair for Calisto staging deploys.
   Install only its *public* key in the staging user's
   `/home/engram-stage-deploy/.ssh/authorized_keys` with this prefix:

   ```text
   restrict,command="/usr/local/sbin/engram-staging-ssh-gateway" ssh-ed25519 <public-key> engram-staging-calisto
   ```

   Set home `.ssh` permissions to 700, `authorized_keys` to 600 and owner
   to `engram-stage-deploy`. The key cannot run an arbitrary command: only
   `deploy <40-character SHA>` passes the forced-command gateway. The root
   deployment script refuses any non-main SHA and any non-staging VM.

5. Pin the staging VM's **verified** SSH host key in the Forgejo mirror
   repository Actions secret `ENGRAM_STAGING_KNOWN_HOSTS`.
   Compare fingerprints at the VM console; do **not** use
   `StrictHostKeyChecking=no` or blindly trust `ssh-keyscan`.
   Save the keypair's *private* part as the Forgejo mirror Actions secret
   `ENGRAM_STAGING_SSH_KEY` (keep it off the public GitHub repository).
   Set the Forgejo mirror Actions **variable**:

   ```text
   ENGRAM_STAGING_SSH_TARGET=engram-stage-deploy@<staging-TAILSCALE-IP>
   ```

6. Set the Forgejo mirror Actions **variable**
   `ENGRAM_FORGEJO_PRIVATE_URL=http://100.89.92.120:3000`, using the current
   Forgejo VM's Tailscale address. The Calisto runner must reach the private
   Forgejo API from its build-container network. This intentionally avoids
   Cloudflare Bot Fight Mode, which previously blocked GitHub API requests.

7. Generate a second Forgejo PAT limited to creating commit statuses on
   `jxyden34/Engram-git-mirror`; save it as the Forgejo mirror secret
   `ENGRAM_STAGING_STATUS_TOKEN`. This is separate from the registry
   read-only credential and the production deployment PAT.

## Verify before enabling automation

From the staging VM, using a SHA already built in FORGE:

```sh
sudo /usr/local/sbin/engram-staging-deploy <exact-40-character-main-SHA>
sudo cat /var/lib/engram-staging/current-sha
curl -fsS http://127.0.0.1:8080/health
```

This controller fetches the exact commit from GitHub's `main`, verifies
its ancestry, ensures no forbidden external integration credentials are set,
checks for unreviewed changed migrations, logs into Forgejo with its stage-only
registry reader and pulls the exact SHA-tagged images. It then starts the
isolated Compose project and requires API/web health, running app containers
with matching image tags, and absence of unsafe background services.

**Important limitations:**
- Database schema migrations are not automatically applied for an existing
  staging database. A commit changing `db/init.sql` or `db/migrations`
  is deliberately stopped pending migration review; never use a staging
  failure to justify changing production schema.
- Images use exact full-SHA tags, not a registry-enforced immutable digest
  lock. Digest-based attestations and an independent prod gate test are
  still recommended before making this a mandatory release control.
- A failed staging deploy does **not** touch Blackwall, but may leave
  staging partially updated. Investigate/fix staging before promotion.
- The controller does not delete staging data, orphaned volumes or images.
  The dedicated VM's `ops/staging/cleanup.sh --prune-old-images`
  removes only unused dangling images older than 14 days. A stage-only,
  explicitly confirmed volume reset is available with
  `ENGRAM_STAGING_CONFIRM_RESET=delete-staging-only` and
  `ops/staging/cleanup.sh --reset-stage-volumes`; it is destructive and
  must never be run on Blackwall.
  For a manual clean stage reset, the equivalent Compose command is `docker compose -p engram-staging -f docker-compose.yml
  -f ops/staging/images.yml down -v` **on the staging VM only**, using a
  configured `ENGRAM_RELEASE_SHA`. This irreversibly deletes staging data.

When manual staging passes, set the Forgejo mirror Actions repository
**variable** `ENGRAM_STAGING_ENABLED=true`. The
`Engram - FORGE Docker Build` workflow then deploys every successful new
build to staging and publishes its outcome at the commit-status API path
`/api/v1/repos/jxyden34/Engram-git-mirror/statuses/<SHA>`
under `engram/staging`.

A failed staging SSH/smoke step reports `failure`. Do not mistake the GitHub
bridge's successful dispatch for a successful staging deploy.

## Optional production release promotion gate

**Only after** successful stage jobs have written visible per-commit statuses,
create a **read-only** Forgejo PAT scoped to
`jxyden34/Engram-git-mirror`. Save it in the GitHub `production`
environment as `FORGEJO_STAGING_READ_TOKEN`. Then set the **GitHub**
repository Actions variable:

```text
ENGRAM_REQUIRE_STAGING=true
```

The GitHub Release workflow looks up the **latest** `engram/staging` status
for the release's exact 40-character commit SHA over its private Tailscale API
connection. Any missing, failed, error or pending status blocks the
**request to deploy production**. A successful stage status does not bypass
the existing explicit GitHub Release confirmation, CI check, production
environment protections, or Blackwall's image/health preflight.

Do not enable this gate until a controlled test confirms that a **missing or
failed staging status blocks a release** and a success permits an already
deployed no-op release. Keep this feature opt-in until that evidence exists.

## Operator acceptance checklist

- [ ] New isolated VM identified, without production volumes or secrets
- [ ] Fresh staging-only PostgreSQL/Redis/MinIO credentials and stores
- [ ] Background connector scheduler, backups and external messaging disabled
- [ ] Staging private SSH access with forced command and verified host key
- [ ] Manual SHA deployment and API/web smoke checks passing
- [ ] FORGE automatic post-build staging deployment passing
- [ ] Forgejo `engram/staging` status accurate for a passing and failing run
- [ ] Production release gate validated on success and failure, then enabled
- [ ] Resource budgets and safe stage-only cleanup/retention tested
- [ ] A broken staging deployment confirmed to have **no production effect**
