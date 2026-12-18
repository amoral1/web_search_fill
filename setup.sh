#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install --with-deps chromium
echo "Done. Run: source .venv/bin/activate && python agent.py \"https://your-url\""
