#!/usr/bin/env bash
# Three-container smoke test for the combined Harbor image.
# Checks health, login, push and pull, a multi-gigabyte push, a proxy-cache
# pull, a Trivy scan, garbage collection, recovery when Harbor starts before
# its databases, and that data and keys survive recreating the containers.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
TEST_DIR=$(cd "$(dirname "$0")" && pwd)
COMPOSE_FILE="$TEST_DIR/compose.yaml"
HOSTNAME_HARBOR=${HARBOR_HOSTNAME:-harbor.smoke.test}
HOST_PORT=${HARBOR_HOST_PORT:-8080}
REGISTRY="${HOSTNAME_HARBOR}:${HOST_PORT}"
BASE_URL="http://${REGISTRY}"
IMAGE_LOCAL=${HARBOR_IMAGE:-harbor-smoke:local}
ALPINE_IMAGE=${SMOKE_ALPINE_IMAGE:-alpine:3.21}
LARGE_BYTES=${SMOKE_LARGE_BYTES:-2147483648}
WORKDIR=${SMOKE_WORKDIR:-$(mktemp -d /tmp/harbor-smoke.XXXXXX)}
KEEP_STACK=${SMOKE_KEEP_STACK:-1}

if [[ $(id -u) -eq 0 ]]; then
  DOCKER=(docker)
else
  DOCKER=(sudo -E docker)
fi

log() { printf '%s\n' "$*"; }
fail() { printf 'SMOKE FAIL: %s\n' "$*" >&2; exit 1; }
pass() { printf 'PASS: %s\n' "$*"; }

need() {
  command -v "$1" >/dev/null 2>&1 || fail "missing required command: $1"
}

compose() {
  "${DOCKER[@]}" compose -f "$COMPOSE_FILE" --project-directory "$TEST_DIR" "$@"
}

harbor_curl() {
  local body status
  body=$(mktemp)
  status=$(curl -sS -o "$body" -w '%{response_code}' -u "admin:${HARBOR_ADMIN_PASSWORD}" "$@")
  if [[ $status -lt 200 || $status -ge 300 ]]; then
    printf 'Harbor API HTTP %s\n' "$status" >&2
    cat "$body" >&2
    printf '\n' >&2
    rm -f "$body"
    return 1
  fi
  cat "$body"
  rm -f "$body"
}

wait_http() {
  local url=$1
  local timeout=${2:-300}
  local start now
  start=$(date +%s)
  while true; do
    if curl --fail -sS "$url" >/dev/null 2>&1; then
      return 0
    fi
    now=$(date +%s)
    if (( now - start >= timeout )); then
      return 1
    fi
    sleep 2
  done
}

wait_healthy() {
  local timeout=${1:-360}
  local start now body
  start=$(date +%s)
  while true; do
    body=$(curl -sS "$BASE_URL/api/v2.0/health" || true)
    if printf '%s' "$body" | jq -e '.status == "healthy"' >/dev/null 2>&1; then
      printf '%s\n' "$body"
      return 0
    fi
    now=$(date +%s)
    if (( now - start >= timeout )); then
      printf '%s\n' "$body" >&2
      compose logs --no-color --tail=200 harbor || true
      return 1
    fi
    sleep 3
  done
}

ensure_hosts() {
  if ! grep -Eq "[[:space:]]${HOSTNAME_HARBOR}([[:space:]]|$)" /etc/hosts; then
    if [[ $(id -u) -eq 0 ]]; then
      printf '127.0.0.1 %s\n' "$HOSTNAME_HARBOR" >> /etc/hosts
    else
      printf '127.0.0.1 %s\n' "$HOSTNAME_HARBOR" | sudo tee -a /etc/hosts >/dev/null
    fi
  fi
}

