"""python -m ivaren [--echo] [--no-ui] [--config PATH] [--simulate a.wav b.wav --out-dir DIR]"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import traceback
from functools import partial
from pathlib import Path

from ivaren.config import load_config

log = logging.getLogger("ivaren")


class DiagnosticFormatter(logging.Formatter):
    """Keep request data, exception messages and third-party log output off disk."""

    def format(self, record):
        event = f"{record.module}.{record.funcName}:{record.lineno}"
        if record.exc_info:
            event += f" {record.exc_info[0].__name__}"
            places = traceback.extract_tb(record.exc_info[2])[-4:]  # only file names and lines: enough to find the fault
            event += "".join(f" > {os.path.basename(p.filename)}:{p.lineno}" for p in places)
        return f"{self.formatTime(record)} {record.levelname} {event}"


def setup_logging(cfg, verbose: bool) -> None:
    cfg.paths.logs.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    from logging.handlers import RotatingFileHandler
    fh = RotatingFileHandler(cfg.paths.logs / "ivaren.log", maxBytes=2_000_000, backupCount=1, encoding="utf-8")
    fh.setFormatter(DiagnosticFormatter())
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    root.addHandler(fh)
    if sys.stderr:
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        sh.setLevel(logging.INFO if verbose else logging.WARNING)
        sh.addFilter(lambda record: not getattr(record, "file_only", False))
        root.addHandler(sh)


async def print_events(bus) -> None:
    q = bus.subscribe()
    while True:
        e = await q.get()
        k = e["kind"]
        if k == "state":
            print(f"[{e['state']}]", flush=True)
        elif k == "transcript":
            print(f"  you: {e['text']}", flush=True)
        elif k == "reply_done":
            print(f"  ivaren: {e['text']}", flush=True)
        elif k == "error":
            print(f"  ! {e.get('message')}", flush=True)


# fn: Assistant.confirm and active: Assistant.active, once the assistant exists.
# stop_screen ends a screen action; start_screen allows them again when a new request starts.
CONFIRMER: dict = {}


def build_ivaren_tools(cfg, bus, extra_tools=None) -> list:
    """Memory tools plus the on-screen ones, when there is a desktop."""
    extra_tools = list(extra_tools or [])
    try:
        from ivaren.computer.screen_io import Win32ScreenIO
        from ivaren.computer.tools import ComputerTools
        computer = ComputerTools(Win32ScreenIO(), cfg.protect, Path.home(), publish=bus.publish,
                                 confirm_getter=lambda: CONFIRMER.get("fn"))
        CONFIRMER["stop_screen"], CONFIRMER["start_screen"] = computer.stop, computer.begin_turn
        extra_tools += computer.mcp_tools()
    except Exception as e:  # no desktop session, missing pyautogui, ...
        log.warning("on-screen computer use unavailable: %s", e)
    return extra_tools


def build_tool_options(cfg, server, names, hook) -> dict:
    """The tools and the safety hook as Claude Agent SDK options."""
    from claude_agent_sdk import HookMatcher
    from ivaren.tools.hook import deny_unexpected
    return dict(tools=list(cfg.claude.tools), allowed_tools=[*cfg.claude.tools, *names],
                mcp_servers={"ivaren": server}, add_dirs=[str(Path.home())], can_use_tool=deny_unexpected,
                hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[hook], timeout=120)]})


def build_responder(cfg, args, bus):
    """Returns (responder, connections or None). Nothing is connected until connections.start()."""
    if args.echo:
        from ivaren.assistant import EchoResponder
        return EchoResponder(), None
    from ivaren.codex.server import CodexServer
    from ivaren.config import user_config_path
    from ivaren.connections import CHATGPT, Connections
    from ivaren.engines import EngineSwitch, Shared, build_claude, build_codex, build_hook
    from ivaren.memory.conversations import ConversationIndex
    from ivaren.memory.rag import make_rag_search
    from ivaren.memory.tools import make_memory_tools
    from ivaren.memory.vault import Vault
    from ivaren.setup_user import save_mode
    from ivaren.tools.system_tools import create_ivaren_server, ivaren_tools
    cfg.paths.workspace.mkdir(parents=True, exist_ok=True)
    vault = Vault(cfg.paths.vault)
    vault.ensure()
    index = ConversationIndex(cfg.paths.data / "conversations.db")
    rag = make_rag_search(cfg.paths.data / "rag", cfg.nightly.embed_model)
    tools = ivaren_tools(cfg, build_ivaren_tools(cfg, bus, make_memory_tools(vault, index, rag=rag)))
    hook = build_hook(cfg, bus, lambda: CONFIRMER.get("fn"), active=lambda: CONFIRMER.get("active", lambda: False)())
    shared = Shared(cfg, bus, vault, tools, hook, build_tool_options(cfg, *create_ivaren_server(tools), hook))
    codex = CodexServer()
    switch = EngineSwitch(lambda mode: build_codex(shared, codex) if mode == CHATGPT else build_claude(shared, mode))
    switch.memory = (vault, index, switch.summary_ask)
    switch.usage = switch
    connections = Connections(cfg.auth.mode, codex, on_use=switch.use, publish=bus.publish,
                              save=lambda mode: save_mode(user_config_path(), mode))
    return switch, connections


class _Dashboard:
    def __init__(self, provider, runner, task):
        self.provider, self.runner, self.task = provider, runner, task

    async def close(self):
        self.task.cancel()
        await self.runner.cleanup()


async def start_dashboard(cfg, bus, key, on_window=None):
    """The window's server. It starts before everything slow; attach_dashboard() connects the rest."""
    import aiohttp
    from ivaren.memory.rag import rag_counts
    from ivaren.ui.data import WeatherCache, open_meteo_url, parse_open_meteo
    from ivaren.memory.obsidian import Notes
    from ivaren.ui.provider import DashboardProvider
    from ivaren.ui.server import start_server
    from ivaren.ui.vitals import VitalsSampler

    async def fetch_weather():
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as s:
            async with s.get(open_meteo_url(cfg.weather.lat, cfg.weather.lon)) as r:
                r.raise_for_status()
                return parse_open_meteo(await r.json(), cfg.weather.label)

    provider = DashboardProvider(
        bus=bus, assistant=None, requests_path=cfg.paths.logs / "requests.jsonl",
        nightly_path=cfg.paths.data / "nightly_status.json",
        usage=dict, memory=lambda: {"conversations": [], "rag": rag_counts(cfg.paths.data / "rag")},
        weather=WeatherCache(fetch_weather), mic_level=lambda: 0.0, notes=Notes(cfg.paths.vault),
        vitals=VitalsSampler(), time_offset_minutes=cfg.time_offset_minutes, on_window=on_window)
    runner = await start_server(provider, cfg.ui.port, key)
    return _Dashboard(provider, runner, asyncio.create_task(provider.run()))


