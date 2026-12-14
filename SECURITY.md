# What Jarvis may and may not do

Jarvis lets an AI use your PC (files, a shell, your screen, mouse and keyboard). Every tool call passes one policy
(`src/jarvis/tools/policy.py`, `src/jarvis/computer/guard.py`) before it runs:

- **Allowed:** reading/writing in your user folder, web search, opening apps and websites, media/volume, clipboard,
  looking at the screen and using mouse/keyboard.
- **Needs your spoken "yes"** (silence or anything unclear = no): deleting, installing, sending data
  (uploads, mail, `git push`), running scripts or programs, stopping programs, shutting down.
- **Never, whatever is asked:** system folders (`C:\Windows`, Program Files...), system tools (Registry Editor,
  Services, Disk Management...), Jarvis's own folder, settings and sign-in, secret folders (`.ssh`, browser profiles...), and the
  private folders and names you list under `[protect]` in `%APPDATA%\Jarvis\config.toml`. Protected windows are
  blacked out in screenshots and can't be clicked or typed into.

It is a strong guard, not a sandbox: don't run Jarvis on a PC where a mistake would be unacceptable. The policy reads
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

The installer works without administrator rights and only for your Windows user. What it downloads comes from
python.org, PyPI, Hugging Face, Microsoft and (if you want Obsidian) the Obsidian project; it refuses a program that
isn't signed by its maker. `JarvisSetup.exe` itself isn't signed, because certificates cost money: download it only from
this repository's releases page, where GitHub builds it from the public code. For Obsidian, setup adds one entry to its
list of vaults and keeps a copy of the list from before (`obsidian.json.before-jarvis`).

**Stop** in Jarvis's window ends the reply, the speech and the typing on your screen at once, and counts as "no" to an
open question. A program or command that has already started is not undone.

Found a security problem? Please open a GitHub issue without exploit details, and we'll arrange a private channel.
