#!/usr/bin/env node
/**
 * token_keepalive.mjs
 *
 * Lightweight CDP session keepalive daemon (~30MB RSS):
 *   - Connects to the locally running persistent-profile Chromium on 127.0.0.1:9222.
 *   - Every ~5 min (+/- jitter), gently alternates between Binance markets overview
 *     and personal dashboard so the authenticated web session stays active.
 *   - Captures any rotated p20t / csrftoken and atomically syncs control/token.json (0600).
 *   - Watches page URL strictly: if kicked back to accounts.binance.com (or login page),
 *     records session_dead in runtime/session_status.json, writes control/TOKEN_EXPIRED
 *     (fail-closed protection), and STOPS navigating — NEVER attempts auto-login!
 */
import { execFile, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  CdpClient,
  DEFAULT_CDP_HOST,
  DEFAULT_CDP_PORT,
  getOrCreatePageTarget,
  sleep,
} from "./cdp.mjs";
import {
  EMPTY_MD5,
  PROJECT_ROOT,
  TOKEN_EXPIRED_PATH,
  TOKEN_PATH,
  extractCredentials,
  verifyCredentialsLive,
  writeTokenAtomic,
} from "./capture_token.mjs";

const STATUS_PATH = path.join(PROJECT_ROOT, "runtime", "session_status.json");
const AUTO_RELOGIN_SH = path.join(PROJECT_ROOT, "session", "auto_relogin_qr.sh");
const NOTIFIER_PY = path.join(PROJECT_ROOT, "src", "notifier.py");
const BASE_INTERVAL_SEC = Number(process.env.KEEPALIVE_INTERVAL_SEC || 300);

function triggerReloginOrEmail(reason) {
  if (process.platform !== "win32" && fs.existsSync(AUTO_RELOGIN_SH)) {
    try {
      // Launch in an independent systemd transient unit so stopping binance-keepalive.service
      // inside auto_relogin_qr.sh never kills auto_relogin_qr.sh itself!
      const useSystemdRun = fs.existsSync("/usr/bin/systemd-run");
      const cmd = useSystemdRun ? "systemd-run" : "bash";
      const args = useSystemdRun
        ? ["--unit=binance-relogin-qr", "--collect", "--no-block", "bash", AUTO_RELOGIN_SH, `keepalive:${reason}`]
        : [AUTO_RELOGIN_SH, `keepalive:${reason}`];
      const child = spawn(cmd, args, { detached: true, stdio: "ignore" });
      child.unref();
      log(`Launched auto_relogin_qr.sh (systemd-run=${useSystemdRun}, reason=${reason})`);
      return;
    } catch (e) {
      log(`WARN: failed to launch auto_relogin_qr.sh: ${e.message}`);
    }
  }
  const pyBin = process.platform === "win32" ? "python" : "python3";
  execFile(
    pyBin,
    [
      NOTIFIER_PY,
      "--subject",
      "紧急：币安保活检测到会话掉线，实盘已暂停",
      "--body",
      `保活守护检测到币安会话失效（原因：${reason}），已写入 control/TOKEN_EXPIRED 停发并暂停切页，请扫码重登。`,
    ],
    { timeout: 20_000 },
    () => {}
  );
}
const JITTER_SEC = Number(process.env.KEEPALIVE_JITTER_SEC || 45);
const PAGES = [
  "https://www.binance.com/en/markets/overview",
  "https://www.binance.com/en/my/dashboard",
];

function log(msg) {
  console.log(`${new Date().toISOString()} [token_keepalive] ${msg}`);
}

function writeStatus(obj) {
  fs.mkdirSync(path.dirname(STATUS_PATH), { recursive: true });
  const tmp = `${STATUS_PATH}.tmp.${process.pid}`;
  fs.writeFileSync(
    tmp,
    JSON.stringify({ ...obj, updatedAt: new Date().toISOString() }, null, 2) + "\n",
    "utf8"
  );
  fs.renameSync(tmp, STATUS_PATH);
}

function markTokenExpired(reason) {
  try {
    fs.mkdirSync(path.dirname(TOKEN_EXPIRED_PATH), { recursive: true });
    fs.writeFileSync(
      TOKEN_EXPIRED_PATH,
      `${new Date().toISOString()} reason=${reason}\n`,
      "utf8"
    );
  } catch (e) {
    log(`WARN: failed to write TOKEN_EXPIRED: ${e.message}`);
  }
}

export function isLoginRedirectUrl(url) {
  const s = String(url || "").toLowerCase();
  return s.includes("accounts.binance.com") || s.includes("/login");
}

