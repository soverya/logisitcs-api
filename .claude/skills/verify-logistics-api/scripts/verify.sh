#!/usr/bin/env bash
# Drive a disposable Logistics API instance for verification.
#
#   verify.sh up                         start Postgres + API for a new run, print its RUN_ID
#   verify.sh doctor                     read-only: is this run's instance worth driving?
#   verify.sh http <step> <METHOD> <PATH> [--token T] [--data JSON]
#                                        call the API, save request + response as evidence
#   verify.sh sql <step> "<SELECT ...>"  read-only second view of stored state, saved as evidence
#   verify.sh token <step> <email> <password>
#                                        sign in, save the exchange, print only the access token
#   verify.sh down                       stop this run's API and database, keep the evidence
#   verify.sh list                       show runs and whether each is still up
#
# Every command except `up` and `list` acts on $VERIFY_RUN, or on the newest run if unset.
# State lives in .verify/runs/<RUN_ID>/, evidence in .verify/evidence/<RUN_ID>/.
set -euo pipefail

ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
VERIFY_DIR="$ROOT/.verify"
RUNS="$VERIFY_DIR/runs"
EVIDENCE_ROOT="$VERIFY_DIR/evidence"
PG_IMAGE="postgres:17"
LABEL="logistics-verify"

die() { echo "verify: $*" >&2; exit 1; }

current_run() {
  local id="${VERIFY_RUN:-}"
  if [[ -z "$id" ]]; then
    id="$(ls -1t "$RUNS" 2>/dev/null | head -1 || true)"
    [[ -n "$id" ]] || die "no runs; start one with: verify.sh up"
  fi
  [[ -f "$RUNS/$id/state" ]] || die "unknown run $id (see: verify.sh list)"
  echo "$id"
}

load() {
  RUN_ID="$(current_run)"
  # shellcheck disable=SC1090
  source "$RUNS/$RUN_ID/state"
}

free_port() {
  python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()'
}

psql_in() {
  docker exec -i "$DB_CONTAINER" psql -h 127.0.0.1 -U logistics -d logistics -v ON_ERROR_STOP=1 "$@"
}

