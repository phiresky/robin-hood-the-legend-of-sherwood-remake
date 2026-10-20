#!/bin/bash
set -eu
packet=$(dirname "$(realpath "$0")")
root=$(pwd)
port=${1:-5194}
cd "$root/level-editor/app"
AUDIT_PORT=$port setsid npx vite --config "$root/level-editor/refinement/browser/vite.audit.config.mts" > "$packet/devserver-v2.log" 2>&1 &
group=$!
trap 'kill -TERM -- -$group 2>/dev/null || true; wait $group 2>/dev/null || true' EXIT
ready=
for _ in $(seq 1 120); do
 if curl -s -o /dev/null "http://127.0.0.1:$port/"; then ready=1; break; fi
 sleep 1
done
[ -n "$ready" ] || { echo 'Editor server failed; inspect devserver-v2.log' >&2; exit 1; }
node "$packet/verify_publication.mjs" "$packet/config.json" "http://127.0.0.1:$port"
