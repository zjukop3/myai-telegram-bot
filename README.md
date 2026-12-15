# myai-telegram-bot

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-111111?style=flat-square"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-111111?style=flat-square">
  <a href="https://github.com/OWNER/myai-telegram-bot/actions"><img alt="CI" src="https://github.com/OWNER/myai-telegram-bot/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Telegram Bot API" src="https://img.shields.io/badge/telegram-26A5E4?style=flat-square&logo=telegram&logoColor=white">
  <img alt="Status: alpha" src="https://img.shields.io/badge/status-alpha-orange?style=flat-square">
</p>

<p align="center">
  <b>把你自己电脑上的 my-ai / Ollama 无审查模型，搬进 Telegram 私聊。</b><br>
  Talk to the uncensored model you already run locally — from any phone, anywhere.
</p>

> **生态补充项目 / Ecosystem add-on.**
> 本仓库是 [**51bodila/all-uncensored-ai**](https://github.com/51bodila/all-uncensored-ai)（`uai`）的**附属扩展**，不是它的替代品。
> `uai` 负责挑模型、装 Ollama、把 `my-ai` 建好；本项目只负责**把已经跑起来的模型接上 Telegram**。
> 如果你还没在本机跑起 `my-ai`，请先看主项目。

---

## 为什么要有这个项目

`uai` 让你在一台电脑上一条命令跑起最强的本地无审查模型，`my-ai` 就待在那台机器上。问题是：你不可能一直坐在那台电脑前面。

想在外面、在手机上、在地铁里问它一个“云端 AI 会拒绝”的问题，眼下只有两条路：装一个笨重的远程桌面，或者把端口直接暴露到公网（然后被扫）。

`myai-telegram-bot` 是第三条路：**Telegram 作为传输层**。bot 用出站长轮询连 Telegram，所以你不需要公网 IP、不需要开路由端口、不需要证书；聊天内容只在「你的手机 ↔ Telegram ↔ 你的电脑」之间流转，推理全程在你自己的 GPU 上，不经过任何第三方推理 API。私有、离线、随时随地。

## 特性

- 🔌 **零公网暴露** — 默认长轮询（outbound polling），NAT / 内网 / CGNAT 后面直接能跑
- ⚡ **流式输出** — 边生成边编辑消息，首字延迟 ≈ 本地模型的 TTFT
- 🧠 **上下文托管** — 每个 chat 独立会话历史，可配置轮数，`/reset` 一键清空
- 🔒 **白名单** — `ALLOWED_USER_IDS` 只放行你自己的 Telegram user id
- 🎛 **直连 Ollama API** — 不引入第二套推理栈，`num_ctx` / `temperature` 透传给 `/api/chat`
- 🩺 **自检** — `/status` 报告端点、模型是否已装入、已安装模型列表
- 🐍 **依赖极少** — 只有 `python-telegram-bot` 和 `httpx`
- 📱 **手机上也能用** — 只要电脑上的 Ollama 在跑，手机 Telegram 就是客户端

## 与主项目的关系

| | [all-uncensored-ai](https://github.com/51bodila/all-uncensored-ai) | myai-telegram-bot |
|---|---|---|
| 定位 | 检测硬件 / 选模型 / 装 Ollama / 调 `my-ai` | 把跑起来的模型接到 Telegram |
| 入口 | `uai` 命令 | `myai-telegram-bot` 命令 |
| 依赖 | 无（自举） | 需要已有的 `my-ai` 或任意 Ollama 端点 |
| 修改主项目 | — | 否（纯 HTTP 调 `/api/chat`） |

本项目**不**下载模型、**不**检测硬件、**不**安装 Ollama、**不**替代 `uai test`。它假设你已经跑过 `uai`（或自己 `ollama pull` + `ollama create my-ai`）。提 issue 前请先分清问题属于哪个仓库：模型选择、速度、显存 → 主项目；Telegram 侧收发、命令、会话 → 这里。

## 前置条件

- 一台已经能跑 `my-ai` 的电脑（Windows / macOS / Linux）
- Python 3.10+
- 一个 Telegram bot token（找 [@BotFather](https://t.me/BotFather) 发 `/newbot` 拿）

## 安装

```bash
git clone https://github.com/OWNER/myai-telegram-bot.git
cd myai-telegram-bot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

## 快速上手

1. 先确认本地模型活着：

```bash
ollama list              # 应该能看到 my-ai
ollama run my-ai "hi"    # 能回话就行
```

2. 不带白名单先跑一次，在 Telegram 里给 bot 发 `/id`，记下你的 user id。

3. 配置并启动：

```bash
export TELEGRAM_BOT_TOKEN="123456:ABC-DEF..."
export OLLAMA_HOST="http://127.0.0.1:11434"
export OLLAMA_MODEL="my-ai"
export NUM_CTX="32768"                # 别超过 `uai` 建模型时的上下文
export ALLOWED_USER_IDS="123456789"   # 你的 Telegram user id
myai-telegram-bot
```

4. 对着 bot 说话。`/reset` 清上下文，`/status` 看引擎状态。

Python 里直接调用核心模块：

```python
import asyncio
from myai_telegram_bot.ollama_client import OllamaClient

async def demo() -> None:
    async with OllamaClient(model="my-ai", num_ctx=32768) as client:
        print(await client.healthcheck())
        async for chunk in client.stream_chat([{"role": "user", "content": "用一句话解释本地推理"}]):
            print(chunk, end="", flush=True)

asyncio.run(demo())
```

## 配置项

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | —（必填） | @BotFather 给的 token |
| `OLLAMA_HOST` | `http://127.0.0.1:11434` | 本地 Ollama / my-ai 端点 |
| `OLLAMA_MODEL` | `my-ai` | 模型名，`ollama list` 里看到的那个 |
| `NUM_CTX` | `8192` | 上下文长度，与 `uai` 建模型时的一致 |
| `TEMPERATURE` | `0.7` | 采样温度 |
| `SYSTEM_PROMPT` | 内置 | 覆盖默认 system prompt |
| `HISTORY_TURNS` | `12` | 每个 chat 保留的对话轮数 |
| `ALLOWED_USER_IDS` | 空（放行所有人） | 逗号分隔的 Telegram user id 白名单 |
| `TELEGRAM_WEBHOOK_URL` | 空 | 设置后改用 webhook 模式 |
| `WEBHOOK_PORT` | `8080` | webhook 监听端口 |
| `TELEGRAM_WEBHOOK_SECRET` | 空 | webhook 的 `secret_token` |
| `LOG_LEVEL` | `INFO` | `DEBUG` 可看到每次消息编辑 |

## 内网穿透 / 公网访问

**默认不需要内网穿透。** 长轮询是 bot 主动 `getUpdates` 拉消息，你的电脑只需要**出站** HTTPS 到 `api.telegram.org`，不需要公网 IP、不需要端口映射、不需要 TLS 证书。手机在 4G/5G、电脑在 NAT 后面，一样能聊。

只有下面两种情况下才需要隧道：

**A. 你想用 webhook 模式**（更低延迟、不用常驻长连接）：

```bash
# 用 cloudflared 把本地 8080 暴露出去
cloudflared tunnel --url http://localhost:8080
# 假设拿到 https://random-words.trycloudflare.com

export TELEGRAM_BOT_TOKEN="..."
export TELEGRAM_WEBHOOK_URL="https://random-words.trycloudflare.com"
export TELEGRAM_WEBHOOK_SECRET="$(openssl rand -hex 16)"
export WEBHOOK_PORT=8080
myai-telegram-bot
```

`ngrok http 8080` 同理。

**B. 你想让别的设备也用这个 Ollama**（局域网里的平板，或另一台机器上的 bot）：

```bash
# 让 Ollama 监听所有网卡（默认只监听 127.0.0.1）
export OLLAMA_HOST=0.0.0.0:11434
ollama serve

# 只给可信网络用 cloudflared 开一条临时隧道
cloudflared tunnel --url http://localhost:11434
```

⚠️ 把 Ollama 暴露到公网等于把**无审查**模型开放给所有人，并消耗你的算力。除非你清楚在做什么，否则不要这么干；至少套一层 [Cloudflare Access](https://developers.cloudflare.com/cloudflare-one/policies/access/)。

## 常用命令

| 命令 | 作用 |
|---|---|
| `/start` | 显示端点、模型、上下文 |
| `/help` | 命令列表 |
| `/id` | 打印你的 Telegram user id（配置白名单用） |
| `/status` | 探测 Ollama，检查模型是否已装入 |
| `/model` | 当前模型 + 已安装模型列表 |
| `/reset` | 清空当前 chat 的对话历史 |

## 常见问题

**Q: bot 回 `cannot reach Ollama`？**
A: `OLLAMA_HOST` 不对，或 Ollama 没跑。本机先试 `curl http://127.0.0.1:11434/api/tags`。如果 bot 跑在 Docker 里，要用 `host.docker.internal`（macOS/Windows）或宿主 IP。

**Q: 回 `model 'my-ai' is not installed`？**
A: 先回主项目跑一遍 `uai`，或 `ollama create my-ai -f Modelfile`。`/model` 会列出实际装了哪些。

**Q: 为什么回复比本地 CLI 慢一点？**
A: Telegram 消息编辑有速率限制，`EDIT_INTERVAL`（默认 1.2s）控制刷新节奏。首字依然很快，后面是被节流过的。

**Q: 长对话被截断？**
A: `NUM_CTX` 设小了，或 `HISTORY_TURNS` 太大。两者要匹配：`NUM_CTX=32768` 配 `HISTORY_TURNS=12` 比较稳。

**Q: 消息太长发不出去（超 4096 字符）？**
A: 自动切分成多条发送，每片上限 `TELEGRAM_LIMIT=4000`。

**Q: 会不会把我的聊天内容发给 Telegram？**
A: 会经过 Telegram 服务器（这是它的传输层），但**推理**只在你的机器上跑，没有第三方推理 API 参与。要更严格就用局域网 WebUI。

## Roadmap

- [ ] 图片输入（Ollama vision 模型 + `telegram.Photo`）
- [ ] 语音消息 → whisper.cpp 本地转写 → 模型
- [ ] 多模型切换 `/use <model>`
- [ ] 每个 chat 独立 `NUM_CTX` 与 person
- [ ] `Dockerfile` + `docker compose` 一键起
- [ ] webhook + Cloudflare Access 模板
- [ ] 简单速率限制（防自己刷爆 GPU）

## 贡献

Issue / PR 欢迎。请标明问题属于本项目（Telegram 桥接层）还是主项目（模型选择、安装、速度）。涉及主项目行为请提到 [51bodila/all-uncensored-ai](https://github.com/51bodila/all-uncensored-ai)。

## License

MIT，见 [LICENSE](LICENSE)。与主项目保持一致。

---

# English

<p align="center">
  <b>Bring the uncensored model you already run locally into a Telegram private chat.</b>
</p>

> **Ecosystem add-on.** This repo is an **extension** of [**51bodila/all-uncensored-ai**](https://github.com/51bodila/all-uncensored-ai) (`uai`), not a replacement. `uai` picks the model, installs Ollama and builds `my-ai`; this project only **bridges the already-running model to Telegram**.

## Why this exists

`uai` gets you the strongest local uncensored model running with one command — and then `my-ai` sits on that one machine. You are not always sitting in front of it.

To ask it something a cloud model would refuse while you are out and about, you either remote-desktop into your box, or punch a hole in your router and hope nobody scans it. `myai-telegram-bot` is the third option: **Telegram as the transport**. The bot uses outbound long polling, so no public IP, no port forwarding, no TLS certificates. Chat flows phone ↔ Telegram ↔ your machine; inference stays on your GPU.

## Features

- **No ingress exposure** — long polling works behind NAT / CGNAT
- **Streaming** — the reply message is edited as tokens arrive
- **Per-chat context** — separate history per chat, `HISTORY_TURNS` bounded, `/reset` to clear
- **Allow-list** — `ALLOWED_USER_IDS` restricts the bot to your Telegram user id
- **Direct Ollama API** — `num_ctx` and `temperature` forwarded to `/api/chat`
- **Self-check** — `/status` probes the endpoint and reports installed models
- **Tiny dependency surface** — `python-telegram-bot` + `httpx`

## Relationship to the main project

This repo does **not** download models, benchmark hardware, install Ollama, or replace `uai test`. It assumes you already ran `uai` (or did `ollama pull` + `ollama create my-ai` yourself). Model quality, speed and VRAM issues belong to the main repo; Telegram delivery issues belong here.

## Install

```bash
git clone https://github.com/OWNER/myai-telegram-bot.git
cd myai-telegram-bot
python -m venv .venv && source .venv/bin/activate
pip install -e .
```

## Quick start

```bash
export TELEGRAM_BOT_TOKEN="123456:ABC-DEF..."
export OLLAMA_HOST="http://127.0.0.1:11434"
export OLLAMA_MODEL="my-ai"
export NUM_CTX="32768"
export ALLOWED_USER_IDS="123456789"
myai-telegram-bot
```

Send `/id` to the bot first if you do not know your Telegram user id. Then just talk to it. `/reset` clears context, `/status` checks the engine.

## Tunneling

Not needed by default. Long polling is outbound-only. You only need a tunnel if you switch to `TELEGRAM_WEBHOOK_URL` (e.g. `cloudflared tunnel --url http://localhost:8080`) or if you deliberately expose Ollama to other devices. Exposing an uncensored model to the internet means anyone can burn your GPU — put access control in front of it.

## Roadmap

- [ ] Vision input (Ollama vision models + `telegram.Photo`)
- [ ] Voice messages via local whisper.cpp transcription
- [ ] `/use <model>` runtime model switching
- [ ] Dockerfile + compose
- [ ] Webhook + Cloudflare Access template
- [ ] Rate limiting

## License

MIT — see [LICENSE](LICENSE). Same as the main project.
