#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
annotation_python="${ANNOTATION_PYTHON:-$project_root/veplex.work/venv/bin/python}"
if [[ ! -x "$annotation_python" ]]; then
    annotation_python=python3
fi
cd "$project_root"
exec "$annotation_python" -m streamlit run annotation_app/app.py \
    --server.address 127.0.0.1 --server.port "${ANNOTATION_PORT:-8501}" \
    --server.headless true --browser.gatherUsageStats false "$@"
