# Third-party components

Ivaren's own source code is MIT-licensed (see `LICENSE`). It does **not** include the components below in this
repository (except the fonts); the installer downloads them from their official sources, under their own licenses.

| Component | License | Notes |
|---|---|---|
| Lexend font (`src/ivaren/ui/static/fonts`) | SIL Open Font License 1.1 | included, see `fonts/OFL.txt` |
| openWakeWord (library) | Apache-2.0 | |
| openWakeWord's shared speech-feature models (`melspectrogram`, `embedding_model`) | see "Speech features" below | downloaded at setup |
| Silero VAD (`silero_vad`) | MIT | downloaded at setup with the two models above |
| openWakeWord's own wake words (`alexa`, `hey_mycroft`...) | **CC BY-NC-SA 4.0** (non-commercial) | not used, unless you choose one in `[wake] model` |
| piper-tts (text-to-speech) | GPL-3.0-or-later | installed from PyPI, not distributed here |
| Piper voice `en_GB-alan-medium` | all rights reserved, **not licensed for commercial use** ([model card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_GB/alan/medium/MODEL_CARD)) | downloaded at setup; Ivaren's voice |
| Piper voice `en_GB-northern_english_male-medium` | CC BY-SA 4.0 ([model card](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_GB/northern_english_male/medium/MODEL_CARD)) | downloaded at setup; a second voice to try |
| faster-whisper, Whisper models | MIT | |
| claude-agent-sdk | MIT | it installs Anthropic's Claude Code CLI, which has its own terms (Anthropic Commercial/Consumer Terms) |
| openai-codex-cli-bin (OpenAI's Codex CLI) | Apache-2.0 | used for the ChatGPT sign-in; the service has its own terms (OpenAI Terms of Use) |
| pywebview, psutil, pyautogui | BSD | |
| pystray | LGPL-3.0 | |
| onnxruntime, sounddevice, pycaw | MIT | |
| LanceDB | Apache-2.0 | |
| Qwen models `qwen3:4b`, `qwen3-embedding:0.6b` | Apache-2.0 | only with the optional nightly indexer, through Ollama |
| Qwen model `qwen2.5vl:3b` | Qwen Research License (**non-commercial**) | only with the optional nightly indexer, through Ollama |
| Microsoft Visual C++ runtime (`msvc-runtime`) | Microsoft's Visual Studio redistribution terms | installed from PyPI, only where Windows lacks it |

Optional services, each under its own terms: OpenAI (ChatGPT), Anthropic (Claude), Groq (speech recognition, if you add a key),
Open-Meteo (weather and city lookup), Ollama (runs the models of the optional nightly indexer).

## Speech features

The wake word needs two small models from openWakeWord. `embedding_model` is its version of Google's
[speech_embedding](https://tfhub.dev/google/speech_embedding/1), which Google licenses under Apache-2.0. `melspectrogram`
is a fixed calculation (Torch's melspectrogram function) that prepares the sound for it. openWakeWord's README puts "all of
the included pre-trained models" under CC BY-NC-SA 4.0 (non-commercial) and doesn't say if these two count. People have
[asked](https://github.com/dscripka/openWakeWord/issues/338), without an answer so far (December 2026).

## The "Hey Ivaren" wake word

The model in `src/ivaren/wake_words` was made for this app and is included. It was trained only on synthetic voices and
openly licensed speech and noise. How: [docs/wake-word.md](docs/wake-word.md). The data:

<!-- WAKE-DATA -->
