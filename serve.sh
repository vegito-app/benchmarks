set -eu
export LD_LIBRARY_PATH="$PWD/cuda/lib:${LD_LIBRARY_PATH:-}"
export PYTHONPATH="$PWD/src/terminal"
test "$(nvidia-smi --query-gpu=power.limit --format=csv,noheader,nounits)" = 200.00
test -x build/strata-poly
echo $$ >server.pid
exec "$PWD/tools/bin/python" -u -m serve.server --engine strata --config "${POLY_CONFIG:-$PWD/config.json}" --host 127.0.0.1 --port 18245
