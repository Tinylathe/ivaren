"""The Stop button, the chat history kept for the window, and opening the notes folder."""
import asyncio
import json

from fakes import FakeSpeaker, wait_until
from test_assistant import make, running

from ivaren.events import EventBus
from ivaren.memory.obsidian import Notes
from ivaren.ui.provider import DashboardProvider


async def test_stop_ends_a_spoken_reply_and_does_not_listen_again():
    speaker = FakeSpeaker(block=True)
    a, mic, bus, resp, ended = make(["wake"], [16000, 16000], ["a long story", "never heard"], speaker=speaker)
    stopped = []
    a.on_stop = lambda: stopped.append(True)
    async with running(a):
        await wait_until(lambda: speaker.spoken)
        a.interrupt()
        await wait_until(lambda: ended)
    assert speaker.stopped and stopped == [True]
    assert [t for t, _ in resp.calls] == ["a long story"]
    assert bus.states()[-1] == "idle"


async def test_stop_ends_a_typed_reply_that_is_still_thinking_and_the_next_message_works():
    a, mic, bus, resp, ended = make([], [], [])
    started = asyncio.Event()

    async def slow(text, conv):
        if text == "slow":
            started.set()
            await asyncio.sleep(60)
        yield "Done."
    resp.respond = slow
    async with running(a):
        a.submit_text("slow")
        await asyncio.wait_for(started.wait(), 2)
        a.interrupt()
        await wait_until(lambda: bus.states()[-1] == "idle")
        a.submit_text("quick")
        await wait_until(lambda: any(k == "reply_done" and d["text"] == "Done." for k, d in bus.events))


async def test_stop_while_listening_goes_back_to_idle():
    a, mic, bus, resp, ended = make(["wake"], [], [])

    async def forever(q, timeout):
        await asyncio.sleep(60)
    a.recorder = forever
    async with running(a):
        await wait_until(lambda: a.state == "listening")
        a.interrupt()
        await wait_until(lambda: a.state == "idle")
    assert not resp.calls


async def test_stop_answers_an_open_question_with_no():
    a, mic, bus, resp, ended = make([], [], [])

    async def forever(q, timeout):
        await asyncio.sleep(60)
    a.recorder = forever
    async with running(a):
        await wait_until(lambda: a.state == "idle")
        a._in_turn = True
        question = asyncio.create_task(a.confirm("Delete it?"))
        await wait_until(lambda: a.state == "listening")
        a.interrupt()
        assert await asyncio.wait_for(question, 2) is False


async def test_a_yes_heard_just_before_stop_does_not_count_and_ivaren_is_idle_afterwards():
    a, mic, bus, resp, ended = make([], [16000], [])
    hearing, go_on, answers = asyncio.Event(), asyncio.Event(), []

    async def slow_yes(audio):
        hearing.set()
        await go_on.wait()
        return "yes"
    a.transcriber.transcribe = slow_yes

    async def asks(text, conv):
        async def hook():  # the AI's safety hook runs in its own task
            answers.append(await a.confirm("Delete it?"))
        conv.hook = asyncio.create_task(hook())
        await asyncio.shield(conv.hook)
        yield "Done."
    resp.respond = asks
    async with running(a):
        a.submit_text("delete it")
        await asyncio.wait_for(hearing.wait(), 2)
        a.interrupt()
        await wait_until(lambda: a.state == "idle")
        mic.push(3)  # the main loop is listening for the wake word again
        await asyncio.sleep(0.05)
        go_on.set()
        await asyncio.sleep(0.05)
        assert a.state == "idle" and not a._paused.is_set()
        assert answers == [False]
        assert await a.confirm("Delete another?") is False  # nothing is running that could ask


async def test_a_question_is_spoken_after_an_earlier_stop():
    import threading
    from ivaren.audio.speaker import Speaker
    s = Speaker.__new__(Speaker)
    s._stop, s.playing, played = threading.Event(), False, []
    s.synth = lambda text: text
    s._play_blocking = lambda audio: played.append((audio, s._stop.is_set()))
    s.stop()
    await s.say_now("Delete it?")
    assert played == [("Delete it?", False)]


async def test_stop_while_idle_does_nothing():
    a, mic, bus, resp, ended = make([], [], [])
    async with running(a):
        await wait_until(lambda: a.state == "idle")
        a.interrupt()
        assert not a._stop.is_set()


def provider(tmp_path, bus, **kw):
    class A:
        state, muted = "idle", False
        def new_chat(self): pass
    return DashboardProvider(bus=bus, assistant=A(), requests_path=tmp_path / "r", nightly_path=tmp_path / "n",
                             usage=dict, memory=dict, weather=None, mic_level=lambda: 0.0, **kw)


async def test_snapshot_keeps_the_messages_the_open_question_and_the_activity(tmp_path):
    bus = EventBus()
    p = provider(tmp_path, bus)
    bus.publish("transcript", text="Delete the draft", typed=True)
    bus.publish("computer", action="Looking at the screen")
    bus.publish("confirm", question="Delete it?")
    snap = p.snapshot()
    assert (snap["confirm"], snap["activity"]) == ("Delete it?", "Looking at the screen")
    bus.publish("confirm", question="Delete it?", answer=False)
    bus.publish("reply_done", text="Kept it.", interrupted=True)
    snap = p.snapshot()
    assert [(m["who"], m["text"]) for m in snap["messages"]] == [("typed", "Delete the draft"), ("ivaren", "Kept it.")]
    assert snap["messages"][-1]["stopped"] and snap["confirm"] is None and snap["activity"] is None
    assert await p.action("new_chat") and p.snapshot()["messages"] == []


async def test_notes_open_in_obsidian_only_when_it_knows_the_folder(tmp_path):
    vault, config, opened = tmp_path / "Ivaren Vault", tmp_path / "obsidian.json", []
    notes = Notes(vault, config=config, opens_links=lambda: True, start=opened.append)
    assert notes.open() is False  # nothing to open yet
    vault.mkdir()
    (vault / "About Me.md").write_text("# About Me", encoding="utf-8")
    assert notes.open() and opened == [str(vault)]
    config.write_text(json.dumps({"vaults": {"a1": {"path": str(vault).upper(), "ts": 1}}}), encoding="utf-8")
    assert notes.open() and opened[1].startswith("obsidian://open?path=") and "Ivaren%20Vault" in opened[1]
    p = provider(tmp_path, EventBus(), notes=notes)
    assert p.snapshot()["notes"] == {"path": str(vault), "obsidian": True}
    assert await p.action("open_notes") and len(opened) == 3
