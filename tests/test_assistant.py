import sys
import asyncio
import contextlib
from pathlib import Path

import numpy as np
import pytest

from fakes import FakeBus, FakeMic, FakeRecorder, FakeSpeaker, FakeTranscriber, FakeWake, frame, wait_until
from ivaren.assistant import Assistant, EchoResponder
from ivaren.config import load_config
from ivaren.vad import record_utterance

CFG = load_config(Path(__file__).resolve().parents[1] / "config.toml")


class RecordingResponder(EchoResponder):
    def __init__(self):
        self.calls = []

    async def respond(self, text, conversation):
        self.calls.append((text, conversation.id))
        async for d in super().respond(text, conversation):
            yield d


def make(wake_script, recordings, texts, speaker=None, frames=40):
    mic = FakeMic(frames=frames)
    bus = FakeBus()
    responder = RecordingResponder()
    ended = []
    a = Assistant(CFG, mic=mic, wake=FakeWake(wake_script), recorder=FakeRecorder(recordings),
                  transcriber=FakeTranscriber(texts), speaker=speaker or FakeSpeaker(),
                  responder=responder, bus=bus, chime=lambda kind: None)

    async def on_end(conv):
        ended.append(conv)
    a.on_conversation_end = on_end
    return a, mic, bus, responder, ended


@contextlib.asynccontextmanager
async def running(a):
    task = asyncio.create_task(a.run())
    try:
        yield task
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


@pytest.mark.parametrize("commands", [["Hey Ivaren, close Ivaren."], ["hello there", "quit"]])
async def test_voice_quit_stops_run_without_sending_command_to_ai(commands):
    a, mic, bus, resp, ended = make(["wake"], [16000] * len(commands), commands)
    seen = []

    async def local(name):
        seen.append(name)

    a.on_local_command = local
    await asyncio.wait_for(a.run(), timeout=2)
    assert seen == ["quit"]
    assert len(resp.calls) == len(commands) - 1
    assert not mic.queues


async def test_wake_record_transcribe_echo():
    a, mic, bus, resp, ended = make(["wake"], [16000, None], ["What time is it?"])
    async with running(a):
        await wait_until(lambda: ended)
    assert a.speaker.spoken == ["You said: What time is it?"]
    assert bus.states() == ["idle", "listening", "thinking", "speaking", "followup", "idle"]
    assert a.recorder.timeouts == [CFG.vad.start_timeout_seconds, CFG.followup_seconds]


async def test_followup_within_window_reuses_conversation():
    a, mic, bus, resp, ended = make(["wake"], [16000, 16000, None], ["first question", "second question"])
    async with running(a):
        await wait_until(lambda: ended)
    assert [t for t, _ in resp.calls] == ["first question", "second question"]
    assert resp.calls[0][1] == resp.calls[1][1]
    assert len(ended) == 1 and len(ended[0].turns) == 2


async def test_followup_timeout_ends_conversation_and_next_wake_is_new():
    a, mic, bus, resp, ended = make(["wake"] + [None] * 5 + ["wake"], [16000, None, 16000, None],
                                    ["one", "two"])
    async with running(a):
        await wait_until(lambda: len(ended) == 2)
    assert resp.calls[0][1] != resp.calls[1][1]


async def test_wake_during_speaking_interrupts():
    speaker = FakeSpeaker(block=True)
    a, mic, bus, resp, ended = make(["wake", None, "wake"], [16000, 16000, None],
                                    ["tell me a long story", "stop, what time is it"],
                                    speaker=speaker, frames=1)
    async with running(a):
        await wait_until(lambda: speaker.spoken)
        speaker.block = False
        mic.push(3)
        await wait_until(lambda: ended)
    assert speaker.stopped >= 1
    assert [t for t, _ in resp.calls] == ["tell me a long story", "stop, what time is it"]
    states = bus.states()
    assert states.index("speaking") < states.index("listening", states.index("speaking"))