ensure_insecure_registry() {
  local daemon_json=/etc/docker/daemon.json
  local current='{}'
  if [[ $(id -u) -eq 0 ]]; then
    mkdir -p /etc/docker
  else
    sudo mkdir -p /etc/docker
  fi
  if [[ -f $daemon_json ]]; then
    if [[ $(id -u) -eq 0 ]]; then
      current=$(cat "$daemon_json")
    else
      current=$(sudo cat "$daemon_json")
    fi
  fi
  if printf '%s' "$current" | jq -e --arg r "$REGISTRY" '.["insecure-registries"] // [] | index($r)' >/dev/null; then
    return 0
  fi
  if [[ $(id -u) -eq 0 ]]; then
    printf '%s' "$current" | jq --arg r "$REGISTRY" '
      .["insecure-registries"] = ((.["insecure-registries"] // []) + [$r] | unique)
    ' | tee "$daemon_json" >/dev/null
  else
    printf '%s' "$current" | jq --arg r "$REGISTRY" '
      .["insecure-registries"] = ((.["insecure-registries"] // []) + [$r] | unique)
    ' | sudo tee "$daemon_json" >/dev/null
  fi
  if command -v systemctl >/dev/null 2>&1 && systemctl is-system-running >/dev/null 2>&1; then
    if [[ $(id -u) -eq 0 ]]; then
      systemctl restart docker
    else
      sudo systemctl restart docker
    fi
  else
    if [[ $(id -u) -eq 0 ]]; then
      pkill -x dockerd || true
      sleep 1
      dockerd >/tmp/dockerd-smoke.log 2>&1 &
    else
      sudo pkill -x dockerd || true
      sleep 1
      sudo sh -c 'dockerd >/tmp/dockerd-smoke.log 2>&1 &'
    fi
  fi
  local _
  for _ in $(seq 1 30); do
    if "${DOCKER[@]}" info >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  fail "docker daemon did not come back after enabling the insecure registry"
}

json_get() {
  local url=$1
  harbor_curl "$url"
}

artifact_digest() {
  local repo=$1
  local ref=$2
  json_get "$BASE_URL/api/v2.0/projects/library/repositories/${repo}/artifacts/${ref}" | jq -r '.digest'
}

wait_scan() {
  local repo=$1
  local ref=$2
  local timeout=${3:-900}
  local start now overview status
  start=$(date +%s)
  while true; do
    overview=$(json_get "$BASE_URL/api/v2.0/projects/library/repositories/${repo}/artifacts/${ref}?with_scan_overview=true" \
      | jq -c '.scan_overview // {}')
    status=$(printf '%s' "$overview" | jq -r 'to_entries[0].value.scan_status // empty')
    case "$status" in
      Success)
        printf '%s\n' "$overview"
        return 0
        ;;
      Error|Stopped)
        printf '%s\n' "$overview" >&2
        return 1
        ;;
    esac
    now=$(date +%s)
    if (( now - start >= timeout )); then
      printf '%s\n' "$overview" >&2
      return 1
    fi
    sleep 5
  done
}

wait_gc() {
  local gc_id=$1
  local timeout=${2:-300}
  local start now status
  start=$(date +%s)
  while true; do
    status=$(json_get "$BASE_URL/api/v2.0/system/gc/${gc_id}" | jq -r '.job_status // .status // empty')
    case "$status" in
      Success|Finished)
        return 0
        ;;
      Error|Stopped)
        json_get "$BASE_URL/api/v2.0/system/gc/${gc_id}" >&2 || true
        return 1
        ;;
    esac
    now=$(date +%s)
    if (( now - start >= timeout )); then
      json_get "$BASE_URL/api/v2.0/system/gc/${gc_id}" >&2 || true
      return 1
    fi
    sleep 3
  done
}

hash_keys() {
  "${DOCKER[@]}" run --rm -v harbor-smoke-harbor:/data:ro alpine:3.21 \
    sh -c 'sha256sum /data/secret/keys/secretkey /data/secret/core/private_key.pem /data/secret/registry/root.crt'
}

cleanup() {
  local rc=$?
  if [[ $KEEP_STACK != 1 ]]; then
    compose down --remove-orphans >/dev/null 2>&1 || true
  fi
  if [[ ${SMOKE_KEEP_WORKDIR:-0} != 1 ]]; then
    rm -rf "$WORKDIR"
  fi
  return "$rc"
}

need curl
need jq
need python3
need openssl
need sha256sum
"${DOCKER[@]}" info >/dev/null

mkdir -p "$WORKDIR"
trap cleanup EXIT

export HARBOR_HOSTNAME="$HOSTNAME_HARBOR"
export HARBOR_EXTERNAL_URL="$BASE_URL"
export HARBOR_IMAGE="$IMAGE_LOCAL"
export HARBOR_ADMIN_PASSWORD=${HARBOR_ADMIN_PASSWORD:-SmokeAdmin1}
export HARBOR_DB_PASSWORD=${HARBOR_DB_PASSWORD:-SmokeDbPass1}
export HARBOR_REDIS_PASSWORD=${HARBOR_REDIS_PASSWORD:-SmokeRedis1}

log "workdir $WORKDIR"
log "registry $REGISTRY"

ensure_hosts
ensure_insecure_registry

