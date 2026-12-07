#!/usr/bin/env bash
# auto_relogin_qr.sh
#
# Triggered automatically when session expiry / login kick is detected (or run
# manually by the owner):
#   1. Uses flock to ensure only ONE relogin flow runs at a time.
#   2. Stops lightweight keepalive + switches persistent profile to full Chrome.
#   3. Runs qr_login.mjs --force --email-qr (opens Binance login page, clicks QR
#      with real mouse events, emails fresh QR PNG to QQ Mail, waits for human scan).
#   4. Always restores chrome-headless-shell + binance-keepalive on exit.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
LOCK_FILE="${PROJECT_ROOT}/runtime/relogin_qr.lock"
LOG_FILE="${PROJECT_ROOT}/logs/auto-relogin-qr.log"
REASON="${1:-session_expired}"

mkdir -p "$(dirname "$LOCK_FILE")" "$(dirname "$LOG_FILE")"

exec 9>"$LOCK_FILE"
if ! flock -n 9; then
  echo "$(date -Is) [auto_relogin_qr] Another relogin flow is already running; skipping." >>"$LOG_FILE"
  exit 0
fi

log() {
  echo "$(date -Is) [auto_relogin_qr] $*" | tee -a "$LOG_FILE"
}

USED_SYSTEMD=0
if command -v systemctl >/dev/null 2>&1 && systemctl list-unit-files 2>/dev/null | grep -q "binance-browser.service"; then
  USED_SYSTEMD=1
fi

restore_keepalive() {
  log "Restoring lightweight chrome-headless-shell + keepalive..."
  "${SCRIPT_DIR}/browser_ctl.sh" stop >>"$LOG_FILE" 2>&1 || true
  if [[ "$USED_SYSTEMD" -eq 1 ]]; then
    systemctl start binance-browser.service >>"$LOG_FILE" 2>&1 || true
    systemctl start binance-keepalive.service >>"$LOG_FILE" 2>&1 || true
  else
    "${SCRIPT_DIR}/browser_ctl.sh" start-keepalive >>"$LOG_FILE" 2>&1 || true
  fi
}
trap restore_keepalive EXIT

log "Triggered (reason=${REASON}). Stopping keepalive and launching full Chrome for QR login..."
if [[ "$USED_SYSTEMD" -eq 1 ]]; then
  systemctl stop binance-keepalive.service binance-browser.service >>"$LOG_FILE" 2>&1 || true
fi
"${SCRIPT_DIR}/browser_ctl.sh" start-login >>"$LOG_FILE" 2>&1

cd "$SCRIPT_DIR"
node qr_login.mjs --force --email-qr --reason "$REASON" >>"$LOG_FILE" 2>&1 || true
log "Finished QR login session."
