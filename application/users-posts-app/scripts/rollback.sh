#!/usr/bin/env bash
set -euo pipefail
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
exec "${PYTHON:-python3}" "$PROJECT_ROOT/scripts/eks-app.py" rollback "$@"
