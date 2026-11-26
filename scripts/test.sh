#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENERGY_COST_DIR="${ENERGY_COST_DIR:-${ROOT}/../../../energy-cost}"
if [[ ! -f "${ENERGY_COST_DIR}/pyproject.toml" ]]; then
  echo "energy-cost package not found at ${ENERGY_COST_DIR}; set ENERGY_COST_DIR to its folder." >&2
  exit 1
fi
ENERGY_COST="$(cd "${ENERGY_COST_DIR}" && pwd)"

docker run --rm \
  -v "${ROOT}:/src:ro" \
  -v "${ENERGY_COST}:/energy-cost-src:ro" \
  python:3.12-slim \
  bash -c "cp -r /energy-cost-src /energy-cost && cp -r /src /work && cd /work \
    && pip install -q --root-user-action=ignore /energy-cost '.[test]' \
    && pytest -p no:cacheprovider"
