#!/bin/sh
set -eu

export ENVIRONMENT="${ENVIRONMENT:-production}"

python -m app.core.preflight

exec "$@"
