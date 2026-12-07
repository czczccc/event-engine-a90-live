#!/usr/bin/env node
/**
 * capture_token.mjs
 *
 * Reads authenticated Binance web session credentials (p20t + csrftoken) from
 * local Chromium (127.0.0.1:9222), verifies them via a READ-ONLY private bapi
 * call (base-detail -> HTTP 200 & success===true), and atomically writes
 * control/token.json with strict 0600 permissions.
 */
import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  CdpClient,
  DEFAULT_CDP_HOST,
  DEFAULT_CDP_PORT,
  getOrCreatePageTarget,
} from "./cdp.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
export const PROJECT_ROOT = path.resolve(__dirname, "..");
export const TOKEN_PATH =
  process.env.TOKEN_PATH || path.join(PROJECT_ROOT, "control", "token.json");
export const TOKEN_EXPIRED_PATH = path.join(PROJECT_ROOT, "control", "TOKEN_EXPIRED");

const BINANCE_COOKIE_URLS = [
  "https://www.binance.com",
  "https://accounts.binance.com",
];
export const EMPTY_MD5 = "d41d8cd98f00b204e9800998ecf8427e";
const WEB_UA =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
  "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36";

function md5Hex(s) {
  return crypto.createHash("md5").update(String(s)).digest("hex");
}

function isValidCsrf(v) {
  const s = String(v || "").trim();
  return s.length >= 16 && s.toLowerCase() !== EMPTY_MD5;
}

/**
 * Extracts { p20t, csrftoken, expirationTimestamp, csrfSource } from an active CDP client.
 * Priority for csrftoken:
 *   1) md5(cookie:cr00) — verified exact match with Binance private /bapi/ requests
 *   2) observedLiveCsrf (from /bapi/.../private/ request, strictly rejecting md5(""))
 *   3) cookie:csrftoken (strictly rejecting md5(""))
 */
export async function extractCredentials(cdp, observedLiveCsrf = null) {
  const { cookies = [] } = await cdp.send("Network.getCookies", {
    urls: BINANCE_COOKIE_URLS,
  });

  // Prefer www.binance.com / .binance.com over accounts.binance.com for p20t
  let p20tCookie = null;
  let cr00Cookie = null;
  let csrfCookie = null;

  for (const c of cookies) {
    if (!c.value) continue;
    if (c.name === "p20t") {
      if (!p20tCookie || c.domain === "www.binance.com" || c.domain === ".binance.com") {
        p20tCookie = c;
      }
    } else if (c.name === "cr00") {
      if (!cr00Cookie || c.domain === ".binance.com" || c.domain === "www.binance.com") {
        cr00Cookie = c;
      }
    } else if (c.name === "csrftoken") {
      if (!csrfCookie || c.domain === ".binance.com" || c.domain === "www.binance.com") {
        csrfCookie = c;
      }
    }
  }

  const p20t = p20tCookie?.value ? String(p20tCookie.value).trim() : "";
  let csrftoken = "";
  let csrfSource = "";

  if (cr00Cookie?.value && String(cr00Cookie.value).trim()) {
    const derived = md5Hex(cr00Cookie.value.trim());
    if (isValidCsrf(derived)) {
      csrftoken = derived;
      csrfSource = "md5(cookie:cr00)";
    }
  }
  if (!csrftoken && isValidCsrf(observedLiveCsrf)) {
    csrftoken = String(observedLiveCsrf).trim();
    csrfSource = "live_private_bapi_header";
  }
  if (!csrftoken && isValidCsrf(csrfCookie?.value)) {
    csrftoken = String(csrfCookie.value).trim();
    csrfSource = "cookie:csrftoken";
  }

  let expirationTimestamp = null;
  if (p20tCookie && typeof p20tCookie.expires === "number" && p20tCookie.expires > 0) {
    expirationTimestamp = Math.floor(p20tCookie.expires);
  }

  return { p20t, csrftoken, expirationTimestamp, csrfSource };
}

/**
 * Read-only verification against Binance private base-detail endpoint using the
 * exact OrderClient headers. Guarantees we never save a broken/stale token.json.
 */
export async function verifyCredentialsLive(creds) {
  if (!creds?.p20t || !isValidCsrf(creds?.csrftoken)) {
    return { valid: false, status: 0, reason: "missing_or_empty_credentials" };
  }
  try {
    const res = await fetch(
      "https://www.binance.com/bapi/accounts/v1/private/account/user/base-detail",
      {
        method: "POST",
        headers: {
          "content-type": "application/json",
          clienttype: "web",
          csrftoken: creds.csrftoken,
          cookie: `p20t=${creds.p20t}`,
          "user-agent": WEB_UA,
        },
        body: "{}",
        signal: AbortSignal.timeout(10_000),
      }
    );
    if (res.status === 401 || res.status === 403) {
      return { valid: false, status: res.status, reason: `http_${res.status}` };
    }
    const j = await res.json().catch(() => null);
    const ok = res.ok && j && (j.success === true || j.code === "000000");
    return {
      valid: Boolean(ok),
      status: res.status,
      code: j?.code ?? null,
      reason: ok ? "ok" : `api_rejected_${j?.code ?? res.status}`,
    };
  } catch (e) {
    return { valid: false, status: 0, reason: `network_error:${e.message}` };
  }
}