cmd_up() {
  command -v docker >/dev/null || die "docker not found"
  command -v uv >/dev/null || die "uv not found"
  docker info >/dev/null 2>&1 || die "docker daemon not running"

  RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  local state_dir="$RUNS/$RUN_ID" evidence="$EVIDENCE_ROOT/$RUN_ID"
  mkdir -p "$state_dir" "$evidence"

  DB_CONTAINER="$LABEL-$RUN_ID"
  # Empty, throwaway data dir (tmpfs); host port picked by Docker, bound to loopback only.
  docker run -d --name "$DB_CONTAINER" --label "$LABEL=$RUN_ID" \
    -e POSTGRES_USER=logistics -e POSTGRES_PASSWORD=logistics -e POSTGRES_DB=logistics \
    --tmpfs /var/lib/postgresql/data -p 127.0.0.1::5432 "$PG_IMAGE" >/dev/null
  DB_PORT="$(docker port "$DB_CONTAINER" 5432/tcp | head -1 | sed 's/.*://')"

  # pg_isready passes while init scripts still run on the socket-only temp server.
  # A TCP query to the real database only succeeds once init has finished.
  local i
  for i in $(seq 1 60); do
    if docker exec "$DB_CONTAINER" psql -h 127.0.0.1 -U logistics -d logistics -tAc 'select 1' \
      >/dev/null 2>&1; then break; fi
    sleep 1
  done
  [[ $i -lt 60 ]] || die "database did not become ready; logs: docker logs $DB_CONTAINER"

  DATABASE_URL="postgresql+asyncpg://logistics:logistics@127.0.0.1:$DB_PORT/logistics"
  JWT_SECRET="verify-secret-verify-secret-verify-0000"
  (cd "$ROOT" && uv sync --frozen && DATABASE_URL="$DATABASE_URL" JWT_SECRET="$JWT_SECRET" \
    uv run --frozen alembic upgrade head) >"$evidence/00-migrate.log" 2>&1 \
    || die "migrations failed; see $evidence/00-migrate.log"

  API_PORT="$(free_port)"
  API_URL="http://127.0.0.1:$API_PORT"
  GIT_REV="$(git -C "$ROOT" rev-parse --short HEAD)$(git -C "$ROOT" diff --quiet HEAD -- app migrations || echo '+dirty')"
  # Start uvicorn from the synced venv directly (no uv wrapper), so $! is the listener itself.
  cd "$ROOT"
  DATABASE_URL="$DATABASE_URL" JWT_SECRET="$JWT_SECRET" \
    nohup "$ROOT/.venv/bin/uvicorn" --factory app.main:create_app \
      --host 127.0.0.1 --port "$API_PORT" >"$state_dir/api.log" 2>&1 &
  API_PID=$!

  cat >"$state_dir/state" <<EOF
RUN_ID=$RUN_ID
DB_CONTAINER=$DB_CONTAINER
DB_PORT=$DB_PORT
DATABASE_URL=$DATABASE_URL
API_PORT=$API_PORT
API_URL=$API_URL
API_PID=$API_PID
GIT_REV=$GIT_REV
EVIDENCE=$evidence
EOF

  for i in $(seq 1 60); do
    if curl -fsS "$API_URL/health" 2>/dev/null | grep -q '"ok"'; then break; fi
    kill -0 "$API_PID" 2>/dev/null || die "API exited; see $state_dir/api.log"
    sleep 1
  done
  [[ $i -lt 60 ]] || die "API did not answer /health; see $state_dir/api.log"

  echo "RUN_ID=$RUN_ID"
  echo "API_URL=$API_URL"
  echo "EVIDENCE=$evidence"
  echo "export VERIFY_RUN=$RUN_ID"
}

our_listener() {
  [[ "$(lsof -nP -iTCP:"$API_PORT" -sTCP:LISTEN -t 2>/dev/null | head -1)" == "$API_PID" ]]
}

cmd_doctor() {
  load
  local ok=1
  check() { if eval "$2"; then echo "ok   $1"; else echo "FAIL $1"; ok=0; fi; }
  echo "run $RUN_ID  api $API_URL  db 127.0.0.1:$DB_PORT  built from $GIT_REV"
  check "api process $API_PID alive" 'kill -0 "$API_PID" 2>/dev/null'
  check "port $API_PORT owned by this run" 'our_listener'
  check "GET /health is ok" 'curl -fsS "$API_URL/health" | grep -q "\"ok\""'
  check "openapi title is Logistics API" \
    'curl -fsS "$API_URL/openapi.json" | jq -e ".info.title == \"Logistics API\"" >/dev/null'
  check "db container running" \
    '[[ "$(docker inspect -f "{{.State.Running}}" "$DB_CONTAINER" 2>/dev/null)" == true ]]'
  local head current
  head="$(cd "$ROOT" && DATABASE_URL="$DATABASE_URL" JWT_SECRET=x \
    uv run --frozen alembic heads 2>/dev/null | awk '{print $1}' | head -1)"
  current="$(psql_in -tAc 'select version_num from alembic_version' 2>/dev/null || true)"
  check "db at migration head ($head)" '[[ -n "$head" && "$current" == "$head" ]]'
  local now
  now="$(git -C "$ROOT" rev-parse --short HEAD)$(git -C "$ROOT" diff --quiet HEAD -- app migrations || echo '+dirty')"
  if [[ "$now" != "$GIT_REV" ]]; then
    echo "warn code changed since launch ($GIT_REV -> $now); the API runs without reload: down + up"
  fi
  [[ $ok == 1 ]] || exit 1
}

