/**
 * Minimal zero-bloat Chrome DevTools Protocol (CDP) client bound strictly to
 * 127.0.0.1 (never exposed externally). Uses Node built-in fetch + ws.
 */
import WebSocket from "ws";

export const DEFAULT_CDP_HOST = process.env.CDP_HOST || "127.0.0.1";
export const DEFAULT_CDP_PORT = Number(process.env.CDP_PORT || 9222);

function assertLocalHost(host) {
  if (host !== "127.0.0.1" && host !== "localhost" && host !== "[::1]") {
    throw new Error(`Refusing non-local CDP host: ${host} (must be 127.0.0.1)`);
  }
}

async function fetchLocalCdp(path, host, port, opts = {}) {
  assertLocalHost(host);
  const candidates = host === "127.0.0.1" ? ["127.0.0.1", "[::1]"] : [host];
  let lastErr = null;
  for (const h of candidates) {
    const url = `http://${h}:${port}${path}`;
    try {
      return await fetch(url, { signal: AbortSignal.timeout(5000), ...opts });
    } catch (e) {
      lastErr = e;
    }
  }
  throw lastErr;
}

export async function cdpGetJson(path, host = DEFAULT_CDP_HOST, port = DEFAULT_CDP_PORT) {
  const res = await fetchLocalCdp(path, host, port);
  if (!res.ok) {
    throw new Error(`CDP HTTP ${res.status} on http://${host}:${port}${path}`);
  }
  return res.json();
}

export async function listPageTargets(host = DEFAULT_CDP_HOST, port = DEFAULT_CDP_PORT) {
  const targets = await cdpGetJson("/json/list", host, port);
  return targets.filter((t) => t.type === "page" && t.webSocketDebuggerUrl);
}

export async function getOrCreatePageTarget(
  preferredUrlMatch = "binance.com",
  host = DEFAULT_CDP_HOST,
  port = DEFAULT_CDP_PORT
) {
  const pages = await listPageTargets(host, port);
  if (pages.length > 0) {
    const matched = pages.find((p) => (p.url || "").includes(preferredUrlMatch));
    return matched || pages[0];
  }
  const res = await fetchLocalCdp("/json/new?about:blank", host, port, {
    method: "PUT",
  });
  if (!res.ok) {
    throw new Error(`Failed to create new CDP page target: HTTP ${res.status}`);
  }
  return res.json();
}

export class CdpClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
  }

  async connect(timeoutMs = 8000) {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      const timer = setTimeout(() => {
        try { ws.close(); } catch {}
        reject(new Error(`CDP WebSocket connect timeout (${timeoutMs}ms)`));
      }, timeoutMs);

      ws.once("open", () => {
        clearTimeout(timer);
        this.ws = ws;
        resolve(this);
      });

      ws.once("error", (err) => {
        clearTimeout(timer);
        reject(err);
      });

      ws.on("message", (buf) => {
        let msg;
        try {
          msg = JSON.parse(buf.toString("utf8"));
        } catch {
          return;
        }
        if (msg.id && this.pending.has(msg.id)) {
          const { res, rej, timer: t } = this.pending.get(msg.id);
          clearTimeout(t);
          this.pending.delete(msg.id);
          if (msg.error) {
            rej(new Error(`CDP ${msg.error.code}: ${msg.error.message}`));
          } else {
            res(msg.result || {});
          }
          return;
        }
        if (msg.method && this.listeners.has(msg.method)) {
          for (const fn of this.listeners.get(msg.method)) {
            try { fn(msg.params || {}); } catch {}
          }
        }
      });

      ws.on("close", () => {
        for (const { rej, timer: t } of this.pending.values()) {
          clearTimeout(t);
          rej(new Error("CDP WebSocket closed"));
        }
        this.pending.clear();
      });
    });
  }

  on(method, fn) {
    if (!this.listeners.has(method)) this.listeners.set(method, new Set());
    this.listeners.get(method).add(fn);
    return () => this.listeners.get(method)?.delete(fn);
  }

  send(method, params = {}, timeoutMs = 15000) {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      return Promise.reject(new Error("CDP WebSocket is not open"));
    }
    const id = this.nextId++;
    return new Promise((res, rej) => {
      const timer = setTimeout(() => {
        this.pending.delete(id);
        rej(new Error(`CDP command timeout: ${method}`));
      }, timeoutMs);
      this.pending.set(id, { res, rej, timer });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  async evaluate(expression, awaitPromise = true) {
    const r = await this.send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise,
    });
    if (r.exceptionDetails) {
      const txt = r.exceptionDetails.exception?.description || r.exceptionDetails.text || "JS exception";
      throw new Error(`CDP evaluate error: ${txt}`);
    }
    return r.result ? r.result.value : undefined;
  }

  /**
   * Dispatches real mouse move + press + release events at viewport coordinates (x, y).
   * Needed for Binance's QR-code switch button which requires pointer/mouse events.
   */
  async realClick(x, y) {
    const rx = Math.round(x);
    const ry = Math.round(y);
    await this.send("Input.dispatchMouseEvent", {
      type: "mouseMoved",
      x: rx,
      y: ry,
      button: "none",
      buttons: 0,
    });
    await sleep(60);
    await this.send("Input.dispatchMouseEvent", {
      type: "mousePressed",
      x: rx,
      y: ry,
      button: "left",
      buttons: 1,
      clickCount: 1,
    });
    await sleep(55);
    await this.send("Input.dispatchMouseEvent", {
      type: "mouseReleased",
      x: rx,
      y: ry,
      button: "left",
      buttons: 0,
      clickCount: 1,
    });
  }

  close() {
    if (this.ws) {
      try { this.ws.close(); } catch {}
      this.ws = null;
    }
  }
}

export function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}
