"""Final-review regression I6: other websites must not read the event stream or press buttons."""
import pytest
from aiohttp import WSServerHandshakeError

from test_ui import KEY, OURS, Provider, client_for

LOCAL = OURS


async def test_ws_rejects_foreign_origin():
    c = await client_for(Provider())
    try:
        with pytest.raises(WSServerHandshakeError):
            await c.ws_connect("/ws", headers={**LOCAL, "Origin": "https://evil.example"}, protocols=("jarvis", KEY))
        ok = await c.ws_connect("/ws", headers={**LOCAL, "Origin": "http://127.0.0.1:8765"}, protocols=("jarvis", KEY))
        await ok.close()
    finally:
        await c.close()


async def test_action_rejects_foreign_origin():
    p = Provider()
    c = await client_for(p)
    try:
        r = await c.post("/api/action", data='{"action": "mute"}',
                         headers={**LOCAL, "Origin": "https://evil.example", "Content-Type": "text/plain"})
        assert r.status == 403 and p.actions == []
        r = await c.post("/api/action", json={"action": "mute"}, headers={**LOCAL, "Origin": "http://localhost:8765"})
        assert r.status == 200
    finally:
        await c.close()


async def test_snapshot_rejects_foreign_origin():
    c = await client_for(Provider())
    try:
        r = await c.get("/api/snapshot", headers={**LOCAL, "Origin": "https://evil.example"})
        assert r.status == 403
    finally:
        await c.close()
