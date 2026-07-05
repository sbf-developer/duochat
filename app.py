"""Web UI for watching two local chatbots talk forever."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from chat_engine import ConversationConfig, Turn, check_ollama, list_ollama_models, make_bots, run_conversation

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="Duo Chat")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/models")
async def models() -> dict:
    try:
        return {"models": await asyncio.to_thread(list_ollama_models)}
    except Exception as exc:
        return {"models": [], "error": str(exc)}


@app.get("/api/health")
async def health() -> dict:
    try:
        models = await asyncio.to_thread(list_ollama_models)
        return {"ok": True, "models": models}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


async def send_json(websocket: WebSocket, payload: dict) -> None:
    await websocket.send_text(json.dumps(payload, ensure_ascii=False))


@app.websocket("/ws")
async def chat_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    stop_event = threading.Event()
    task: asyncio.Task | None = None

    async def run_loop(config: ConversationConfig) -> None:
        loop = asyncio.get_running_loop()
        outbox: asyncio.Queue[dict | None] = asyncio.Queue()

        async def forward_events() -> None:
            while True:
                payload = await outbox.get()
                if payload is None:
                    break
                await send_json(websocket, payload)

        forward_task = asyncio.create_task(forward_events())

        def emit(payload: dict) -> None:
            loop.call_soon_threadsafe(outbox.put_nowait, payload)

        def on_turn(turn: Turn, turn_number: int, bot) -> None:
            emit(
                {
                    "type": "turn",
                    "turn": turn_number,
                    "speaker": turn.speaker,
                    "model": turn.model or bot.model,
                    "content": turn.content,
                    "color": bot.color,
                }
            )

        def on_typing(bot, turn_number: int) -> None:
            emit(
                {
                    "type": "typing",
                    "turn": turn_number,
                    "speaker": bot.name,
                    "model": bot.model,
                }
            )

        def should_stop() -> bool:
            return stop_event.is_set()

        def sleep(seconds: float) -> None:
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                if stop_event.is_set():
                    return
                time.sleep(0.1)

        try:
            bot_a, bot_b = make_bots(config)
            missing = check_ollama([bot_a.model, bot_b.model])
            if missing:
                await send_json(
                    websocket,
                    {
                        "type": "error",
                        "message": f"Missing models: {', '.join(missing)}. Run: ollama pull <model>",
                    },
                )
                return

            emit(
                {
                    "type": "started",
                    "bot_a": {"name": bot_a.name, "model": bot_a.model},
                    "bot_b": {"name": bot_b.name, "model": bot_b.model},
                }
            )

            await asyncio.to_thread(
                run_conversation,
                config,
                should_stop=should_stop,
                on_turn=on_turn,
                on_typing=on_typing,
                sleep=sleep,
            )
        except Exception as exc:
            await send_json(websocket, {"type": "error", "message": str(exc)})
        finally:
            loop.call_soon_threadsafe(outbox.put_nowait, None)
            await forward_task
            stop_event.clear()
            await send_json(websocket, {"type": "stopped"})

    try:
        while True:
            raw = await websocket.receive_text()
            message = json.loads(raw)
            msg_type = message.get("type")

            if msg_type == "start":
                if task and not task.done():
                    stop_event.set()
                    await task

                stop_event.clear()
                config = ConversationConfig(
                    bot_a_name=message.get("bot_a_name", "Alice"),
                    bot_b_name=message.get("bot_b_name", "Bob"),
                    bot_a_model=message.get("bot_a_model", "qwen2.5:3b"),
                    bot_b_model=message.get("bot_b_model", "qwen2.5:3b"),
                    seed=message.get(
                        "seed",
                        "What is the most interesting question humans have never answered?",
                    ),
                    max_history=int(message.get("max_history", 20)),
                    delay=float(message.get("delay", 0)),
                    timeout=int(message.get("timeout", 300)),
                )
                task = asyncio.create_task(run_loop(config))

            elif msg_type == "stop":
                stop_event.set()
                if task and not task.done():
                    await task
                task = None

    except WebSocketDisconnect:
        stop_event.set()
        if task and not task.done():
            task.cancel()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="127.0.0.1", port=8766, reload=False)