async def test_wake_detector_runs_in_speaking_mode_during_reply():
    speaker = FakeSpeaker(block=True)
    a, mic, bus, resp, ended = make(["wake"], [16000, None], ["hello there"], speaker=speaker, frames=1)
    async with running(a):
        await wait_until(lambda: speaker.spoken)
        mic.push(2)
        await wait_until(lambda: len(a.wake.speaking_seen) >= 3)
        assert a.wake.speaking_seen[-1] is True
        speaker.block = False
        speaker.stop()
        await wait_until(lambda: ended)
    assert a.wake.speaking is False


class SlowCheck(FakeTranscriber):
    """The name check waits until the test lets it go on."""
    def __init__(self, texts):
        super().__init__(texts)
        self.checking, self.go = asyncio.Event(), asyncio.Event()

    async def transcribe(self, audio, checking_name: bool = False):
        if checking_name:
            self.checking.set()
            await self.go.wait()
        return await super().transcribe(audio, checking_name)


class HeldRecorder:
    """A recording that lasts until the test ends it."""
    def __init__(self):
        self.started, self.end = asyncio.Event(), asyncio.Event()
        self.timeouts: list[float] = []
        self.running = self.cancelled = False

    async def __call__(self, frames, start_timeout):
        self.timeouts.append(start_timeout)
        self.running = True
        self.started.set()
        try:
            await self.end.wait()
            return np.zeros(48000, dtype=np.int16)
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        finally:
            self.running = False


def weak(texts, recordings=(), before=30, frames=None):
    """An assistant that gets one weak wake score, plus lists of its chimes and wake detector resets."""
    a, mic, bus, resp, ended = make([None] * before + ["candidate"], list(recordings), texts,
                                    frames=before + 10 if frames is None else frames)
    chimes, resets = [], []
    a.chime = chimes.append
    a.wake.reset = lambda: resets.append(True)
    return a, bus, resp, ended, chimes, resets


def transcripts(bus):
    return [d["text"] for k, d in bus.events if k == "transcript"]


async def test_weak_score_without_the_name_drops_the_recording_at_once(caplog):
    caplog.set_level("INFO")
    a, bus, resp, ended, chimes, resets = weak([])
    a.transcriber, a.recorder = SlowCheck(["what a nice day"]), HeldRecorder()
    live_at_wake_check = []
    process = a.wake.process
    a.wake.process = lambda f: (live_at_wake_check.append(a.recorder.running), process(f))[1]
    async with running(a):
        await asyncio.wait_for(a.transcriber.checking.wait(), 2)
        await asyncio.wait_for(a.recorder.started.wait(), 2)  # already recording during the check
        a.transcriber.go.set()
        await wait_until(lambda: len(live_at_wake_check) == 40)
    assert a.recorder.cancelled and not any(live_at_wake_check)  # one reader of the microphone at a time
    assert resp.calls == [] and chimes == [] and transcripts(bus) == [] and resets == [True]
    assert bus.states() == ["idle"]
    assert a.transcriber.lengths == [21 * 1280] and a.transcriber.checked_name == [True]
    assert "heard something without the wake word" in caplog.text


@pytest.mark.parametrize("name", ["Hey Ivaren.", "Hey Ivan"])  # an accent can turn it into Ivan
async def test_weak_score_with_only_the_name_chimes_and_waits_for_the_request(name):
    a, bus, resp, ended, chimes, resets = weak([name], [None])
    async with running(a):
        await wait_until(lambda: bus.states()[-2:] == ["listening", "idle"])
    assert chimes == ["wake"] and resp.calls == [] and transcripts(bus) == [] and resets == [True]
    assert a.recorder.timeouts == [CFG.vad.start_timeout_seconds]


async def test_name_found_while_still_recording_chimes_at_once():
    a, bus, resp, ended, chimes, resets = weak(["Hey Ivaren", "open notepad"])
    a.recorder = HeldRecorder()
    async with running(a):
        await wait_until(lambda: chimes == ["wake"] and a.recorder.running)
        assert a.state == "listening" and len(a.transcriber.lengths) == 1
        a.recorder.end.set()
        await wait_until(lambda: resp.calls)
    assert resp.calls[0][0] == "open notepad"
    assert a.transcriber.lengths[:2] == [21 * 1280, 48000]  # the request without the pre-roll
    assert a.transcriber.checked_name[:2] == [True, False]
    assert transcripts(bus)[0] == "open notepad"


