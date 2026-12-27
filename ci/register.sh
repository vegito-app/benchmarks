#!/usr/bin/env bash
# Run inside Nestor Full with a fresh registration token on stdin.
set -euo pipefail
export DOCKER_HOST="unix:///run/user/$(id -u)/docker.sock"
test -S "/run/user/$(id -u)/docker.sock" || export DOCKER_HOST=tcp://127.0.0.1:2375
docker info --format '{{json .SecurityOptions}}' | grep -qw rootless
image=ghcr.io/actions/actions-runner@sha256:c42d2486c3e48af611257202bf1616cceaa916d5b56d5a1c84a5a138d206e84f
name=nestor-benchmarks
docker run -d --name "$name" --cap-drop ALL --security-opt no-new-privileges \
  --memory 1g --cpus 1 --pids-limit 180 --restart unless-stopped "$image" \
  bash -c 'until test -f .configured; do sleep 2; done; exec ./run.sh'
docker exec -i "$name" bash -ec '
  read -r ACTIONS_RUNNER_INPUT_TOKEN
  test -n "$ACTIONS_RUNNER_INPUT_TOKEN"
  export ACTIONS_RUNNER_INPUT_TOKEN
  ./config.sh --unattended --url https://github.com/vegito-app/benchmarks --name nestor-full-benchmarks --no-default-labels --labels nestor-full-gpu --work _work
  touch .configured'
