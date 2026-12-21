# FORGE: approved Engram deployments

## Production releases

A successful push to main builds the two images. Production promotion requires an increase to the root `VERSION` on main, successful push CI and a stable GitHub release tagged at that same commit. A docs-only change or a pipeline repair leaves the running version alone. The recovery workflow requires an explicit dispatch.

The FORGE builder exports each amd64 image and uploads it in 16 MiB chunks with a checksum-pinned regctl binary. This keeps large Docker layers within the HTTPS proxy request limit. The public GitHub job waits for both packages before dispatching through the private controller. It then checks the public API version, web version and login page. The controller checks the worker processes locally.

Before a version bump, check for database migrations and rehearse them against a restored backup. Container promotion does not run schema changes or reverse them on rollback.

This repository has a GitHub-to-Forgejo bridge in `.github/workflows/forge-bridge.yml`.

## Private Tailscale path (replaces public Cloudflare API access)

GitHub-hosted runners were getting a Cloudflare Bot Fight Mode browser challenge (HTTP 403 with `cf-mitigated: challenge`) on the public Forgejo API. The bridge now connects ephemeral GitHub runners to a **dedicated Tailscale node on the Forgejo VM itself**, then calls its private API directly. Do not disable Cloudflare protection or publicly expose port 3000.

1. On the KVM Forgejo guest (`192.168.122.127`, not Blackwall's hypervisor), install Tailscale, run `sudo tailscale up`, and record `tailscale ip -4` (a `100.x.y.z` tailnet IP). Check `curl http://100.x.y.z:3000/api/v1/version` returns Forgejo JSON, even if it requires authentication.
2. In Tailscale's Access Controls, configure a dedicated `tag:engram-ci`, owned by tailnet admins. Allow that tag access **only to the Forgejo VM on TCP/3000**. Check the rest of the tailnet policy; broad allow-all ACLs would override the intended isolation. Do not grant the CI tag access to Blackwall, Calisto SSH, or other services.
3. In Tailscale Admin → Settings → OAuth clients, create a client with writable `auth_keys` scope allowed to create nodes tagged `tag:engram-ci`. Store the OAuth client ID and client secret as GitHub repository Actions secrets `TS_OAUTH_CLIENT_ID` and `TS_OAUTH_SECRET`. Never commit or paste the secret.
4. In GitHub → Engram → Settings → Secrets and variables → Actions → Variables, add a **repository variable** `FORGEJO_TAILNET_URL` with value `http://100.x.y.z:3000` (replace with Forgejo VM's actual Tailscale IPv4 address). This is private network metadata, not a secret.
5. Keep `FORGEJO_BUILD_DISPATCH_TOKEN` as a GitHub repository secret with access to `Engram-git-mirror` and `FORGEJO_PROD_DISPATCH_TOKEN` as a GitHub `production` environment secret for `forge-gitops` dispatch. Verify the latter's access.
6. Merge this change only after the guest is joined, the tag ACL is restricted, and the GitHub secrets/variable are configured. A successful main push CI should join Tailscale, check the mirrored SHA over the private API, and trigger a build on Calisto.
7. The GitHub release job no longer checks public Forgejo container-registry manifests from a GitHub-hosted runner, because that public hostname is Cloudflare-challenged. Instead it checks private Forgejo API access and dispatches the private `forge-gitops` job. The Blackwall controller's `check` operation verifies both images **before** stopping any containers. A missing image safely fails the deployment request.

The hop from GitHub to the Forgejo VM is encrypted by Tailscale; inside the VM the Forgejo API is reachable at `http://100.x.y.z:3000`. The API continues to require a Forgejo token. GitHub Actions' temporary tailnet node leaves when each job ends. A dispatch is still not proof of a successful Blackwall deployment.
## Optional staging promotion gate

See [Staging deployment](STAGING.md) for the separate VM, safe credentials,
host-restricted SSH deploy, smoke testing and the dedicated status evidence.
When enabled, the FORGE image-build workflow starts a new staging job after
both images have been published. The staging VM confirms the exact SHA and
application readiness, then FORGE publishes `engram/staging` success/failure
to its mirror repository.

**Neither feature turns on automatically.** The Forgejo mirror variable
`ENGRAM_STAGING_ENABLED=true` enables post-build staging; the GitHub Actions
repository variable `ENGRAM_REQUIRE_STAGING=true` enables the production
release gate, which additionally requires a scoped `FORGEJO_STAGING_READ_TOKEN`
in the GitHub `production` environment. Configure and test staging first,
then enable the production gate. A missing/failed staging status blocks the
production dispatch when the gate is enabled. Do not treat a status on an old
SHA as proof of a currently healthy running environment.

## Events

- **Push to main**: the existing GitHub `CI` workflow runs. Only a successful **push** run triggers the bridge. The bridge waits until `Engram-git-mirror` has the same commit, then dispatches `engram-docker.yml` with the full 40-character SHA.
- **Publish a GitHub Release** (not draft/prerelease): the bridge verifies the release tag points to a commit on main, waits for **both** Forgejo OCI images, then dispatches `forge-gitops`'s manually tested `engram-deploy.yml` using that exact SHA. Publishing the release is the explicit confirmation.
- **Manual**: `forge-gitops` → Actions → `FORGE - Deploy Engram` continues to support a pinned SHA and does not require a GitHub Release.

Neither GitHub dispatch endpoint waits for the downstream Forgejo job to finish. Check both FORGE Actions runs for success. The bridge prevents **requesting** production when images are missing, not failed deployments after they start.

## One-time setup (not performed automatically)

1. In Forgejo, create a scoped PAT with permission to dispatch Actions on **only** `jxyden34/Engram-git-mirror`. Save this as a GitHub **repository secret** named `FORGEJO_BUILD_DISPATCH_TOKEN`. It needs API access to read the mirror's main branch.
2. Create a separate Forgejo PAT scoped to **only** private `jxyden34/forge-gitops` with the permission necessary to dispatch its Actions and **read package images** from `jxyden34`. Store this as a GitHub **production environment secret**, `FORGEJO_PROD_DISPATCH_TOKEN`.
3. In GitHub → Settings → Environments → create `production`. If available on your GitHub plan and repository visibility, configure required reviewer approval, restrict to release tags, and ensure environment secrets are inaccessible before approval. Publishing a Release is already an explicit separate confirmation from merging to main.
4. Ensure `Engram-git-mirror` is a working **pull mirror** of this repository. The build workflow is `.forgejo/workflows/engram-docker.yml`; it must accept `release_sha` and have existing `REGISTRY_TOKEN` available for publishing images.
5. Ensure private `forge-gitops` has the previously manually tested `.forgejo/workflows/engram-deploy.yml` with secrets `BLACKWALL_DEPLOY_KEY` and `BLACKWALL_KNOWN_HOSTS`. Keep this deployment workflow, SSH key and deploy-account controls off the public source repository.
6. On Blackwall, verify the root-owned `/usr/local/sbin/forge-engram-deploy` controller, root-owned state directory, restricted sudoers and current verified backup. Test its health and rollback operations **on staging** before relying on automatic rollback in production.
7. Require GitHub branch protection and CI on main. Review release changes, DB migrations and data compatibility before publishing a release.

Forgejo token scope names can vary by version. Select **specific repositories** wherever possible and avoid using a full-account/admin token.

## Controlled first test

1. Merge the bridge PR after its GitHub CI passes.
2. Wait until `Engram-git-mirror` receives the merge commit and verify the FORGE Docker build run succeeds, publishing both images with `forge-<full SHA>` tags.
3. Test `forge-gitops` manual deployment using the **already-running** `c0c72e6c6e6ecfc16df47c09ee4dd13c3296b33d` release. It should report "Release already configured" and change nothing.
4. Use a future **reviewed, compatible, green-CI release** for an end-to-end changeover test. Avoid forcing a production failure solely to test rollback.
5. Confirm application health and both worker processes, then inspect the forge-gitops deploy run. For an incident, manually run the rollback operation from Blackwall if needed and investigate.

## Important limitations

- The currently installed deploy controller's health-check URL must be verified against the actual production networking before a real deployment. Do not assume the sample `127.0.0.1:8080` or `/health` URLs are correct.
- The controller does not automatically apply or roll back database migrations. Backup recency, backup restoreability, and migration compatibility remain separate release requirements.
- The public check confirms the release version and login page. Consult the private deployment run for individual worker health and rollback details.
- `workflow_run` only acts on successful `CI` **push** runs from `main`. A failed or newer mirror commit can suppress an older build request without affecting production.
