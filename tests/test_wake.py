import numpy as np

from ivaren.wake import WakeDetector, own_model


class StubModel:
    def __init__(self):
        self.score = 0.0
        self.resets = 0

    def predict(self, frame):
        return {"hey_ivaren": self.score}

    def reset(self):
        self.resets += 1


def det(**kw):
    m = StubModel()
    d = WakeDetector(threshold=0.5, speaking_threshold=0.75, candidate_threshold=0.25,
                     refractory_seconds=0.16, model=m)
    return d, m


F = np.zeros(1280, dtype=np.int16)


def test_wake_detector_uses_speaking_threshold():
    d, m = det()
    m.score = 0.6
    assert d.process(F) == "wake"
    d.reset()
    d.speaking = True
    assert d.process(F) is None
    m.score = 0.8
    assert d.process(F) == "wake"


def test_candidate_only_when_not_speaking():
    d, m = det()
    m.score = 0.3
    assert [d.process(F) for _ in range(3)] == [None, None, "candidate"]
    d.reset()
    d.speaking = True
    assert [d.process(F) for _ in range(4)] == [None] * 4


def test_a_score_that_is_still_rising_wakes_at_once():
    """The score of a clear "Hey Ivaren" climbs over a few frames: it must not end as a weak hit."""
    d, m = det()
    hits = []
    for m.score in (0.1, 0.3, 0.45, 0.9, 0.9):
        hits.append(d.process(F))
    assert hits == [None, None, None, "wake", None]


def test_a_short_weak_score_is_still_checked():
    d, m = det()
    hits = []
    for m.score in (0.3, 0.1, 0.0, 0.0, 0.0, 0.0):
        hits.append(d.process(F))
    assert hits == [None, None, "candidate", None, None, None]


def test_a_weak_score_is_forgotten_when_ivaren_starts_to_speak_or_the_model_is_reset():
    d, m = det()
    m.score = 0.3
    d.process(F)
    d.speaking = True
    m.score = 0.0
    d.process(F)
    d.speaking = False
    assert [d.process(F) for _ in range(3)] == [None] * 3
    m.score = 0.3
    d.process(F)
    d.reset()
    m.score = 0.0
    assert [d.process(F) for _ in range(3)] == [None] * 3


def test_refractory_after_hit():
    d, m = det()
    m.score = 0.9
    assert d.process(F) == "wake"
    assert d.process(F) is None  # 80 ms later, still refractory (160 ms)
    assert d.process(F) is None
    assert d.process(F) == "wake"


def test_reset_clears_model_state():
    d, m = det()
    d.reset()
    assert m.resets == 1


def test_another_wake_word_can_be_anywhere_on_the_pc(tmp_path):
    """docs/wake-word.md: the full path, without .onnx."""
    file = tmp_path / "hey_computer.onnx"
    file.write_bytes(b"model")
    assert own_model(file.with_suffix("").as_posix()) == file
    assert own_model((tmp_path / "missing").as_posix()) is None
    assert own_model("alexa") is None  # openWakeWord's own