async def test_name_found_after_the_recording_ended_answers_it():
    a, bus, resp, ended, chimes, resets = weak([], [48000, None])
    a.transcriber = SlowCheck(["Hey Ivaren", "open notepad"])
    async with running(a):
        await wait_until(lambda: a.recorder.timeouts)
        await asyncio.sleep(0.02)
        assert chimes == [] and a.state == "idle"
        a.transcriber.go.set()
        await wait_until(lambda: ended)
    assert [t for t, _ in resp.calls] == ["open notepad"] and chimes == ["wake"]
    assert a.recorder.timeouts == [CFG.vad.start_timeout_seconds, CFG.followup_seconds]


async def test_a_check_slower_than_the_wait_for_speech_still_gives_time_after_the_chime():
    a, bus, resp, ended, chimes, resets = weak([], [None, 48000, None])
    a.transcriber = SlowCheck(["Hey Ivaren", "open notepad"])
    async with running(a):
        await wait_until(lambda: a.recorder.timeouts)
        await asyncio.sleep(0.02)
        a.transcriber.go.set()
        await wait_until(lambda: ended)
    assert [t for t, _ in resp.calls] == ["open notepad"] and chimes == ["wake"]


def mute(a):
    a.set_muted(True)


def mute_and_unmute(a):
    a.set_muted(True)
    a.set_muted(False)


def stop(a):
    a._stop.set()  # the window hides its Stop button while idle, so this is only a safety net


@pytest.mark.parametrize("action", [mute, mute_and_unmute, stop])
@pytest.mark.parametrize("recording_over", [False, True])
async def test_muted_or_stopped_during_the_name_check_does_nothing(action, recording_over):
    a, bus, resp, ended, chimes, resets = weak([])
    a.transcriber, a.recorder = SlowCheck(["Hey Ivaren", "open notepad"]), HeldRecorder()
    async with running(a):
        await asyncio.wait_for(a.recorder.started.wait(), 2)
        if recording_over:
            a.recorder.end.set()
            await wait_until(lambda: not a.recorder.running)
        action(a)
        a.transcriber.go.set()
        await wait_until(lambda: resets)
        await asyncio.sleep(0.02)
        assert not a.recorder.running and len(a.recorder.timeouts) == 1
    assert chimes == [] and resp.calls == [] and transcripts(bus) == [] and "listening" not in bus.states()
    assert bus.states()[-1] == ("muted" if action is mute else "idle")


@pytest.mark.parametrize("action", [mute, mute_and_unmute, Assistant.interrupt])
async def test_muted_or_stopped_while_recording_after_the_name_answers_nothing(action):
    a, bus, resp, ended, chimes, resets = weak(["Hey Ivaren", "open notepad"])
    a.recorder = HeldRecorder()
    async with running(a):
        await wait_until(lambda: a.state == "listening" and a.recorder.running)
        action(a)
        await wait_until(lambda: a.state in ("idle", "muted"))
        assert a.recorder.cancelled and len(a.recorder.timeouts) == 1
    assert chimes == ["wake"] and resp.calls == [] and transcripts(bus) == [] and len(a.transcriber.lengths) == 1


async def test_a_failing_name_check_drops_the_recording_and_keeps_listening():
    a, bus, resp, ended, chimes, resets = weak([])
    a.recorder = HeldRecorder()

    async def broken(audio, checking_name=False):
        await a.recorder.started.wait()
        raise OSError("model is broken")
    a.transcriber.transcribe = broken
    async with running(a) as task:
        await wait_until(lambda: chimes)
        await asyncio.sleep(0.02)
        assert not task.done()
    assert a.recorder.cancelled and resets == [True] and chimes == ["error"]
    assert any(k == "error" for k, _ in bus.events)
    assert bus.states() == ["idle"]


class MarkedVad:
    """Speech is any frame that isn't all zeros."""
    def predict(self, f) -> float:
        return float(f[0] != 0)


