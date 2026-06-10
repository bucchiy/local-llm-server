#!/usr/bin/env bash
# Roast API を再起動する（app.py のプロンプト等を編集したあとに実行）。
# 8080 で動いている旧プロセスをポート指定で止めて、デタッチ起動し直す。
set -uo pipefail

pid=$(ss -ltnH 'sport = :8080' 2>/dev/null | grep -oP 'pid=\K[0-9]+' | head -1)
if [ -n "${pid:-}" ]; then
  kill "$pid" && echo "stopped old pid $pid"
  sleep 1
fi

cd /home/ebuchi/roastbot
setsid bash run.sh > /home/ebuchi/roastbot/api.log 2>&1 < /dev/null &
disown || true
echo "restarted (api.log を参照)"
