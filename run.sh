set -eu
export DISPLAY=:1 NESTOR_VISIBLE_DISPLAY=:1 NESTOR_CAPTURE_DISPLAY=:190
export POLY_HOST=http://127.0.0.1:18245
xdpyinfo >/dev/null
test "$(nvidia-smi --query-gpu=power.limit --format=csv,noheader,nounits)" = 200.00
curl -fsS "$POLY_HOST/health"
curl -fsS "$POLY_HOST/v1/models"
pgrep -a -x strata-poly | grep 'UD-Q3_K_XL'
cd "$(dirname "$0")/bench"
exec python3 runner.py --model Qwen4-35B-A3B-UD-Q3_K_XL --repeat 1
