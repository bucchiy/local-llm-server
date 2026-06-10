#!/usr/bin/env bash
# Spark Roast API 起動スクリプト
set -euo pipefail

cd /home/ebuchi/roastbot

# .env があれば読み込む（ROAST_API_TOKEN 等）
if [ -f /home/ebuchi/roastbot/.env ]; then
  set -a
  . /home/ebuchi/roastbot/.env
  set +a
fi

export OLLAMA_URL="${OLLAMA_URL:-http://127.0.0.1:11434}"
export DESCRIBE_MODEL="${DESCRIBE_MODEL:-huihui_ai/qwen3.5-abliterated:35b}"
export ROAST_MODEL="${ROAST_MODEL:-hf.co/Aratako/calm3-22b-RP-v3-GGUF:Q6_K}"

exec /home/ebuchi/roastbot/.venv/bin/uvicorn app:app --host 0.0.0.0 --port 8080
