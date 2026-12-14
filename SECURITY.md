# What Jarvis may and may not do

Jarvis lets an AI use your PC (files, a shell, your screen, mouse and keyboard). Every tool call passes one policy
(`src/jarvis/tools/policy.py`, `src/jarvis/computer/guard.py`) before it runs:

Jarvis asks for a clear spoken **yes** before deleting files, installing software, sending data,
running scripts or shutting down. It also asks before replacing a nonempty file outside its workspace
or cutting more than 200 characters or half a file. Small edits usually go ahead.
It checks named buttons such as Send, Buy and Delete and risky keys such as Delete or Enter where
they could submit something. Windows can leave a button unnamed, especially an icon. Jarvis can
miss that action. Watch the screen while it works.

Silence, an unclear reply or "I didn't say yes" means no. **Stop** cancels the current request and any
pending question until your next request. It cannot undo an action already taken. **Mute** keeps
the microphone off for requests and confirmations. You can still type. Unmute to answer a question
within 45 seconds or Jarvis declines.

Jarvis blocks access to system folders (`C:\Windows`, Program Files...), system tools (Registry Editor,
  Services, Disk Management...), Jarvis's own folder, settings and sign-in, secret folders (`.ssh`, browser profiles...), and the
  private folders and names you list under `[protect]` in `%APPDATA%\Jarvis\config.toml`. Protected windows are
  blacked out in screenshots and can't be clicked or typed into.

Jarvis runs with your Windows permissions. Don't run Jarvis on a PC where a mistake would be unacceptable. The policy reads
the text of each shell command; a command that builds a path while it runs (in pieces, or decoded) can get past it.
Moving the mouse into the top-left corner stops any on-screen action immediately.

The same policy applies to ChatGPT and Claude. ChatGPT runs through OpenAI's Codex with Codex's own tools, shell,
plugins and settings turned off, so it can only use Jarvis's tools, and those pass the policy. The one exception is web search, which OpenAI runs on
its own servers: it can't touch your PC, and Jarvis doesn't see the search words first. Jarvis checks these
limits each time Codex starts and doesn't use it if they aren't active.

Your sign-in: Jarvis never sees a password or token and shows only your plan's name. Codex keeps the ChatGPT login in
`.jarvis\codex` in your user folder, apart from any Codex you use yourself; **Sign out** removes it. Claude Code keeps
the Claude login, which is shared with Claude Code on this PC. With either, Jarvis never uses an API key,
even if one is set on your PC.
API keys you enter in setup are stored as Windows user environment variables, never in Jarvis's files or logs.

Setup checks Python package downloads against locked SHA-256 checksums and checks publisher
signatures on programs it downloads directly. The terminal installer trusts GitHub HTTPS for the
Jarvis source ZIP. It has no independent checksum or signature. Voice models are checked by loading them.

The installer runs for your Windows account. `JarvisSetup.exe` itself isn't signed, because certificates cost money: download it only from
this repository's releases page, where GitHub builds it from the public code. For Obsidian, setup adds one entry to its
list of vaults and keeps a copy of the list from before (`obsidian.json.before-jarvis`).

The window uses a local server with a new key on each start. Keep its URL private.
The new `logs\jarvis.log` entries contain diagnostic locations and error types and are safe to share.
Check for older entries before sharing an existing log. **Keep `logs\requests.jsonl` private.** It contains your requests.

Speech recognition is local by default. Only answer yes to Groq in terminal setup if you want to
send voice clips there. Your requests and the screenshots and file contents needed to answer them
go to the connected AI provider. If you set a city, it goes to Open-Meteo.

[Report a security problem privately](https://github.com/Tinylathe/jarvis/security/advisories/new).
