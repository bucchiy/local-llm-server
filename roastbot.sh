#!/usr/bin/env bash
# ============================================================
#  Spark Roast API 管理スクリプト  (roastbot.sh)
#
#  サブコマンド:
#    ./roastbot.sh start     起動（フォアグラウンド。Ctrl-C で停止）
#    ./roastbot.sh stop      停止（:8080 を掴んでいるプロセスを止める）
#    ./roastbot.sh restart   再起動
#    ./roastbot.sh status    稼働確認（/health を表示）
#    ./roastbot.sh logs      ログを追尾（tail -f api.log）
#
#  ──────────────────────────────────────────────────────────
#  ▼ nohup でバックグラウンド常駐させたい場合
#     （ターミナルを閉じても動かし続ける。手軽だが簡易的）
#
#       nohup ./roastbot.sh start > ~/roastbot/api.log 2>&1 &
#
#     ・起動したらそのまま端末を閉じてOK
#     ・ログを見る :  ./roastbot.sh logs      （= tail -f api.log）
#     ・状態を見る :  ./roastbot.sh status
#     ・止める     :  ./roastbot.sh stop
#
#     ※ ずっと安定して動かすなら systemd 常駐を推奨:
#         systemctl --user enable --now ollama roastbot
#       nohup はログアウトや環境次第で落ちることがある（保険程度の常駐）。
#  ──────────────────────────────────────────────────────────
# ============================================================
set -uo pipefail

DIR="/home/ebuchi/roastbot"
PORT=8080
OLLAMA_BIN="/home/ebuchi/.local/bin/ollama"
OLLAMA_API="http://127.0.0.1:11434"
LOG="$DIR/api.log"

# :8080 を LISTEN しているPIDを返す（信頼できる方法で取得）。
# ※ ss の 'sport = :8080' フィルタ構文は取りこぼすことがあったので使わない。
api_pid() {
  ss -ltnp 2>/dev/null | grep ":$PORT " | grep -oP 'pid=\K[0-9]+' | head -1
}

# ollama が起きていなければ起動する（API はこれが無いと動かない）
ensure_ollama() {
  if curl -s --max-time 3 "$OLLAMA_API/api/version" >/dev/null 2>&1; then
    return 0
  fi
  echo "[roastbot] ollama を起動します..."
  OLLAMA_HOST=127.0.0.1:11434 nohup "$OLLAMA_BIN" serve > "$HOME/.ollama-serve.log" 2>&1 &
  for _ in $(seq 1 30); do
    curl -s --max-time 2 "$OLLAMA_API/api/version" >/dev/null 2>&1 && return 0
    sleep 1
  done
  echo "[roastbot] 警告: ollama の起動確認に失敗（$HOME/.ollama-serve.log を確認）"
}

cmd_start() {
  local pid; pid="$(api_pid)"
  if [ -n "$pid" ]; then
    echo "[roastbot] 既に :$PORT で稼働中 (pid $pid)。'restart' か 'stop' を使ってください。"
    exit 1
  fi
  ensure_ollama
  cd "$DIR"
  # .env を読み込んで環境変数に展開（DESCRIBE_BACKEND / GROQ_API_KEY / トークン等）
  if [ -f "$DIR/.env" ]; then set -a; . "$DIR/.env"; set +a; fi
  echo "[roastbot] API 起動 (:$PORT)  — フォアグラウンド実行 / Ctrl-C で停止"
  echo "[roastbot] バックグラウンド常駐は: nohup ./roastbot.sh start > $LOG 2>&1 &"
  # uvicorn をフォアグラウンドで exec（nohup でラップすればバックグラウンド常駐になる）
  exec "$DIR/.venv/bin/uvicorn" app:app --host 0.0.0.0 --port "$PORT"
}

cmd_stop() {
  local pid; pid="$(api_pid)"
  if [ -z "$pid" ]; then
    echo "[roastbot] 稼働していません (:$PORT)"
    return 0
  fi
  echo "[roastbot] 停止します (pid $pid)"
  kill "$pid" 2>/dev/null
  for _ in 1 2 3 4 5; do [ -z "$(api_pid)" ] && break; sleep 1; done
  # しぶとければ強制終了
  pid="$(api_pid)"; [ -n "$pid" ] && { echo "[roastbot] 強制終了 (pid $pid)"; kill -9 "$pid" 2>/dev/null; }
  echo "[roastbot] 停止完了"
}

cmd_status() {
  local pid; pid="$(api_pid)"
  if [ -z "$pid" ]; then
    echo "[roastbot] 停止中 (:$PORT に LISTEN なし)"
    return 0
  fi
  echo "[roastbot] 稼働中 (pid $pid)"
  echo -n "[roastbot] health: "
  curl -s --max-time 5 "http://127.0.0.1:$PORT/health" || echo "(応答なし)"
  echo
}

cmd_logs() {
  [ -f "$LOG" ] || { echo "ログがまだありません: $LOG"; exit 0; }
  tail -f "$LOG"
}

case "${1:-}" in
  start)   cmd_start ;;
  stop)    cmd_stop ;;
  restart) cmd_stop; sleep 1; cmd_start ;;
  status)  cmd_status ;;
  logs)    cmd_logs ;;
  *) echo "使い方: $0 {start|stop|restart|status|logs}"; exit 1 ;;
esac
