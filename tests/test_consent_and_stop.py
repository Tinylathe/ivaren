"""On-screen actions that delete, send or submit need a spoken yes, and nothing acts after Stop or while muted."""
import asyncio
import threading

import pytest

from fakes import wait_until
from jarvis.codex.engine import CodexThread
from jarvis.codex.server import CodexServer
from jarvis.computer.consent import BUTTON, INPUT, ITEM, OTHER, Element, click_question, key_question
from jarvis.computer.guard import WindowInfo
from jarvis.computer.screen_io import Win32ScreenIO
from jarvis.config import Tier
from jarvis.tools.hook import make_pre_tool_use_hook
from test_assistant import make, running
from test_assistant_review import EchoSpeaker
from test_codex import FAKE
from test_computer_tools import NOTEPAD, FailSafeException, FakeIO, text_of
from test_computer_tools import make as make_tools

CHROME = WindowInfo(7, "Inbox - Google Chrome", "chrome.exe", (0, 0, 1920, 1080))
DELETE_BOX = WindowInfo(8, "Delete File", "explorer.exe", (0, 0, 1920, 1080), cls="#32770")


# -- which actions need a yes ------------------------------------------------
@pytest.mark.parametrize("name,kind,window,asks", [
    ("Delete", BUTTON, CHROME, True), ("Send ‪(Ctrl-Enter)‬", BUTTON, CHROME, True), ("Envoyer", BUTTON, CHROME, True),
    ("Supprimer définitivement", BUTTON, CHROME, True), ("Don't save", BUTTON, NOTEPAD, True),
    ("Ne pas enregistrer", BUTTON, NOTEPAD, True), ("Buy now", BUTTON, CHROME, True), ("Yes", BUTTON, DELETE_BOX, True),
    ("OK", BUTTON, DELETE_BOX, True), ("OK", BUTTON, NOTEPAD, False), ("Reply", BUTTON, CHROME, False),
    ("Send", OTHER, CHROME, True), ("Please delete the old report before Monday", OTHER, CHROME, False),
    ("Delete me please now", ITEM, CHROME, False), ("Paint", BUTTON, CHROME, False), ("Sender", BUTTON, CHROME, False),
    ("Message to send", INPUT, CHROME, False), ("", BUTTON, CHROME, False)])
def test_clicks(name, kind, window, asks):
    assert bool(click_question("click", Element(name, kind), window)) is asks


@pytest.mark.parametrize("keys,text,el,window,asks", [
    (["enter"], None, Element("Type a message", INPUT), CHROME, True),
    (["enter"], None, Element("Address and search bar", INPUT), CHROME, False),
    (["enter"], None, Element("Rechercher", INPUT), CHROME, False),
    (["shift", "enter"], None, Element("Type a message", INPUT), CHROME, False),
    (["ctrl", "enter"], None, Element("Message body", INPUT), CHROME, True),
    (["enter"], None, Element("Text editor", INPUT), NOTEPAD, False),
    (["enter"], None, None, CHROME, True),
    (["enter"], None, Element("Send", BUTTON), CHROME, True), (["space"], None, Element("Delete", BUTTON), CHROME, True),
    (["space"], None, Element("Play", BUTTON), CHROME, False),
    ([], "hello\n", Element("Type a message", INPUT), CHROME, True),
    ([], "hello", Element("Type a message", INPUT), CHROME, False),
    (["delete"], None, Element("notes.txt", ITEM), WindowInfo(1, "x", "explorer.exe", (0, 0, 9, 9)), True),
    (["shift", "delete"], None, Element("mail", ITEM), CHROME, True),
    (["delete"], None, Element("Subject", INPUT), CHROME, False), (["ctrl", "s"], None, None, CHROME, False)])
def test_keys(keys, text, el, window, asks):
    assert bool(key_question(keys, text, el, window)) is asks


class NamedIO(FakeIO):
    def __init__(self, el, **kw):
        super().__init__(windows=(CHROME,), fg=CHROME, **kw)
        self.el = el

    def element(self, x, y):
        if isinstance(self.el, Exception):
            raise self.el
        return self.el

    def focused(self):
        return self.element(0, 0)


def answering(value, do=lambda: None):
    asked = []

    async def confirm(q):
        asked.append(q)
        do()
        return value
    return confirm, asked


