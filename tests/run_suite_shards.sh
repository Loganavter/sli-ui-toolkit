#!/usr/bin/env bash
# Run the toolkit suite in parallel shards and report one verdict.
#
# Why: a full run is ~3 min serial and the toolkit's tests are independent files (each builds its own widgets over the
# same offscreen platform), so N processes over disjoint file lists is the same work in parallel. Measured 2026-12-02 on
# a 6-core host: 2856 tests, 44 s wall with 4 shards.
#
# One caveat that cost an investigation: a SINGLE failure in one shard may be a timing-sensitive test under load, not a
# regression. `tests/test_scroll_edge_fade.py::test_the_fade_follows_the_scroll_position` failed once in a 4-shard run
# and passed alone, with any prefix of its shard, with the files after it, and on a re-run of the same layout. Re-run a
# lone failure by itself before treating it as a regression, and record both runs (`test-journal.sh import`).
#
# Usage:
#   tests/run_suite_shards.sh [shards] [-- extra pytest args]
#   tests/run_suite_shards.sh 4
set -uo pipefail

SHARDS="${1:-4}"
shift || true
if [ "${1:-}" = "--" ]; then shift; fi
EXTRA_ARGS=("$@")

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2

RESULTS_DIR="$(mktemp -d "${TMPDIR:-/tmp}/sli-toolkit-suite-XXXXXX")" || exit 2
trap 'rm -rf "$RESULTS_DIR"' EXIT

mapfile -t FILES < <(ls tests/test_*.py)
[ "${#FILES[@]}" -gt 0 ] || { echo "no test files under tests/" >&2; exit 2; }

# Largest file first, round-robin: the biggest file lands in the emptiest shard.
mapfile -t SORTED < <(for f in "${FILES[@]}"; do printf '%s %s\n' "$(stat -c %s "$f")" "$f"; done | sort -rn | cut -d' ' -f2-)

BUCKETS=()
for ((i = 0; i < SHARDS; i++)); do BUCKETS[i]=""; done
index=0
for f in "${SORTED[@]}"; do
    BUCKETS[index]="${BUCKETS[index]} $f"
    index=$(( (index + 1) % SHARDS ))
done

start=$(date +%s)
pids=()
export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-offscreen}" PYTHONDONTWRITEBYTECODE=1
for ((i = 0; i < SHARDS; i++)); do
    # shellcheck disable=SC2086
    python3 -m pytest ${BUCKETS[i]} -q -o addopts="" -p no:cacheprovider "${EXTRA_ARGS[@]}" \
        > "$RESULTS_DIR/shard-$i.log" 2>&1 &
    pids[i]=$!
done

failed=0
for ((i = 0; i < SHARDS; i++)); do
    if ! wait "${pids[i]}"; then failed=$((failed + 1)); fi
    tail -1 "$RESULTS_DIR/shard-$i.log" | sed "s/^/[shard $i] /"
done
wall=$(( $(date +%s) - start ))

echo "suite: $SHARDS shards, wall ${wall}s, failed shards: $failed"
if [ "$failed" -ne 0 ]; then
    echo "--- failures ---"
    grep -hE "^FAILED|^ERROR" "$RESULTS_DIR"/shard-*.log | sort -u | head -40
    echo "A lone failure may be load-timing: re-run each named test by itself before calling it a regression."
    exit 1
fi
exit 0
