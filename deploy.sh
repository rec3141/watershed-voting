#!/usr/bin/env bash
# Deploy site/ to https://northinglab.com/watershed-voting/ (DreamHost shared, static only).
#
# Usage: ./deploy.sh             # publish
#        ./deploy.sh --dry-run   # show what would change, touch nothing
#
# Overlays files and never deletes on the server. To remove a stale file, delete it
# there by hand: an rsync --delete against a docroot is how other sites lost data.
#
# PMTiles files are large and change rarely, so compare by size+mtime (rsync's default)
# rather than -c checksums, which would re-read every gigabyte on every deploy.
# --chmod forces web-sane modes: a 700 dir from a private checkout = instant 403.
set -euo pipefail
cd "$(dirname "$0")"

REMOTE_HOST="${REMOTE_HOST:-dreamhost}"
REMOTE_DIR="${REMOTE_DIR:-northinglab.com/watershed-voting}"
SITE_URL="${SITE_URL:-https://northinglab.com/watershed-voting/}"

DRY=()
[ "${1:-}" = "--dry-run" ] && DRY=(--dry-run)

[ -f site/index.html ] || { echo "site/index.html missing — nothing to deploy" >&2; exit 1; }

# Stamp the build so a stale cached page is easy to spot (index.html carries __BUILD__).
BUILD="$(git rev-parse --short HEAD 2>/dev/null || echo dev)-$(date +%s)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
rsync -a --exclude 'proto/' site/ "$STAGE"/
LC_ALL=C sed -i '' "s/__BUILD__/$BUILD/g" "$STAGE/index.html" 2>/dev/null || true

echo "==> $SITE_URL  (build $BUILD)"
ssh "$REMOTE_HOST" "mkdir -p ~/'$REMOTE_DIR'"
rsync -rlvz --chmod=D755,F644 "${DRY[@]}" "$STAGE"/ "$REMOTE_HOST:$REMOTE_DIR/"

if [ ${#DRY[@]} -eq 0 ]; then
  printf "    verify  %s  %s\n" "$(curl -s -o /dev/null -w '%{http_code}' -L "$SITE_URL")" "$SITE_URL"
fi