async def test_a_click_on_delete_waits_for_the_yes():
    for yes in (True, False):
        fio, (confirm, asked) = NamedIO(Element("Delete", BUTTON)), answering(yes)
        t, _ = make_tools(fio, confirm)
        await t.mouse("click", 10, 10)
        assert asked == ["Shall I click Delete?"] and bool(fio.calls) is yes


async def test_harmless_clicks_do_not_ask():
    fio, (confirm, asked) = NamedIO(Element("Reply", BUTTON)), answering(False)
    t, _ = make_tools(fio, confirm)
    await t.mouse("click", 10, 10)
    assert fio.calls and not asked


async def test_without_a_way_to_ask_or_to_look_nothing_risky_happens():
    fio = NamedIO(Element("Delete", BUTTON))
    t, _ = make_tools(fio, None)
    assert text_of(await t.mouse("click", 10, 10)).startswith("Refused") and not fio.calls
    fio, (confirm, asked) = NamedIO(OSError("no automation")), answering(False)
    t, _ = make_tools(fio, confirm)
    await t.mouse("click", 10, 10)
    assert asked and not fio.calls


async def test_the_yes_is_only_for_what_was_there_when_asked():
    fio = NamedIO(Element("Delete", BUTTON))
    confirm, _ = answering(True, lambda: setattr(fio, "el", Element("Delete everything", BUTTON)))
    t, _ = make_tools(fio, confirm)
    assert "changed" in text_of(await t.mouse("click", 10, 10)) and not fio.calls


async def test_stop_during_the_question_wins():
    fio = NamedIO(Element("Delete", BUTTON))
    confirm, _ = answering(True, lambda: t.stop())
    t, _ = make_tools(fio, confirm)
    assert text_of(await t.mouse("click", 10, 10)).startswith("Refused") and not fio.calls


# -- Stop ----------------------------------------------------------------------
class FakePG:
    FAILSAFE = True
    FailSafeException = FailSafeException

    def __init__(self):
        self.pos, self.log, self.on_move = (500, 500), [], lambda: None

    def position(self):
        return self.pos

    def moveTo(self, x, y, **kw):
        self.pos = (x, y)
        self.on_move()

    def __getattr__(self, name):
        return lambda *a, **kw: self.log.append(name)


def real_io():
    s = Win32ScreenIO.__new__(Win32ScreenIO)
    s.pg, s.cancel = FakePG(), threading.Event()
    return s


@pytest.mark.parametrize("act", [lambda s: s.click(900, 900), lambda s: s.scroll(900, 900, -3),
                                 lambda s: s.drag(900, 900, 100, 100)])
def test_stop_while_the_pointer_glides_means_no_input(act):
    s = real_io()
    s.pg.on_move = s.cancel.set
    with pytest.raises(FailSafeException):
        act(s)
    assert s.pg.log == []


def test_stop_in_the_middle_of_a_drag_does_not_drop():
    s = real_io()
    s.pg.on_move = lambda: s.cancel.set() if s.pg.log else None
    with pytest.raises(FailSafeException):
        s.drag(505, 505, 900, 900)
    assert s.pg.log == ["mouseDown", "press", "mouseUp"]  # Escape, then the button is released


def test_actions_work_when_nobody_stops_them():
    s = real_io()
    s.click(900, 900, count=2)
    s.drag(900, 900, 100, 100)
    s.hotkey("ctrl", "s")
    assert s.pg.log == ["click", "click", "mouseDown", "mouseUp", "hotkey"]


async def test_a_stopped_action_stays_stopped_when_the_next_request_starts():
    fio, going, go_on, done = FakeIO(), threading.Event(), threading.Event(), []

    def slow(*a):
        cancel = fio.cancel
        going.set()
        go_on.wait(5)
        done.append(cancel.is_set())
        if cancel.is_set():
            raise FailSafeException()
    fio.click = slow
    t, _ = make_tools(fio)
    act = asyncio.create_task(t.mouse("click", 10, 10))
    await asyncio.to_thread(going.wait, 5)
    t.stop()
    t.begin_turn()
    go_on.set()
    await act
    assert done == [True] and not t.stopped  # the old action ended, the new request may act


async def test_no_tool_runs_when_no_request_is_active(tmp_path):
    state = {"active": True}

    async def confirm(q):
        state["active"] = False  # Stop while the question is open
        return True
    hook = make_pre_tool_use_hook(lambda: confirm, home=tmp_path, cwd=tmp_path, active=lambda: state["active"])

    async def decide(**args):
        return (await hook({"tool_name": "PowerShell", "tool_input": args}, None, None)
                )["hookSpecificOutput"]["permissionDecision"]
    assert await decide(command="Get-Date") == "allow"
    assert await decide(command="Remove-Item x.txt") == "deny"
    assert await decide(command="Get-Date") == "deny"


