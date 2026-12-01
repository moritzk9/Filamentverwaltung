#!/usr/bin/env bash
set -euo pipefail
umask 077

image=${1:?App-Image mit Tag angeben}
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
workspace=$(mktemp -d)
project=filament-release-test-$$
cat > "$workspace/image.yaml" <<EOF
services:
  app: &test-image
    image: "$image"
    pull_policy: never
  init: *test-image
EOF
compose=(docker compose -p "$project" --env-file "$workspace/.env" -f "$root/compose.yaml" -f "$workspace/image.yaml")
port=${RELEASE_TEST_PORT:-18080}
export APP_CONTAINER_PORT=${RELEASE_TEST_CONTAINER_PORT:-18000}
base="http://127.0.0.1:$port"
password="$workspace/new-password"
export TEST_TEAM_USERNAME=3duser

cleanup() {
  if [[ -f "$workspace/.env" ]]; then
    "${compose[@]}" down --volumes
  fi
  rm -r -- "$workspace"
}
trap cleanup EXIT

python3 "$root/tests/first_login.py" configure "$workspace" "$port"
if ! "${compose[@]}" up -d --no-build --wait --wait-timeout 240; then
  "${compose[@]}" logs --tail=80 db init app
  exit 1
fi

python3 "$root/tests/first_login.py" first-login "$workspace" "$port"
python3 "$root/tests/employee_profiles.py" "$base" "$password"
python3 "$root/tests/variant_changes.py" "$base" "$password"
python3 "$root/tests/inventory_search.py" "$base" "$password"
python3 "$root/tests/http_smoke.py" "$base" "$password" "$workspace/state"
python3 "$root/tests/inventory_extensions.py" "$base" "$password"
python3 "$root/tests/release_persistence.py" seed "$base" "$password" "$workspace/persistence"
"${compose[@]}" up -d --no-build --no-deps --pull never --force-recreate --wait app
python3 "$root/tests/first_login.py" after-restart "$workspace" "$port"
python3 "$root/tests/release_persistence.py" check "$base" "$password" "$workspace/persistence"
