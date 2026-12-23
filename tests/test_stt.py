"""The local recogniser gets the name as a hint only to check the wake word: ordinary requests never go through the hint."""
from types import SimpleNamespace

import numpy as np
import pytest

from ivaren.stt import Transcriber


def hear(text, no_speech, logprob, **kw):
    calls = []

    def transcribe(pcm, **options):
        calls.append(options)
        return [SimpleNamespace(text=f" {text} ", no_speech_prob=no_speech, avg_logprob=logprob)], None
    t = Transcriber()
    t.model = SimpleNamespace(transcribe=transcribe)
    return t._run(np.zeros(16000, dtype=np.int16), **kw), calls[0]


def test_the_recogniser_is_told_the_name_when_checking_it():
    text, options = hear("Hey Ivaren. Open Chrome.", 0.02, -0.27, checking_name=True)
    assert text == "Hey Ivaren. Open Chrome."
    assert options["hotwords"].startswith("Hey Ivaren")


# scores measured on noise
@pytest.mark.parametrize("text,no_speech,logprob", [("Hey.", 0.58, -0.57), ("Hi.", 0.36, -1.23), ("Hey Ivaren", 0.37, -1.08)])
def test_the_name_heard_in_noise_does_not_count(text, no_speech, logprob):
    assert hear(text, no_speech, logprob, checking_name=True)[0] == ""


def test_an_ordinary_request_gets_no_hint_and_is_never_dropped():
    text, options = hear("Open the big window.", 0.55, -0.9)  # a real voice that the model is not sure about
    assert text == "Open the big window."
    assert not options.get("hotwords")


async def test_transcribe_passes_on_that_the_name_is_checked():
    calls = []
    t = Transcriber()
    t.model = SimpleNamespace(transcribe=lambda pcm, **options: (calls.append(options), ([], None))[1])
    await t.transcribe(np.zeros(16000, dtype=np.int16), checking_name=True)
    await t.transcribe(np.zeros(16000, dtype=np.int16))
    assert calls[0]["hotwords"] and not calls[1]["hotwords"]