def attach_dashboard(cfg, provider, assistant, mic, responder, connections) -> None:
    from ivaren.claude.usage import UsageTracker
    from ivaren.memory.conversations import ConversationIndex
    from ivaren.memory.rag import rag_counts
    usage = getattr(responder, "usage", None) or UsageTracker(cfg.paths.data / "usage.json")
    index = responder.memory[1] if getattr(responder, "memory", None) else ConversationIndex(
        cfg.paths.data / "conversations.db")
    provider.usage = lambda: {k: vars(w) for k, w in usage.snapshot().items()}
    provider.memory = lambda: {"conversations": [vars(m) for m in index.recent(20)],
                               "rag": rag_counts(cfg.paths.data / "rag")}
    provider.mic_level = lambda: getattr(mic, "level", 0.0)
    provider.voice_level = lambda: getattr(getattr(assistant, "speaker", None), "level", 0.0)
    provider.connections = connections
    provider.attach(assistant)


def load_listening(cfg):
    """The slow imports and the models that listen. Runs in a thread, so the window works meanwhile."""
    from ivaren.vad import load_vad
    vad = load_vad()  # first: it keeps openWakeWord's training code out
    from ivaren.wake import WakeDetector
    wake = WakeDetector.from_config(cfg.wake)
    import claude_agent_sdk  # noqa: F401  (the slowest import of build_responder)
    return vad, wake


async def amain(args, desktop=None) -> int:
    dashboard = None
    try:
        cfg = load_config(args.config)
        from ivaren.events import EventBus
        bus = EventBus()
        from ivaren.ui.server import new_key
        key = desktop.key if desktop else new_key()
        if cfg.ui.enabled and (args.serve or not args.no_ui):
            try:
                dashboard = await start_dashboard(cfg, bus, key, desktop.window_action if desktop else None)
            except OSError as e:  # e.g. port already in use: keep the assistant running without the dashboard
                log.warning("dashboard unavailable: %s", e)
                print(f"Dashboard unavailable ({e.strerror or e}). Change [ui] port in config.toml.", flush=True)
        if desktop:
            desktop.provider = dashboard and dashboard.provider
            desktop.ready.set()  # the window can open now and says that Ivaren is starting
        return await run_core(args, cfg, bus, key, dashboard, desktop)
    except Exception:
        # For logs\ivaren.log only: the error goes on to the caller, which shows it on the console.
        log.error("Ivaren stopped on an error", exc_info=True, extra={"file_only": True})
        raise
    finally:
        if desktop:
            desktop.close_windows()
        if dashboard:
            await dashboard.close()


