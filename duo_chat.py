#!/usr/bin/env python3
"""CLI entry point for two local Ollama chatbots talking forever."""

from __future__ import annotations

import argparse
import json
import signal
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from chat_engine import Bot, ConversationConfig, Turn, run_conversation

console = Console()
running = True


def handle_interrupt(_signum: int, _frame: Any) -> None:
    global running
    running = False
    console.print("\n[dim]Stopping after this turn...[/dim]")


def log_turn(log_path: Path | None, turn: Turn) -> None:
    if log_path is None:
        return
    record = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "speaker": turn.speaker,
        "content": turn.content,
    }
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def print_turn(bot: Bot, content: str, turn_number: int) -> None:
    title = f"{bot.name} - turn {turn_number}"
    panel = Panel(
        Text(content, style=bot.color),
        title=title,
        border_style=bot.color,
        expand=False,
    )
    console.print(panel)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run two local Ollama chatbots in an endless conversation."
    )
    parser.add_argument("--bot-a-name", default="Alice")
    parser.add_argument("--bot-b-name", default="Bob")
    parser.add_argument("--bot-a-model", default="qwen2.5:3b")
    parser.add_argument("--bot-b-model", default="qwen2.5:3b")
    parser.add_argument(
        "--seed",
        default="What is the most interesting question humans have never answered?",
        help="Opening line from bot A.",
    )
    parser.add_argument(
        "--max-history",
        type=int,
        default=20,
        help="How many past turns each bot remembers (0 = full history).",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.0,
        help="Pause in seconds between turns.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="Seconds to wait for each Ollama response.",
    )
    parser.add_argument(
        "--log",
        type=Path,
        default=None,
        help="Optional JSONL file to append each turn.",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=0,
        help="Stop after this many turns (0 = run forever).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    signal.signal(signal.SIGINT, handle_interrupt)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, handle_interrupt)

    config = ConversationConfig(
        bot_a_name=args.bot_a_name,
        bot_b_name=args.bot_b_name,
        bot_a_model=args.bot_a_model,
        bot_b_model=args.bot_b_model,
        seed=args.seed,
        max_history=args.max_history,
        delay=args.delay,
        timeout=args.timeout,
    )

    turn_number = 0

    def on_turn(turn: Turn, number: int, bot: Bot) -> None:
        nonlocal turn_number
        turn_number = number
        print_turn(bot, turn.content, number)
        log_turn(args.log, turn)

    console.print(
        Panel(
            f"[bold]{config.bot_a_name}[/bold] ({config.bot_a_model}) <-> "
            f"[bold]{config.bot_b_name}[/bold] ({config.bot_b_model})\n"
            "Press Ctrl+C to stop.",
            title="Duo Chat",
            border_style="blue",
        )
    )

    try:
        run_conversation(
            config,
            should_stop=lambda: not running
            or (args.max_turns > 0 and turn_number >= args.max_turns),
            on_turn=on_turn,
            sleep=time.sleep,
        )
    except RuntimeError as exc:
        console.print(f"[red]{exc}[/red]")
        raise SystemExit(1) from exc

    console.print("[dim]Conversation ended.[/dim]")


if __name__ == "__main__":
    main()
