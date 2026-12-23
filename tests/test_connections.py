"""The Connections panel: status, sign-in, switching, remembering the choice."""
import asyncio
import sys
import tomllib
from pathlib import Path

import pytest

from ivaren import old_name
from ivaren.claude.auth import LoginStatus
from ivaren.codex.server import CodexServer
from ivaren.connections import CHATGPT, CLAUDE, KEY, Connections
from ivaren.setup_user import save_mode
from ivaren.ui.provider import DashboardProvider

FAKE = [sys.executable, str(Path(__file__).parent / "fake_codex.py")]


class Proc:
    def __init__(self, code):
        self.code, self.returncode, self.killed = code, None, False

    async def wait(self):
        if self.code is None:
            await asyncio.sleep(60)
        self.returncode = self.code

    def kill(self):
        self.killed = True


class Rig:
    def __init__(self, home, mode=CLAUDE, claude=False, login_code=0):
        self.claude, self.used, self.saved, self.opened, self.events = claude, [], [], [], []
        self.proc = Proc(login_code)

        async def use(m):
            self.used.append(m)

        async def login():
            if login_code == 0:
                self.claude = True
            return self.proc

        def check(m):
            return LoginStatus(self.claude, "claude.exe", "claude.ai" if self.claude else None, "Not logged in.")
        self.server = CodexServer(FAKE, home=home)
        self.c = Connections(mode, self.server, on_use=use, save=self.saved.append, check=check, claude_login=login,
                             publish=lambda kind, **d: self.events.append((kind, d)), open_url=self.opened.append)

    def status(self, mode):
        return self.c.items[mode]["status"]

    async def press(self, name, value=None):
        assert self.c.act(name, value)
        await asyncio.gather(self.c._task, return_exceptions=True)


@pytest.fixture(autouse=True)
def no_key(monkeypatch):
    for name in ("IVAREN_ANTHROPIC_API_KEY", old_name.KEY_VAR):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
async def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    await r.c.close()


async def test_nothing_connected_at_first(rig):
    await rig.c.start()
    assert (rig.status(CHATGPT), rig.status(CLAUDE)) == ("disconnected", "disconnected")
    assert rig.used == [] and rig.c.in_use is None
    assert not rig.server.running  # Codex doesn't stay in memory for nothing


async def test_connect_chatgpt_opens_the_browser_and_uses_it(rig):
    await rig.c.start()
    await rig.press("connect", CHATGPT)
    assert rig.opened == ["https://auth.example/x"]
    assert rig.c.items[CHATGPT] == {"status": "connected", "detail": "ChatGPT Free plan"}
    assert rig.used == [CHATGPT] and rig.saved == [CHATGPT] and rig.c.snapshot()["in_use"] == CHATGPT
    shown = [d["connections"]["items"][0]["status"] for k, d in rig.events if k == "connections"]
    assert "connecting" in shown and shown[-1] == "connected"
    assert "x@y.z" not in str(rig.events)


async def test_refused_sign_in_says_why(rig, tmp_path):
    (tmp_path / "bad_login").write_text("")
    await rig.press("connect", CHATGPT)
    assert rig.c.items[CHATGPT] == {"status": "disconnected", "detail": "Sign-in didn't finish. Try again."}
    assert rig.used == [] and not rig.server.running


async def test_cancel_and_one_thing_at_a_time(rig, tmp_path):
    (tmp_path / "slow_login").write_text("")
    assert rig.c.act("connect", CHATGPT)
    while not rig.opened:
        await asyncio.sleep(0.01)
    assert not rig.c.act("use_ai", CLAUDE) and not rig.c.act("connect", CLAUDE)
    assert rig.c.act("cancel_connect")
    await asyncio.gather(rig.c._task, return_exceptions=True)
    assert rig.status(CHATGPT) == "disconnected" and not rig.server.running
    await asyncio.sleep(0.01)
    assert rig.c.snapshot()["busy"] is False and rig.events[-1][1]["connections"]["busy"] is False


async def test_cancel_before_codex_answers(rig, tmp_path):
    (tmp_path / "stuck_login").write_text("")
    assert rig.c.act("connect", CHATGPT)
    while '"account/login/start"' not in (f.read_text() if (f := tmp_path / "calls.jsonl").exists() else ""):
        await asyncio.sleep(0.01)
    rig.c.act("cancel_connect")
    await asyncio.wait_for(asyncio.gather(rig.c._task, return_exceptions=True), 10)
    assert rig.status(CHATGPT) == "disconnected" and not rig.server.running


async def test_closing_during_sign_in_starts_nothing_new(rig, tmp_path):
    (tmp_path / "slow_login").write_text("")
    assert rig.c.act("connect", CHATGPT)
    while not rig.opened:
        await asyncio.sleep(0.01)
    before = (tmp_path / "calls.jsonl").read_text()
    await asyncio.wait_for(rig.c.close(), 5)
    assert not rig.server.running and (tmp_path / "calls.jsonl").read_text() == before