class RealRecorder:
    """The app's own recorder, so that its recordings have their real length."""
    def __init__(self):
        self.timeouts: list[float] = []
        self.results: list = []

    async def __call__(self, frames, start_timeout):
        self.timeouts.append(start_timeout)
        audio = await record_utterance(frames, MarkedVad(), start_timeout=start_timeout,
                                       end_silence=CFG.vad.end_silence_seconds)
        self.results.append(audio)
        return audio


def hear(mic, *parts):
    """Puts (frames, is it speech) on the microphone."""
    for n, speech in parts:
        for _ in range(n):
            mic.queues[0].put_nowait(frame(int(speech)))


TAIL = [(2, True), (17, False)]  # "...ren", then quiet
REQUEST = [(10, True), (14, False)]
QUIET = [(200, False)]  # ends the follow-up


def real(texts):
    a, bus, resp, ended, chimes, resets = weak(texts, before=0, frames=0)
    a.recorder = RealRecorder()
    return a, a.mic, resp, ended, chimes


@pytest.mark.parametrize("chime_first", [False, True])
async def test_a_recording_with_only_the_end_of_the_name_is_made_again(chime_first):
    a, mic, resp, ended, chimes = real([])
    a.transcriber = SlowCheck(["Hey Ivaren", "open notepad"])
    async with running(a):
        await wait_until(lambda: mic.queues)
        hear(mic, (1, False))
        await asyncio.wait_for(a.transcriber.checking.wait(), 2)
        if chime_first:
            a.transcriber.go.set()
            await wait_until(lambda: chimes)
        hear(mic, *TAIL, *REQUEST, *QUIET)
        if not chime_first:
            await wait_until(lambda: a.recorder.results)
            a.transcriber.go.set()
        await wait_until(lambda: ended)
    assert [t for t, _ in resp.calls] == ["open notepad"] and chimes == ["wake"]
    assert len(a.recorder.results[0]) == 16 * 1280  # the end of the name and the closing silence
    assert a.transcriber.lengths[:2] == [1280, 27 * 1280]  # the request: nothing of the queue was thrown away


async def test_a_very_slow_check_does_not_use_up_the_wait_after_the_chime():
    a, mic, resp, ended, chimes = real([])
    a.transcriber = SlowCheck(["Hey Ivaren", "open notepad"])
    async with running(a):
        await wait_until(lambda: mic.queues)
        hear(mic, (1, False), (143, False), *REQUEST, *QUIET)  # over 11 s before anything is said
        await wait_until(lambda: a.recorder.results)
        await asyncio.sleep(0.05)  # the recording is closed first; a shorter sleep takes no time on Windows
        a.transcriber.go.set()
        await wait_until(lambda: ended)
    assert a.recorder.results[0] is None and [t for t, _ in resp.calls] == ["open notepad"]


async def test_a_request_said_in_one_breath_is_recorded_once():
    a, mic, resp, ended, chimes = real(["Hey Ivaren", "open notepad"])
    async with running(a):
        await wait_until(lambda: mic.queues)
        hear(mic, (1, False), (12, True), (14, False), *QUIET)
        await wait_until(lambda: ended)
    assert [t for t, _ in resp.calls] == ["open notepad"]
    assert a.recorder.timeouts == [CFG.vad.start_timeout_seconds, CFG.followup_seconds]


async def test_quiet_after_a_quick_check_is_waited_for_only_once():
    a, mic, resp, ended, chimes = real(["Hey Ivaren"])
    async with running(a):
        await wait_until(lambda: mic.queues)
        hear(mic, (1, False), *QUIET)
        await wait_until(lambda: a.recorder.results and a.state == "idle")
        await asyncio.sleep(0.02)
    assert a.recorder.timeouts == [CFG.vad.start_timeout_seconds] and a.recorder.results == [None]
    assert chimes == ["wake"] and resp.calls == []


class TailThenHeld(HeldRecorder):
    async def __call__(self, frames, start_timeout):
        if not self.timeouts:
            self.timeouts.append(start_timeout)
            return np.zeros(16000, dtype=np.int16)
        return await super().__call__(frames, start_timeout)


