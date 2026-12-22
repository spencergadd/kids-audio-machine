#!/usr/bin/env bash
# Block until the web server answers, so the kiosk never opens a dead page.
set -u
URL="${KAM_URL:-http://127.0.0.1:8080}/api/status"
for _ in $(seq 1 60); do
  if curl -fsS "$URL" >/dev/null 2>&1; then
    exit 0
  fi
  sleep 1
done
echo "Server did not come up at $URL within 60s" >&2
exit 1