cmd_http() {
  load
  [[ $# -ge 3 ]] || die "usage: verify.sh http <step> <METHOD> <PATH> [--token T] [--data JSON]"
  local step="$1" method="$2" path="$3"; shift 3
  local token="" data=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --token) token="$2"; shift 2 ;;
      --data) data="$2"; shift 2 ;;
      *) die "unknown option $1" ;;
    esac
  done
  local out="$EVIDENCE/$step.http.txt" body status
  local args=(-sS -X "$method" -w '\n%{http_code}' -H 'Accept: application/json')
  [[ -n "$token" ]] && args+=(-H "Authorization: Bearer $token")
  [[ -n "$data" ]] && args+=(-H 'Content-Type: application/json' --data "$data")
  local raw
  raw="$(curl "${args[@]}" "$API_URL$path")"
  status="${raw##*$'\n'}"
  body="${raw%$'\n'*}"
  {
    echo "# step: $step   run: $RUN_ID   at: $(date -u +%FT%TZ)"
    echo "> $method $path"
    [[ -n "$token" ]] && echo "> Authorization: Bearer <token>"
    [[ -n "$data" ]] && echo "> $data"
    echo "< $status"
    echo "$body" | jq . 2>/dev/null || echo "$body"
  } >"$out"
  echo "HTTP $status  ($out)" >&2
  echo "$body"
}

cmd_sql() {
  load
  [[ $# -eq 2 ]] || die "usage: verify.sh sql <step> \"<SELECT ...>\""
  local step="$1" query="$2" out="$EVIDENCE/$1.sql.txt"
  [[ "$(echo "$query" | tr '[:upper:]' '[:lower:]')" =~ ^[[:space:]]*(select|with) ]] \
    || die "sql is read-only: start the query with SELECT or WITH"
  {
    echo "# step: $step   run: $RUN_ID   at: $(date -u +%FT%TZ)"
    echo "> $query"
    psql_in -c "begin read only; $query; rollback;" 2>&1
  } | tee "$out"
}

cmd_token() {
  [[ $# -eq 3 ]] || die "usage: verify.sh token <step> <email> <password>"
  local body
  body="$(cmd_http "$1" POST /api/v1/auth/token \
    --data "$(jq -nc --arg e "$2" --arg p "$3" '{email:$e,password:$p}')")"
  echo "$body" | jq -er .access_token || die "sign-in failed: $body"
}

cmd_down() {
  load
  # Kill only the PID this run started, and only while it is still our uvicorn.
  if ps -o command= -p "$API_PID" 2>/dev/null | grep -q "uvicorn.*--port $API_PORT"; then
    kill -TERM "$API_PID" 2>/dev/null || true
    for _ in 1 2 3 4 5; do kill -0 "$API_PID" 2>/dev/null || break; sleep 1; done
    kill -KILL "$API_PID" 2>/dev/null || true
  fi
  cp "$RUNS/$RUN_ID/api.log" "$EVIDENCE/api.log" 2>/dev/null || true
  docker rm -f "$DB_CONTAINER" >/dev/null 2>&1 || true
  rm -rf "${RUNS:?}/$RUN_ID"
  echo "stopped run $RUN_ID; evidence kept in $EVIDENCE"
}

cmd_list() {
  local id
  for id in $(ls -1t "$RUNS" 2>/dev/null); do
    (VERIFY_RUN="$id"; load
     if kill -0 "$API_PID" 2>/dev/null; then echo "$id  up    $API_URL"; else echo "$id  down  (run: VERIFY_RUN=$id verify.sh down)"; fi)
  done
}

case "${1:-}" in
  up) shift; cmd_up "$@" ;;
  doctor) shift; cmd_doctor "$@" ;;
  http) shift; cmd_http "$@" ;;
  sql) shift; cmd_sql "$@" ;;
  token) shift; cmd_token "$@" ;;
  down) shift; cmd_down "$@" ;;
  list) shift; cmd_list "$@" ;;
  *) sed -n '2,16p' "$0"; exit 2 ;;
esac