async def test_browser_that_does_not_open(rig, tmp_path):
    (tmp_path / "slow_login").write_text("")
    rig.c.open_url = lambda url: False
    await asyncio.wait_for(rig.press("connect", CHATGPT), 10)
    assert "browser didn't open" in rig.c.items[CHATGPT]["detail"]


async def test_codex_error_text_is_not_shown(rig, tmp_path):
    (tmp_path / "account_error").write_text("")
    await rig.c.start()
    assert rig.status(CHATGPT) == "error" and "x@y.z" not in str(rig.events) + str(rig.c.snapshot())


async def test_connect_claude_uses_claude_codes_own_window(rig):
    await rig.press("connect", CLAUDE)
    assert rig.status(CLAUDE) == "connected" and rig.used == [CLAUDE]


async def test_closed_claude_window_is_not_a_sign_in(tmp_path):
    r = Rig(tmp_path, login_code=1)
    await r.press("connect", CLAUDE)
    assert r.c.items[CLAUDE] == {"status": "disconnected", "detail": "Sign-in didn't finish. Try again."}
    await r.c.close()


async def test_start_uses_the_saved_choice_and_switching_is_remembered(tmp_path):
    (tmp_path / "signed_in").write_text("plus")
    r = Rig(tmp_path, mode=CHATGPT, claude=True)
    switched = []
    r.c.on_switched = lambda: switched.append(r.c.in_use)
    await r.c.start()
    assert r.used == [CHATGPT] and r.saved == []
    await r.press("use_ai", CLAUDE)
    assert r.used == [CHATGPT, CLAUDE] and r.saved == [CLAUDE] and switched == [CHATGPT, CLAUDE]
    await r.c.close()


async def test_sign_out_of_chatgpt_only(tmp_path):
    (tmp_path / "signed_in").write_text("plus")
    r = Rig(tmp_path, mode=CHATGPT, claude=True)
    await r.c.start()
    await r.press("disconnect", CHATGPT)
    assert r.used == [CHATGPT, None] and r.status(CHATGPT) == "disconnected" and not (tmp_path / "signed_in").exists()
    await r.press("disconnect", CLAUDE)
    assert r.claude
    await r.c.close()


async def test_signed_out_elsewhere_is_noticed(tmp_path):
    r = Rig(tmp_path, claude=True)
    await r.c.start()
    r.claude = False
    await r.press("check_connections")
    assert r.used == [CLAUDE, None] and r.status(CLAUDE) == "disconnected"
    await r.c.close()


async def test_missing_codex_and_key_row(tmp_path, monkeypatch):
    import ivaren.connections as mod
    monkeypatch.setenv("IVAREN_ANTHROPIC_API_KEY", "sk-ant-x")
    monkeypatch.setattr(mod, "codex_cli", lambda: None)
    r = Rig(tmp_path)
    r.server.command = None
    await r.c.refresh()
    assert r.status(CHATGPT) == "missing" and KEY in r.c.items
    await r.c.close()


async def test_unknown_buttons_are_refused(rig):
    assert not rig.c.act("connect", "nope") and not rig.c.act("connect") and not rig.c.act("delete_all", CLAUDE)


async def test_the_window_gets_and_sends_connections(rig):
    from ivaren.events import EventBus
    p = DashboardProvider(bus=EventBus(), assistant=None, requests_path=Path("x"), nightly_path=Path("x"), usage=dict,
                          memory=dict, weather=None, mic_level=lambda: 0, connections=rig.c)
    assert p.snapshot()["connections"]["items"][0]["name"] == "ChatGPT"
    assert await p.action("connect", CHATGPT) is True
    await rig.c._task
    assert p.snapshot()["connections"]["in_use"] == CHATGPT


# -- remembering the choice ---------------------------------------------------
@pytest.mark.parametrize("before", [
    None, "", "# mine\n[weather]\nlabel = 'Fes'  # home\n", "[auth]\n\n[weather]\nlabel = 'x'\n",
    "top = 1\n[auth] # sign-in\nmode = \"claude-account\"\n\n[protect]\nkeywords = [\"mode = 1\"]\n"])
def test_save_mode_changes_nothing_else(tmp_path, before):
    f = tmp_path / "sub" / "config.toml"
    if before is not None:
        f.parent.mkdir()
        f.write_text(before, encoding="utf-8")
    save_mode(f, CHATGPT)
    text = f.read_text(encoding="utf-8")
    new, old = tomllib.loads(text), tomllib.loads(before or "")
    assert new.pop("auth") == {"mode": CHATGPT}
    old.pop("auth", None)
    assert new == old
    assert all(c in text for c in ("# mine", "# home", "# sign-in") if c in (before or ""))


def test_save_mode_never_leaves_a_broken_file(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('auth = { mode = "claude-account" }\n')
    with pytest.raises(ValueError):
        save_mode(f, CHATGPT)
    assert f.read_text() == 'auth = { mode = "claude-account" }\n'
    with pytest.raises(ValueError):
        save_mode(f, "nope")
