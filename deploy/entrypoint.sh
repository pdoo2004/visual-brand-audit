#!/bin/bash
set -eu

export BRANDLENS_HOST=127.0.0.1
export BRANDLENS_PORT=8000
export PYTHONPATH=/app/src

python -m brandlens.api &
API_PID=$!

nginx -g 'daemon off;' &
NGINX_PID=$!

term() {
  kill "$API_PID" "$NGINX_PID" 2>/dev/null || true
  wait || true
}
trap term INT TERM

while kill -0 "$API_PID" 2>/dev/null && kill -0 "$NGINX_PID" 2>/dev/null; do
  sleep 2
done
term
exit 1
