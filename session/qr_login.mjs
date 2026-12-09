#!/usr/bin/env node
/**
 * qr_login.mjs
 *
 * Pure-human QR login flow over local CDP (127.0.0.1:9222):
 *   1. Connects to the locally running persistent-profile Chromium.
 *   2. Checks if already logged in (p20t present & not on login page).
 *   3. Navigates to https://accounts.binance.com/zh-CN/login.
 *   4. Uses a real CDP mouse event (mouseMoved -> mousePressed -> mouseReleased)
 *      on Binance's QR-code switch icon so the official QR code renders.
 *   5. Saves the QR screenshot to runtime/qr_login.png (and full page to
 *      runtime/login_screen.png) for the human owner to scan with the Binance App.
 *   6. Waits passively for the user to finish scanning (and any phone/browser
 *      2FA / verification step manually). Never touches passwords and never
 *      attempts to solve or bypass any verification challenge.
 *   7. Upon login, captures live csrftoken + p20t cookie and writes
 *      control/token.json (0600 permissions) atomically.
 */
import { execFile } from "node:child_process";
import crypto from "node:crypto";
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

const LOGIN_URL = process.env.BINANCE_LOGIN_URL || "https://accounts.binance.com/zh-CN/login";
const DASHBOARD_URL = "https://www.binance.com/en/my/dashboard";
const QR_PNG_PATH = path.join(PROJECT_ROOT, "runtime", "qr_login.png");
const PHONE_VERIFY_PNG_PATH = path.join(PROJECT_ROOT, "runtime", "phone_verify_qr.png");
const FULL_PNG_PATH = path.join(PROJECT_ROOT, "runtime", "login_screen.png");
const STATUS_PATH = path.join(PROJECT_ROOT, "runtime", "session_status.json");

const TIMEOUT_SEC = Number(process.env.QR_TIMEOUT_SEC || 180);
const NOTIFIER_PY = path.join(PROJECT_ROOT, "src", "notifier.py");

