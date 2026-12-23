import asyncio

import numpy as np
import pytest

from ivaren.audio import devices
from ivaren.audio.chime import make_chime
from ivaren.audio.mic import FRAME, MicStream


def test_models_load_once_on_demand(monkeypatch, tmp_path):
    import sys
    from unittest.mock import Mock
    from ivaren.audio.speaker import Speaker
    from ivaren.stt import Transcriber

    piper, whisper = Mock(), Mock()
    monkeypatch.setitem(sys.modules, "piper", piper)
    monkeypatch.setitem(sys.modules, "faster_whisper", whisper)
    piper.PiperVoice.load.return_value.config.sample_rate = 16000
    piper.PiperVoice.load.return_value.synthesize.return_value = []
    speaker = Speaker(tmp_path / "voice.onnx")
    transcriber = Transcriber()
    piper.PiperVoice.load.assert_not_called()
    whisper.WhisperModel.assert_not_called()
    assert transcriber.model is transcriber.model
    whisper.WhisperModel.assert_called_once()
    speaker.synth("first")
    speaker.synth("second")
    piper.PiperVoice.load.assert_called_once()
    speaker.synth("I'm Ivaren.")  # spelled so that the voice says ih-VAR-en
    assert piper.PiperVoice.load.return_value.synthesize.call_args.args == ("I'm Ivaaren.",)


FAKE_DEVICES = [
    {"name": "Microphone Array (2- Realtek(R) Audio)", "max_input_channels": 2, "max_output_channels": 0},
    {"name": "Speakers (2- Realtek(R) Audio)", "max_input_channels": 0, "max_output_channels": 2},
    {"name": "Virtual Mic (Virtual Mic for AudioRelay)", "max_input_channels": 1, "max_output_channels": 0},
]


@pytest.fixture
def fake_devices(monkeypatch):
    monkeypatch.setattr(devices, "_query", lambda: FAKE_DEVICES)


def test_resolve_device_default(fake_devices):
    assert devices.resolve_device("", "input") is None


def test_resolve_device_by_substring(fake_devices):
    assert devices.resolve_device("realtek", "input") == 0
    assert devices.resolve_device("realtek", "output") == 1
    assert devices.resolve_device("audiorelay", "input") == 2


def test_resolve_device_by_index(fake_devices):
    assert devices.resolve_device(1, "output") == 1
    assert devices.resolve_device("1", "output") == 1


def test_resolve_device_not_found_lists_names(fake_devices):
    with pytest.raises(devices.DeviceNotFound) as e:
        devices.resolve_device("blue yeti", "input")
    assert "Microphone Array" in str(e.value)


def test_chime_waveform_shape():
    wav, sr = make_chime("wake")
    assert wav.dtype == np.float32 and wav.ndim == 1
    assert len(wav) == int(0.12 * sr)
    assert np.abs(wav).max() <= 1.0


class FlakyStream:
    """Fake sounddevice.InputStream: first instance fails on start, later ones deliver frames."""
    created = 0

    def __init__(self, *, callback, **kw):
        FlakyStream.created += 1
        self.n = FlakyStream.created
        self.callback = callback

    def start(self):
        if self.n == 1:
            raise OSError("device unavailable")
        self.callback(np.full((FRAME, 1), 1000, dtype=np.int16), FRAME, None, None)

    def stop(self): pass

    def close(self): pass


async def test_micstream_reopens_after_error():
    FlakyStream.created = 0
    loop = asyncio.get_running_loop()
    mic = MicStream(device=None, loop=loop, stream_factory=FlakyStream, retry_seconds=0.01)
    q = mic.subscribe()
    mic.start()
    assert mic.status == "lost"
    frame = await asyncio.wait_for(q.get(), timeout=2)
    assert mic.status == "ok"
    assert frame.shape == (FRAME,) and frame.dtype == np.int16
    assert mic.level > 0
    mic.stop()
