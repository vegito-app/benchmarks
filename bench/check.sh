#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
run=${1:?run directory}
export DOCKER_HOST="${NESTOR_TEST_DOCKER_HOST:-unix:///run/user/$(id -u)/docker.sock}"
case "$DOCKER_HOST" in unix:///run/user/$(id -u)/docker.sock|tcp://127.0.0.1:2375) ;; *) exit 2 ;; esac
unset DOCKER_CONTEXT
docker info --format '{{json .SecurityOptions}}' | grep -qw rootless || exit 1
image=python:3.12-alpine
docker image inspect "$image" >/dev/null
python3 - "$run" <<'PY' | timeout 90 docker run --pull=never --rm -i --network none --read-only --tmpfs /tmp:rw,noexec,nosuid,nodev,size=2m,mode=1777 --user 65534:65534 --cap-drop ALL --security-opt no-new-privileges --pids-limit 16 --cpus .5 --memory 128m --ulimit nofile=64:64 "$image" python -IB -c 'import json,sys,pathlib;src,test=json.load(sys.stdin);pathlib.Path("/tmp/server.py").write_text(src);exec(test)' > "$run/checks.tmp"
import ast,json,pathlib,re,sys
s=(pathlib.Path(sys.argv[1])/'response.txt').read_text()
m=re.fullmatch(r'\s*```(?:python3?|py)?[ \t]*\n(.*?)\n```\s*',s,re.S|re.I)
s=m[1] if m else s
import os
extra=pathlib.Path('stock_cases.py').read_text() if os.environ.get('BENCH_TASK')=='stock' else ''
print(json.dumps([s,extra+'\n'+pathlib.Path('check_http.py').read_text()]))
PY
mv "$run/checks.tmp" "$run/checks.json"
cat "$run/checks.json"
