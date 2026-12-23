# Ivaren

/ɪˈvɑːrən/

A voice **and** text assistant for Windows that can actually use your PC. Say **"Hey Ivaren"** or type in its
window, ask anything, and it answers using your ChatGPT or Claude plan. It can open apps, click and type on your screen while you watch,
manage files, search the web and remember past conversations, with safeguards you can configure.

Free and open source (MIT). Windows 10/11 only.

![Ivaren's window with a chat. At the bottom, an amber card asks for a spoken yes or no before deleting old files.](docs/pictures/window.webp)

The bottom of the window always says what Ivaren is doing: ready, listening, thinking, speaking, using your screen, or
waiting for your yes or no. **Stop** and **Mute** are next to it.

## Install

You need Windows 10 or 11, an internet connection and about 3 GB of space. It takes 5 to 15 minutes. Pick one way:

### Download the installer (no coding needed)

1. Download **[IvarenSetup.exe](https://github.com/Tinylathe/ivaren/releases/latest/download/IvarenSetup.exe)** and open it.
2. Windows may show "Windows protected your PC", because the installer has no paid certificate. Click **More info**,
   then **Run anyway**. You can read everything it does: [installer/Ivaren.iss](installer/Ivaren.iss) and
   [setup.ps1](setup.ps1).
3. Answer its questions (city, Obsidian, start with Windows) and wait. At the end, Ivaren opens.

### Or install from a terminal

Open **PowerShell** and paste:

```powershell
irm https://raw.githubusercontent.com/Tinylathe/ivaren/main/install.ps1 | iex
```

Both ways install Ivaren for you only, in `%LOCALAPPDATA%\Programs\Ivaren`, without administrator rights. They add what
is missing: Python 3.11, the voice models and, on some PCs, Microsoft's WebView2 and C++ libraries.

Setup checks Python package downloads against locked SHA-256 checksums and checks publisher
signatures on programs it downloads directly. The terminal installer trusts GitHub HTTPS for the
Ivaren source ZIP. It has no independent checksum or signature. Voice models are checked by loading them.

### Update or uninstall

**To update**, do the same again: your settings, sign-in and memory stay. The app got a new name and a new wake word in
version 0.4.0. If you have an older version, close Obsidian first. The update then gives your app folder, settings,
shortcut and notes folder the new name, also in Obsidian. The text of your notes doesn't change. Sensitivity settings
you made for the old wake word don't carry over.
If you also have an older copy in another folder, for example from git, update it too before you use it again: both
share their settings and list of private folders, and those move.

**To uninstall**, use Windows Settings > Apps > Ivaren. After a terminal install, run
`powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\Programs\Ivaren\scripts\uninstall.ps1"` (add `-AlsoData` to
delete settings and the ChatGPT sign-in too), then delete the folder. Your notes are never deleted.

### Your notes in Obsidian (optional)

Ivaren writes what it remembers as plain Markdown notes in the `IvarenVault` folder of your user folder.
[Obsidian](https://obsidian.md) is a free app that shows them nicely. Setup asks if you want it. If you say yes, it
installs Obsidian, adds your notes to it, and leaves your other vaults alone. You can do it later too:
`powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\Programs\Ivaren\scripts\setup-obsidian.ps1"`.

### Connect ChatGPT or Claude

The first time, Ivaren's window asks which AI to connect. Press **Connect**, sign in on the page that opens in your browser, and
Ivaren starts using it. You can connect both and press **Use** to switch; the new AI starts with an empty chat.

| Connection | What you need | Cost |
|---|---|---|
| **ChatGPT** | a Free, Go, Plus or Pro plan | included in your plan; Free has a small limit that OpenAI can change |
| **Claude** | a Claude Pro or Max plan | included in your plan |
| **Anthropic API key** | a key from [console.anthropic.com](https://console.anthropic.com), entered in the terminal setup | pay per use |

Ivaren never sees your password. ChatGPT sign-in is done by OpenAI's [Codex](https://github.com/openai/codex) and uses
your plan's Codex limits. Claude sign-in is done by Anthropic's Claude Code, in its own window, and is shared with
Claude Code if you use it. With a plan, Ivaren never uses an API key, even if one is set on your PC, so it can't bill
you unexpectedly. An API key you enter is stored as a Windows user environment variable (`IVAREN_ANTHROPIC_API_KEY`),
never in Ivaren's files. To enter one, run `Install-Ivaren.bat` in Ivaren's folder and choose 3.

Anthropic's [terms](https://code.claude.com/docs/en/legal-and-compliance) ask developers of other apps to use API keys
rather than Claude plans. If you want to be sure to stay within them, choose ChatGPT or an Anthropic API key.

### Optional: better speech recognition

Speech recognition starts on your PC. To send clips to [Groq](https://console.groq.com/keys),
run `Install-Ivaren.bat` and answer yes to the speech question. Enter a key if asked.
A key alone never enables Groq. Run setup again and answer no to switch it off.

## Using it

- **Talk:** "Hey Ivaren..." (a chime confirms). After it answers you have 15 s to reply without the wake word.
  Say "Hey Ivaren" while it talks to interrupt.
- **Type:** at the bottom of the window. Enter sends, Shift+Enter adds a line, **New chat** starts over.
  Typed messages are answered in text only.
- **Keys:** Esc stops Ivaren, Ctrl+M switches the microphone off and on, Tab reaches every button.
- **History** shows your last conversations and opens your notes. **Details** shows your plan's usage, this computer,
  the memory index and what Ivaren did. In a small window both are in the menu.
- **On your screen:** ask "open the calculator and compute 12 times 7" and watch it work. To stop it at once, push
  the mouse into the **top-left corner** of the screen, say "Hey Ivaren", or press **Stop** in its window.
- **Model choice:** with Claude, a quick router picks Haiku, Sonnet or Opus per request; with ChatGPT, Ivaren uses
  one everyday model. Say "think hard" to force the best model, "quick answer" for the fastest.
- **Memory:** "remember that I prefer metric units", "let's continue where we left off".
- **Quit completely** with **Quit Ivaren** in the window's menu, the window's **X**, **Quit** on the corner pill, or **Quit Ivaren**
  in the tray menu. By voice, say "Hey Ivaren", wait for the chime, then say "quit" or "close Ivaren".
  This releases the microphone and stops the app until you open the Desktop shortcut or sign in to Windows again.
  The independent nightly indexer can still run without opening a window.
- **Hide** with **Hide to tray** in the window's menu, the minimize button, **Hide** on the corner pill, or "hide dashboard". Ivaren keeps listening with all
  windows hidden. Say "show dashboard", click the tray icon or use the Desktop shortcut to bring it back.
  Say "go to sleep" to mute, and use the window or the tray menu to unmute.

### Performance

The new window needs about a tenth of the processor time of the one before while Ivaren listens, thinks or speaks, and
almost none while it waits. A hidden window is put to sleep. Ivaren's core uses 28% less memory, and its window no longer
waits for the speech models: its page is ready after 0.2 instead of 2 seconds. In a quiet room the wake word model rests
too: the core then uses 1.3% of one processor core instead of about 6%. (Medians of three runs on a Linux test
computer, with a simulated silent microphone and no account checks. Windows will differ.)

#### In [0.3.1](https://github.com/Tinylathe/ivaren/releases/tag/v0.3.1)

Compared with 0.3.0, Ivaren used **93% less idle CPU** and **36% less working memory** before the first
conversation. Startup time fell **71%**, from 6.32 to 1.86 seconds. These are medians of three runs per
version on one Windows PC with simulated microphone silence and no account checks.

The wake detector stays ready. Ivaren loads speech models and Claude's response clients on demand,
so the first spoken request or reply can take longer. CPU readings and weather refresh when Details is open.

## Safety

Ivaren asks for a clear spoken **yes** before deleting files, installing software, sending data,
running scripts or shutting down. It also asks before replacing a nonempty file outside its workspace
or cutting more than 200 characters or half a file. Small edits usually go ahead.
It checks named buttons such as Send, Buy and Delete and risky keys such as Delete or Enter where
they could submit something. Windows can leave a button unnamed, especially an icon. Ivaren can
miss that action. Watch the screen while it works.

Silence, an unclear reply or "I didn't say yes" means no. **Stop** cancels the current request and any
pending question until your next request. It cannot undo an action already taken. **Mute** keeps
the microphone off for requests and confirmations. You can still type. Unmute to answer a question
within 45 seconds or Ivaren declines.

You can block private folders and names. Add them in `%APPDATA%\Ivaren\config.toml`:

```toml
[protect]
paths = ["~/Documents/Taxes", "~/Documents/Company"]
keywords = ["Payroll", "Confidential"]
```

Protected windows are blacked out before any screenshot reaches the AI, and Ivaren can't click or type into them.
Details and limits: [SECURITY.md](SECURITY.md).

## What leaves your PC

Your requests, and the screenshots and files Ivaren reads for them, go to the AI you use: OpenAI (ChatGPT) or
Anthropic (Claude). Optional: voice clips to Groq if you opted in during setup; your city to
Open-Meteo for the weather. Wake-word detection, the voice and (without Groq) speech recognition run locally.

## Settings

Your own settings live in `%APPDATA%\Ivaren\config.toml` and override the defaults in `config.toml` (the app's
file; don't edit it, updates replace it). Useful keys:

| Setting | What it does |
|---|---|
| `[auth] mode` | the AI to start with: `"chatgpt-account"`, `"claude-account"` or `"anthropic-key"` (the button with the AI's name, at the top of the window, changes it) |
| `[codex.tiers.*] model`, `effort` | the ChatGPT models; `model = ""` = your account's default |
| `[protect] paths`, `keywords` | your private folders/names (see Safety) |
| `[weather] label`, `lat`, `lon` | weather location (setup fills it in) |
| `[audio] input_device`, `output_device` | part of a device name, `""` = Windows default |
| `[wake] threshold`, `speaking_threshold` | wake word sensitivity |
| `[vad] end_silence_seconds` | how long a pause ends your sentence |
| `[stt] prompt` | names/words it keeps mishearing |
| `[hud] fullscreen_on_wake` | the full-screen display when you say "Hey Ivaren" |
| `time_offset_minutes` | correct a wrong PC clock |

## Troubleshooting

The window uses a local server with a new key on each start. Keep its URL private.
`logs\ivaren.log` contains diagnostic locations and error types and is safe to share.
A `logs\before-0.4.0.log` can contain more, so read it before sharing it. **Keep `logs\requests.jsonl` private.** It contains your requests.

| Problem | Fix |
|---|---|
| Doesn't hear you | Settings, Privacy & security, Microphone: allow access for desktop apps (and the Python entry), restart Ivaren |
| Doesn't react to "Hey Ivaren" | lower `[wake] threshold` a little; check the microphone in Windows sound settings |
| "I'm not connected to an AI yet" | open Ivaren's window and press **Connect** next to ChatGPT or Claude |
| Sign-in fails or the page doesn't open | press **Cancel**, then **Connect** again. Or run `.venv\Scripts\python.exe -m ivaren.connections chatgpt-account` in the Ivaren folder |
| Wakes itself while talking | raise `[wake] speaking_threshold` (laptop speakers), or use headphones |
| "Ivaren is already running" | it's in the tray (near the clock); the Desktop icon brings its window up |
| Anything else | look at `logs\ivaren.log` in the Ivaren folder, and open an issue with the relevant lines |

## For developers

```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1      # same as the .bat (flags: -NoQuestions -WithNightly)
.venv\Scripts\python.exe -m ivaren                        # run (tray + window)
.venv\Scripts\python.exe -m ivaren --no-ui --echo         # console; repeats what you say (no AI)
.venv\Scripts\python.exe -m pytest                        # tests
powershell -ExecutionPolicy Bypass -File installer\build.ps1     # IvarenSetup.exe (needs Inno Setup 6)
```

Layout: `src/ivaren/assistant.py` (wake, listen, turn loop) · `connections.py` + `engines.py`
(sign-in, switching AI) · `claude/` (Agent SDK runner, tiers, prompts, auth) · `codex/` (ChatGPT through Codex) ·
`tools/` (policy every tool call passes) · `computer/` (screen, mouse, keyboard, redaction) · `ui/` (dashboard,
HUD, tray) · `memory/` + `nightly/` (Obsidian notes, optional local indexer with Ollama, run setup with
`-WithNightly`).

To release: raise the version in `pyproject.toml` and `src/ivaren/__init__.py`, commit, push a tag such as `v0.5.0`,
or publish a pre-release with a new tag. GitHub then builds `IvarenSetup.exe`, tests it on clean Windows machines (a new
install, and updates from versions 0.3.1 and 0.4.0), adds it to the release and makes that release the latest one.

Contributions welcome: open an issue first for larger changes.

## License

MIT, see [LICENSE](LICENSE). The "Hey Ivaren" wake-word model was made for this app, see
[docs/wake-word.md](docs/wake-word.md). Third-party parts have their own licenses, see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Note: not everything that setup downloads may be used
commercially. The voice (`en_GB-alan-medium`), for example, is **not licensed for commercial use**.
