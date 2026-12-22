#!/usr/bin/env bash
# Run from the repository root against a provisioned, isolated pgvector database.
set -euo pipefail
if [[ ! "${SCHOLARFLOW_DB:-}" =~ ^scholarflow_dev_[a-zA-Z0-9_]+$ ]]; then
  echo 'Select a dedicated scholarflow_dev_ test database.' >&2
  exit 2
fi
python -m pip check
python -m alembic upgrade head
python -m alembic check
python -m backend.setup_local
python -m unittest -v \
  backend.tests.test_auth backend.tests.test_imports \
  backend.tests.test_translator backend.tests.test_compare \
  backend.contracts.test_api experiments.retrieval.test_chunker
python -m backend.tests.scope_drill
