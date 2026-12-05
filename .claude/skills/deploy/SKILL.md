---
name: deploy
description: Deploy emberlog-web or emberlog-api to the home Raspberry Pi k8s cluster (ARM image built on sparrow, pushed to ghcr.io, rolled out by Argo CD). Use when asked to deploy, release or ship the web app or the API, or bump either version.
---

# Deploy emberlog-web / emberlog-api

Run the deploy script from the repo root. It deploys whatever is on `origin/main`, so
changes must be merged first.

```bash
scripts/deploy.sh api --dry-run    # checks only, always run first
scripts/deploy.sh api              # patch bump, e.g. 0.3.7 -> 0.3.8
scripts/deploy.sh web 0.3.0        # explicit version
```

What it does, in order (component `<c>` is `web` or `api`):
1. On `sparrow` (aarch64 build host, passwordless SSH), checks that
   `~/development/emberlog` is clean on `main`, then fast-forward pulls.
2. Refuses a tag that already exists on ghcr.io, and checks that sparrow's ghcr.io
   login can push before starting the long build.
3. Builds `ghcr.io/jcrawford2000/emberlog-<c>:<version>` from `packages/<c>` natively on
   sparrow and pushes it.
4. Only then bumps `newTag` in `packages/<c>/k8s/overlays/home/kustomization.yaml`,
   commits `chore: bump <c> version to <version>` on sparrow and pushes to `main`.
5. Argo CD (app `emberlog-<c>`, auto-sync on `main`) applies it; the script waits with
   local `kubectl` until deployment `emberlog-<c>` runs the new image and the rollout
   finishes.

Rules:
- Deploying is outward-facing: confirm with the user before running without `--dry-run`.
- API config map changes (`packages/api/k8s/base/config-map.yaml`) reach the pod only
  when it restarts. Ship them with a new API image (this script) so the pod restarts.
- The version-bump commit is pushed straight to `main` from sparrow. After a deploy,
  `git pull` locally before branching.
- If the credential check fails, the user must run `docker login ghcr.io -u jcrawford2000`
  on sparrow themselves with a GitHub token that has `write:packages`. Never handle the
  token yourself.
- Run real deploys in the background; the build on the Pi takes several minutes.
