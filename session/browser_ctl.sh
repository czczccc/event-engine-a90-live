#!/usr/bin/env bash
# browser_ctl.sh
#
# Persistent-profile local Chromium controller for Binance web session.
# Security invariant: CDP debugging port is bound STRICTLY to 127.0.0.1:9222.
#
# Two modes sharing the SAME persistent profile directory:
#   start-login     -> Full Chrome/Chromium (for human QR login)
#   start-keepalive -> Lean chrome-headless-shell (for low-RAM 24/7 keepalive)
#   stop            -> Clean SIGTERM so cookies flush safely to profile disk
#   status          -> Check PID, RSS memory, and 127.0.0.1:9222 CDP health

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
PROFILE_DIR="${BROWSER_PROFILE_DIR:-${PROJECT_ROOT}/runtime/browser_profile}"
PID_FILE="${PROJECT_ROOT}/runtime/binance_browser.pid"
LOG_FILE="${PROJECT_ROOT}/logs/binance-browser.log"
CDP_PORT="${CDP_PORT:-9222}"

find_full_chrome() {
  for cand in \
    "${CHROME_FULL_BIN:-}" \
    "$(command -v google-chrome-stable 2>/dev/null || true)" \
    "$(command -v google-chrome 2>/dev/null || true)" \
    "$(command -v chromium 2>/dev/null || true)" \
    "$(command -v chromium-browser 2>/dev/null || true)" \
    $(ls -1 /root/.cache/ms-playwright/chromium-*/chrome-linux/chrome 2>/dev/null | tail -n 1 || true); do
    if [[ -n "$cand" && -x "$cand" ]]; then
      echo "$cand"
      return 0
    fi
  done
  return 1
}

find_headless_shell() {
  for cand in \
    "${CHROME_SHELL_BIN:-}" \
    $(ls -1 /root/.cache/ms-playwright/chromium_headless_shell-*/chrome-linux/headless_shell 2>/dev/null | tail -n 1 || true); do
    if [[ -n "$cand" && -x "$cand" ]]; then
      echo "$cand"
      return 0
    fi
  done
  # Fallback to full chrome if headless_shell is not separately installed
  find_full_chrome
}

stop_browser() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      echo "[browser_ctl] Stopping browser PID=$pid (SIGTERM for clean profile flush)..."
      kill -TERM "$pid" 2>/dev/null || true
      for _ in $(seq 1 20); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.25
      done
      if kill -0 "$pid" 2>/dev/null; then
        echo "[browser_ctl] Force-killing stubborn PID=$pid"
        kill -KILL "$pid" 2>/dev/null || true
      fi
    fi
    rm -f "$PID_FILE"
  fi
}

wait_cdp_ready() {
  for _ in $(seq 1 30); do
    if curl -fsS "http://127.0.0.1:${CDP_PORT}/json/version" >/dev/null 2>&1; then
      echo "[browser_ctl] CDP ready at http://127.0.0.1:${CDP_PORT}"
      return 0
    fi
    sleep 0.3
  done
  echo "[browser_ctl] ERROR: CDP did not come up on 127.0.0.1:${CDP_PORT}; check ${LOG_FILE}" >&2
  return 1
}

start_mode() {
  local mode="$1"
  local bin=""
  local extra_flags=()

  stop_browser
  mkdir -p "$PROFILE_DIR" "$(dirname "$LOG_FILE")"
  chmod 700 "$PROFILE_DIR"

  if [[ "$mode" == "login" ]]; then
    bin="$(find_full_chrome)" || {
      echo "[browser_ctl] ERROR: No Chrome/Chromium binary found. Install chromium or playwright chromium first." >&2
      exit 1
    }
    extra_flags=(--headless=new)
  else
    bin="$(find_headless_shell)" || {
      echo "[browser_ctl] ERROR: No chrome-headless-shell or Chromium binary found." >&2
      exit 1
    }
    if [[ "$(basename "$bin")" != "headless_shell" ]]; then
      extra_flags=(--headless=new)
    fi
  fi

  if [[ "$(id -u)" -eq 0 ]]; then
    extra_flags+=(--no-sandbox)
  fi

  echo "[browser_ctl] Starting mode=${mode} bin=${bin} profile=${PROFILE_DIR} cdp=127.0.0.1:${CDP_PORT}"
  nohup "$bin" \
    "${extra_flags[@]}" \
    --user-data-dir="$PROFILE_DIR" \
    --remote-debugging-address=127.0.0.1 \
    --remote-debugging-port="$CDP_PORT" \
    --no-first-run \
    --no-default-browser-check \
    --disable-gpu \
    --disable-dev-shm-usage \
    --disable-background-networking \
    --disable-sync \
    --metrics-recording-only \
    --mute-audio \
    --window-size=1280,860 \
    --lang=zh-CN \
    "about:blank" \
    >>"$LOG_FILE" 2>&1 &

  echo "$!" >"$PID_FILE"
  wait_cdp_ready
}

status_browser() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      local rss_kb
      rss_kb="$(ps -o rss= -p "$pid" 2>/dev/null | tr -d ' ' || echo 0)"
      echo "[browser_ctl] RUNNING PID=${pid} RSS=$((rss_kb / 1024))MB"
      curl -fsS "http://127.0.0.1:${CDP_PORT}/json/version" | head -c 300 && echo ""
      return 0
    fi
  fi
  echo "[browser_ctl] STOPPED"
  return 1
}

case "${1:-}" in
  start-login)     start_mode login ;;
  start-keepalive) start_mode keepalive ;;
  stop)            stop_browser ;;
  status)          status_browser ;;
  *)
    echo "Usage: $0 {start-login|start-keepalive|stop|status}" >&2
    exit 2
    ;;
esac
