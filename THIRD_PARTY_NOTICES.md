# Third-party components

Ivaren's own source code is MIT-licensed (see `LICENSE`). It does **not** include the components below in this
repository (except the fonts); the installer downloads them from their official sources, under their own licenses.

| Component | License | Notes |
|---|---|---|
| Lexend font (`src/jarvis/ui/static/fonts`) | SIL Open Font License 1.1 | included, see `fonts/OFL.txt` |
| openWakeWord (library) | Apache-2.0 | |
| openWakeWord pre-trained models, incl. `hey_jarvis` | **CC BY-NC-SA 4.0** (non-commercial) | downloaded at setup; don't use them commercially |
| piper-tts (text-to-speech) | GPL-3.0-or-later | installed from PyPI, not distributed here |
| Piper voice `en_GB-alan-medium` | see its model card on Hugging Face (rhasspy/piper-voices) | downloaded at setup |
| faster-whisper, Whisper models | MIT | |
| claude-agent-sdk | MIT | it installs Anthropic's Claude Code CLI, which has its own terms (Anthropic Commercial/Consumer Terms) |
| openai-codex-cli-bin (OpenAI's Codex CLI) | Apache-2.0 | used for the ChatGPT sign-in; the service has its own terms (OpenAI Terms of Use) |
| pywebview, psutil, pyautogui | BSD | |
| pystray | LGPL-3.0 | |
| onnxruntime, sounddevice, pycaw | MIT | |
| LanceDB | Apache-2.0 | |
| Microsoft Visual C++ runtime (`msvc-runtime`) | Microsoft's Visual Studio redistribution terms | installed from PyPI, only where Windows lacks it |

Optional services, each under its own terms: OpenAI (ChatGPT), Anthropic (Claude), Groq (speech recognition, if you add a key),
Open-Meteo (weather and city lookup), Ollama models (nightly indexer, optional).

Until version 0.3.1 this project was called Jarvis, a fan's nod to a fictional character from Marvel. It has no
affiliation to or endorsement by Marvel or Disney.
