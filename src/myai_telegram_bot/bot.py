"""myai-telegram-bot: talk to your local my-ai / Ollama model from Telegram.

Run with::

    export TELEGRAM_BOT_TOKEN="..."
    export OLLAMA_MODEL="my-ai"
    myai-telegram-bot

Environment variables are documented in README.md (section: 配置项).
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

from telegram import Update
from telegram.constants import ChatAction
from telegram.error import BadRequest
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from .ollama_client import OllamaClient, OllamaError

LOG = logging.getLogger("myai_telegram_bot")

TELEGRAM_LIMIT = 4000
EDIT_INTERVAL = 1.2
PLACEHOLDER = "\u23f3 thinking with your local model..."
DEFAULT_SYSTEM_PROMPT = (
    "You are the user's private assistant running on their own machine. "
    "Answer directly and completely. Skip preambles and disclaimers."
)

History = dict[int, list[dict[str, str]]]


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Settings:
    token: str
    ollama_host: str
    model: str
    num_ctx: int
    temperature: float
    system_prompt: str
    history_turns: int
    allowed_ids: frozenset[int]
    webhook_url: str
    webhook_secret: str
    webhook_port: int

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        if not token:
            raise SystemExit(
                "TELEGRAM_BOT_TOKEN is required. Create a bot with @BotFather and "
                "export the token (see README.md -> Quick start)."
            )

        raw_ids = os.getenv("ALLOWED_USER_IDS", "").replace(" ", "").strip()
        try:
            allowed = frozenset(int(part) for part in raw_ids.split(",") if part)
        except ValueError as exc:
            raise SystemExit(
                f"ALLOWED_USER_IDS must be comma separated integers, got {raw_ids!r}"
            ) from exc

        return cls(
            token=token,
            ollama_host=os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/"),
            model=os.getenv("OLLAMA_MODEL", "my-ai").strip() or "my-ai",
            num_ctx=int(os.getenv("NUM_CTX", "8192")),
            temperature=float(os.getenv("TEMPERATURE", "0.7")),
            system_prompt=os.getenv("SYSTEM_PROMPT", "").strip() or DEFAULT_SYSTEM_PROMPT,
            history_turns=max(1, int(os.getenv("HISTORY_TURNS", "12"))),
            allowed_ids=allowed,
            webhook_url=os.getenv("TELEGRAM_WEBHOOK_URL", "").strip(),
            webhook_secret=os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip(),
            webhook_port=int(os.getenv("WEBHOOK_PORT", "8080")),
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _render(text: str, *, streaming: bool = False) -> str:
    """Keep the visible tail of a growing reply inside Telegram's limit."""
    marker = " \u258c" if streaming else ""
    budget = TELEGRAM_LIMIT - len(marker) - 1
    body = text if len(text) <= budget else "\u2026" + text[-budget:]
    return body + marker