@pytest.mark.parametrize("action", [mute, mute_and_unmute, Assistant.interrupt])
async def test_muted_or_stopped_during_the_second_recording_answers_nothing(action):
    a, bus, resp, ended, chimes, resets = weak(["Hey Ivaren", "open notepad"])
    a.recorder = TailThenHeld()
    async with running(a):
        await asyncio.wait_for(a.recorder.started.wait(), 2)
        action(a)
        await wait_until(lambda: a.state in ("idle", "muted"))
        assert a.recorder.cancelled and len(a.recorder.timeouts) == 2
    assert chimes == ["wake"] and resp.calls == [] and transcripts(bus) == [] and len(a.transcriber.lengths) == 1


async def test_no_second_recording_when_muted_just_as_the_first_one_ended():
    a = weak([])[0]
    first = asyncio.create_task(asyncio.sleep(0, np.zeros(16000, dtype=np.int16)))
    a._mute_changed.set()  # muted and unmuted again: a new recording would forget that
    assert await a._after_check(first) is None
    assert a.recorder.timeouts == []


async def test_the_next_check_does_not_start_with_the_sound_of_a_dropped_one():
    a, mic, bus, resp, ended = make([None] * 30 + ["candidate", None, None, "candidate"], [None, None],
                                    ["what a nice day", "nothing"], frames=40)
    async with running(a):
        await wait_until(lambda: len(a.transcriber.lengths) == 2)
    assert a.transcriber.lengths == [21 * 1280, 3 * 1280]


async def test_after_a_clear_wake_word_the_request_is_taken_as_it_is():
    a, mic, bus, resp, ended = make(["wake"], [16000, 16000, None], ["What time is it?", "Hey Ivan, open the file"])
    async with running(a):
        await wait_until(lambda: ended)
    assert [c[0] for c in resp.calls] == ["What time is it?", "Hey Ivan, open the file"]
    assert a.transcriber.checked_name == [False, False]


@pytest.mark.parametrize("text", ["", "you", "Thank you."])
async def test_blank_or_hallucinated_transcript_returns_idle(text):
    a, mic, bus, resp, ended = make(["wake"], [16000], [text])
    async with running(a):
        await wait_until(lambda: a.transcriber.lengths)
        await asyncio.sleep(0.05)
    assert resp.calls == []
    assert bus.states()[-1] == "idle"


async def test_muted_ignores_wake():
    a, mic, bus, resp, ended = make(["wake"], [16000], ["hello"])
    a.set_muted(True)
    async with running(a):
        await asyncio.sleep(0.05)
    assert resp.calls == []
    assert "muted" in bus.states()


async def test_assistant_calls_on_turn_end_after_speaking():
    a, mic, bus, resp, ended = make(["wake"], [16000, None], ["hello"])
    calls = []
    resp.on_turn_end = lambda: calls.append(len(a.speaker.spoken))
    async with running(a):
        await wait_until(lambda: ended)
    assert calls == [1]


class DrainSpeaker(FakeSpeaker):
    def __init__(self):
        super().__init__()
        self.log = []

    async def drain(self):
        self.log.append("drain")

    async def say_now(self, text):
        self.log.append(f"say:{text}")


@pytest.mark.parametrize("texts,recordings,expected", [
    (["Yes, go ahead."], [16000], True),
    (["no thanks"], [16000], False),
    (["hmm maybe"], [16000], False),
    ([], [None], False),
])
async def test_confirm_drains_asks_and_listens(texts, recordings, expected):
    sp = DrainSpeaker()
    a, mic, bus, resp, ended = make([], recordings, texts, speaker=sp)
    a._q = mic.subscribe()
    a._in_turn = True
    assert await a.confirm("Shall I delete a.txt?") is expected
    assert sp.log[:2] == ["drain", "say:Shall I delete a.txt?"]
    assert a.recorder.timeouts == [CFG.confirm_timeout_seconds]
    assert any(k == "confirm" for k, _ in bus.events)


from ivaren.memory.conversations import ConvMatch  # noqa: E402


