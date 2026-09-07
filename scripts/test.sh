#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

docker run --rm \
  -v "${ROOT}:/app" \
  -w /app \
  python:3.12-slim \
  bash -c "pip install -q .[test] && pytest"
