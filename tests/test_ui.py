import asyncio
import json

import pytest
from aiohttp import WSServerHandshakeError
from aiohttp.test_utils import TestClient, TestServer

from ivaren.ui.data import WeatherCache, parse_open_meteo, request_stats
from ivaren.ui.server import create_app, new_key
from ivaren.ui.vitals import VitalsSampler

METEO = {
    "current": {"time": "2026-11-30T14:00", "temperature_2m": 19.4, "relative_humidity_2m": 71,
                "wind_speed_10m": 18.2, "weather_code": 2},
    "hourly": {"time": [f"2026-11-30T{h:02d}:00" for h in range(14, 20)],
               "temperature_2m": [19.4, 19.1, 18.5, 17.2, 16.0, 15.1]},
}


def test_weather_parse_fixture():
    w = parse_open_meteo(METEO, "Springfield")
    assert w["temp_c"] == 19.4 and w["humidity"] == 71 and w["wind_kmh"] == 18.2
    assert w["condition"] == "Partly cloudy" and w["label"] == "Springfield"
    assert w["hourly"][0] == {"hour": "14:00", "temp": 19.4} and len(w["hourly"]) == 6


async def test_weather_cache_returns_last_good_on_error():
    calls = []

    async def fetch():
        calls.append(1)
        if len(calls) > 1:
            raise OSError("offline")
        return {"temp_c": 20}
    cache = WeatherCache(fetch, ttl=0)
    assert (await cache.get())["temp_c"] == 20
    assert (await cache.get())["temp_c"] == 20 and len(calls) == 2


def test_request_stats_tier_mix_and_latency():
    recs = [{"ts": f"2026-11-30T10:0{i}", "tier": t, "first_audio_ms": ms, "model": "m", "transcript": f"q{i}"}
            for i, (t, ms) in enumerate([("simple", 900), ("default", 1800), ("simple", None), ("hard", 2500)])]
    st = request_stats(recs)
    assert st["tier_mix"] == {"simple": 2, "default": 1, "hard": 1}
    assert [p["ms"] for p in st["latency"]] == [900, 1800, 2500]
    assert st["recent"][0]["transcript"] == "q3"


def test_vitals_snapshot_keys():
    v = VitalsSampler().sample()
    assert {"cpu", "cpu_per_core", "ram_used", "ram_total", "disk_used", "disk_total", "battery", "plugged",
            "net_up_bps", "net_down_bps", "top", "temp"} <= set(v)
    assert 0 <= v["cpu"] <= 100


class Provider:
    def __init__(self):
        self.actions = []
        self.queue = asyncio.Queue()

    def snapshot(self):
        return {"state": "idle", "vitals": {}, "weather": None}

    async def action(self, name, value=None):
        self.actions.append((name, value))
        return True

    def subscribe(self):
        return self.queue

    def unsubscribe(self, q):
        pass


KEY = new_key()
OURS = {"Host": "127.0.0.1:8765", "X-Ivaren-Key": KEY}


async def test_idle_dashboard_waits_for_events_and_samples_only_on_demand(tmp_path):
    from unittest.mock import Mock
    from ivaren.events import EventBus
    from ivaren.ui.provider import DashboardProvider

    bus, vitals, memory = EventBus(), Mock(), Mock()
    assistant = Mock(state="idle", muted=False)
    p = DashboardProvider(bus=bus, assistant=assistant, requests_path=tmp_path / "r",
                          nightly_path=tmp_path / "n", usage=dict, memory=memory, weather=None,
                          mic_level=lambda: 0.2, vitals=vitals)
    queue = bus.subscribe()
    task = asyncio.create_task(p.run())
    try:
        await asyncio.sleep(0.15)
        assert queue.empty()
        assert p.live_snapshot()["state"] == "idle"
        memory.assert_not_called()
        vitals.sample.assert_not_called()
        assistant.state = "listening"
        bus.publish("state", state="listening")
        assert (await queue.get())["kind"] == "state"
        await asyncio.sleep(0.15)
        assert queue.empty()  # no window is open: nobody needs the sound level
        p.subscribe()
        bus.publish("state", state="listening")
        assert (await queue.get())["kind"] == "state"
        level = await asyncio.wait_for(queue.get(), 1)
        assert level["kind"] == "mic_level" and level["level"] == 0.2
        await p.reading("vitals")
        vitals.sample.assert_called_once()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def client_for(provider):
    c = TestClient(TestServer(create_app(provider, port=8765, key=KEY)))
    await c.start_server()
    return c