export async function runKeepaliveTick(
  pageIdx,
  { host = DEFAULT_CDP_HOST, port = DEFAULT_CDP_PORT, tokenPath = TOKEN_PATH, pages = PAGES } = {}
) {
  const target = await getOrCreatePageTarget("binance.com", host, port);
  const cdp = new CdpClient(target.webSocketDebuggerUrl);
  await cdp.connect();

  let observedLiveCsrf = null;
  const offReq = cdp.on("Network.requestWillBeSent", (params) => {
    const u = params.request?.url || "";
    const hdrs = params.request?.headers || {};
    if (u.includes("/bapi/") && u.includes("/private/")) {
      const c = hdrs.csrftoken || hdrs.Csrftoken || hdrs.CSRFToken;
      if (c && String(c).trim() && String(c).trim().toLowerCase() !== EMPTY_MD5) {
        observedLiveCsrf = String(c).trim();
      }
    }
  });

  try {
    await cdp.send("Page.enable");
    await cdp.send("Network.enable");
    await cdp.send("Runtime.enable");

    const preUrl = await cdp.evaluate("location.href");
    if (isLoginRedirectUrl(preUrl)) {
      writeStatus({ status: "session_dead", reason: "already_on_login_page", url: preUrl });
      markTokenExpired("keepalive_detected_login_url");
      return { alive: false, reason: "already_on_login_page", url: preUrl };
    }

    const nextUrl = pages[pageIdx % pages.length];
    const wasBlank = !preUrl || preUrl === "about:blank";
    await cdp.send("Page.navigate", { url: nextUrl });
    await sleep(wasBlank ? 8000 : 5000);

    const postUrl = await cdp.evaluate("location.href");
    if (isLoginRedirectUrl(postUrl)) {
      writeStatus({ status: "session_dead", reason: "kicked_to_login", url: postUrl });
      markTokenExpired("keepalive_kicked_to_login");
      return { alive: false, reason: "kicked_to_login", url: postUrl };
    }

    let creds = await extractCredentials(cdp, observedLiveCsrf);
    if (!creds.p20t || !creds.csrftoken) {
      // Allow extra time for Chromium SQLite cookie DB hydration on cold start
      await sleep(4000);
      creds = await extractCredentials(cdp, observedLiveCsrf);
    }
    if (!creds.p20t || !creds.csrftoken) {
      return {
        alive: false,
        transient: true,
        reason: "missing_p20t_or_csrf",
        url: postUrl,
        hasP20t: Boolean(creds.p20t),
        hasCsrf: Boolean(creds.csrftoken),
      };
    }

    // Read-only live bapi verification guarantees token.json is ALWAYS HTTP-200 authenticated!
    const liveCheck = await verifyCredentialsLive(creds);
    if (!liveCheck.valid) {
      if (liveCheck.status === 401 || liveCheck.status === 403) {
        writeStatus({
          status: "session_dead",
          reason: `bapi_auth_failed_${liveCheck.status}`,
          url: postUrl,
        });
        markTokenExpired(`keepalive_bapi_${liveCheck.status}`);
        return { alive: false, transient: false, reason: `bapi_auth_failed_${liveCheck.status}`, url: postUrl };
      }
      // Transient network hiccup: keep running without overwriting token.json
      throw new Error(`live verify transient error: ${liveCheck.reason}`);
    }

    const wr = writeTokenAtomic(creds, tokenPath);
    if (fs.existsSync(TOKEN_EXPIRED_PATH)) {
      try {
        fs.unlinkSync(TOKEN_EXPIRED_PATH);
        log("Cleared stale control/TOKEN_EXPIRED after HTTP-200 live verification.");
      } catch (e) {
        log(`WARN: failed to clear TOKEN_EXPIRED: ${e.message}`);
      }
    }
    writeStatus({
      status: "alive",
      url: postUrl,
      csrfSource: wr.csrfSource,
      tokenChanged: wr.changed,
      expirationTimestamp: wr.expirationTimestamp,
    });
    return { alive: true, url: postUrl, ...wr };
  } finally {
    offReq();
    cdp.close();
  }
}

async function main() {
  const once = process.argv.includes("--once");
  let idx = 0;
  let deadNotified = false;
  let consecutiveMisses = 0;

  log(
    `Started (cdp=${DEFAULT_CDP_HOST}:${DEFAULT_CDP_PORT}, interval=${BASE_INTERVAL_SEC}s +/- ${JITTER_SEC}s, once=${once})`
  );

  while (true) {
    try {
      // If previously marked dead, passively check if human finished re-login via qr_login.mjs
      if (deadNotified) {
        const target = await getOrCreatePageTarget("binance.com");
        const cdp = new CdpClient(target.webSocketDebuggerUrl);
        await cdp.connect();
        try {
          await cdp.send("Network.enable");
          const curUrl = await cdp.evaluate("location.href");
          const creds = await extractCredentials(cdp);
          if (creds.p20t && creds.csrftoken && !isLoginRedirectUrl(curUrl)) {
            log("Human re-login detected! Resuming keepalive.");
            deadNotified = false;
            consecutiveMisses = 0;
          } else {
            if (once) process.exit(2);
            await sleep(60_000);
            continue;
          }
        } finally {
          cdp.close();
        }
      }

      const res = await runKeepaliveTick(idx++);
      if (!res.alive) {
        if (res.transient && !once) {
          consecutiveMisses += 1;
          if (consecutiveMisses < 2) {
            log(
              `WARN: transient ${res.reason} (miss ${consecutiveMisses}/2, url=${res.url}); retrying in 15s before marking expired`
            );
            await sleep(15_000);
            continue;
          }
          writeStatus({
            status: "session_dead",
            reason: res.reason,
            url: res.url,
            hasP20t: res.hasP20t,
            hasCsrf: res.hasCsrf,
          });
          markTokenExpired("keepalive_missing_cookie");
        } else if (res.transient && once) {
          markTokenExpired("keepalive_missing_cookie");
        }
        log(
          `SESSION DEAD (${res.reason}, url=${res.url}) -> wrote control/TOKEN_EXPIRED & paused navigation. Waiting for manual QR re-login.`
        );
        deadNotified = true;
        if (!once) {
          triggerReloginOrEmail(res.reason);
        }
        if (once) process.exit(2);
      } else {
        consecutiveMisses = 0;
        log(
          `ALIVE url=${res.url} tokenChanged=${res.changed} csrfSource=${res.csrfSource} exp=${
            res.expirationTimestamp ? new Date(res.expirationTimestamp * 1000).toISOString() : "session"
          }`
        );
        if (once) process.exit(0);
      }
    } catch (err) {
      log(`WARN: keepalive tick error: ${err.message}`);
      if (once) process.exit(1);
    }

    const jitter = Math.floor((Math.random() * 2 - 1) * JITTER_SEC);
    const waitSec = Math.max(60, BASE_INTERVAL_SEC + jitter);
    await sleep(waitSec * 1000);
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