async def test_the_assistant_is_active_only_during_a_turn():
    a, mic, bus, resp, ended = make([], [], [])
    seen = []

    async def answer(text, conv):
        seen.append(a.active())
        a.interrupt()
        seen.append(a.active())
        yield "Done."
    resp.respond = answer
    started = []
    a.on_turn_start = lambda: started.append(True)
    async with running(a):
        assert not a.active()
        a.submit_text("hi")
        await wait_until(lambda: len(seen) == 2)
        await wait_until(lambda: a.state == "idle")
    assert seen == [True, False] and started == [True] and not a.active()


# -- Codex turns that are over --------------------------------------------------
@pytest.fixture
async def codex(tmp_path):
    s = CodexServer(FAKE, home=tmp_path / "codex")
    s.calls, s.sent = [], []

    async def tool(params):
        s.calls.append(params["turnId"])
        return {"success": True, "contentItems": []}
    s.on_tool_call = tool
    await s.start()
    reply = s._reply

    async def spy(m):
        s.sent.append(m)
        if m["id"] != 5:  # the stand-in never sent that one
            await reply(m)
    s._reply = spy
    yield s
    await s.close()


def late(server, turn, thread="t1"):
    server._on_request({"id": 5, "method": "item/tool/call", "params": {"threadId": thread, "turnId": turn, "tool": "x"}})


async def test_a_late_tool_call_of_a_stopped_turn_is_refused(codex):
    t = CodexThread(codex, "t1", Tier("small", "low"), [])
    late(codex, "turn0")  # no turn was ever started
    await t.query("hang")
    turn = t._turn
    late(codex, turn)
    await wait_until(lambda: codex.calls == [turn])
    await t.interrupt()
    late(codex, turn)
    await t.query("hang")
    late(codex, turn)  # the stopped turn, while the next one runs
    late(codex, t._turn)
    await wait_until(lambda: len(codex.calls) == 2)
    await asyncio.sleep(0.05)
    assert codex.calls == [turn, t._turn]
    assert len([m for m in codex.sent if "stopped" in str(m)]) == 3


async def test_stop_before_codex_named_the_turn_still_ends_it(codex):
    t = CodexThread(codex, "t1", Tier("small", "low"), [])
    q = asyncio.create_task(t.query("hang"))
    await asyncio.sleep(0)  # the request is on its way, the answer isn't here
    await asyncio.sleep(0)
    q.cancel()
    with pytest.raises(asyncio.CancelledError):
        await q
    await t._starting
    log = (codex.home / "calls.jsonl").read_text()
    assert "turn/interrupt" in log and "t1" not in codex._turns


# -- mute ------------------------------------------------------------------------
async def test_a_question_while_muted_waits_for_unmute():
    a, mic, bus, resp, ended = make([], [16000], ["yes"], speaker=EchoSpeaker())
    a._q, a._in_turn = mic.subscribe(), True
    a.set_muted(True)
    q = asyncio.create_task(a.confirm("Delete it?"))
    await asyncio.sleep(0.05)
    assert not a.transcriber.lengths and "Unmute" in a.speaker.spoken[0]
    a.set_muted(False)
    assert await asyncio.wait_for(q, 2) is True


async def test_muting_drops_what_is_being_recorded():
    a, mic, bus, resp, ended = make([], [], ["yes"], speaker=EchoSpeaker())
    recording = asyncio.Event()

    async def forever(q, timeout):
        recording.set()
        await asyncio.sleep(60)
    a.recorder, a._q, a._in_turn = forever, mic.subscribe(), True
    q = asyncio.create_task(a.confirm("Delete it?"))
    await asyncio.wait_for(recording.wait(), 2)
    a.set_muted(True)
    assert await asyncio.wait_for(q, 2) is False
    assert not a.transcriber.lengths


async def test_a_yes_transcribed_after_muting_does_not_count():
    a, mic, bus, resp, ended = make([], [16000], [], speaker=EchoSpeaker())

    async def hears(audio):
        a.set_muted(True)
        return "yes"
    a.transcriber.transcribe, a._q, a._in_turn = hears, mic.subscribe(), True
    assert await a.confirm("Delete it?") is False


