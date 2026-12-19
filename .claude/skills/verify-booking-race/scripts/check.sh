#!/usr/bin/env bash
# Model-check the booking race (model/BookingRace.tla) with TLC.
#
#   check.sh            run both configurations and compare with the recorded expectations
#   check.sh design     make-offer reads the listing without a lock (what design.md says today)
#   check.sh locked     make-offer reads the listing with SELECT ... FOR SHARE
#   check.sh mutants    run deliberate breaks; each must be caught (proves the check can fail)
#   OFFERS=3 check.sh   use three offers instead of two (slower)
#
# Exit 0 when every result matches its expectation, 1 otherwise, 2 on a tool error.
# Full TLC output (with counterexample traces): .verify/booking-race/<config>.out
set -euo pipefail

SKILL="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$(git -C "$SKILL" rev-parse --show-toplevel)"
OUT="$ROOT/.verify/booking-race"
BUILD="$OUT/build"
JAR="$SKILL/tools/tla2tools.jar"
JAR_URL="https://github.com/tlaplus/tlaplus/releases/download/v1.8.0/tla2tools.jar"
JAR_SHA="b6cd3c359d6b9f5ee8af6699fb8e0e87606cbbff644954fbe79fd8f4b68da6f7"
JAVA_IMAGE="eclipse-temurin@sha256:29a28010cbba870b62ada5c495c258393aef8476c9ba886059de4901024bbd6b"
OFFERS="${OFFERS:-2}"

# Expected result per configuration: "pass", or the name of the property that is violated.
# design: KNOWN FINDING F1 (see SKILL.md). Change it only when the code or design changes.
expect() {
  case "$1" in
    design) echo PendingOnlyWhileOpen ;;
    locked) echo pass ;;
    mutant-*) echo violated ;;   # any violation: the break was caught
  esac
}

die() { echo "check: $*" >&2; exit 2; }

prepare() {
  mkdir -p "$BUILD"
  if [[ ! -f "$JAR" ]] || [[ "$(shasum -a 256 "$JAR" | cut -d' ' -f1)" != "$JAR_SHA" ]]; then
    mkdir -p "$(dirname "$JAR")"
    curl -fsSL -o "$JAR" "$JAR_URL" || die "could not download $JAR_URL"
    [[ "$(shasum -a 256 "$JAR" | cut -d' ' -f1)" == "$JAR_SHA" ]] || die "tla2tools.jar checksum mismatch"
  fi
  docker info >/dev/null 2>&1 || die "docker is not running"
  cp "$SKILL/model/BookingRace.tla" "$BUILD/"
  (cd "$ROOT" && PYTHONPATH="$ROOT" uv run --frozen python "$SKILL/scripts/extract_from_code.py" "$BUILD/FromCode.tla") \
    | sed 's/^/from code: /'
}

# run <name> <MakeOfferLocksListing> <Mutant>  -> prints "pass" or the violated property
run() {
  local name="$1" lock="$2" mutant="$3"
  local offers
  offers="$(for i in $(seq 1 "$OFFERS"); do printf 'o%s\n' "$i"; done | paste -sd, -)"
  cat >"$BUILD/$name.cfg" <<EOF
CONSTANTS
  Offers = {${offers}}
  MakeOfferLocksListing = $lock
  Mutant = "$mutant"
SPECIFICATION Spec
INVARIANTS
  AtMostOneActiveBooking
  ListingMatchesBooking
  AcceptedIffBooking
  PendingOnlyWhileOpen
  NoUniqueViolation
PROPERTIES
  RejectedIsFinal
  ListingMovesAllowed
EOF
  # o1, o2, ... are undefined identifiers, so TLC reads them as model values.
  docker run --rm -v "$BUILD:/m" -v "$JAR:/tools/tla2tools.jar:ro" -w /m "$JAVA_IMAGE" \
    java -XX:+UseParallelGC -cp /tools/tla2tools.jar tlc2.TLC -workers auto -cleanup \
      -metadir "/tmp/tlc-$name" -config "$name.cfg" BookingRace.tla \
    >"$OUT/$name.out" 2>&1 || true
  local out="$OUT/$name.out"
  if grep -q "No error has been found" "$out"; then echo pass
  elif grep -qE "^Error: Invariant [A-Za-z]+ is violated" "$out"; then
    grep -oE "^Error: Invariant [A-Za-z]+" "$out" | head -1 | awk '{print $3}'
  elif grep -q "Action property" "$out" || grep -q "Temporal properties were violated" "$out"; then
    grep -oE "Action property [A-Za-z]+" "$out" | head -1 | awk '{print $3}' | grep . || echo temporal
  elif grep -q "Deadlock reached" "$out"; then echo deadlock
  else echo "error (see $out)"
  fi
}

report() {
  local name="$1" got="$2" want mark=ok
  want="$(expect "$1")"
  if [[ "$want" == violated ]]; then [[ "$got" != pass && "$got" != error* ]] || mark=UNEXPECTED
  else [[ "$got" == "$want" ]] || mark=UNEXPECTED
  fi
  local states
  states="$(grep -oE '[0-9,]+ distinct states found' "$OUT/$name.out" | tail -1 || true)"
  printf '%-30s got %-24s expected %-22s %s  %s\n' "$name" "$got" "$want" "$mark" "${states:+($states)}"
  [[ $mark == ok ]]
}

main() {
  local which="${1:-all}" failed=0
  mkdir -p "$OUT"
  prepare
  local configs=()
  case "$which" in
    all) configs=(design locked) ;;
    design|locked) configs=("$which") ;;
    mutants) configs=(mutant-no-reject-on-cancel mutant-accept-no-listing-lock) ;;
    *) sed -n '2,10p' "$0"; exit 2 ;;
  esac
  for c in "${configs[@]}"; do
    local got
    case "$c" in
      design) got="$(run design FALSE none)" ;;
      locked) got="$(run locked TRUE none)" ;;
      mutant-no-reject-on-cancel) got="$(run "$c" TRUE no_reject_on_cancel)" ;;
      mutant-accept-no-listing-lock) got="$(run "$c" TRUE accept_no_listing_lock)" ;;
    esac
    report "$c" "$got" || failed=1
  done
  echo "traces: $OUT/<config>.out"
  exit $failed
}

main "$@"
