"""ChatGPT plans through Codex: protocol client, tools and safety policy, usage windows, errors."""
import asyncio
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from claude_agent_sdk import tool

from jarvis.assistant import Conversation
from jarvis.codex.engine import CodexPool, pick_model, rate_infos
from jarvis.codex.server import CodexError, CodexServer, codex_env
from jarvis.codex.tools import ToolBridge, json_schema, make_pc_tools
from jarvis.config import ProtectCfg, Tier, load_config
from jarvis.engines import NOT_CONNECTED, EngineSwitch, Shared, build_codex, build_hook
from jarvis.events import EventBus

FAKE = [sys.executable, str(Path(__file__).parent / "fake_codex.py")]


class Vault:
    def about_me(self):
        return "Likes tea."


@pytest.fixture
def cfg(tmp_path):
    c = load_config(user=False)
    ws = tmp_path / "ws"
    ws.mkdir()
    return replace(c, paths=replace(c.paths, workspace=ws, data=tmp_path / "data", logs=tmp_path / "logs"),
                   codex_tiers={**c.codex_tiers, "default": Tier("small", "low"), "max": Tier("", "high")})


@pytest.fixture
async def rig(cfg, tmp_path):
    """(engine, server, bus queue, spoken questions); the answer to every question is in `say_yes`."""
    class Rig:
        questions: list = []
        say_yes = False
    r = Rig()
    r.questions = []

    async def confirm(q):
        r.questions.append(q)
        return r.say_yes

    @tool("picture", "d", {})
    async def picture(args):
        return {"content": [{"type": "image", "data": "QQ==", "mimeType": "image/png"}, {"type": "text", "text": "hi"}]}
    bus = EventBus()
    r.cfg, r.q, r.server = cfg, bus.subscribe(), CodexServer(FAKE, home=tmp_path / "codex")
    r.engine = build_codex(Shared(cfg, bus, Vault(), [picture], build_hook(cfg, bus, lambda: confirm)), r.server)
    await r.engine.warm_up()

    async def ask(text, conv=None):
        return "".join([d async for d in r.engine.responder.respond(text, conv or Conversation())])
    r.ask = ask
    r.calls = lambda method: [c for c in map(json.loads, (tmp_path / "codex" / "calls.jsonl").read_text().splitlines())
                              if c.get("method") == method]
    yield r
    await r.engine.close()
    await r.server.close()


async def test_answers_stream_and_the_thread_is_kept(rig):
    conv = Conversation()
    assert await rig.ask("hi", conv) == "Hello."
    assert conv.session_id == "t1"
    assert await rig.ask("again", conv) == "Hello."
    assert len(rig.calls("thread/start")) == 1
    start = rig.calls("thread/start")[0]["params"]
    assert start["environments"] == [] and start["approvalPolicy"] == "never" and start["sandbox"] == "read-only"
    assert "Likes tea." in start["baseInstructions"]
    assert all(c["params"]["environments"] == [] for c in rig.calls("turn/start"))


async def test_spoken_override_changes_model_without_a_new_thread(rig):
    conv = Conversation()
    await rig.ask("hi", conv)
    await rig.ask("think really hard about tea", conv)
    a, b = (c["params"] for c in rig.calls("turn/start"))
    assert (a["model"], a["effort"]) == ("small", "low")
    assert (b["model"], b["effort"]) == ("big", "high")  # "" = the account's default model
    assert len(rig.calls("thread/start")) == 1


async def test_keys_never_reach_codex(rig, monkeypatch, tmp_path):
    for k in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "IVAREN_ANTHROPIC_API_KEY", "JARVIS_ANTHROPIC_API_KEY",
              "GROQ_API_KEY", "CODEX_API_KEY"):
        monkeypatch.setenv(k, "x")
    assert not [k for k in codex_env(tmp_path) if k.upper().endswith("_API_KEY")]


async def test_usage_limit_is_explained(rig):
    out = await rig.ask("limit")
    assert "usage limit" in out and "resets" in out


async def test_monthly_window_of_a_free_plan_is_labelled(rig):
    w = rig.engine.usage.snapshot()["seven_day"]
    assert (w.used_pct, w.label) == (12.0, "Monthly")


async def test_crash_is_reported_then_the_conversation_goes_on(rig):
    conv = Conversation()
    await rig.ask("hi", conv)
    assert await rig.ask("crash", conv) == "Sorry, I couldn't reach ChatGPT just now."
    assert await rig.ask("hi", conv) == "Hello."
    assert rig.calls("thread/resume")[-1]["params"]["threadId"] == "t1"


async def test_lost_thread_starts_afresh(rig):
    conv = Conversation(session_id="gone", seed_summary="We spoke of tea.")
    assert await rig.ask("hi", conv) == "Hello."
    assert "We spoke of tea." in rig.calls("turn/start")[-1]["params"]["input"][0]["text"]


async def test_interrupt_stops_the_turn(rig):
    conv = Conversation()
    gen = rig.engine.responder.respond("hang", conv)
    assert await gen.__anext__() == "Working"
    await gen.aclose()
    assert await asyncio.wait_for(rig.ask("hi", conv), 10) == "Hello."
    assert len(rig.calls("turn/interrupt")) == 1


