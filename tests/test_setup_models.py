"""An interrupted download must be noticed and repaired when setup runs again."""
import jarvis.setup_models as sm


def test_broken_wake_word_model_is_downloaded_again(tmp_path, monkeypatch):
    import openwakeword.utils
    (tmp_path / "hey.onnx").write_text("half")
    (tmp_path / "hey.tflite").write_text("half")
    calls = []

    def download(names, folder):   # like openWakeWord: only looks at whether the .tflite exists
        calls.append(names)
        if not (tmp_path / "hey.tflite").exists():
            (tmp_path / "hey.tflite").write_text("whole")
            (tmp_path / "hey.onnx").write_text("whole")

    monkeypatch.setattr(openwakeword.utils, "download_models", download)
    monkeypatch.setattr(sm, "_complete", lambda f: f.read_text() == "whole")
    assert sm._wake_word("hey", tmp_path)
    assert len(calls) == 2


def test_wake_word_that_stays_broken_is_reported(tmp_path, monkeypatch):
    import openwakeword.utils
    monkeypatch.setattr(openwakeword.utils, "download_models",
                        lambda names, folder: (tmp_path / "hey.onnx").write_text("half"))
    assert not sm._wake_word("hey", tmp_path)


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
