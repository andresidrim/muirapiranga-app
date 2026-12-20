#!/usr/bin/env bash
# Sobe a aplicação com um comando: ./run.sh
# Use ./run.sh --reset para recriar o banco de trabalho do zero (útil antes de gravar a demo).
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -d .venv ]; then
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt

python db/setup.py "$@"
exec streamlit run app/main.py
