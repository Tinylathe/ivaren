"""The orchestrator: IDLE -> LISTENING -> THINKING -> SPEAKING -> FOLLOWUP -> IDLE."""
from __future__ import annotations

import asyncio
import contextlib
import difflib
import logging
import re
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum
from typing import AsyncIterator, Awaitable, Callable, Protocol

import numpy as np

from ivaren.confirm_text import parse_yes_no
from ivaren.local_commands import parse_local_command
from ivaren.memory.recall import parse_recall
from ivaren.speech_text import CodeFenceFilter, SentenceSplitter, sanitize_for_speech
from ivaren.vad import FRAME_SECONDS, ONSET_FRAMES
from ivaren.wake_text import is_noise_transcript, strip_wake_prefix

log = logging.getLogger(__name__)
PREROLL_FRAMES = 21  # ~1.7 s, checked for the name after a weak wake score
MIN_SPEECH_SECONDS = 0.4  # less speech than this after a weak hit is only the end of "Ivaren", not a request


class State(StrEnum):
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    SPEAKING = "speaking"
    FOLLOWUP = "followup"
    MUTED = "muted"


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    session_id: str | None = None
    turns: list[tuple[str, str]] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    seed_summary: str | None = None
    models: list[str] = field(default_factory=list)


class Responder(Protocol):
    def respond(self, text: str, conversation: Conversation) -> AsyncIterator[str]: ...


class EchoResponder:
    async def respond(self, text: str, conversation: Conversation) -> AsyncIterator[str]:
        yield f"You said: {text}"


Recorder = Callable[[asyncio.Queue, float], Awaitable[np.ndarray | None]]


UNMUTE_SECONDS = 45  # how long a question waits for a muted microphone
CHAT_IDLE_SECONDS = 15 * 60  # a typed chat quiet this long is saved and a new one starts