async def test_codex_own_approval_requests_are_refused(rig):
    assert "Not permitted" in await rig.ask("approval")


# -- tools ------------------------------------------------------------------
async def use(rig, name, **args):
    out = await rig.ask(f"tool:{name}|{json.dumps(args)}")
    first, result = out.split("\n", 1)
    assert first == "One moment."
    return json.loads(result)


async def test_jarvis_tool_returns_picture_then_text(rig):
    r = await use(rig, "picture")
    assert r["success"] and r["contentItems"] == [
        {"type": "inputImage", "imageUrl": "data:image/png;base64,QQ=="}, {"type": "inputText", "text": "hi"}]


async def test_files_and_shell_work_inside_the_user_folder(rig, tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "gsk_secret")
    f = str(rig.cfg.paths.workspace / "note.txt")
    if not str(tmp_path).lower().startswith(str(Path.home()).lower()):
        pytest.skip("the temp folder is outside the user folder")
    assert (await use(rig, "Write", file_path=f, content="one\ntwo\n"))["success"]
    assert (await use(rig, "Edit", file_path=f, old_string="two", new_string="2"))["success"]
    assert (await use(rig, "Read", file_path=f))["contentItems"][0]["text"] == "one\n2"
    shell = await use(rig, "PowerShell", command="Get-ChildItem | Select-Object -ExpandProperty Name")
    assert shell["contentItems"][0]["text"] == "note.txt"


async def test_delete_needs_a_spoken_yes(rig):
    f = rig.cfg.paths.workspace / "note.txt"
    f.write_text("x")
    r = await use(rig, "PowerShell", command="Remove-Item note.txt")
    assert not r["success"] and rig.questions and f.exists()
    rig.say_yes = True
    await use(rig, "PowerShell", command="Remove-Item note.txt")
    assert not f.exists()


@pytest.mark.parametrize("name,args", [
    ("Read", {"file_path": "~/.ssh/id_rsa"}), ("Read", {"file_path": "~/.codex/auth.json"}),
    ("Read", {"file_path": "~/.jarvis/codex/auth.json"}), ("Read", {"file_path": "~/.ivaren/codex/auth.json"}),
    ("Write", {"file_path": "~/AppData/Roaming/Jarvis/config.toml", "content": "x"}),
    ("Write", {"file_path": "~/AppData/Roaming/Ivaren/config.toml", "content": "x"}),
    ("PowerShell", {"command": "type ~\\.jarvis\\codex\\auth.json"}),
    ("Write", {"file_path": "C:/Windows/x.txt", "content": "x"}), ("Grep", {"pattern": "x", "path": "~/.claude"})])
async def test_off_limits_places_stay_off_limits(rig, name, args):
    r = await use(rig, name, **args)
    assert not r["success"] and "safety policy" in r["contentItems"][0]["text"]


async def test_unknown_tool_and_missing_argument(rig):
    assert not (await use(rig, "Bash", command="dir"))["success"]
    assert "file_path" in (await use(rig, "Read"))["contentItems"][0]["text"]


async def test_searches_skip_what_may_not_be_read(tmp_path):
    (tmp_path / "ok").mkdir()
    (tmp_path / "Taxes").mkdir()
    (tmp_path / "ok" / "a.txt").write_text("needle here")
    (tmp_path / "Taxes" / "b.txt").write_text("needle there")
    tools = {t.name: t for t in make_pc_tools(cwd=tmp_path, home=tmp_path, env=dict,
                                              allowed=lambda p: "Taxes" not in str(p))}
    for name, args in (("Grep", {"pattern": "NEEDLE"}), ("Glob", {"pattern": "**/*.txt"}), ("Glob", {"pattern": "*.txt"})):
        text = (await tools[name].handler(args))["content"][0]["text"]
        assert "a.txt" in text and "b.txt" not in text
    assert "Put the folder" in (await tools["Glob"].handler({"pattern": "C:/x/*"}))["content"][0]["text"]


async def test_protected_folder_blocks_shell_and_search(cfg):
    private = cfg.paths.workspace / "Private"
    private.mkdir()
    cfg = replace(cfg, protect=ProtectCfg(paths=(private,), keywords=("Payroll",)))
    hook = build_hook(cfg, EventBus(), lambda: None)
    bridge = ToolBridge(make_pc_tools(cwd=cfg.paths.workspace, home=Path.home(), env=dict, allowed=lambda p: True), [], hook)
    for name, args in (("Grep", {"pattern": "a"}), ("PowerShell", {"command": "dir Private"}),
                       ("Write", {"file_path": "payroll.txt", "content": "x"})):
        assert not (await bridge.call({"tool": name, "arguments": args}))["success"]


# -- small parts ------------------------------------------------------------
def test_pick_model_falls_back_to_what_the_plan_has():
    models = [{"model": "a", "isDefault": True, "supportedReasoningEfforts": [{"reasoningEffort": "low"}]}]
    assert pick_model(models, Tier("not-in-this-plan", "max")) == ("a", None)
    assert pick_model([], Tier("", None)) == (None, None)


