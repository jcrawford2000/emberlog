#!/usr/bin/env bash
# Deploy an Emberlog component (web or api) to the home k8s (Raspberry Pi) cluster.
#
# Builds the ARM image natively on the build host (sparrow), pushes it to ghcr.io,
# then bumps the image tag in the component's home overlay and pushes to main.
# Argo CD (auto-sync on main) rolls it out; this script waits for the rollout.
#
# Order matters: the image is pushed BEFORE the tag bump lands on main, so Argo
# never points at an image that doesn't exist.
#
# Usage:
#   scripts/deploy.sh <web|api> [VERSION] [--dry-run]
#
#   web|api    which component to deploy
#   VERSION    new image tag, e.g. 0.2.2 (default: patch bump of the current tag on main)
#   --dry-run  run every check and print the plan; build, push and commit nothing
#
# Env overrides: BUILD_HOST (default sparrow), BUILD_DIR (default ~/development/emberlog)

set -euo pipefail

BUILD_HOST="${BUILD_HOST:-sparrow}"
BUILD_DIR="${BUILD_DIR:-~/development/emberlog}"
NAMESPACE="emberlog"
ROLLOUT_TIMEOUT="${ROLLOUT_TIMEOUT:-600s}"

COMPONENT=""
VERSION=""
DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    -h|--help) sed -n '2,19p' "$0"; exit 0 ;;
    web|api) COMPONENT="$arg" ;;
    *) VERSION="$arg" ;;
  esac
done

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
remote() { ssh -o BatchMode=yes "$BUILD_HOST" "set -euo pipefail; cd $BUILD_DIR; $*"; }

[ -n "$COMPONENT" ] || die "usage: scripts/deploy.sh <web|api> [VERSION] [--dry-run]"

# Each component: packages/<name> holds the Dockerfile, its home overlay sets the
# image tag, and the k8s Deployment / Argo app are both named emberlog-<name>.
CONTEXT="packages/$COMPONENT"
IMAGE="ghcr.io/jcrawford2000/emberlog-$COMPONENT"
OVERLAY="$CONTEXT/k8s/overlays/home/kustomization.yaml"
DEPLOYMENT="emberlog-$COMPONENT"

# --- 1. Build host checkout: clean, on main, up to date ------------------------
log "Updating $BUILD_HOST:$BUILD_DIR"
remote '
  [ "$(git branch --show-current)" = main ] || { echo "not on main" >&2; exit 1; }
  [ -z "$(git status --porcelain)" ] || { echo "working tree not clean:" >&2; git status --short >&2; exit 1; }
  git pull --ff-only --quiet
  echo "main @ $(git log --oneline -1)"
' || die "build host checkout is not usable (see above)"

CURRENT="$(remote "sed -n 's/^ *newTag: *\"\\{0,1\\}\\([^\"]*\\)\"\\{0,1\\} *\$/\\1/p' $OVERLAY")"
[ -n "$CURRENT" ] || die "could not read current newTag from $OVERLAY"

if [ -z "$VERSION" ]; then
  IFS=. read -r MAJ MIN PAT <<<"$CURRENT"
  VERSION="$MAJ.$MIN.$((PAT + 1))"
fi
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "version must look like X.Y.Z (got '$VERSION')"
[ "$VERSION" != "$CURRENT" ] || die "version $VERSION is already the deployed tag"

TAG="$IMAGE:$VERSION"
log "Deploying $COMPONENT $CURRENT -> $VERSION  ($TAG)"

# --- 2. Registry checks ------------------------------------------------------------
# The packages are public, so an anonymous lookup tells us whether the tag exists.
REPO_PATH="${IMAGE#ghcr.io/}"
ANON_TOKEN="$(curl -fsS "https://ghcr.io/token?scope=repository:$REPO_PATH:pull" | sed 's/.*"token":"\([^"]*\)".*/\1/')"
TAG_STATUS="$(curl -s -o /dev/null -w '%{http_code}' \
  -H "Authorization: Bearer $ANON_TOKEN" \
  -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.v2+json' \
  "https://ghcr.io/v2/$REPO_PATH/manifests/$VERSION")"
case "$TAG_STATUS" in
  404) ;;
  200) die "$TAG already exists on ghcr.io; pick a new version" ;;
  *) die "could not check whether $TAG exists (HTTP $TAG_STATUS)" ;;
esac

# Fail now, not after a long build, if the build host's ghcr login can't push.
# (The credential stays on the build host and is never printed.)
log "Checking $BUILD_HOST's ghcr.io push credentials"
PUSH_AUTH="$(remote "
  A=\$(python3 -c 'import json,os; print(json.load(open(os.path.expanduser(\"~/.docker/config.json\")))[\"auths\"][\"ghcr.io\"][\"auth\"])' 2>/dev/null || true)
  [ -n \"\$A\" ] || { echo missing; exit 0; }
  curl -s -o /dev/null -w '%{http_code}' -H \"Authorization: Basic \$A\" \
    'https://ghcr.io/token?scope=repository:$REPO_PATH:pull,push&service=ghcr.io'
")"
[ "$PUSH_AUTH" = 200 ] || die "$BUILD_HOST can't push to ghcr.io (token check: $PUSH_AUTH). On $BUILD_HOST run: docker login ghcr.io -u jcrawford2000  (password: a GitHub token with write:packages)"

if [ "$DRY_RUN" -eq 1 ]; then
  log "Dry run: would build + push $TAG on $BUILD_HOST, bump $OVERLAY to $VERSION, push to main, wait for rollout"
  kubectl -n "$NAMESPACE" get deploy "$DEPLOYMENT" \
    -o jsonpath='{"currently running: "}{.spec.template.spec.containers[0].image}{"\n"}'
  exit 0
fi

# --- 3. Build and push the ARM image ---------------------------------------------
log "Building $TAG on $BUILD_HOST (native arm64)"
remote "cd $CONTEXT && docker build --network host --no-cache -t $TAG ."
log "Pushing $TAG"
remote "docker push $TAG"

# --- 4. Bump the overlay tag and push to main (Argo picks this up) ----------------
log "Bumping $OVERLAY to $VERSION"
remote "
  sed -i 's/^\\( *newTag: *\\).*\$/\\1\"$VERSION\"/' $OVERLAY
  git add $OVERLAY
  git commit --quiet -m 'chore: bump $COMPONENT version to $VERSION'
  git push --quiet
  echo \"pushed \$(git log --oneline -1)\"
"

# --- 5. Wait for Argo CD to roll it out -------------------------------------------
log "Waiting for Argo CD to roll out $TAG"
deadline=$((SECONDS + 300))
until [ "$(kubectl -n "$NAMESPACE" get deploy "$DEPLOYMENT" -o jsonpath='{.spec.template.spec.containers[0].image}')" = "$TAG" ]; do
  [ "$SECONDS" -lt "$deadline" ] || die "Argo hasn't applied $TAG after 5 min; check the $DEPLOYMENT app in Argo CD"
  sleep 10
done
kubectl -n "$NAMESPACE" rollout status "deploy/$DEPLOYMENT" --timeout="$ROLLOUT_TIMEOUT"
log "Deployed $TAG"
