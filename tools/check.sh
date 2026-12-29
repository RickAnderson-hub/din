#!/bin/bash
# SPDX-FileCopyrightText: 2026 Nave Kuhar
# SPDX-License-Identifier: GPL-3.0-or-later
# Every check, side by side: ruff, the unit tests, and the tests of the calendar service, the
# accounts and the real window. Nothing shows on your screen. Before a commit, and on GitHub.
#   tools/check.sh        (what failed is printed in full)
cd "$(dirname "$0")/.."
export PYTHONPATH=$PWD/src PYTHONDONTWRITEBYTECODE=1
LOGS=$(mktemp -d)
trap 'rm -rf "$LOGS"' EXIT
pytest="-m pytest -q -p no:cacheprovider"
# On a small computer (GitHub's for private projects) as many at once as it has processors:
# tests with a time limit would fail for having to wait for the others.
most=$(nproc); [ "$most" -lt 4 ] || most=99
turn() { while [ "$(jobs -rp | wc -l)" -ge "$most" ]; do wait -n; done; }
run() { # NAME CMD…
  local name=$1; shift
  if timeout 600 "$@" >"$LOGS/$name" 2>&1; then
    echo "ok    $name $(grep -E "[0-9]+ passed" "$LOGS/$name" | tail -1)"
    rm "$LOGS/$name"
  else echo "FAIL  $name"; fi
}
run ruff .venv/bin/ruff check &
run format .venv/bin/ruff format --check &
# In parts: the unit tests by file, the others by test.
tests_in() { # what can't be loaded is a failure too
  local found
  found=$(.venv/bin/python $pytest --collect-only "$@" 2>/dev/null) || echo "$found" >>"$LOGS/finding the tests"
  grep "^tests/.*::" <<<"$found"
}
files=(tests/test_*.py)
mapfile -t service < <(DIN_EDS_TEST=1 tests_in tests/test_eds.py tests/test_accounts.py)
mapfile -t window < <(DIN_WINDOW_TEST=1 tests_in tests/window)
[ ${#service[@]} -gt 0 ] && [ ${#window[@]} -gt 0 ] || echo "Some tests weren't found." >"$LOGS/finding the tests"
for n in 0 1 2; do
  unit=(); some=(); real=()
  for ((i = n; i < ${#files[@]}; i += 3)); do unit+=("${files[i]}"); done
  for ((i = n; i < ${#service[@]}; i += 3)); do some+=("${service[i]}"); done
  for ((i = n; i < ${#window[@]}; i += 3)); do real+=("${window[i]}"); done
  turn; run "unit tests $((n + 1))" tests/hidden-desktop.sh .venv/bin/python $pytest "${unit[@]}" &
  turn; run "calendar service $((n + 1))" tests/run-eds-tests.sh "${some[@]}" &
  turn; run "real window $((n + 1))" tests/run-window-tests.sh "${real[@]}" &
done
wait
# Only the logs of what failed are left.
failed=0
for log in "$LOGS"/*; do
  [ -e "$log" ] || continue
  failed=1
  echo; echo "== $(basename "$log")"
  tail -n 80 "$log"
done
exit $failed
