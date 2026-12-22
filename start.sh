#!/bin/sh
cd "$(dirname "$0")" || exit 1
[ -d .venv ] || python3 -m venv .venv
.venv/bin/python -m pip install -q -r requirements.txt || exit 1
echo "Откройте http://127.0.0.1:8000"
.venv/bin/python -m uvicorn app.main:app --port 8000