function sendEmailAsync(subject, body, imagePaths = []) {
  const pyBin = process.platform === "win32" ? "python" : "python3";
  const args = [NOTIFIER_PY, "--subject", subject, "--body", body];
  for (const img of imagePaths) {
    if (img && fs.existsSync(img)) args.push("--image", img);
  }
  execFile(pyBin, args, { timeout: 25_000 }, (err, stdout, stderr) => {
    if (err) {
      console.error(`[qr_login] email notice skipped/failed: ${(stderr || err.message).trim()}`);
    } else if (stdout) {
      console.log(`[qr_login] ${stdout.trim()}`);
    }
  });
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

/**
 * Finds the QR toggle button or an already-rendered QR code canvas/svg/img.
 * Returns { state: "qr_visible"|"need_click"|"not_found", box: {x,y,width,height}|null }.
 */
const LOCATE_QR_JS = `(() => {
  const isVis = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width > 16 && r.height > 16 && st.visibility !== "hidden" && st.display !== "none" && Number(st.opacity) > 0;
  };

  // 1) Check if an actual QR code canvas/img/svg (>= 120x120 roughly square) is already visible
  const qrCandidates = Array.from(document.querySelectorAll("canvas, img, svg")).filter((el) => {
    if (!isVis(el)) return false;
    const r = el.getBoundingClientRect();
    const ratio = r.width / Math.max(1, r.height);
    if (r.width < 110 || r.width > 340 || ratio < 0.8 || ratio > 1.25) return false;
    const cls = String(el.className || "") + " " + String(el.parentElement?.className || "");
    const alt = String(el.getAttribute("alt") || "");
    const tag = el.tagName.toLowerCase();
    return tag === "canvas" || /qr|code|scan/i.test(cls + " " + alt);
  });
  if (qrCandidates.length > 0) {
    const r = qrCandidates[0].getBoundingClientRect();
    return {
      state: "qr_visible",
      box: { x: r.x, y: r.y, width: r.width, height: r.height },
      url: location.href,
    };
  }

  // 2) Otherwise look for Binance's QR-login switch button (top-right icon or QR tab)
  const selectors = [
    '[data-bn-type="icon"][class*="qr"]',
    '[class*="qrcode"]',
    '[class*="qr-code"]',
    '[aria-label*="QR" i]',
    '[aria-label*="二维码"]',
    'button[class*="qr" i]',
    'svg[class*="qr" i]',
  ];
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (isVis(el)) {
      const r = el.getBoundingClientRect();
      return {
        state: "need_click",
        selector: sel,
        box: { x: r.x, y: r.y, width: r.width, height: r.height },
        url: location.href,
      };
    }
  }

  // 3) Fallback: button/clickable element containing QR text or small square icon next to login title
  const clickables = Array.from(document.querySelectorAll("button, a, div[role='button'], span, svg"));
  for (const el of clickables) {
    if (!isVis(el)) continue;
    const txt = (el.innerText || el.getAttribute("aria-label") || el.getAttribute("title") || "").trim();
    if (/^(qr|scan|二维码|扫码登录)$/i.test(txt) || /扫码|QR\s*code/i.test(txt)) {
      const r = el.getBoundingClientRect();
      if (r.width <= 260 && r.height <= 90) {
        return {
          state: "need_click",
          selector: "text:" + txt.slice(0, 24),
          box: { x: r.x, y: r.y, width: r.width, height: r.height },
          url: location.href,
        };
      }
    }
  }

  return { state: "not_found", box: null, url: location.href };
})()`;

const DETECT_STAY_SIGNED_IN_JS = `(() => {
  const url = String(location.href || "");
  const txt = (document.body?.innerText || "").slice(0, 1200);
  const isStayPage =
    url.includes("stay-signed-in") ||
    /保持登录状态|stay signed in/i.test(txt);
  if (!isStayPage) return { active: false, url };
  const isVis = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width > 10 && r.height > 10 && st.display !== "none" && st.visibility !== "hidden" && Number(st.opacity) > 0;
  };
  let dontShowBox = null;
  const chkCandidates = Array.from(document.querySelectorAll("input[type='checkbox'], [role='checkbox'], label"));
  for (const el of chkCandidates) {
    const labelTxt = (el.innerText || el.parentElement?.innerText || "").trim();
    if (/不再.*显示|don.?t show/i.test(labelTxt)) {
      const r = el.getBoundingClientRect();
      if (r.width > 4 && r.height > 4) {
        const checked = Boolean(el.checked || el.getAttribute("aria-checked") === "true");
        dontShowBox = { x: r.x + Math.min(12, r.width / 2), y: r.y + r.height / 2, checked };
        break;
      }
    }
  }
  const btns = Array.from(document.querySelectorAll("button")).filter(isVis);
  const yesBtn = btns.find((b) => /^(是|yes|继续|确认|保持登录)$/i.test((b.innerText || "").trim()));
  let yesBox = null;
  if (yesBtn) {
    const r = yesBtn.getBoundingClientRect();
    yesBox = { x: r.x + r.width / 2, y: r.y + r.height / 2, text: (yesBtn.innerText || "").trim() };
  }
  return { active: true, url, dontShowBox, yesBox };
})()`;

const DETECT_CHALLENGE_JS = `(() => {
  const txt = (document.body?.innerText || "").slice(0, 4000);
  // Check for security verification modal/iframe covering the center of the 1280x860 viewport
  const iframes = Array.from(document.querySelectorAll("iframe")).filter((f) => {
    const r = f.getBoundingClientRect();
    const st = getComputedStyle(f);
    return r.width >= 300 && r.height >= 300 && st.display !== "none" && st.visibility !== "hidden" && Number(st.opacity) > 0;
  });
  const overlays = Array.from(document.querySelectorAll("[role='dialog'], [class*='modal' i], [class*='verify' i], [class*='bnc-modal' i]")).filter((el) => {
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    return r.width >= 320 && r.height >= 320 && st.display !== "none" && st.visibility !== "hidden" && Number(st.opacity) > 0;
  });
  const hasModalOverlay = iframes.length > 0 || overlays.length > 0;
  const hasCaptcha = hasModalOverlay || /security verification|人机验证|安全验证|手机验证|当前设备验证|滑动|captcha|verify you are human|puzzle|人脸/i.test(txt);
  const expiredQr = /expired|已过期|刷新二维码|refresh/i.test(txt);
  return { hasCaptcha, hasModalOverlay, iframeCount: iframes.length, expiredQr, url: location.href, title: document.title };
})()`;

async function savePhoneVerifyModalCrop(cdp) {
  fs.mkdirSync(path.dirname(PHONE_VERIFY_PNG_PATH), { recursive: true });
  // Centered Binance security verification modal on 1280x860 viewport
  const shot = await cdp.send("Page.captureScreenshot", {
    format: "png",
    clip: { x: 420, y: 75, width: 440, height: 540, scale: 2 },
  });
  fs.writeFileSync(PHONE_VERIFY_PNG_PATH, Buffer.from(shot.data, "base64"));
}

async function saveScreenshots(cdp, qrBox = null) {
  fs.mkdirSync(path.dirname(FULL_PNG_PATH), { recursive: true });

  const full = await cdp.send("Page.captureScreenshot", { format: "png" });
  const fullBuf = Buffer.from(full.data, "base64");
  fs.writeFileSync(FULL_PNG_PATH, fullBuf);

  if (qrBox && qrBox.width > 40 && qrBox.height > 40) {
    const pad = 28;
    const clip = {
      x: Math.max(0, Math.floor(qrBox.x - pad)),
      y: Math.max(0, Math.floor(qrBox.y - pad)),
      width: Math.ceil(qrBox.width + pad * 2),
      height: Math.ceil(qrBox.height + pad * 2),
      scale: 2,
    };
    const qrShot = await cdp.send("Page.captureScreenshot", { format: "png", clip });
    const qrBuf = Buffer.from(qrShot.data, "base64");
    fs.writeFileSync(QR_PNG_PATH, qrBuf);
    return crypto.createHash("sha256").update(qrBuf).digest("hex").slice(0, 12);
  }

  // Fallback: save full screenshot to QR_PNG_PATH as well so caller always has a fresh image
  fs.writeFileSync(QR_PNG_PATH, fullBuf);
  return crypto.createHash("sha256").update(fullBuf).digest("hex").slice(0, 12);
}

export async function runQrLogin({
  host = DEFAULT_CDP_HOST,
  port = DEFAULT_CDP_PORT,
  timeoutSec = TIMEOUT_SEC,
  clearExpired = true,
  forceLogin = false,
  emailQr = false,
  reason = "manual",
} = {}) {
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
    await cdp.send("Emulation.setDeviceMetricsOverride", {
      width: 1280,
      height: 860,
      deviceScaleFactor: 1,
      mobile: false,
    });

    // Fast check: already logged in?
    if (!forceLogin) {
      const existing = await extractCredentials(cdp, observedLiveCsrf);
      if (existing.p20t && existing.csrftoken && !(target.url || "").includes("accounts.binance.com")) {
        const wr = writeTokenAtomic(existing, TOKEN_PATH);
        if (clearExpired && fs.existsSync(TOKEN_EXPIRED_PATH)) {
          fs.unlinkSync(TOKEN_EXPIRED_PATH);
        }
        writeStatus({
          status: "logged_in",
          url: target.url || "",
          expirationTimestamp: wr.expirationTimestamp,
          csrfSource: wr.csrfSource,
        });
        console.log(`[qr_login] Already logged in! Captured -> ${TOKEN_PATH}`);
        return { ok: true, alreadyLoggedIn: true, ...wr };
      }
    }

    writeStatus({ status: "awaiting_qr_scan", loginUrl: LOGIN_URL });
    console.log(`[qr_login] Opening ${LOGIN_URL} ...`);
    await cdp.send("Page.navigate", { url: LOGIN_URL });
    await sleep(3500);

    // Dismiss cookie banner if present so viewport is clean
    const cookieBtn = await cdp.evaluate(`(() => {
      const b = Array.from(document.querySelectorAll("button")).find(
        (x) => /接受所有|Accept All/i.test(x.innerText || "")
      );
      if (!b) return null;
      const r = b.getBoundingClientRect();
      return r.width > 10 ? { x: r.x + r.width / 2, y: r.y + r.height / 2 } : null;
    })()`);
    if (cookieBtn) {
      await cdp.realClick(cookieBtn.x, cookieBtn.y);
      await sleep(700);
    }

    // Reveal QR code: click toggle AT MOST ONCE (clicking twice toggles it back off!),
    // then wait up to 8s for Binance's QR <canvas> to finish loading.
    let qrBox = null;
    let clickedToggle = false;
    for (let attempt = 1; attempt <= 10; attempt++) {
      const loc = await cdp.evaluate(LOCATE_QR_JS);
      if (loc.state === "qr_visible") {
        qrBox = loc.box;
        console.log(`[qr_login] QR code visible on check ${attempt} (${Math.round(qrBox.width)}x${Math.round(qrBox.height)}).`);
        break;
      }
      if (loc.state === "need_click" && loc.box && !clickedToggle) {
        clickedToggle = true;
        const cx = loc.box.x + loc.box.width / 2;
        const cy = loc.box.y + loc.box.height / 2;
        console.log(`[qr_login] Dispatching single real mouse click on QR toggle (${loc.selector}) at (${Math.round(cx)}, ${Math.round(cy)}) ...`);
        await cdp.realClick(cx, cy);
        await sleep(2500);
      } else {
        await sleep(900);
      }
    }

    let lastHash = await saveScreenshots(cdp, qrBox);
    let lastQrEmailTs = Date.now();
    console.log(`[qr_login] QR screenshot saved -> ${QR_PNG_PATH}`);
    console.log(`[qr_login] Full login screenshot -> ${FULL_PNG_PATH}`);
    console.log(`[qr_login] Please open your Binance mobile App and scan the QR code (waiting up to ${timeoutSec}s)...`);
    if (emailQr && qrBox) {
      sendEmailAsync(
        "第一步：币安会话需重登，请手机扫码（附登录二维码）",
        `检测到币安登录会话失效（原因：${reason}），实盘已自动停发保护。\n\n请打开手机【币安 App】扫描下方二维码确认登录。\n如扫码后币安弹出“人脸安全验证”，系统会自动为您切换为“手机验证”并立刻再发一封带刷脸二维码的邮件！`,
        [QR_PNG_PATH]
      );
    }

    const deadline = Date.now() + timeoutSec * 1000;
    let challengeHandled = false;
    let lastStayClickTs = 0;

    while (Date.now() < deadline) {
      await sleep(2000);

      const creds = await extractCredentials(cdp, observedLiveCsrf);
      const curUrl = await cdp.evaluate("location.href");
      const onLoginPage = String(curUrl || "").includes("accounts.binance.com");

      // Handle Binance's post-scan "Stay signed in (5 days)?" confirmation screen
      if (onLoginPage && Date.now() - lastStayClickTs >= 6000) {
        const stay = await cdp.evaluate(DETECT_STAY_SIGNED_IN_JS);
        if (stay && stay.active && stay.yesBox) {
          lastStayClickTs = Date.now();
          if (stay.dontShowBox && !stay.dontShowBox.checked) {
            await cdp.realClick(stay.dontShowBox.x, stay.dontShowBox.y);
            await sleep(400);
          }
          console.log(
            `[qr_login] Stay-signed-in prompt detected (${stay.url}) -> clicking "${stay.yesBox.text}" (5-day persistent session)...`
          );
          await cdp.realClick(stay.yesBox.x, stay.yesBox.y);
          await sleep(3000);
          continue;
        }
      }

      if (creds.p20t && !onLoginPage) {
        console.log(`[qr_login] Login detected! URL=${curUrl}. Verifying credentials on dashboard...`);
        await cdp.send("Page.navigate", { url: DASHBOARD_URL });
        await sleep(3500);
        const finalCreds = await extractCredentials(cdp, observedLiveCsrf);
        const v = await verifyCredentialsLive(finalCreds);
        if (!v.valid) {
          console.log(`[qr_login] Credentials not yet valid (${v.reason}), waiting...`);
          continue;
        }
        const wr = writeTokenAtomic(finalCreds, TOKEN_PATH);
        if (clearExpired && fs.existsSync(TOKEN_EXPIRED_PATH)) {
          fs.unlinkSync(TOKEN_EXPIRED_PATH);
        }
        writeStatus({
          status: "logged_in",
          url: await cdp.evaluate("location.href"),
          expirationTimestamp: wr.expirationTimestamp,
          csrfSource: wr.csrfSource,
        });
        console.log(
          `[qr_login] SUCCESS -> ${TOKEN_PATH} (verified=true, csrfSource=${wr.csrfSource}, exp=${
            wr.expirationTimestamp ? new Date(wr.expirationTimestamp * 1000).toISOString() : "session"
          })`
        );
        if (emailQr) {
          sendEmailAsync(
            "✅ 币安扫码登录成功，实盘凭据已验真并自动恢复",
            `已验真通过（HTTP 200）并写入最新 control/token.json（csrf来源：${wr.csrfSource}），同时清除 TOKEN_EXPIRED 停发标记。\n系统正在切回轻量 chrome-headless-shell 保活并恢复实盘运行。`
          );
        }
        return { ok: true, alreadyLoggedIn: false, ...wr };
      }

      const chk = await cdp.evaluate(DETECT_CHALLENGE_JS);
      if (chk.hasCaptcha) {
        if (!challengeHandled) {
          challengeHandled = true;
          writeStatus({ status: "manual_verification_required", url: chk.url });
          console.log(
            "[qr_login] Security verification modal detected! Switching to 'Phone Verification' so owner can scan face-verify QR on mobile App..."
          );
          // Click "手机验证" in the centered Binance verification modal (1280x860 viewport)
          await sleep(1000);
          await cdp.realClick(640, 380);
          await sleep(3200);
          await savePhoneVerifyModalCrop(cdp);
          await saveScreenshots(cdp, null);
          console.log(`[qr_login] Phone verification QR saved -> ${PHONE_VERIFY_PNG_PATH}`);
          if (emailQr) {
            sendEmailAsync(
              "第二步：请用手机币安 App 扫下方二维码完成人脸验证",
              `您已扫完第一步登录码，币安要求进行二次人脸安全验证。\n系统已自动为您切到「手机验证」模式，请直接用手机【币安 App】扫描下方二维码完成刷脸确认（通过后将自动恢复实盘）。`,
              [PHONE_VERIFY_PNG_PATH]
            );
          }
        }
        // Never crop/email the obscured login QR canvas underneath while a verification modal is open!
        continue;
      }

      // Only refresh & email login QR when NO verification modal is open and at least 55s elapsed
      const loc = await cdp.evaluate(LOCATE_QR_JS);
      if (loc.state === "qr_visible" && !challengeHandled) {
        const h = await saveScreenshots(cdp, loc.box);
        if (h !== lastHash && Date.now() - lastQrEmailTs >= 55_000) {
          lastHash = h;
          lastQrEmailTs = Date.now();
          console.log(`[qr_login] QR code refreshed -> ${QR_PNG_PATH} (hash=${h})`);
          if (emailQr) {
            sendEmailAsync(
              "币安登录二维码已刷新，请扫最新码",
              `上一张登录二维码已过期刷新，请用手机币安 App 扫描下方最新二维码完成登录。`,
              [QR_PNG_PATH]
            );
          }
        }
      }
    }

    writeStatus({ status: "qr_login_timeout" });
    if (emailQr) {
      sendEmailAsync(
        "提醒：本次币安扫码登录已超时，实盘仍处于暂停状态",
        `等待 ${timeoutSec} 秒未检测到扫码完成，实盘将继续保持安全停发（TOKEN_EXPIRED）。\n需要恢复时请在服务器执行 session/auto_relogin_qr.sh 重新获取二维码。`
      );
    }
    throw new Error(`QR login timed out after ${timeoutSec}s without p20t cookie`);
  } finally {
    offReq();
    cdp.close();
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const forceLogin = process.argv.includes("--force");
  const keepExpired = process.argv.includes("--keep-expired");
  const emailQr = process.argv.includes("--email-qr");
  const reasonIdx = process.argv.indexOf("--reason");
  const reason = reasonIdx >= 0 && process.argv[reasonIdx + 1] ? process.argv[reasonIdx + 1] : "manual";
  runQrLogin({ forceLogin, clearExpired: !keepExpired, emailQr, reason })
    .then(() => process.exit(0))
    .catch((err) => {
      console.error(`[qr_login] FAILED: ${err.message}`);
      process.exit(1);
    });
}