if ! "${DOCKER[@]}" image inspect "$IMAGE_LOCAL" >/dev/null 2>&1 || [[ ${SMOKE_REBUILD:-0} == 1 ]]; then
  log "building $IMAGE_LOCAL"
  "${DOCKER[@]}" buildx build --load --platform "linux/$(uname -m | sed 's/x86_64/amd64/;s/aarch64/arm64/')" \
    -t "$IMAGE_LOCAL" "$ROOT/images/harbor"
fi

"${DOCKER[@]}" pull "$ALPINE_IMAGE" >/dev/null

log "starting PostgreSQL and Valkey"
compose up -d postgres valkey
compose up -d --wait postgres valkey || compose up -d postgres valkey

log "starting Harbor"
compose up -d harbor
wait_http "$BASE_URL/api/v2.0/ping" 360 || fail "Harbor ping did not become ready"
health_json=$(wait_healthy 360) || fail "Harbor health check failed"
printf '%s\n' "$health_json" | jq -e '.status == "healthy"' >/dev/null
printf '%s\n' "$health_json" | jq -e '[.components[].status] | all(. == "healthy")' >/dev/null
pass "health"

login_json=$(harbor_curl "$BASE_URL/api/v2.0/users/current")
printf '%s\n' "$login_json" | jq -e '.username == "admin"' >/dev/null || fail "admin login failed"
printf '%s\n' "$HARBOR_ADMIN_PASSWORD" | "${DOCKER[@]}" login "$REGISTRY" -u admin --password-stdin >/dev/null
pass "login"

"${DOCKER[@]}" tag "$ALPINE_IMAGE" "$REGISTRY/library/smoke:alpine"
"${DOCKER[@]}" push "$REGISTRY/library/smoke:alpine"
pushed_digest=$(artifact_digest smoke alpine)
[[ $pushed_digest == sha256:* ]] || fail "pushed artifact digest missing"
"${DOCKER[@]}" rmi "$REGISTRY/library/smoke:alpine" >/dev/null
"${DOCKER[@]}" pull "$REGISTRY/library/smoke:alpine"
pulled_digest=$(artifact_digest smoke alpine)
[[ $pulled_digest == "$pushed_digest" ]] || fail "pulled digest $pulled_digest != pushed $pushed_digest"
pass "push and pull"

log "building multi-gigabyte image (${LARGE_BYTES} bytes)"
mkdir -p "$WORKDIR/large"
dd if=/dev/urandom of="$WORKDIR/large/blob" bs=1M count=$((LARGE_BYTES / 1048576)) status=none
cat > "$WORKDIR/large/Dockerfile" <<'EOF'
FROM scratch
COPY blob /blob
EOF
"${DOCKER[@]}" build -t "$REGISTRY/library/smoke:large" "$WORKDIR/large"
"${DOCKER[@]}" push "$REGISTRY/library/smoke:large"
large_size=$(json_get "$BASE_URL/api/v2.0/projects/library/repositories/smoke/artifacts/large" | jq -r '.size')
python3 - "$large_size" "$LARGE_BYTES" <<'PY'
import sys
size = int(sys.argv[1])
need = int(sys.argv[2])
if size < need:
    raise SystemExit(f"large artifact size {size} is below {need}")
print(f"large artifact size {size}")
PY
"${DOCKER[@]}" rmi "$REGISTRY/library/smoke:large" >/dev/null
"${DOCKER[@]}" pull "$REGISTRY/library/smoke:large"
pass "multi-gigabyte push"

log "creating Docker Hub proxy cache"
if ! json_get "$BASE_URL/api/v2.0/registries?name=dockerhub" | jq -e '.[0].id' >/dev/null; then
  harbor_curl -H 'Content-Type: application/json' \
    -d '{"name":"dockerhub","type":"docker-hub","url":"https://hub.docker.com"}' \
    "$BASE_URL/api/v2.0/registries" >/dev/null
fi
registry_id=$(json_get "$BASE_URL/api/v2.0/registries?name=dockerhub" | jq -r '.[0].id')
[[ $registry_id =~ ^[0-9]+$ ]] || fail "proxy registry id missing"
if ! json_get "$BASE_URL/api/v2.0/projects?name=dockerhub" | jq -e '.[0].project_id' >/dev/null; then
  harbor_curl -H 'Content-Type: application/json' \
    -d "{\"project_name\":\"dockerhub\",\"registry_id\":${registry_id},\"metadata\":{\"public\":\"true\"}}" \
    "$BASE_URL/api/v2.0/projects" >/dev/null
