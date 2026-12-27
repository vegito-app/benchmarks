#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")"
export POLY_ROOT="${POLY_ROOT:-/workspaces/ai-nestor/.containers/nestor/benchmarks/poly-real}"
export BENCH_HERMES=1
export BENCH_JOB="${BENCH_JOB:-job-$(python3 -c 'import secrets;print(secrets.token_hex(8))')}"
python3 loop.py --cycles 1
rc=0
python3 agent_run.py "$BENCH_JOB" || rc=$?
python3 report.py "$BENCH_JOB"
test "$rc" = 0 || exit "$rc"
python3 - "$POLY_ROOT/$BENCH_JOB" <<'PY'
from pathlib import Path
import sys,json
root=Path(sys.argv[1])
for name in ("agent.json","tools.json"):
    cases=json.loads((root/name).read_text())["cases"]
    if len(cases)!=3 or not all(c["passed"] for c in cases):
        sys.exit("Hermes scenario failed")
(root/"complete").touch()
PY