def match(cid, title, score, session=None):
    return ConvMatch(cid, session or f"s-{cid}", title, f"summary of {title}", 1.0, f"{cid}.md", score)


async def test_recall_single_match_picks_up_session():
    a, mic, bus, resp, ended = make(["wake"], [16000, 16000, None],
                                    ["continue the conversation about the slides", "add a conclusion"])
    async def lookup(topic):
        assert topic == "the slides"
        return [match("a", "Q3 slides", 5.0)]
    a.recall_lookup = lookup
    async with running(a):
        await wait_until(lambda: ended)
    assert "Picking up our conversation about Q3 slides." in " ".join(a.speaker.spoken)
    assert resp.calls[0][0] == "add a conclusion"
    assert ended[0].session_id == "s-a" and ended[0].seed_summary == "summary of Q3 slides"


async def test_recall_no_match_says_so():
    a, mic, bus, resp, ended = make(["wake"], [16000], ["resume our chat about volcanoes"])
    async def lookup(topic):
        return []
    a.recall_lookup = lookup
    async with running(a):
        await wait_until(lambda: a.speaker.spoken)
        await asyncio.sleep(0.02)
    assert "don't remember" in a.speaker.spoken[0] and resp.calls == []


async def test_recall_ambiguous_asks_and_uses_answer():
    a, mic, bus, resp, ended = make(["wake"], [16000, 16000, 16000, None],
                                    ["continue the conversation about the trip", "the Spain one", "book hotels"])
    async def lookup(topic):
        return [match("a", "Trip to Italy", 5.0), match("b", "Trip to Spain", 4.5)]
    a.recall_lookup = lookup
    async with running(a):
        await wait_until(lambda: ended)
    assert any("Did you mean" in s for s in a.speaker.spoken)
    assert ended[0].session_id == "s-b" and resp.calls[0][0] == "book hotels"


async def test_recall_last_conversation():
    a, mic, bus, resp, ended = make(["wake"], [16000, 16000, None], ["let's continue where we left off", "go on"])
    seen = []
    async def lookup(topic):
        seen.append(topic)
        return [match("z", "Garden plans", 0.0)]
    a.recall_lookup = lookup
    async with running(a):
        await wait_until(lambda: ended)
    assert seen == ["__last__"] and ended[0].session_id == "s-z"


async def test_local_command_show_dashboard_no_claude_call():
    a, mic, bus, resp, ended = make(["wake"], [16000], ["show dashboard"])
    got = []

    async def on_cmd(cmd):
        got.append(cmd)
        return "Dashboard's up."
    a.on_local_command = on_cmd
    async with running(a):
        await wait_until(lambda: a.speaker.spoken)
        await asyncio.sleep(0.02)
    assert got == ["show_dashboard"] and resp.calls == [] and a.speaker.spoken == ["Dashboard's up."]


async def test_local_command_mute():
    a, mic, bus, resp, ended = make(["wake"], [16000], ["go to sleep"])
    async with running(a):
        await wait_until(lambda: a.muted)
        await asyncio.sleep(0.02)
    assert resp.calls == [] and bus.states()[-1] == "muted"


async def test_spoken_words_stay_out_of_diagnostics(caplog):
    caplog.set_level("DEBUG")
    a, _, _, _, ended = make(["wake"], [16000, None], ["private phrase"])
    async with running(a):
        await wait_until(lambda: ended)
    assert "heard 14 characters" in caplog.text
    assert "private phrase" not in caplog.text


def test_file_log_omits_exception_text_and_arguments():
    import logging
    from ivaren.__main__ import DiagnosticFormatter
    error = ValueError("private phrase")
    record = logging.LogRecord("ivaren", logging.ERROR, "assistant.py", 12,
                               "heard %s", ("private phrase",), (ValueError, error, None))
    line = DiagnosticFormatter().format(record)
    assert "private phrase" not in line and "ValueError" in line
    try:
        raise error
    except ValueError:
        record.exc_info = sys.exc_info()
    line = DiagnosticFormatter().format(record)  # and where it happened
    assert "private phrase" not in line and " ValueError > test_assistant.py:" in line
