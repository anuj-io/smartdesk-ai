#!/usr/bin/env bash
set -euo pipefail
image=${1:-smartdesk:ci}
volume=$(docker volume create)
name="smartdesk-test-$$"
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null
}
trap cleanup EXIT
for mode in seed verify; do
  docker run -d --name "$name" -p 127.0.0.1::8501 -v "$volume:/state" "$image"
  address=$(docker port "$name" 8501/tcp)
  curl -fsS --retry 15 --retry-delay 2 --retry-all-errors --max-time 3 "http://$address/_stcore/health"
  docker exec "$name" sh -ec 'test "$(id -u)" -ne 0 && test ! -e .env'
  docker exec -i "$name" python - "$mode" < scripts/demo_recovery.py
  docker rm -f "$name"
done
