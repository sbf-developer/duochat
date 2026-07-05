"""Shared chatbot conversation engine for CLI and web UI."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

import requests

OLLAMA_URL = "http://localhost:11434/api/chat"
REASONING_TAG = "redacted_reasoning"


@dataclass
class Bot:
    name: str
    model: str
    system: str
    color: str


@dataclass
class Turn:
    speaker: str
    content: str
    model: str = ""


@dataclass
class ConversationConfig:
    bot_a_name: str = "Alice"
    bot_b_name: str = "Bob"
    bot_a_model: str = "qwen2.5:3b"
    bot_b_model: str = "qwen2.5:3b"
    seed: str = "What is the most interesting question humans have never answered?"
    max_history: int = 20
    delay: float = 0.0
    timeout: int = 300


def strip_thinking(text: str) -> str:
    open_tag = f"<{REASONING_TAG}>"
    close_tag = f"</{REASONING_TAG}>"
    pattern = re.compile(
        re.escape(open_tag) + r".*?" + re.escape(close_tag),
        re.DOTALL | re.IGNORECASE,
    )
    cleaned = pattern.sub("", text).strip()
    return cleaned or text.strip()


def build_messages(bot: Bot, history: list[Turn]) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = [{"role": "system", "content": bot.system}]
    for turn in history:
        if turn.speaker == bot.name:
            messages.append({"role": "assistant", "content": turn.content})
        else:
            messages.append({"role": "user", "content": turn.content})
    return messages


def chat(bot: Bot, history: list[Turn], timeout: int) -> str:
    payload = {
        "model": bot.model,
        "messages": build_messages(bot, history),
        "stream": False,
    }
    response = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
    response.raise_for_status()
    content = response.json()["message"]["content"]
    return strip_thinking(content)


def trim_history(history: list[Turn], max_history: int) -> list[Turn]:
    if max_history <= 0 or len(history) <= max_history:
        return history
    return history[-max_history:]


def make_bots(config: ConversationConfig) -> tuple[Bot, Bot]:
    bot_a = Bot(
        name=config.bot_a_name,
        model=config.bot_a_model,
        color="cyan",
        system=(
            f"You are {config.bot_a_name}, a curious conversationalist in a dialogue "
            f"with {config.bot_b_name}. Reply in 2-4 sentences. Ask follow-up questions, "
            "build on what was said, and stay on topic. Do not mention being an AI."
        ),
    )
    bot_b = Bot(
        name=config.bot_b_name,
        model=config.bot_b_model,
        color="green",
        system=(
            f"You are {config.bot_b_name}, a thoughtful conversationalist in a dialogue "
            f"with {config.bot_a_name}. Reply in 2-4 sentences. Challenge ideas politely, "
            "offer new angles, and keep the conversation moving. Do not mention being an AI."
        ),
    )
    return bot_a, bot_b


def list_ollama_models() -> list[str]:
    response = requests.get("http://localhost:11434/api/tags", timeout=5)
    response.raise_for_status()
    return [item["name"] for item in response.json().get("models", [])]


def check_ollama(models: list[str]) -> list[str]:
    try:
        installed = set(list_ollama_models())
    except requests.RequestException as exc:
        raise RuntimeError(
            "Cannot reach Ollama at http://localhost:11434. Start it with: ollama serve"
        ) from exc

    return [model for model in models if model not in installed]


def run_conversation(
    config: ConversationConfig,
    *,
    should_stop: Callable[[], bool],
    on_turn: Callable[[Turn, int, Bot], None],
    on_typing: Callable[[Bot, int], None] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> None:
    bot_a, bot_b = make_bots(config)
    missing = check_ollama([bot_a.model, bot_b.model])
    if missing:
        raise RuntimeError(f"Missing Ollama models: {', '.join(missing)}")

    history: list[Turn] = [
        Turn(speaker=bot_a.name, content=config.seed, model=bot_a.model)
    ]
    turn_number = 1
    on_turn(history[-1], turn_number, bot_a)

    next_bot = bot_b
    while not should_stop():
        if config.delay > 0 and sleep:
            sleep(config.delay)
        if should_stop():
            break

        if on_typing:
            on_typing(next_bot, turn_number + 1)

        context = trim_history(history, config.max_history)
        reply = chat(next_bot, context, config.timeout)

        turn_number += 1
        turn = Turn(speaker=next_bot.name, content=reply, model=next_bot.model)
        history.append(turn)
        on_turn(turn, turn_number, next_bot)

        next_bot = bot_a if next_bot is bot_b else bot_b
