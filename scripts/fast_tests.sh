#!/usr/bin/env bash
# Runs the fast test tier: the modules marked `fast` in tests/tiers.txt, without coverage. Pull
# requests run it in CI; the full suite (python3 -m unittest discover -s tests) runs in each task's
# local QA and in the scheduled CI workflow. Arguments are passed to unittest (for example -v).
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/.." && pwd -P)
TIERS="$REPO_ROOT/tests/tiers.txt"

modules=()
# `|| [ -n "$tier" ]` keeps a last line without a trailing newline.
while read -r tier module _ || [ -n "$tier" ]; do
  if [ "$tier" = fast ]; then
    modules[${#modules[@]}]=$module
  fi
done <"$TIERS"

if [ "${#modules[@]}" -eq 0 ]; then
  echo "error: no fast modules in $TIERS" >&2
  exit 1
fi

cd "$REPO_ROOT"
# Like `discover -s tests`, put tests/ on the import path for the shared support modules.
PYTHONPATH="$REPO_ROOT/tests${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m unittest ${1+"$@"} "${modules[@]}"