async def run_core(args, cfg, bus, key, dashboard, desktop) -> int:
    from ivaren.assistant import Assistant
    from ivaren.audio.chime import play_chime
    from ivaren.audio.devices import resolve_device
    from ivaren.audio.speaker import Speaker
    from ivaren.stt import Transcriber

    def make_transcriber(cfg):
        local = Transcriber(cfg.stt.model, cfg.stt.compute_type, cfg.paths.models, cfg.stt.beam_size)
        if cfg.stt.cloud != "groq":
            return local
        from ivaren.stt_cloud import CloudTranscriber
        return CloudTranscriber(local, model=cfg.stt.cloud_model, prompt=cfg.stt.prompt)
    from ivaren.vad import record_utterance

    loop = asyncio.get_running_loop()
    out_dev = resolve_device(cfg.audio.output_device, "output")

    if args.simulate:
        from ivaren.audio.filemic import FileMic
        mic = FileMic(args.simulate, loop, gap_seconds=args.sim_gap, tail_seconds=cfg.followup_seconds + 4)
        chime = lambda kind: None  # noqa: E731
    else:
        from ivaren.audio.mic import MicStream
        from ivaren.audio.privacy import mic_privacy_block
        mic = MicStream(resolve_device(cfg.audio.input_device, "input"), loop, diagnose=mic_privacy_block)
        chime = partial(play_chime, device=out_dev)

    print("Loading models...", flush=True)
    vad, wake = await asyncio.to_thread(load_listening, cfg)
    responder, connections = build_responder(cfg, args, bus)
    if connections:
        connecting = connections.begin()
    v = cfg.vad
    recorder = lambda q, start_timeout: record_utterance(  # noqa: E731
        q, vad, start_timeout=start_timeout, end_silence=v.end_silence_seconds,
        max_seconds=v.max_utterance_seconds, speech_threshold=v.speech_threshold,
        on_speech=lambda: assistant.heard_speech())
    assistant = Assistant(
        cfg, mic=mic, wake=wake, recorder=recorder,
        transcriber=make_transcriber(cfg),
        speaker=Speaker(cfg.tts.voice, cfg.tts.length_scale, out_dev, cfg.tts.sentence_silence,
                        sink_dir=args.out_dir),
        responder=responder, bus=bus, chime=chime)
    if getattr(responder, "memory", None):
        from ivaren.memory.summarize import make_conversation_end
        vault, index, summary_ask = responder.memory

        async def file_conversation(conv):
            await make_conversation_end(vault, index, summary_ask(conv), responder.end, bus.publish)(conv)
        assistant.on_conversation_end = file_conversation

        async def recall_lookup(topic):
            return index.recent(1) if topic == "__last__" else index.search(topic)
        assistant.recall_lookup = recall_lookup
    elif hasattr(responder, "end"):
        assistant.on_conversation_end = responder.end
    CONFIRMER["fn"], CONFIRMER["active"] = assistant.confirm, assistant.active
    assistant.on_turn_start = lambda: CONFIRMER.get("start_screen", lambda: None)()
    assistant.on_stop = lambda: CONFIRMER.get("stop_screen", lambda: None)()
    address = f"http://127.0.0.1:{cfg.ui.port}/#{key}"  # whoever has it controls Ivaren: shown in the console, never logged
    if dashboard:
        attach_dashboard(cfg, dashboard.provider, assistant, mic, responder, connections)
        if connections:
            bus.publish("connections", connections=connections.snapshot())
        if not desktop:
            print(f"Dashboard: {address}", flush=True)
    state_watch = None
    if desktop:
        states = bus.subscribe()  # now, so that attach() muting the assistant is seen

        async def watch_state():
            while True:
                e = await states.get()
                if e["kind"] == "state":
                    desktop.on_state(e["state"])
                if e["kind"] in ("state", "computer", "reply_done"):
                    desktop.on_hud_event(e)
        state_watch = asyncio.create_task(watch_state())
        desktop.attach(assistant)  # in the same step as the window's server, so a mute can't fall between them
    if connections:
        try:
            await connecting
        except BaseException:  # quit from the window while still starting: leave no program behind
            await responder.close()
            await connections.close()
            raise
        if not connections.in_use:
            problem = connections.items.get(connections.mode, {}).get("detail", "")
            print(f"Not connected to an AI. {problem}".strip(), flush=True)
            if desktop:
                desktop.show_soon()  # connecting an AI is the next step
            elif not args.serve:
                print("Sign in with: python -m ivaren.connections chatgpt-account   (or claude-account)", flush=True)
                await responder.close()
                await connections.close()
                return 1

    printer = asyncio.create_task(print_events(bus))

    def on_mic(status):
        if dashboard:
            dashboard.provider.set_mic(status, getattr(mic, "problem", None))
        if desktop:
            desktop.on_state("lost" if status == "lost" else (assistant.state or "idle"))
    if hasattr(mic, "on_status"):
        mic.on_status = on_mic
    mic.start()
    if getattr(mic, "status", "ok") == "lost":  # it starts as "lost", so a first failure is no change
        on_mic("lost")
    async def on_local_command(cmd):
        if cmd == "quit" and desktop:
            desktop.quit()
            return None
        if cmd == "show_dashboard":
            if desktop:
                desktop.show_dashboard()
            else:
                import webbrowser
                webbrowser.open(address)
            return "Dashboard's up."
        if cmd == "hide_dashboard":
            if desktop:
                desktop.hide_dashboard()
            return "Done."
        return None
    assistant.on_local_command = on_local_command

    if connections:
        connections.on_switched = assistant.switch_chat  # the new AI doesn't know what was said to the other one

    print("Ivaren is listening. Say 'hey ivaren'. Ctrl+C to quit.", flush=True)
    run = asyncio.create_task(assistant.run())
    try:
        if args.simulate:
            await mic.finished.wait()
            while assistant.state not in ("idle", "muted"):
                await asyncio.sleep(0.1)
            run.cancel()
        await run
    except asyncio.CancelledError:
        pass
    finally:
        mic.stop()
        printer.cancel()
        if state_watch:
            state_watch.cancel()
        if desktop:
            desktop.close_windows()
        if connections:
            try:
                await responder.close()
            finally:
                await connections.close()
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(prog="ivaren")
    ap.add_argument("--config", type=Path, default=None)
    ap.add_argument("--echo", action="store_true", help="repeat what you said instead of asking an AI")
    ap.add_argument("--no-ui", action="store_true", help="no tray/dashboard (console only)")
    ap.add_argument("--serve", action="store_true", help="with --no-ui: still serve the dashboard at 127.0.0.1")
    ap.add_argument("--simulate", type=Path, nargs="+", help="feed WAV files instead of the microphone")
    ap.add_argument("--out-dir", type=Path, help="with --simulate: write spoken replies as WAV files here")
    ap.add_argument("--sim-gap", type=float, default=6.0, help="seconds of silence between simulated WAVs")
    ap.add_argument("--show", action="store_true", help="open the dashboard window (desktop shortcut)")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()
    from ivaren.util import utf8_stdout
    utf8_stdout()
    from ivaren.computer.screen_io import make_dpi_aware
    make_dpi_aware()  # before any window exists: screenshots, rects and clicks all in physical pixels
    from ivaren.claude.no_console import hide_child_consoles
    hide_child_consoles()  # no empty "claude" console windows under pythonw
    from ivaren.old_name import UNFINISHED, UNFINISHED_TEXT
    if UNFINISHED.exists():   # starting now would use empty settings: no private folders, no notes
        print(UNFINISHED_TEXT, flush=True)
        if args.show and sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, UNFINISHED_TEXT, "Ivaren", 0x30)
        sys.exit(1)
    from ivaren.claude.auth import scrub_env
    removed = scrub_env(os.environ)  # never bill the API, even if a key is set
    cfg = load_config(args.config)
    setup_logging(cfg, args.verbose)
    if removed:
        log.warning("removed from Ivaren's environment: %s", ", ".join(removed))
    login = None
    if cfg.ui.enabled and not (args.simulate or args.no_ui or args.echo):
        from ivaren.login import LoginStart
        login = LoginStart(cfg.paths.data)
        # Login task: pythonw -m ivaren. Desktop shortcut: pythonw -m ivaren --show.
        if not login.allowed(explicit=args.show or not Path(sys.executable).stem.lower().startswith("pythonw")):
            return
    if not args.simulate:  # simulations may run beside the real Ivaren
        from ivaren.single_instance import acquire, request_show
        if acquire() is None:
            if not args.show or request_show():
                sys.exit(0)
            msg = "Ivaren is already running (see the tray icon); not starting a second copy."
            log.warning(msg)
            print(msg, flush=True)
            sys.exit(0)
    try:
        if cfg.ui.enabled and not args.no_ui and not args.simulate:
            from ivaren.ui.desktop import DesktopApp
            app = DesktopApp(cfg)
            if login:
                app.on_quit = login.quit
            app.show_on_start = args.show
            sys.exit(app.run(lambda desktop: amain(args, desktop)))
        sys.exit(asyncio.run(amain(args)))
    except KeyboardInterrupt:
        print("Bye.")


if __name__ == "__main__":
    main()