def test_rate_windows():
    five, week = rate_infos({"primary": {"usedPercent": 100, "windowDurationMins": 300, "resetsAt": 5},
                             "secondary": {"usedPercent": 50, "windowDurationMins": 10080, "resetsAt": None}})
    assert (five.rate_limit_type, five.status, five.label) == ("five_hour", "rejected", "5-hour")
    assert (week.rate_limit_type, week.status, week.label) == ("seven_day", "allowed", "Weekly")
    assert rate_infos(None) == []


def test_json_schema():
    assert json_schema({"title": str, "level": int})["properties"] == {"title": {"type": "string"}, "level": {"type": "integer"}}
    assert json_schema({"type": "object", "properties": {}}) == {"type": "object", "properties": {}}
    assert json_schema({}) == {"type": "object", "required": [], "properties": {}}


# -- switching --------------------------------------------------------------
class StubResponder:
    def __init__(self, name):
        self.name, self.sessions = name, []

    async def respond(self, text, conv):
        self.sessions.append(conv.session_id)
        yield self.name
        await asyncio.sleep(0)
        conv.session_id = f"{self.name}-session"
        yield "!"


class StubEngine:
    def __init__(self, mode):
        self.mode, self.responder, self.active, self.retired, self.closed = mode, StubResponder(mode), 0, False, False

    async def warm_up(self):
        pass

    async def close(self):
        self.closed = True


async def test_switch_keeps_the_running_answer_and_drops_the_foreign_session():
    s = EngineSwitch(StubEngine)
    conv = Conversation()
    assert [d async for d in s.respond("x", conv)] == [NOT_CONNECTED]
    await s.use("a")
    first = s.engine
    gen = s.respond("x", conv)
    assert await gen.__anext__() == "a"
    await s.use("b")
    await asyncio.sleep(0)
    assert not first.closed
    assert [d async for d in gen] == ["!"]
    await asyncio.sleep(0.01)
    assert first.closed
    assert [d async for d in s.respond("x", conv)] == ["b", "!"]
    assert s.engine.responder.sessions == [None]
    await s.use(None)
    assert [d async for d in s.respond("x", conv)] == [NOT_CONNECTED]
    await s.close()


async def test_summary_calls_use_a_private_thread_without_tools(rig):
    assert await rig.engine.summary_ask("User: hi") == "Hello."
    p = rig.calls("thread/start")[-1]["params"]
    assert p["ephemeral"] is True and p["dynamicTools"] == []


async def test_codex_that_ignores_the_restrictions_is_not_used(tmp_path):
    (tmp_path / "ignores_config").write_text("")
    s = CodexServer(FAKE, home=tmp_path)
    with pytest.raises(CodexError, match="safety settings"):
        await s.request("account/read")
    assert not s.running


async def test_warm_up_survives_a_missing_codex(tmp_path, cfg):
    await CodexPool(CodexServer([str(tmp_path / "nope.exe")], home=tmp_path), cfg, str).warm_up()


async def test_codex_that_fails_the_check_is_stopped(tmp_path):
    (tmp_path / "no_config_answer").write_text("")
    server = CodexServer(FAKE, home=tmp_path)
    for _ in range(2):  # the second request must not find a running, unchecked Codex
        with pytest.raises(CodexError):
            await server.request("account/read")
        assert not server.running
    assert "account/read" not in (tmp_path / "calls.jsonl").read_text()


async def test_a_conversation_is_summarized_only_by_the_ai_it_was_held_with():
    s = EngineSwitch(StubEngine)
    asked = []

    def engine(mode):
        e = StubEngine(mode)

        async def ask(text):
            asked.append(mode)
            return "{}"
        e.summary_ask = ask
        return e
    s._build = engine
    conv = Conversation()
    await s.use("a")
    [d async for d in s.respond("x", conv)]
    await s.summary_ask(conv)("secret")
    assert asked == ["a"]
    await s.use("b")
    with pytest.raises(RuntimeError):
        await s.summary_ask(conv)("secret")
    [d async for d in s.respond("x", conv)]  # now both saw it
    with pytest.raises(RuntimeError):
        await s.summary_ask(conv)("secret")
    assert asked == ["a"]
    await s.close()


def test_other_programs_get_no_keys(monkeypatch, tmp_path):
    from jarvis.claude.auth import sdk_env
    from jarvis.codex.server import codex_env
    for k in ("GROQ_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "OPENAI_API_KEY", "IVAREN_ANTHROPIC_API_KEY",
              "JARVIS_ANTHROPIC_API_KEY"):
        monkeypatch.setenv(k, "secret-value")
    assert "secret-value" not in codex_env(tmp_path).values()
    claude = sdk_env()
    assert [k for k, v in claude.items() if v == "secret-value"] == ["CLAUDE_CODE_OAUTH_TOKEN"]
    assert claude["GROQ_API_KEY"] == ""  # blank, because the SDK merges this with Ivaren's environment