class Assistant:
    def __init__(self, cfg, *, mic, wake, recorder: Recorder, transcriber, speaker, responder: Responder,
                 bus, chime: Callable[[str], None]) -> None:
        self.cfg = cfg
        self.mic, self.wake, self.recorder = mic, wake, recorder
        self.transcriber, self.speaker, self.responder = transcriber, speaker, responder
        self.bus, self.chime = bus, chime
        self.state: State | None = None
        self.muted = False
        self.on_conversation_end: Callable[[Conversation], Awaitable[None]] | None = None
        self._preroll: deque[np.ndarray] = deque(maxlen=PREROLL_FRAMES)
        self._q: asyncio.Queue | None = None
        self._paused = asyncio.Event()  # frames reserved for a confirmation
        self._background: set[asyncio.Task] = set()
        self.end_timeout = 180.0
        self.recall_lookup: Callable[[str], Awaitable[list]] | None = None  # topic or '__last__' -> matches
        self.on_local_command: Callable[[str], Awaitable[str | None]] | None = None
        self._typed: asyncio.Queue[str] = asyncio.Queue()  # messages typed in the dashboard chat
        self._chat: Conversation | None = None
        self._chat_at = 0.0
        self._in_turn = self._switch_after_turn = False
        self._turn_no = 0  # changes when a turn ends, so a late answer can't count for the next one
        self._stop = asyncio.Event()  # the Stop button
        self.on_stop: Callable[[], None] | None = None  # lets a running screen action stop too
        self.on_turn_start: Callable[[], None] | None = None
        self._cut = False  # this turn was ended early: none of its tools may act any more
        self._mute_changed = asyncio.Event()
        self._hearing = False  # the user is saying, or has said, something that is not dealt with yet
        self._typed_waits = False  # a typed message that lets them finish first
        self.quit_requested = False

    # -- public ---------------------------------------------------------
    def set_muted(self, muted: bool) -> None:
        """Muting also drops a recording that is running: nothing of it is transcribed."""
        if muted != self.muted:
            self.muted = muted
            self._mute_changed.set()
        if self.state in (None, State.IDLE, State.MUTED):
            self._set_state(State.MUTED if muted else State.IDLE)

    def submit_text(self, text: str) -> None:
        """A message typed in the dashboard chat; answered in text (no voice) after any current turn."""
        self._typed.put_nowait(text)
        if self.state != State.FOLLOWUP:
            return
        if self._hearing:  # what is being said is answered first, then this
            self._typed_waits = True
        else:  # nothing is running, Ivaren only waits for more: answer now
            self.interrupt()

    def heard_speech(self) -> None:
        """The recorder says that the user has started to talk."""
        self._hearing = True

    def interrupt(self) -> None:
        """The Stop button: ends the reply, the speech, the listening or the open question right now."""
        if self.state in (None, State.IDLE, State.MUTED):
            return
        self._stop.set()
        self.speaker.stop()
        if self.on_stop:
            self.on_stop()

    def active(self) -> bool:
        """A request is being answered and wasn't stopped, so its tools may act."""
        return self._in_turn and not self._cut and not self._stop.is_set()

    def new_chat(self) -> None:
        self._end_chat()

    def switch_chat(self) -> None:
        """Another AI took over. It starts with an empty chat, after a reply that is still running."""
        self._switch_after_turn = self._in_turn
        if not self._in_turn:
            self._end_chat()
            self.bus.publish("chat_switched")

    async def run(self) -> None:
        self._q = self.mic.subscribe()
        self._set_state(State.MUTED if self.muted else State.IDLE)
        frame_t: asyncio.Task | None = None
        text_t: asyncio.Task | None = None
        try:
            while not self.quit_requested:
                self._stop.clear()
                frame_t = frame_t or asyncio.create_task(self._q.get())
                text_t = text_t or asyncio.create_task(self._typed.get())
                done, _ = await asyncio.wait({frame_t, text_t}, return_when=asyncio.FIRST_COMPLETED)
                if text_t in done:
                    text, text_t = text_t.result(), None
                    if not frame_t.done():
                        frame_t.cancel()  # the turn below reads the microphone queue itself
                    frame_t = None
                    await self._guarded(self._text_turn(text))
                    continue
                frame, frame_t = frame_t.result(), None
                self._preroll.append(frame)
                if self.muted:
                    continue
                hit = self.wake.process(frame)
                if hit:
                    await self._guarded(self._on_wake(hit))
        finally:
            for t in (frame_t, text_t):
                if t:
                    t.cancel()
            self.mic.unsubscribe(self._q)

    async def _guarded(self, coro) -> None:
        try:
            await coro
        except Exception as e:  # keep listening whatever broke (device unplugged, disk full...)
            log.exception("turn failed")
            self.bus.publish("error", message=f"{type(e).__name__}: {e}")
            with contextlib.suppress(Exception):
                self.chime("error")
            self.wake.speaking = False
            self._idle()

    async def _text_turn(self, text: str) -> None:
        self._typed_waits = False
        now = time.monotonic()
        if self._chat is not None and now - self._chat_at > CHAT_IDLE_SECONDS:
            self._end_chat()
        if self._chat is None:
            self._chat = Conversation()
        self._chat_at = now
        log.info("typed message, %d characters", len(text))
        self.bus.publish("transcript", text=text, typed=True)
        try:
            await self._turn(self._chat, text, voice=False)
        finally:
            self._idle()

    def _end_chat(self) -> None:
        conv, self._chat = self._chat, None
        if conv is not None:
            self._finish(conv)

    def _finish(self, conv: Conversation) -> None:
        if conv.turns:
            self.bus.publish("conversation_end", conversation_id=conv.id, turns=len(conv.turns))
            if self.on_conversation_end:
                task = asyncio.create_task(self._end_in_background(conv))
                self._background.add(task)
                task.add_done_callback(self._background.discard)

    async def confirm(self, question: str) -> bool:
        """Ask a yes/no question out loud (after current speech) and listen. Silence/unclear = False."""
        if not self._in_turn:
            return False  # the reply that asks was stopped meanwhile
        turn = self._turn_no

        def stopped() -> bool:
            return self._stop.is_set() or self._turn_no != turn
        self._paused.set()
        previous = self.state
        try:
            if hasattr(self.speaker, "drain"):
                await self.speaker.drain()
            self.bus.publish("confirm", question=question)
            if not stopped():
                await self.speaker.say_now(f"{question} Unmute me to answer." if self.muted else question)
            audio = None
            if await self._unmuted() and not stopped():  # Stop means no
                self.chime("wake")
                self._discard_backlog()  # never let Ivaren's own voice answer the question
                self._set_state(State.LISTENING)
                audio = await self._record(self.cfg.confirm_timeout_seconds)
            answer = None
            if audio is not None:
                heard = await self.transcriber.transcribe(audio)
                if self.muted:
                    heard = ""
                self.bus.publish("transcript", text=heard)
                answer = None if self._is_echo(heard, question) else parse_yes_no(heard)
            ok = answer is True and not stopped()
            self.bus.publish("confirm", question=question, answer=ok)
            return ok
        finally:
            if self._turn_no == turn:
                self._paused.clear()
                self.wake.reset()
                if previous:
                    self._set_state(previous)

    # -- internals ------------------------------------------------------
    def _set_state(self, state: State) -> None:
        if state != self.state:
            self.state = state
            self.bus.publish("state", state=state.value)

    def _idle(self) -> None:
        self.wake.speaking = False
        self._set_state(State.MUTED if self.muted else State.IDLE)

    async def _unmuted(self) -> bool:
        """A question was asked while the microphone is off: give the user time to switch it on. False = no answer."""
        end = time.monotonic() + UNMUTE_SECONDS
        while self.muted and not self._stop.is_set():
            self._mute_changed.clear()
            waits = [asyncio.create_task(e.wait()) for e in (self._mute_changed, self._stop)]
            done, _ = await asyncio.wait(waits, timeout=end - time.monotonic(), return_when=asyncio.FIRST_COMPLETED)
            for t in waits:
                t.cancel()
            if not done:
                return False
        return not self._stop.is_set()

    async def _record(self, timeout: float):
        """Record what the user says. None when nothing was said, the microphone is muted or Stop was pressed."""
        self._hearing = False
        if self._stop.is_set() or self.muted or (self._typed_waits and self.state == State.FOLLOWUP):
            return None
        self._mute_changed.clear()
        record = asyncio.create_task(self.recorder(self._q, timeout))
        ends = [asyncio.create_task(e.wait()) for e in (self._stop, self._mute_changed)]
        try:
            await asyncio.wait({record, *ends}, return_when=asyncio.FIRST_COMPLETED)
            return None if self._stop.is_set() or self._mute_changed.is_set() else await record
        finally:
            for t in (record, *ends):
                t.cancel()
            await asyncio.gather(record, *ends, return_exceptions=True)

    async def _listen(self, start_timeout: float, recording: Awaitable | None = None) -> str | None:
        """Record (or wait for `recording`) + transcribe. Returns cleaned request text,
        or None (nothing usable)."""
        audio = await (recording or self._record(start_timeout))
        self.wake.reset()
        if audio is None:
            return None
        self._hearing = True
        self.bus.publish("heard")  # the recording is over: the window can say so before the text is ready
        text = (await self.transcriber.transcribe(audio)).strip()
        if self._stop.is_set() or self.muted:
            return None
        # People share this log when they report a problem. What was said is only in logs/requests.jsonl.
        log.info("heard %d characters", len(text))
        self.bus.publish("transcript", text=text)
        text = strip_wake_prefix(text)[1]
        if is_noise_transcript(text):
            return None
        # Includes follow-ups and interruptions, before any AI or recall routing.
        if cmd := parse_local_command(text):
            await self._local(cmd)
            return None
        return text

    async def _check_name(self) -> Awaitable | None:
        """A weak wake score: transcribe the last moments while already recording what follows.
        Returns the request's recording to wait for. None: no name, or mute or Stop came first."""
        moments = np.concatenate(self._preroll)
        self._mute_changed.clear()  # an earlier mute doesn't count
        recording = asyncio.create_task(self._record(self.cfg.vad.start_timeout_seconds))
        named = False
        try:
            heard = await self.transcriber.transcribe(moments, checking_name=True)
            if not (self._stop.is_set() or self.muted or self._mute_changed.is_set()):
                named = strip_wake_prefix(heard.strip(), sounded_like_it=True)[0]
                if not named:
                    log.info("heard something without the wake word")
        finally:
            if not named:
                recording.cancel()
                await asyncio.gather(recording, return_exceptions=True)
                self.wake.reset()
                self._preroll.clear()  # the next check must not start with this sound
        return self._after_check(recording) if named else None

    async def _after_check(self, recording: asyncio.Task):
        """The request after a weak hit. The recording made during the name check may be over too early, with
        nothing or only the end of "Ivaren": then record once more. What was said since is still queued."""
        over = recording.done()  # before the chime
        audio = await recording
        if self._mute_changed.is_set():
            return None  # no second recording: it would forget the mute when it starts
        vad = self.cfg.vad
        shortest = ONSET_FRAMES * FRAME_SECONDS + vad.end_silence_seconds + MIN_SPEECH_SECONDS
        too_early = over if audio is None else len(audio) < shortest * 16_000
        if not too_early:
            return audio
        queued = self._q.qsize() * FRAME_SECONDS  # added, so it does not use up the wait after the chime
        return await self._record(vad.start_timeout_seconds + queued)

    async def _on_wake(self, hit: str) -> None:
        recording = None
        if hit == "candidate":  # not sure: no chime and no "listening" until the name is confirmed
            recording = await self._check_name()
            if recording is None:
                self._idle()
                return
        self.chime("wake")
        self._set_state(State.LISTENING)
        text = await self._listen(self.cfg.vad.start_timeout_seconds, recording)
        if text is None:
            self._idle()
            return
        topic = parse_recall(text) if self.recall_lookup else None
        if topic:
            await self._recall(topic)
            return
        await self.converse(Conversation(), text)

    async def _local(self, cmd: str) -> None:
        if cmd == "quit":
            self.quit_requested = True
        reply = await self.on_local_command(cmd) if self.on_local_command else None
        if cmd == "mute":
            await self._say(reply or "Going quiet. Unmute me from the tray.")
            self.set_muted(True)
            self._idle()
            return
        if reply:
            await self._say(reply)
        self._idle()

    async def _say(self, text: str) -> None:
        if self._stop.is_set():
            return

        async def one():
            yield text
        self._set_state(State.SPEAKING)
        await self.speaker.speak(one())
        self._discard_backlog()

    def _discard_backlog(self) -> None:
        """Drop microphone frames queued while nobody was reading them (Ivaren's own speech)."""
        if self._q is None:
            return
        while not self._q.empty():
            self._q.get_nowait()

    @staticmethod
    def _is_echo(heard: str, said: str) -> bool:
        norm = lambda t: " ".join(re.findall(r"[a-z']+", t.lower()))  # noqa: E731
        return difflib.SequenceMatcher(None, norm(heard), norm(said)).ratio() >= 0.75

    @staticmethod
    def _pick(answer: str | None, options: list):
        if not answer:
            return None
        a = answer.lower()
        if re.search(r"(first|former)", a):
            return options[0]
        if re.search(r"(second|latter|other|last)", a):
            return options[1]
        words = set(re.findall(r"\w{3,}", a))
        scored = [(len(words & set(re.findall(r"\w{3,}", o.title.lower()))), i) for i, o in enumerate(options)]
        best, i = max(scored)
        return options[i] if best else None

    async def _recall(self, topic: str) -> None:
        matches = await self.recall_lookup(topic)
        if not matches:
            await self._say("I don't remember a conversation about that.")
            self._idle()
            return
        m = matches[0]
        if topic != "__last__" and len(matches) > 1 and matches[1].score >= 0.8 * matches[0].score:
            await self._say(f"Did you mean {matches[0].title}, or {matches[1].title}?")
            self._set_state(State.LISTENING)
            m = self._pick(await self._listen(self.cfg.vad.start_timeout_seconds + 3), matches[:2])
            if self.quit_requested:
                return
            if m is None:
                await self._say("Never mind, then.")
                self._idle()
                return
        conv = Conversation(session_id=m.session_id, seed_summary=m.summary)
        await self._say(f"Picking up our conversation about {m.title}. Go ahead.")
        self._set_state(State.FOLLOWUP)
        nxt = await self._listen(self.cfg.followup_seconds)
        if nxt is None:
            self._idle()
            return
        await self.converse(conv, nxt)

    async def converse(self, conv: Conversation, text: str) -> None:
        """Run turns (with follow-ups) until the user goes quiet, then end the conversation."""
        try:
            while True:
                interrupted = await self._turn(conv, text)
                if self._stop.is_set():
                    break
                if interrupted:
                    self.chime("wake")
                    self._set_state(State.LISTENING)
                    nxt = await self._listen(self.cfg.vad.start_timeout_seconds)
                else:
                    self._set_state(State.FOLLOWUP)
                    nxt = await self._listen(self.cfg.followup_seconds)
                if nxt is None:
                    break
                text = nxt
        finally:
            self._idle()
            self._finish(conv)

    async def _end_in_background(self, conv: Conversation) -> None:
        try:
            await asyncio.wait_for(self.on_conversation_end(conv), self.end_timeout)
        except Exception:
            log.exception("conversation end handler failed")

    async def _turn(self, conv: Conversation, text: str, voice: bool = True) -> bool:
        self._in_turn, self._cut = True, False
        if self.on_turn_start:
            self.on_turn_start()
        try:
            return await self._run_turn(conv, text, voice)
        finally:
            self._in_turn = False
            self._turn_no += 1
            self._paused.clear()  # a question that was still open is over too
            if self._switch_after_turn:
                self.switch_chat()

    async def _run_turn(self, conv: Conversation, text: str, voice: bool) -> bool:
        """One request/reply. Returns True if the user interrupted with the wake word or Stop.
        voice=False (typed chat): the reply is only shown as text, never spoken."""
        self._set_state(State.THINKING)
        self.wake.speaking = voice
        reply: list[str] = []

        async def sentences():
            fences, splitter, first = CodeFenceFilter(), SentenceSplitter(), True
            async def emit(raw_list):
                nonlocal first
                for raw in raw_list:
                    s = sanitize_for_speech(raw)
                    if s:
                        if first:
                            first = False
                            if voice:
                                self._set_state(State.SPEAKING)
                            self.bus.publish("first_audio")
                            if hasattr(self.responder, "on_first_audio"):
                                self.responder.on_first_audio()
                        yield s
            async for delta in self.responder.respond(text, conv):
                reply.append(delta)
                self.bus.publish("reply_delta", text=delta)
                async for s in emit(splitter.feed(fences.feed(delta))):
                    yield s
            async for s in emit(splitter.feed(fences.flush()) + splitter.flush()):
                yield s

        async def silent(gen) -> bool:
            async for _ in gen:
                pass
            return True

        speak = asyncio.create_task(self.speaker.speak(sentences()) if voice else silent(sentences()))
        stop = asyncio.create_task(self._stop.wait())
        interrupted = False
        try:
            while not speak.done():
                if self._stop.is_set():
                    interrupted = True
                    speak.cancel()
                    break
                if self._paused.is_set():  # a confirmation owns the microphone right now
                    await asyncio.wait({speak}, timeout=0.05)
                    continue
                get = asyncio.create_task(self._q.get())
                done, _ = await asyncio.wait({speak, get, stop}, return_when=asyncio.FIRST_COMPLETED)
                if get not in done:
                    get.cancel()
                    continue
                frame = get.result()
                self._preroll.append(frame)
                if not self.muted and self.wake.process(frame) == "wake":
                    log.info("interrupted by wake word")
                    interrupted = self._cut = True
                    self.speaker.stop()
                    if self.on_stop:
                        self.on_stop()
                    speak.cancel()
                    break
        finally:
            stop.cancel()
            if not speak.done():
                self.speaker.stop()
                speak.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await speak
            self.wake.speaking = False
            if hasattr(self.responder, "on_turn_end"):
                self.responder.on_turn_end()
        conv.turns.append((text, "".join(reply)))
        self.bus.publish("reply_done", text="".join(reply), interrupted=interrupted, typed=not voice)
        return interrupted
