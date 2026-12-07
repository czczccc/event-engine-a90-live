# Binance Web 会话管理（纯人工扫码登录 + CDP 凭据导出 + 轻量保活）

遵循**「登录纯人工、保活轻切页、下单拿复印件、失活即停发」**四项原则：
- **CDP 端口仅绑定本机 `127.0.0.1:9222`**，绝不对外网暴露；
- **全程不碰账号密码、不自动尝试登录、不绕过任何验证**；
- `control/token.json` 原子写入且强制 `0600` 权限，日志绝不打印凭据明文。

---

## 1. VPS 首次安装（Ubuntu/Debian, 建议 2C4G）

```bash
cd /opt/event-engine-a90-live/session
npm install --omit=dev

# 安装 Playwright 配套的全功能 Chromium + 轻量 chrome-headless-shell 及系统依赖
npx playwright install --with-deps chromium chromium-headless-shell
chmod +x browser_ctl.sh
```

---

## 2. 人工手机扫码登录流程（首次或会话过期重登）

```bash
cd /opt/event-engine-a90-live/session

# ① 停止常驻保活，切到全功能 Chrome（复用同一持久化 profile）
sudo systemctl stop binance-keepalive.service binance-browser.service 2>/dev/null || true
./browser_ctl.sh start-login

# ② 打开登录页、真实鼠标点击出二维码并保存截图到 runtime/qr_login.png
node qr_login.mjs
```

- 将生成的 `runtime/qr_login.png` 拉取查看，用你本人手机上的 **币安 App 扫码确认**（若币安要求二次核验/人脸，也由你本人在手机上完成）。
- 登录完成后，脚本会自动把 `p20t` 与 `csrftoken` 原子写入 `control/token.json`（`0600` 权限），并清除旧的 `control/TOKEN_EXPIRED`。

---

## 3. 登录成功后切回轻量保活常驻

```bash
cd /opt/event-engine-a90-live/session

# 平滑停止全功能 Chrome（确保 Cookie 完整落盘），再启动轻量 chrome-headless-shell + 保活守护
./browser_ctl.sh stop
sudo cp ../deploy/binance-browser.service ../deploy/binance-keepalive.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now binance-browser.service binance-keepalive.service

# 检查状态与内存
./browser_ctl.sh status
sudo journalctl -u binance-keepalive.service -n 20 --no-pager
```

---

## 4. 常用手动命令

```bash
# 手动从正在运行的浏览器抄一次凭据到 control/token.json
node capture_token.mjs --clear-expired

# 单次测试保活巡检（不常驻）
node token_keepalive.mjs --once

# 查看会话实时状态
cat ../runtime/session_status.json
```
