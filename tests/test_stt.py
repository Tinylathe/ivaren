"""The local recogniser gets the name as a hint, and noise is not taken for speech."""
from types import SimpleNamespace

import numpy as np
import pytest

from ivaren.stt import Transcriber


def hear(text, no_speech, logprob):
    calls = []

    def transcribe(pcm, **kw):
        calls.append(kw)
        return [SimpleNamespace(text=f" {text} ", no_speech_prob=no_speech, avg_logprob=logprob)], None
    t = Transcriber()
    t.model = SimpleNamespace(transcribe=transcribe)
    return t._run(np.zeros(16000, dtype=np.int16)), calls[0]


def test_the_recogniser_is_told_the_name():
    text, options = hear("Hey Ivaren. Open Chrome.", 0.02, -0.27)
    assert text == "Hey Ivaren. Open Chrome."
    assert options["hotwords"].startswith("Hey Ivaren")


# scores measured on noise and on speech in a noisy room
@pytest.mark.parametrize("text,no_speech,logprob", [("Hey.", 0.58, -0.57), ("Hi.", 0.36, -1.23), ("Hey Ivaren", 0.37, -1.08)])
def test_the_hint_heard_in_noise_is_not_speech(text, no_speech, logprob):
    assert hear(text, no_speech, logprob)[0] == ""


@pytest.mark.parametrize("text,no_speech,logprob", [("Take a screenshot.", 0.13, -0.93), ("Very good. Now close it.", 0.29, -0.14)])
def test_speech_in_a_noisy_room_is_kept(text, no_speech, logprob):
    assert hear(text, no_speech, logprob)[0] == text
