# !/usr/bin/env bash
set -e
cd "$(dirname "$0")"

# Create and activate virtual environment
python -m venv .venv
source .venv/bin/activate

# Install all Python dependencies
pip install -r requirements.txt

# Install Chromium and its OS system-level dependencies
playwright install --with-deps chromium

echo "Done. Run: source .venv/bin/activate && python agent.py \"https://your-url\""