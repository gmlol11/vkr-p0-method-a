#!/usr/bin/env bash
set -eu

python manage.py payment_worker run &
worker=$!
python manage.py runserver --noreload --insecure 0.0.0.0:8000 &
web=$!

stop() {
    kill "$web" "$worker" 2>/dev/null || true
    wait "$web" "$worker" 2>/dev/null || true
}
trap stop EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
wait -n "$web" "$worker"
