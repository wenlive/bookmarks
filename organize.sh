#!/bin/bash
# Keep the original Bash entry point available on Unix.
set -euo pipefail
exec python3 "$(dirname "${BASH_SOURCE[0]}")/organize.py" "$@"
