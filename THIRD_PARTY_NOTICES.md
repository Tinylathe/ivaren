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
openly licensed speech, music and noise. How: [docs/wake-word.md](docs/wake-word.md). The data:

**Changed:** everything below was cut, mixed with other sounds and turned into numbers (speech features) for training. The
recordings and the voices themselves are not in this repository.

Real recordings:

| Data | License | Used for |
|---|---|---|
| [LibriSpeech](https://www.openslr.org/12/), by Vassil Panayotov, Guoguo Chen, Daniel Povey and Sanjeev Khudanpur | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | English speech that must not wake Ivaren; the voices below also read sentences from its texts |
| [FLEURS](https://huggingface.co/datasets/google/fleurs), by Google (Alexis Conneau and others): French, Arabic, Spanish, German, English | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | speech that must not wake Ivaren |
| [The People's Speech](https://huggingface.co/datasets/MLCommons/peoples_speech), by Daniel Galvez and others (MLCommons), only its "clean" part. The recordings come from the [Internet Archive](https://archive.org). The start of a recording's id is the name of its page there, which gives its maker and license (a few pages are gone) | CC BY for the collection. Most recordings are public domain (US courts, Congress, town meetings), the others [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), mostly by CCTV17, GTN TV, PTCT7, MMCTV and Saint Paul Neighborhood Network | hearings, public meetings and local TV in English, which must not wake Ivaren |
| [VoxPopuli](https://github.com/facebookresearch/voxpopuli), by Changhan Wang and others: English, French, German, Spanish. Recordings (short parts of sessions): © European Union, 2019-2020 – Source: European Parliament, [Multimedia Centre](https://multimedia.europarl.europa.eu/en/home) | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) for the collection, and the Parliament's [legal notice](https://www.europarl.europa.eu/legal-notice/en/) for the recordings | speech that must not wake Ivaren |
| [AMI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/corpus/), by the AMI Consortium, as [prepared at the University of Edinburgh](https://huggingface.co/datasets/edinburghcstr/ami) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | meetings, recorded by a microphone on the table, that must not wake Ivaren |
| [MUSAN](https://www.openslr.org/17/), by David Snyder, Guoguo Chen and Daniel Povey: only music that is public domain or CC BY. Its LICENSE and ANNOTATIONS files together name the author of every piece; about half are by Kevin MacLeod (incompetech.com, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for the collection | music that must not wake Ivaren |
| [RIRS_NOISES](https://www.openslr.org/28/), from "A Study on Data Augmentation of Reverberant Speech for Robust Speech Recognition" | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) for the collection | background noise and the echo of rooms |
| [YODAS2](https://huggingface.co/datasets/espnet/yodas2), by Xinjian Li and others: YouTube videos that their makers put under CC BY, in English, French, Arabic, Spanish and German. The dataset's ids of the videos used are in [docs/wake-word-recordings.txt](docs/wake-word-recordings.txt) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) on the dataset card; the videos: [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/), YouTube's Creative Commons license | speech that must not wake Ivaren |
| [ICSI Meeting Corpus](https://groups.inf.ed.ac.uk/ami/icsi/), by the International Computer Science Institute | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | meetings that must not wake Ivaren |
| Songs from the [Free Music Archive](https://freemusicarchive.org), by many artists, found through [free-music-archive-commercial-16khz-full](https://huggingface.co/datasets/benjamin-paine/free-music-archive-commercial-16khz-full). Artist, title, license and page of every song are in [docs/wake-word-recordings.txt](docs/wake-word-recordings.txt) | only CC BY, CC0 or public domain by the archive's own data, song by song (see the list) | music that must not wake Ivaren |

RIRS_NOISES is itself a collection. Only two parts of it were used: the computed rooms, and the short noises that come from
[MUSAN](https://www.openslr.org/17/) (CC BY 4.0; its notes say that these files were marked as public domain on Freesound).
The noise that was recorded in real rooms has other licenses, so it only served to measure the result.

Synthetic voices, all from [Piper](https://huggingface.co/rhasspy/piper-voices). The license is that of the recordings
behind the voice, as given in its model card there:

| Piper voice | Made from | License |
|---|---|---|
| `en_US-libritts-high` | [LibriTTS](https://www.openslr.org/60/), by Heiga Zen and others | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `en_GB-vctk-medium` | [CSTR VCTK Corpus 0.92](https://datashare.ed.ac.uk/handle/10283/3443), by Junichi Yamagishi, Christophe Veaux and Kirsten MacDonald, University of Edinburgh | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `en_GB-aru-medium` | [ARU speech corpus](https://datacat.liverpool.ac.uk/681/), by Carl Hopkins, Simone Graetzer and Gary Seiffert, University of Liverpool | [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) on the corpus page, CC BY 4.0 in the model card |
| `en_GB-cori-medium` | [Hi-Fi TTS](https://www.openslr.org/109/), by Evelina Bakhturina, Vitaly Lavrukhin, Boris Ginsburg and Yang Zhang (NVIDIA); reader: Cori Samuel | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `fr_FR-siwis-medium` | [SIWIS French Speech Synthesis Database](https://datashare.ed.ac.uk/handle/10283/2353), by Junichi Yamagishi, Pierre-Edouard Honnet, Philip Garner and Alexandros Lazaridis | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `it_IT-serena-medium` | [serena-synthetic-it-27h](https://huggingface.co/datasets/committa/serena-synthetic-it-27h), by Marco Baccarani ([Committa](https://committa.it)); already a synthetic voice | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `ar_JO-clartts-medium` | [ClArTTS](https://huggingface.co/datasets/MBZUAI/ClArTTS), by MBZUAI | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| `en_US-sam-medium` | [Sam](https://github.com/Sam-Accenture-Non-Binary-Voice/non-binary-voice-files), by Accenture Labs | [Apache-2.0](https://www.apache.org/licenses/LICENSE-2.0) |
| `de_DE-thorsten-medium` | [Thorsten-Voice](https://github.com/thorstenMueller/Thorsten-Voice) | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `de_DE-kerstin-medium`, `en_US-joe-medium`, `es_ES-davefx-medium`, `nl_BE-nathalie-medium`, `nl_NL-alex-medium`, `nl_NL-pim-medium`, `pt_BR-cadu-medium`, `pt_BR-faber-medium`, `ro_RO-mihai-medium` | [Nabu Casa Voice Datasets](https://github.com/OHF-Voice/voice-datasets) | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) |
| `es_MX-ald-medium` | [Ald Mexican Spanish](https://huggingface.co/datasets/rmcpantoja/Ald_Mexican_Spanish_speech_dataset) | [Unlicense](https://unlicense.org) |
| `es_ES-carlfm-medium` | [carlfm01's speech datasets](https://github.com/carlfm01/my-speech-datasets) (LibriVox) | public domain |
| `en_US-bryce-medium`, `en_US-john-medium`, `en_US-kristin-medium`, `en_US-norman-medium` | [Bryce Beattie's voices](https://brycebeattie.com/files/tts/) (the maker's own voice, and LibriVox) | public domain |

Many of these voices were not trained from zero but started from another one: `aru`, `cori`, `faber`, `kerstin`, `nathalie`,
`siwis` and `vctk` from a Hi-Fi TTS voice (see `cori`), `john` from `kristin`, `bryce` from a voice that its maker did not
release, and most of the others from a Flemish voice (CC0).