def _split(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Split long answers on paragraph or word boundaries."""
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    remaining = text
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip("\n")
    if remaining:
        parts.append(remaining)
    return parts


def _trim(history: list[dict[str, str]], turns: int) -> None:
    keep = max(1, turns) * 2
    if len(history) > keep:
        del history[: len(history) - keep]


async def _safe_edit(message, text: str) -> None:
    try:
        await message.edit_text(text)
    except BadRequest as exc:
        if "not modified" not in str(exc).lower():
            LOG.debug("message edit failed: %s", exc)


async def _guard(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    """Return True when this user is allowed to talk to the bot."""
    settings: Settings = context.application.bot_data["settings"]
    if not settings.allowed_ids:
        return True
    user = update.effective_user
    if user and user.id in settings.allowed_ids:
        return True
    if update.effective_message:
        shown = user.id if user else "unknown"
        await update.effective_message.reply_text(
            "\U0001f512 This bot is private.\n"
            f"Your Telegram user id is: {shown}\n"
            "Ask the owner to add it to ALLOWED_USER_IDS, then restart the bot."
        )
    return False


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


async def on_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update, context):
        return
    settings: Settings = context.application.bot_data["settings"]
    await update.effective_message.reply_text(
        "\U0001f44b Your local model is behind this bot.\n\n"
        f"Endpoint: {settings.ollama_host}\n"
        f"Model: {settings.model}\n"
        f"Context: {settings.num_ctx} tokens\n\n"
        "Just send a message to chat. /reset clears the context, /status checks the engine."
    )


async def on_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update, context):
        return
    await update.effective_message.reply_text(
        "/start  - endpoint and model summary\n"
        "/status - probe the Ollama endpoint\n"
        "/model  - active model and installed models\n"
        "/reset  - clear this chat's history\n"
        "/id     - print your Telegram user id\n\n"
        "Any other text is forwarded to your local model."
    )


async def on_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    chat = update.effective_chat
    await update.effective_message.reply_text(
        f"user_id: {user.id if user else 'unknown'}\n"
        f"chat_id: {chat.id if chat else 'unknown'}"
    )


async def on_reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update, context):
        return
    store: History = context.application.bot_data["history"]
    store.pop(update.effective_chat.id, None)
    await update.effective_message.reply_text("\U0001f9f9 Context cleared.")


async def on_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update, context):
        return
    client: OllamaClient = context.application.bot_data["client"]
    settings: Settings = context.application.bot_data["settings"]
    try:
        info = await client.healthcheck()
    except OllamaError as exc:
        await update.effective_message.reply_text(f"\u26a0\ufe0f {exc}")
        return

    installed = ", ".join(info["available"]) or "(none)"
    if info["model_present"]:
        head = f"\u2705 Endpoint up, model {settings.model!r} is installed."
    else:
        head = (
            f"\u26a0\ufe0f Endpoint up, but {settings.model!r} is not installed.\n"
            "Run `uai` from the main project, or `ollama create my-ai -f Modelfile`."
        )
    await update.effective_message.reply_text(
        f"{head}\n\nHost: {info['host']}\nInstalled: {installed}"
    )


async def on_model(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update, context):
        return
    client: OllamaClient = context.application.bot_data["client"]
    settings: Settings = context.application.bot_data["settings"]
    try:
        models = await client.list_models()
    except OllamaError as exc:
        await update.effective_message.reply_text(f"\u26a0\ufe0f {exc}")
        return
    await update.effective_message.reply_text(
        f"Active: {settings.model}\n"
        f"Context: {settings.num_ctx} tokens\n"
        f"Installed: {', '.join(models) or '(none)'}\n\n"
        "Change the model with the OLLAMA_MODEL environment variable and restart."
    )


# ---------------------------------------------------------------------------
# Free text -> streaming reply
# ---------------------------------------------------------------------------


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not await _guard(update, context):
        return

    message = update.effective_message
    prompt = (message.text or "").strip()
    if not prompt:
        return

    settings: Settings = context.application.bot_data["settings"]
    client: OllamaClient = context.application.bot_data["client"]
    store: History = context.application.bot_data["history"]

    chat_id = update.effective_chat.id
    history = store.setdefault(chat_id, [])
    history.append({"role": "user", "content": prompt})
    _trim(history, settings.history_turns)

    placeholder = await message.reply_text(PLACEHOLDER)
    buffer = ""
    last_edit = 0.0

    try:
        await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
        async for chunk in client.stream_chat(history):
            buffer += chunk
            now = time.monotonic()
            if now - last_edit >= EDIT_INTERVAL:
                last_edit = now
                await _safe_edit(placeholder, _render(buffer, streaming=True))
    except OllamaError as exc:
        LOG.warning("ollama error: %s", exc)
        history.pop()  # do not keep a failed turn in the context
        await _safe_edit(placeholder, f"\u26a0\ufe0f {exc}")
        return

    answer = buffer.strip() or "(the model returned an empty answer)"
    history.append({"role": "assistant", "content": answer})
    _trim(history, settings.history_turns)

    parts = _split(answer)
    await _safe_edit(placeholder, parts[0])
    for part in parts[1:]:
        await message.reply_text(part)


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------


async def _post_init(application: Application) -> None:
    client: OllamaClient = application.bot_data["client"]
    await client.start()
    try:
        info = await client.healthcheck()
    except OllamaError as exc:
        LOG.warning("Ollama not reachable yet: %s", exc)
        return
    if info["model_present"]:
        LOG.info("Connected to Ollama at %s, model %r ready.", info["host"], info["model"])
    else:
        LOG.warning(
            "Ollama is up at %s but %r is not installed. Installed: %s",
            info["host"],
            info["model"],
            ", ".join(info["available"]) or "(none)",
        )


async def _post_shutdown(application: Application) -> None:
    client: OllamaClient = application.bot_data.get("client")
    if client is not None:
        await client.aclose()


def build_application(settings: Settings) -> Application:
    application = (
        ApplicationBuilder()
        .token(settings.token)
        .post_init(_post_init)
        .post_shutdown(_post_shutdown)
        .build()
    )
    application.bot_data["settings"] = settings
    application.bot_data["client"] = OllamaClient(
        model=settings.model,
        host=settings.ollama_host,
        num_ctx=settings.num_ctx,
        temperature=settings.temperature,
        system_prompt=settings.system_prompt,
    )
    application.bot_data["history"] = {}

    application.add_handler(CommandHandler("start", on_start))
    application.add_handler(CommandHandler("help", on_help))
    application.add_handler(CommandHandler("id", on_id))
    application.add_handler(CommandHandler("reset", on_reset))
    application.add_handler(CommandHandler("status", on_status))
    application.add_handler(CommandHandler("model", on_model))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_message))
    return application


def main() -> None:
    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
    )
    settings = Settings.from_env()
    application = build_application(settings)

    if settings.webhook_url:
        base = settings.webhook_url.rstrip("/")
        LOG.info("Starting in webhook mode on port %s", settings.webhook_port)
        application.run_webhook(
            listen="0.0.0.0",
            port=settings.webhook_port,
            url_path=settings.token,
            webhook_url=f"{base}/{settings.token}",
            secret_token=settings.webhook_secret or None,
            drop_pending_updates=True,
        )
    else:
        LOG.info("Starting in long-polling mode (no ingress needed)")
        application.run_polling(
            allowed_updates=Update.ALL_TYPES,
            drop_pending_updates=True,
        )


if __name__ == "__main__":
    main()
