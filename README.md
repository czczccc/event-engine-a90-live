# Event-Engine A90 Live（动态三层闭环版）

面向 Binance BTCUSDT / ETHUSDT 事件合约的自动化交易引擎（正式版：`a90-20261207-dynamic3l`，统一采用 **标准档 `10 / 20 / 50 U` + 快/中/慢三层动态闭环**）。

## 目录结构

```text
event-engine-a90-live/
├── run.py                  # 统一启动入口：python3 run.py
├── README.md               # 本说明文档
├── .gitignore              # Git 忽略规则（屏蔽密钥/日志/运行时状态）
├── src/                    # 核心源代码
│   ├── engine.py           # 交易引擎（含秒级 WS 直发、a90 波动率过滤、仲裁对账）
│   ├── dynamic_loop.py     # 三层动态闭环控制器（快层半仓/熔断 + 中层影子账本/日报 + 慢层14天换血）
│   ├── ta_structure_port.py# 技术形态结构模块
│   └── merge_lastbet.py    # 冷却种子合并工具
├── config/                 # 策略配置与分档表（热读取，改完无需重启）
│   ├── config.json         # 主配置（档位 10/20/50U、极速直发开关、治理开关）
│   ├── tier_state.json     # 策略三档名单
│   ├── fixed_c_map_v6.json # 静态分档映射表
│   └── DISABLE_CELLS       # 禁用策略名单（当前已停用 v4_56）
├── control/                # 实盘开关、凭证与自动熔断标记
│   ├── ARM                 # 实盘总开关（删掉即进入纯模拟盘）
│   └── (token.json / HALT / DISABLE_60M / TOKEN_EXPIRED 均放此目录)
├── data/                   # 公开历史行情缓存与秒级种子（不含个人账号数据）
├── runtime/                # 自动生成的运行状态（state.json / daily_counters_v52.json）
├── logs/                   # 每日 JSONL 审计日志（journal-YYYY-MM-DD.jsonl）
├── deploy/                 # 服务器部署配置
│   ├── event-engine-a90-live.service
│   ├── binance-browser.service
│   └── binance-keepalive.service
├── session/                # 纯人工扫码登录、CDP 凭据导出与轻量保活
│   ├── browser_ctl.sh      # 双档浏览器切换（全功能 Chrome 登录 / headless-shell 常驻）
│   ├── qr_login.mjs        # 手机币安扫码登录（真实鼠标出码 + 截码 + 等待人工确认）
│   ├── capture_token.mjs   # CDP 导出 p20t/csrftoken -> control/token.json (0600)
│   └── token_keepalive.mjs # 定时轻量切页保活 + 掉线写 TOKEN_EXPIRED 停发
├── docs/                   # 实盘环境与回测校准文档
│   └── PRODUCTION_CALIBRATION.md  # 币安 +1s 锁价、实盘 vs 回测差异清单
└── tools/                  # 本地极速回测与换血工具（不参与实盘运行）
    └── fast_backtest.py    # 两段式极速回测（默认 --delay 2s 含币安 +1s 锁价，<0.2 秒/次）
```

## 核心配置开关（`config/config.json`）

| 配置项 | 当前值 | 说明 |
| :--- | :---: | :--- |
| `FAST_PATH_ENABLED` | `true` | 开启盘中秒级直发（`fbk` 触线 & `ETH` 1s WS 脉冲 1 秒内发单）+ 异步余额缓存 |
| `GOV_FLIP_ORDERS` | `false` | `U30 / D30` 只拦截逆势单，不发反手追单（改 `true` 可恢复） |
| `CLOSE_DELAY_SEC` | `1.5` | 收盘确认类策略等待秒数（原 5 秒） |
| `VOL_GATE_ENABLED` | `true` | 开启波动率门控（默认由三层闭环滚动 `p75 / p90` 动态接管；`VOL_GATE_T` 仅作冷启动兜底） |
| `tiering.stakes_u` | `[10, 20, 50]` | 唯一正式标准档位（`0/1/2` 档为 `10/20/50 U`；高波 `p75~p90` 自动减半为 `5/10/25 U`） |
| `dynamic_loop.enabled` | `true` | 开启快/中/慢三层动态闭环（正式生产主架构） |
| `dynamic_loop.auto_apply` | `true` | 每 14 天自动热更新新分档、软停/影子复活名单及波动率 `p75 / p90` 阈值 |
| `dynamic_loop.vol_half_q` | `0.75` | 波动率超过近 60 天未过滤 75 分位时自动减半（`5/10/25 U`） |
| `dynamic_loop.vol_stop_q` | `0.90` | 波动率超过近 60 天未过滤 90 分位时极端空仓避险 |
| `dynamic_loop.emergency_daily_stop_pct` | `0.15` | 极端单日实盘亏损达到 15% 触发当日防爆仓熔断，次日 UTC 00:00 自动恢复 |
| `dynamic_loop.soft_disable_ev_pct` / `revive_ev_pct` | `-3.0` / `+0.5` | 近 60 天 `EV < -3%`（≥15 单）自动软停；影子账本回到 `≥ +0.5%` 自动复活 |

## 百分比安全气囊（`dynamic_loop.pct_airbag`，默认关闭）

开启后优先于 7 档 `equity_ladder`：

- **基准净值 `anchor_eq`**：总净值（可用余额 + 在途本金）一跌破基准，基准立刻降到当前净值；只有过去 `up_hold_days`（默认 3）天的最低净值高于基准、且已观察满 3 天，才把基准抬到这个最低值。引擎每分钟采样一次净值，状态持久化在 `runtime/dynamic_state.json`（重启不丢窗口）。
- **三档注额**：`anchor_eq × top_pct% × [0.2, 0.4, 1.0]`，四舍五入后卡在 `[5, 250] U`；遇 G1b 高波再半仓（保底 5U）。
- **`top_pct` 是百分数**（`0.8` = 0.8%），硬上限 `1.0`，超出或配置写错一律视为关闭（不会误开重仓）。
- 热重载：改 `config.json` 即生效；journal 记录 `PCT_AIRBAG_INIT` / `PCT_AIRBAG_SHIFT`，下单记录带 `anchor_eq` 与 `tiering_mode=pct_airbag:...`。
- 回测：`python tools/fast_backtest.py run --cache 2026_ytd --from 2026-01-01 --to 2026-12-31 --bankroll 5000 --pct-airbag 0.8`（`--pct-hold-days` 可调）。
- **7 档选比例（叠加模式）**：`pct_airbag.ladder_top_pcts` 给 7 档各配一个最高档比例（默认 `[0.5,0.5,0.5,0.8,0.8,1.0,1.0]`，即 L0～L2 用 0.5%、L3～L4 用 0.8%、L5～L6 用 1.0%），并同时打开 `equity_ladder.enabled` 时生效：7 档按净值秒降 / 站稳 3 天升档决定用哪套比例，百分比气囊按基准净值算具体金额。回测：`--pct-ladder-map 0.5,0.5,0.5,0.8,0.8,1.0,1.0`。
- 单测：`python -m unittest discover -s tests -v`。

## 常用操作

* **纯模拟盘启动**：确保 `control/token.json` 不存在（或临时删掉 `control/ARM`），运行 `python3 run.py`。
* **开启实盘**：放好 `control/token.json` 与 `/root/.binance/api.json`，确认 `control/ARM` 存在且无 `HALT` / `TOKEN_EXPIRED`。
* **恢复或禁用单个策略**：直接编辑 `config/DISABLE_CELLS`（一行一个策略名，热生效）。
