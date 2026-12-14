#!/usr/bin/env bash
# Creates mcp/.venv and prints the command that registers the connector with Claude.
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
echo
echo "Installed. Register with Claude Code:"
echo "  claude mcp add yt-likes -- $(pwd)/.venv/bin/python -m yt_likes_sync"
echo "(run from $(pwd) or add --cwd; for Claude Desktop see mcp/README.md)"