/**
 * Atomically writes control/token.json with 0600 permissions.
 */
export function writeTokenAtomic(creds, tokenPath = TOKEN_PATH) {
  if (!creds.p20t || !isValidCsrf(creds.csrftoken)) {
    throw new Error(
      `Refusing to write invalid credentials (has_p20t=${Boolean(creds.p20t)}, valid_csrf=${isValidCsrf(creds.csrftoken)})`
    );
  }

  const payload = {
    p20t: creds.p20t,
    csrftoken: creds.csrftoken,
    capturedAt: new Date().toISOString(),
    csrfSource: creds.csrfSource || "unknown",
  };
  if (creds.expirationTimestamp) {
    payload.expirationTimestamp = creds.expirationTimestamp;
  }

  let changed = true;
  if (fs.existsSync(tokenPath)) {
    try {
      const old = JSON.parse(fs.readFileSync(tokenPath, "utf8"));
      if (old.p20t === payload.p20t && old.csrftoken === payload.csrftoken) {
        changed = false;
      }
    } catch {
      changed = true;
    }
  }

  fs.mkdirSync(path.dirname(tokenPath), { recursive: true });
  const tmpPath = `${tokenPath}.tmp.${process.pid}`;
  fs.writeFileSync(tmpPath, JSON.stringify(payload, null, 2) + "\n", {
    encoding: "utf8",
    mode: 0o600,
  });
  try {
    fs.chmodSync(tmpPath, 0o600);
  } catch {}
  fs.renameSync(tmpPath, tokenPath);
  try {
    fs.chmodSync(tokenPath, 0o600);
  } catch {}

  return {
    written: true,
    changed,
    expirationTimestamp: payload.expirationTimestamp || null,
    csrfSource: payload.csrfSource,
  };
}

export async function captureFromRunningBrowser({
  host = DEFAULT_CDP_HOST,
  port = DEFAULT_CDP_PORT,
  tokenPath = TOKEN_PATH,
  clearExpired = false,
  observedLiveCsrf = null,
  verifyLive = true,
} = {}) {
  const target = await getOrCreatePageTarget("binance.com", host, port);
  const cdp = new CdpClient(target.webSocketDebuggerUrl);
  await cdp.connect();
  try {
    await cdp.send("Network.enable");
    const creds = await extractCredentials(cdp, observedLiveCsrf);
    if (!creds.p20t || !isValidCsrf(creds.csrftoken)) {
      return {
        ok: false,
        reason: "missing_cookies",
        hasP20t: Boolean(creds.p20t),
        hasCsrf: isValidCsrf(creds.csrftoken),
        url: target.url || "",
      };
    }
    if (verifyLive) {
      const v = await verifyCredentialsLive(creds);
      if (!v.valid) {
        return {
          ok: false,
          reason: `live_verify_failed:${v.reason}`,
          hasP20t: true,
          hasCsrf: true,
          url: target.url || "",
        };
      }
    }
    const wr = writeTokenAtomic(creds, tokenPath);
    if (clearExpired && fs.existsSync(TOKEN_EXPIRED_PATH)) {
      fs.unlinkSync(TOKEN_EXPIRED_PATH);
    }
    return {
      ok: true,
      ...wr,
      verifiedLive: verifyLive,
      url: target.url || "",
      p20tLen: creds.p20t.length,
      csrfLen: creds.csrftoken.length,
    };
  } finally {
    cdp.close();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const clearExpired = process.argv.includes("--clear-expired");
  const skipVerify = process.argv.includes("--no-verify");
  captureFromRunningBrowser({ clearExpired, verifyLive: !skipVerify })
    .then((res) => {
      if (!res.ok) {
        console.error(
          `[capture_token] NOT READY (reason=${res.reason}, hasP20t=${res.hasP20t}, hasCsrf=${res.hasCsrf}, url=${res.url})`
        );
        process.exit(2);
      }
      const expStr = res.expirationTimestamp
        ? new Date(res.expirationTimestamp * 1000).toISOString()
        : "session";
      console.log(
        `[capture_token] OK -> ${TOKEN_PATH} (verified=${res.verifiedLive}, changed=${res.changed}, csrfSource=${res.csrfSource}, p20t_len=${res.p20tLen}, exp=${expStr})`
      );
    })
    .catch((err) => {
      console.error(`[capture_token] ERROR: ${err.message}`);
      process.exit(1);
    });
}
