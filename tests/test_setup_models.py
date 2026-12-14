"""An interrupted download must be noticed and repaired when setup runs again."""
import jarvis.setup_models as sm


import pytest


@pytest.mark.parametrize("name", ["hey_jarvis_v0.1.onnx", *sm.WAKE_PARTS])
@pytest.mark.parametrize("missing", [True, False])
def test_wake_word_repairs_each_companion(tmp_path, monkeypatch, name, missing):
    import openwakeword.utils
    files = [tmp_path / n for n in ("hey_jarvis_v0.1.onnx", *sm.WAKE_PARTS)]
    for f in files:
        f.write_text("whole")
        if f.name != "silero_vad.onnx":
            f.with_suffix(".tflite").touch()
    if missing:
        (tmp_path / name).unlink()
    else:
        (tmp_path / name).write_text("half")

    def download(names, folder):
        for f in files:
            marker = f if f.name == "silero_vad.onnx" else f.with_suffix(".tflite")
            if not marker.exists():
                marker.touch()
                f.write_text("whole")

    monkeypatch.setattr(openwakeword.utils, "download_models", download)
    monkeypatch.setattr(sm, "_complete", lambda f: f.exists() and f.read_text() == "whole")
    assert sm._wake_word("hey_jarvis", tmp_path)
    assert all(sm._complete(f) for f in files)


def test_wake_word_that_stays_broken_is_reported(tmp_path, monkeypatch):
    import openwakeword.utils
    monkeypatch.setattr(openwakeword.utils, "download_models",
                        lambda names, folder: (tmp_path / "hey_jarvis_v0.1.onnx").write_text("half"))
    assert not sm._wake_word("hey_jarvis", tmp_path)


def test_broken_voice_is_downloaded_again(tmp_path, monkeypatch):
    model, config = tmp_path / "v.onnx", tmp_path / "v.onnx.json"
    model.write_text("half")

    def download(cmd):
        assert not model.exists()   # the broken file is gone, so piper downloads it
        model.write_text("whole")
        config.write_text("{}")

    monkeypatch.setattr(sm.subprocess, "run", download)
    monkeypatch.setattr(sm, "_complete", lambda f: f.read_text() == "whole")
    assert sm._voice(tmp_path, "v")
    monkeypatch.setattr(sm.subprocess, "run", lambda cmd: 1 / 0)
    assert sm._voice(tmp_path, "v")   # complete: nothing to download


def test_truncated_model_is_not_complete(tmp_path):
    (tmp_path / "x.onnx").write_bytes(b"\x08\x07half a model")
    assert not sm._complete(tmp_path / "x.onnx")


@pytest.mark.parametrize("name", ["config.json", "tokenizer.json", "vocabulary.txt"])
def test_whisper_requires_companions(tmp_path, monkeypatch, name):
    import faster_whisper
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda *a, **kw: object())
    for f in ("config.json", "tokenizer.json", "vocabulary.txt"):
        (tmp_path / f).write_text("{}")
    assert sm._whisper_complete(tmp_path)
    (tmp_path / name).write_text("")
    assert not sm._whisper_complete(tmp_path)
    (tmp_path / name).unlink()
    assert not sm._whisper_complete(tmp_path)
