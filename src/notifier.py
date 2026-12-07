#!/usr/bin/env python3
"""
QQ Mail SMTP notification module (pure Python stdlib, async non-blocking,
with per-event cooldown anti-spam and inline PNG attachment support).

Reads config/email.json (gitignored). Safe no-op if disabled or unconfigured.
CLI usage (also called by Node session scripts):
    python3 src/notifier.py --event session_dead --subject "..." --body "..." --image runtime/qr_login.png
"""
import argparse
import json
import os
import smtplib
import ssl
import threading
import time
from datetime import datetime, timezone, timedelta
from email.header import Header
from email.mime.image import MIMEImage
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

CST = timezone(timedelta(hours=8))

DEFAULT_EMAIL_CFG = {
    "enabled": False,
    "smtp_host": "smtp.qq.com",
    "smtp_port": 465,
    "use_ssl": True,
    "sender": "",
    "auth_code": "",
    "recipients": [],
    "subject_prefix": "[事件合约实盘]",
    "timeout_sec": 15,
}


def _now_cst_str():
    return datetime.now(CST).strftime("%Y-%m-%d %H:%M:%S CST")


class EmailNotifier:
    def __init__(self, config_path):
        self.config_path = config_path
        self._lock = threading.Lock()
        self._cfg_cache = {"key": None, "cfg": dict(DEFAULT_EMAIL_CFG)}
        self._last_sent = {}  # cooldown_key -> epoch_sec

    def load_cfg(self):
        try:
            st = os.stat(self.config_path)
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            return dict(DEFAULT_EMAIL_CFG)
        if key == self._cfg_cache["key"]:
            return self._cfg_cache["cfg"]
        try:
            with open(self.config_path, encoding="utf-8") as f:
                raw = json.load(f)
            cfg = dict(DEFAULT_EMAIL_CFG)
            if isinstance(raw, dict):
                cfg.update(raw)
            if isinstance(cfg.get("recipients"), str):
                cfg["recipients"] = [x.strip() for x in cfg["recipients"].split(",") if x.strip()]
            self._cfg_cache["key"] = key
            self._cfg_cache["cfg"] = cfg
        except Exception:
            pass
        return self._cfg_cache["cfg"]

    def is_ready(self):
        cfg = self.load_cfg()
        return bool(
            cfg.get("enabled")
            and cfg.get("sender")
            and cfg.get("auth_code")
            and cfg.get("recipients")
        )

    def _check_cooldown(self, cooldown_key, cooldown_sec):
        if not cooldown_key or cooldown_sec <= 0:
            return True
        now = time.time()
        with self._lock:
            last = self._last_sent.get(cooldown_key, 0.0)
            if now - last < cooldown_sec:
                return False
            self._last_sent[cooldown_key] = now
            return True

    def build_message(self, cfg, subject, body_text, image_paths=None):
        prefix = str(cfg.get("subject_prefix") or "").strip()
        full_subject = f"{prefix} {subject}".strip() if prefix else subject
        sender = str(cfg["sender"]).strip()
        recipients = [str(r).strip() for r in cfg["recipients"] if str(r).strip()]

        valid_imgs = []
        for p in (image_paths or []):
            if p and os.path.isfile(p):
                valid_imgs.append(p)

        msg = MIMEMultipart("related")
        msg["From"] = sender
        msg["To"] = ", ".join(recipients)
        msg["Subject"] = Header(full_subject, "utf-8")

        footer = f"\n\n---\n发送时间：{_now_cst_str()}\n"
        text_full = body_text + footer

        alt = MIMEMultipart("alternative")
        alt.attach(MIMEText(text_full, "plain", "utf-8"))

        # Clean high-contrast HTML body so inline QR images render directly in QQ Mail App
        esc = (
            body_text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace("\n", "<br/>")
        )
        img_html = ""
        for idx, p in enumerate(valid_imgs):
            cid = f"img_{idx}"
            fname = os.path.basename(p)
            img_html += (
                f'<div style="margin:14px 0;">'
                f'<div style="font-size:12px;color:#475569;margin-bottom:6px;">附图：{fname}</div>'
                f'<img src="cid:{cid}" alt="{fname}" '
                f'style="max-width:340px;border:1px solid #cbd5e1;border-radius:8px;padding:6px;background:#ffffff;"/>'
                f"</div>"
            )
        html_body = (
            '<html><body style="font-family:-apple-system,BlinkMacSystemFont,Segoe UI,PingFang SC,sans-serif;'
            'color:#171717;background:#ffffff;line-height:1.6;font-size:14px;">'
            f"<div>{esc}</div>"
            f"{img_html}"
            f'<hr style="border:none;border-top:1px solid #e2e8f0;margin:16px 0;"/>'
            f'<div style="font-size:12px;color:#64748b;">发送时间：{_now_cst_str()}</div>'
            "</body></html>"
        )
        alt.attach(MIMEText(html_body, "html", "utf-8"))
        msg.attach(alt)

        for idx, p in enumerate(valid_imgs):
            with open(p, "rb") as f:
                data = f.read()
            img = MIMEImage(data)
            cid = f"img_{idx}"
            fname = os.path.basename(p)
            img.add_header("Content-ID", f"<{cid}>")
            img.add_header("Content-Disposition", "inline", filename=fname)
            msg.attach(img)

        return sender, recipients, msg

    def send_sync(self, subject, body_text, image_paths=None, cooldown_key=None, cooldown_sec=0, log_fn=None):
        cfg = self.load_cfg()
        if not (cfg.get("enabled") and cfg.get("sender") and cfg.get("auth_code") and cfg.get("recipients")):
            return False, "email_not_configured"
        if not self._check_cooldown(cooldown_key, cooldown_sec):
            return False, "cooldown_suppressed"

        sender, recipients, msg = self.build_message(cfg, subject, body_text, image_paths=image_paths)
        host = str(cfg.get("smtp_host", "smtp.qq.com"))
        port = int(cfg.get("smtp_port", 465))
        use_ssl = bool(cfg.get("use_ssl", True))
        timeout = float(cfg.get("timeout_sec", 15))
        auth_code = str(cfg["auth_code"])

        try:
            if use_ssl:
                ctx = ssl.create_default_context()
                with smtplib.SMTP_SSL(host, port, timeout=timeout, context=ctx) as srv:
                    srv.login(sender, auth_code)
                    srv.sendmail(sender, recipients, msg.as_string())
            else:
                with smtplib.SMTP(host, port, timeout=timeout) as srv:
                    srv.ehlo()
                    if cfg.get("starttls", False):
                        srv.starttls(context=ssl.create_default_context())
                        srv.ehlo()
                    if auth_code:
                        srv.login(sender, auth_code)
                    srv.sendmail(sender, recipients, msg.as_string())
            if log_fn:
                log_fn(f"email: sent '{subject}' to {len(recipients)} recipient(s)")
            return True, "sent"
        except Exception as e:
            if log_fn:
                log_fn(f"email: send failed ({type(e).__name__}: {e})")
            return False, f"{type(e).__name__}: {e}"

    def notify_async(self, subject, body_text, image_paths=None, cooldown_key=None, cooldown_sec=0, log_fn=None):
        """Non-blocking fire-and-forget notification (never stalls trading thread)."""
        cfg = self.load_cfg()
        if not (cfg.get("enabled") and cfg.get("sender") and cfg.get("auth_code") and cfg.get("recipients")):
            return False
        if not self._check_cooldown(cooldown_key, cooldown_sec):
            return False
        t = threading.Thread(
            target=self.send_sync,
            kwargs={
                "subject": subject,
                "body_text": body_text,
                "image_paths": list(image_paths) if image_paths else None,
                "cooldown_key": None,
                "cooldown_sec": 0,
                "log_fn": log_fn,
            },
            daemon=True,
            name="qq-mail-notify",
        )
        t.start()
        return True


def _cli():
    src_dir = os.path.dirname(os.path.abspath(__file__))
    base = os.path.dirname(src_dir) if os.path.basename(src_dir) == "src" else src_dir
    ap = argparse.ArgumentParser(description="Send QQ Email alert from event-engine-a90-live")
    ap.add_argument("--config", default=os.path.join(base, "config", "email.json"))
    ap.add_argument("--subject", required=True)
    ap.add_argument("--body", default="")
    ap.add_argument("--body-file", default=None)
    ap.add_argument("--image", action="append", default=[])
    ap.add_argument("--test", action="store_true", help="Send a test email to verify QQ SMTP config")
    args = ap.parse_args()

    body = args.body
    if args.body_file and os.path.isfile(args.body_file):
        with open(args.body_file, encoding="utf-8") as f:
            body = f.read()
    if args.test and not body:
        body = "这是一封测试邮件：您的币安事件合约实盘引擎（QQ 邮箱通知模块）已配置成功！"

    notifier = EmailNotifier(args.config)
    ok, detail = notifier.send_sync(args.subject, body, image_paths=args.image)
    print(f"[notifier] ok={ok} detail={detail}")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    _cli()