fi
"${DOCKER[@]}" pull "$REGISTRY/dockerhub/library/alpine:3.20"
proxy_digest=$("${DOCKER[@]}" image inspect "$REGISTRY/dockerhub/library/alpine:3.20" --format '{{index .RepoDigests 0}}')
[[ $proxy_digest == *sha256:* ]] || fail "proxy-cache pull did not record a digest"
# Harbor records the cached repository asynchronously after the registry write.
cached=""
for _ in $(seq 1 30); do
  cached=$(json_get "$BASE_URL/api/v2.0/projects/dockerhub/repositories" | jq -r '.[] | select(.name == "dockerhub/library/alpine") | .name')
  [[ $cached == "dockerhub/library/alpine" ]] && break
  sleep 2
done
[[ $cached == "dockerhub/library/alpine" ]] || fail "proxy-cache repository missing after pull"
pass "proxy-cache pull"

log "scanning alpine artifact with Trivy"
harbor_curl -X POST "$BASE_URL/api/v2.0/projects/library/repositories/smoke/artifacts/alpine/scan" >/dev/null
scan_json=$(wait_scan smoke alpine 900) || fail "Trivy scan did not succeed"
printf '%s\n' "$scan_json"
pass "Trivy scan"

log "running garbage collection"
mkdir -p "$WORKDIR/gc"
printf 'gc-%s\n' "$RANDOM" > "$WORKDIR/gc/blob"
cat > "$WORKDIR/gc/Dockerfile" <<'EOF'
FROM scratch
COPY blob /blob
EOF
"${DOCKER[@]}" build -t "$REGISTRY/library/smoke:gc" "$WORKDIR/gc"
"${DOCKER[@]}" push "$REGISTRY/library/smoke:gc"
harbor_curl -X DELETE "$BASE_URL/api/v2.0/projects/library/repositories/smoke/artifacts/gc" >/dev/null
harbor_curl -H 'Content-Type: application/json' \
  -d '{"schedule":{"type":"Manual"},"parameters":{"delete_untagged":true,"workers":1}}' \
  "$BASE_URL/api/v2.0/system/gc/schedule" >/dev/null
sleep 2
gc_id=$(json_get "$BASE_URL/api/v2.0/system/gc?page=1&page_size=1" | jq -r '.[0].id')
[[ $gc_id =~ ^[0-9]+$ ]] || fail "garbage collection job id missing"
wait_gc "$gc_id" 300 || fail "garbage collection did not succeed"
pass "garbage collection"

keys_before=$(hash_keys)
[[ -n $keys_before ]] || fail "could not hash Harbor keys"

log "recreating containers while keeping volumes"
compose down --remove-orphans
compose up -d postgres valkey
compose up -d --wait postgres valkey || compose up -d postgres valkey
compose up -d harbor
wait_http "$BASE_URL/api/v2.0/ping" 360 || fail "Harbor did not recover after recreate"
wait_healthy 360 >/dev/null || fail "Harbor health failed after recreate"
keys_after=$(hash_keys)
[[ $keys_after == "$keys_before" ]] || fail "Harbor keys changed after recreate"
printf '%s\n' "$HARBOR_ADMIN_PASSWORD" | "${DOCKER[@]}" login "$REGISTRY" -u admin --password-stdin >/dev/null
"${DOCKER[@]}" rmi "$REGISTRY/library/smoke:alpine" >/dev/null || true
"${DOCKER[@]}" pull "$REGISTRY/library/smoke:alpine"
survive_digest=$(artifact_digest smoke alpine)
[[ $survive_digest == "$pushed_digest" ]] || fail "artifact digest changed after recreate"
pass "data and keys survive recreate"

log "starting Harbor before PostgreSQL and Valkey"
compose down --remove-orphans
compose up -d --no-deps harbor
sleep 8
if curl --fail -sS "$BASE_URL/api/v2.0/health" >/dev/null 2>&1; then
  fail "Harbor became healthy before its databases were started"
fi
compose up -d postgres valkey
wait_http "$BASE_URL/api/v2.0/ping" 360 || fail "Harbor did not recover after databases started"
wait_healthy 360 >/dev/null || fail "Harbor health failed after delayed databases"
printf '%s\n' "$HARBOR_ADMIN_PASSWORD" | "${DOCKER[@]}" login "$REGISTRY" -u admin --password-stdin >/dev/null
"${DOCKER[@]}" pull "$REGISTRY/library/smoke:alpine"
pass "recovery when Harbor starts before databases"

log "SMOKE PASS"
