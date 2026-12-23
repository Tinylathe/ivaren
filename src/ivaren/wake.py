"""openWakeWord detector with a stricter threshold while Ivaren speaks and a weak-hit 'candidate' level."""
from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Literal

import numpy as np

from ivaren.vad import FRAME_SECONDS, skip_training_code

Hit = Literal["wake", "candidate"] | None

# A weak score waits this long before it counts as a candidate: the score of a clear "Hey Ivaren" climbs over 2 or 3 frames.
CANDIDATE_WAIT_FRAMES = 2

# While it is quiet the model rests: that is nearly all the processor time Ivaren uses while it waits. A score depends on
# the last 2 seconds (25 frames) and no more. So the model rests only when all of them were quiet, and at the first sound
# it hears the last frames again. From there on every score is exactly the same as without the pause.
QUIET_LEVEL = 10.0  # standard deviation of a frame, of 32768 (-70 dBFS): far below a soft voice across the room
QUIET_FRAMES = 27  # 25, and one more on each side: the model also looks a little back into the frame before


def own_model(name: str) -> Path | None:
    """The wake word made for this app (docs/wake-word.md). Other names are openWakeWord's own models."""
    path = Path(__file__).parent / "wake_words" / f"{name}.onnx"
    return path if path.is_file() else None


class WakeDetector:
    def __init__(self, threshold: float = 0.85, speaking_threshold: float = 0.9,
                 candidate_threshold: float = 0.25, refractory_seconds: float = 1.5,
                 model_name: str = "hey_ivaren", model=None) -> None:
        if model is None:
            skip_training_code()
            from openwakeword.model import Model
            model = Model(wakeword_models=[str(own_model(model_name) or model_name)], inference_framework="onnx")
        self.model = model
        self.threshold = threshold
        self.speaking_threshold = speaking_threshold
        self.candidate_threshold = candidate_threshold
        self._refractory_frames = round(refractory_seconds / FRAME_SECONDS)
        self._cooldown = 0
        self._weak_frames: int | None = None  # frames since a weak score
        self.speaking = False
        self.last_score = 0.0
        self._quiet = 0  # quiet frames in a row
        self._unheard: deque[np.ndarray] = deque(maxlen=QUIET_FRAMES)  # what the model missed while it rested

    def _rests(self, frame: np.ndarray) -> bool:
        self._quiet = self._quiet + 1 if frame.std() < QUIET_LEVEL else 0
        if self._quiet > QUIET_FRAMES and self._weak_frames is None:
            self._unheard.append(frame)
            return True
        while self._unheard:
            self.model.predict(self._unheard.popleft())
        return False

    @classmethod
    def from_config(cls, wake_cfg) -> "WakeDetector":
        return cls(wake_cfg.threshold, wake_cfg.speaking_threshold, wake_cfg.candidate_threshold,
                   wake_cfg.refractory_seconds, wake_cfg.model)

    def process(self, frame: np.ndarray) -> Hit:
        scores = {} if self._rests(frame) else self.model.predict(frame)
        self.last_score = score = max(scores.values()) if scores else 0.0
        if self._cooldown > 0:
            self._cooldown -= 1
            return None
        if score >= (self.speaking_threshold if self.speaking else self.threshold):
            hit: Hit = "wake"
        else:
            if self.speaking:
                self._weak_frames = None
            elif self._weak_frames is not None:
                self._weak_frames += 1
            elif score >= self.candidate_threshold:
                self._weak_frames = 0
            hit = "candidate" if self._weak_frames == CANDIDATE_WAIT_FRAMES else None
        if hit:
            self._cooldown = self._refractory_frames
            self._weak_frames = None
        return hit

    def reset(self) -> None:
        self.model.reset()
        self._quiet = 0
        self._unheard.clear()
        self._cooldown = 0
        self._weak_frames = None
