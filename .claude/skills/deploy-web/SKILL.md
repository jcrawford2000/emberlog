---
name: deploy-web
description: Deploy emberlog-web to the home Raspberry Pi k8s cluster (ARM image built on sparrow, pushed to ghcr.io, rolled out by Argo CD). Use when asked to deploy, release or ship the web app, or bump the web version.
---

# Deploy emberlog-web

Run the deploy script from the repo root. It deploys whatever is on `origin/main`, so
the change must be merged first.

```bash
packages/web/scripts/deploy.sh --dry-run   # checks only, always run first
packages/web/scripts/deploy.sh             # patch bump, e.g. 0.2.1 -> 0.2.2
packages/web/scripts/deploy.sh 0.3.0       # explicit version
```

What it does, in order:
1. On `sparrow` (aarch64 build host, passwordless SSH), checks that
   `~/development/emberlog` is clean on `main`, then fast-forward pulls.
2. Refuses a tag that already exists on ghcr.io, and checks that sparrow's ghcr.io
   login can push before starting the long build.
3. Builds `ghcr.io/jcrawford2000/emberlog-web:<version>` natively on sparrow and pushes it.
4. Only then bumps `newTag` in `packages/web/k8s/overlays/home/kustomization.yaml`,
   commits `chore: bump web version to <version>` on sparrow and pushes to `main`.
5. Argo CD (app `emberlog-web`, auto-sync on `main`) applies it; the script waits with
   local `kubectl` until the deployment runs the new image and the rollout finishes.

Rules:
- Deploying is outward-facing: confirm with the user before running without `--dry-run`.
- The version-bump commit is pushed straight to `main` from sparrow. After a deploy,
  `git pull` locally before branching.
- If the credential check fails, the user must run `docker login ghcr.io -u jcrawford2000`
  on sparrow themselves with a GitHub token that has `write:packages`. Never handle the
  token yourself.
- Run long deploys in the background; the build on the Pi takes several minutes.
