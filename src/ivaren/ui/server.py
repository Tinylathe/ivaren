"""Local dashboard server (127.0.0.1 only): static pages, JSON snapshot, websocket event stream, actions.

Any program on the PC can reach 127.0.0.1, so everything that shows or changes something needs a key that is made
anew at each start. Ivaren's own windows get it in the part of their address after "#", which browsers never send.
"""
from __future__ import annotations

import asyncio
import contextlib
import hmac
import json
import secrets
from pathlib import Path

from aiohttp import WSMsgType, web

STATIC = Path(__file__).parent / "static"
ACTIONS = {"mute", "unmute", "interrupt", "open_notes", "show_dashboard", "hide_dashboard", "quit", "chat", "new_chat",
           "connect", "cancel_connect", "disconnect", "use_ai", "check_connections"}


def new_key() -> str:
    return secrets.token_hex(32)


def create_app(provider, port: int, key: str) -> web.Application:
    allowed = {f"127.0.0.1:{port}", f"localhost:{port}"}
    sockets = set()

    async def shutdown(_):
        # Open WebViews must not keep runner.cleanup() waiting for the HTTP timeout.
        await asyncio.gather(*(ws.close(code=1001) for ws in list(sockets)), return_exceptions=True)

    @web.middleware
    async def host_guard(request, handler):
        # Blocks DNS-rebinding: only our own origin may talk to the server.
        if request.host not in allowed:
            return web.Response(status=403, text="forbidden")
        # Browsers send Origin on cross-site requests and WebSocket handshakes (no CORS for WS):
        # only our own pages (or non-browser clients without an Origin) may talk to us.
        origin = request.headers.get("Origin")
        if origin is not None and origin not in {f"http://{h}" for h in allowed}:
            return web.Response(status=403, text="forbidden origin")
        if request.path.startswith(("/api/", "/ws")) and not has_key(request):
            return web.Response(status=401, text="this needs Ivaren's own window")
        return await handler(request)

    def has_key(request) -> bool:
        # A page can't set headers on a WebSocket, only protocols. Never the address: that would reach the log.
        given = request.headers.get("X-Ivaren-Key") or ""
        if request.path == "/ws":
            given = request.headers.get("Sec-WebSocket-Protocol", "").split(",")[-1].strip()
        return hmac.compare_digest(given.encode(), key.encode())

    async def no_framing(_, response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"

    async def index(_):
        return web.FileResponse(STATIC / "index.html")

    async def pill(_):
        return web.FileResponse(STATIC / "pill.html")

    async def display(_):
        return web.FileResponse(STATIC / "display.html")

    async def snapshot(request):
        if "live" in request.query:
            data = provider.live_snapshot()
        elif hasattr(provider, "details"):
            data = {**provider.live_snapshot(), **await asyncio.to_thread(provider.details)}
        else:
            data = provider.snapshot()
        return web.json_response(data, dumps=lambda o: json.dumps(o, default=str))

    async def reading(request):
        return web.json_response(await provider.reading(request.match_info["kind"]))

    async def action(request):
        try:
            body = await request.json()
        except json.JSONDecodeError:
            return web.json_response({"ok": False}, status=400)
        name = body.get("action")
        if name not in ACTIONS:
            return web.json_response({"ok": False, "error": "unknown action"}, status=400)
        ok = await provider.action(name, body.get("value"))
        return web.json_response({"ok": bool(ok)})

    async def ws_handler(request):
        ws = web.WebSocketResponse(heartbeat=20, protocols=("ivaren",), timeout=1)
        await ws.prepare(request)
        sockets.add(ws)
        q = provider.subscribe()

        async def pump():
            while True:
                event = await q.get()
                await ws.send_str(json.dumps(event, default=str))
        task = asyncio.create_task(pump())
        try:
            async for msg in ws:
                if msg.type == WSMsgType.ERROR:
                    break
        finally:
            sockets.discard(ws)
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
            provider.unsubscribe(q)
        return ws

    app = web.Application(middlewares=[host_guard])
    app.on_shutdown.append(shutdown)
    app.on_response_prepare.append(no_framing)
    app.router.add_get("/", index)
    app.router.add_get("/pill", pill)
    app.router.add_get("/display", display)
    app.router.add_get("/api/snapshot", snapshot)
    app.router.add_get("/api/{kind:vitals|weather}", reading)
    app.router.add_post("/api/action", action)
    app.router.add_get("/ws", ws_handler)
    app.router.add_static("/static/", STATIC)
    return app


async def start_server(provider, port: int, key: str) -> web.AppRunner:
    runner = web.AppRunner(create_app(provider, port, key))
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", port).start()
    return runner