async def test_snapshot_endpoint_json():
    c = await client_for(Provider())
    try:
        r = await c.get("/api/snapshot", headers=OURS)
        assert r.status == 200 and (await r.json())["state"] == "idle"
        page = await c.get("/", headers={"Host": "localhost:8765"})
        assert page.status == 200 and "<html" in (await page.text()).lower()
    finally:
        await c.close()


@pytest.mark.parametrize("host", ["evil.example:8765", "127.0.0.1:9999", "127.0.0.1:8765.evil.example"])
async def test_rejects_foreign_host_header(host):
    c = await client_for(Provider())
    try:
        r = await c.get("/api/snapshot", headers={**OURS, "Host": host})
        assert r.status == 403
    finally:
        await c.close()


@pytest.mark.parametrize("action", ["quit", "hide_dashboard"])
async def test_window_controls_require_ivaren_key(action):
    p = Provider()
    c = await client_for(p)
    try:
        r = await c.post("/api/action", json={"action": action}, headers={"Host": OURS["Host"]})
        assert r.status == 401 and not p.actions
        r = await c.post("/api/action", json={"action": action}, headers=OURS)
        assert r.status == 200 and p.actions == [(action, None)]
    finally:
        await c.close()


async def test_action_mute_calls_provider():
    p = Provider()
    c = await client_for(p)
    try:
        r = await c.post("/api/action", json={"action": "mute"}, headers=OURS)
        assert r.status == 200 and p.actions == [("mute", None)]
        bad = await c.post("/api/action", json={"action": "format_disk"}, headers=OURS)
        assert bad.status == 400
    finally:
        await c.close()


async def test_ws_pushes_events():
    p = Provider()
    c = await client_for(p)
    try:
        ws = await c.ws_connect("/ws", headers={"Host": "127.0.0.1:8765"}, protocols=("ivaren", KEY))
        await p.queue.put({"kind": "state", "state": "listening"})
        msg = await asyncio.wait_for(ws.receive_json(), 2)
        while msg.get("kind") != "state":
            msg = await asyncio.wait_for(ws.receive_json(), 2)
        assert msg["state"] == "listening"
        await ws.close()
    finally:
        await c.close()


async def test_other_programs_on_the_pc_get_nothing():
    """Any local program can connect, so the address alone must not be enough."""
    p = Provider()
    c = await client_for(p)
    host = {"Host": "127.0.0.1:8765"}
    try:
        for headers in (host, {**host, "X-Ivaren-Key": "guess"}, {**host, "X-Ivaren-Key": ""}):
            assert (await c.get("/api/snapshot", headers=headers)).status == 401
            assert (await c.post("/api/action", json={"action": "chat", "value": "hi"}, headers=headers)).status == 401
        assert (await c.get(f"/api/snapshot?k={KEY}", headers=host)).status == 401  # addresses end up in logs
        for protocols in ((), ("ivaren",), ("ivaren", "guess")):
            with pytest.raises(WSServerHandshakeError):
                await c.ws_connect("/ws", headers=host, protocols=protocols)
        assert p.actions == []
        page = await c.get("/", headers=host)
        assert KEY not in await page.text()
        assert page.headers["X-Frame-Options"] == "DENY" and "frame-ancestors" in page.headers["Content-Security-Policy"]
    finally:
        await c.close()


async def test_provider_snapshot_shape(tmp_path):
    from ivaren.events import EventBus
    from ivaren.ui.provider import DashboardProvider

    class A:
        state, muted = "idle", False
        def set_muted(self, m): self.muted = m
    (tmp_path / "requests.jsonl").write_text(json.dumps({"tier": "simple", "first_audio_ms": 900, "ts": "x"}) + "\n")
    (tmp_path / "nightly_status.json").write_text(json.dumps({"state": "finished", "done": 3}))
    bus = EventBus()
    p = DashboardProvider(bus=bus, assistant=A(), requests_path=tmp_path / "requests.jsonl",
                          nightly_path=tmp_path / "nightly_status.json", usage=lambda: {"five_hour": {"used_pct": 40}},
                          memory=lambda: {"conversations": [], "rag": {"items": 0}}, weather=None,
                          mic_level=lambda: 0.2)
    bus.publish("transcript", text="hello")
    bus.publish("reply_done", text="Hi there.")
    snap = p.snapshot()
    assert snap["state"] == "idle" and snap["tier_mix"] == {"simple": 1} and snap["nightly"]["done"] == 3
    assert snap["usage"]["five_hour"]["used_pct"] == 40
    assert [e["kind"] for e in snap["log"]][-2:] == ["transcript", "reply_done"]
    assert await p.action("mute") and p.assistant.muted is True
    assert not await p.action("open_notes")  # no notes folder was given
