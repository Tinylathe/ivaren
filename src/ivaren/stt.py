"""Local speech-to-text with faster-whisper (CPU)."""
from __future__ import annotations

import asyncio
import os
from functools import cached_property
from pathlib import Path

import numpy as np

# The model does not know the name. The other names keep it from hearing Evan or Aaron as Ivaren.
# Only for checking the wake word: with a hint, ordinary requests come out worse.
NAME_HINT = "Hey Ivaren. Hey Ivan. Hey Evan. Hey Aaron."


class Transcriber:
    def __init__(self, model: str = "small.en", compute_type: str = "int8", models_dir: Path | None = None,
                 beam_size: int = 1) -> None:
        local = models_dir / "whisper" / model if models_dir else None
        self.source = str(local) if local and (local / "model.bin").exists() else model
        self.compute_type = compute_type
        self.beam_size = beam_size

    @cached_property
    def model(self):
        # First use is on the transcription worker, never the UI or audio thread.
        from faster_whisper import WhisperModel
        threads = max(2, (os.cpu_count() or 4) // 2)
        return WhisperModel(self.source, device="cpu", compute_type=self.compute_type, cpu_threads=threads)

    def _run(self, audio: np.ndarray, checking_name: bool = False) -> str:
        pcm = audio.astype(np.float32) / 32768.0
        segments, _ = self.model.transcribe(pcm, language="en", beam_size=self.beam_size, vad_filter=False,
                                            condition_on_previous_text=False, without_timestamps=True,
                                            hotwords=NAME_HINT if checking_name else None)
        if checking_name:  # because of the hint, noise can come out as "Hey.": the model's own scores show it
            segments = [s for s in segments if s.no_speech_prob < 0.3 or s.avg_logprob > -0.5]
        return " ".join(s.text.strip() for s in segments).strip()

    async def transcribe(self, audio: np.ndarray, checking_name: bool = False) -> str:
        """checking_name: the wake word model is not sure, so the text decides whether the name was said."""
        return await asyncio.get_running_loop().run_in_executor(None, self._run, audio, checking_name)
