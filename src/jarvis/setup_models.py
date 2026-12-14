"""Download the local voice models named in config.toml (called by setup.ps1)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from jarvis.config import load_config

# Extra British male voices downloaded for auditioning (python -m jarvis.voice_demo --all).
AUDITION_VOICES = ["en_GB-alan-medium", "en_GB-northern_english_male-medium"]


def _complete(model: Path) -> bool:
    """An interrupted download leaves a file that exists but can't be used, so really open it."""
    import onnxruntime
    try:
        onnxruntime.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        return True
    except Exception:
        return False


def _wake_word(model: str, folder: Path | None = None) -> bool:
    import openwakeword.utils
    folder = folder or Path(openwakeword.utils.__file__).parent / "resources" / "models"
    for _ in range(2):
        openwakeword.utils.download_models([model], str(folder))
        broken = [f for f in folder.glob("*.onnx") if not _complete(f)]
        if not broken:
            return True
        for f in broken:   # openWakeWord downloads both kinds again when the .tflite is missing
            f.unlink()
            f.with_suffix(".tflite").unlink(missing_ok=True)
    return False


def _voice_complete(model: Path) -> bool:
    try:
        json.loads(model.with_name(model.name + ".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return _complete(model)


def _voice(folder: Path, voice: str) -> bool:
    model = folder / f"{voice}.onnx"
    if _voice_complete(model):
        return True
    print(f"  piper voice {voice}")
    model.unlink(missing_ok=True)
    model.with_name(model.name + ".json").unlink(missing_ok=True)
    # through "import jarvis", which loads the C++ libraries piper needs
    run = "import jarvis, runpy; runpy.run_module('piper.download_voices', run_name='__main__')"
    subprocess.run([sys.executable, "-c", run, voice, "--data-dir", str(folder)])
    return _voice_complete(model)


def main() -> int:
    cfg = load_config()
    models = cfg.paths.models

    print("  wake word + VAD (openWakeWord)")
    ok = _wake_word(cfg.wake.model)

    piper_dir = cfg.tts.voice.parent
    piper_dir.mkdir(parents=True, exist_ok=True)
    for voice in dict.fromkeys([cfg.tts.voice.stem, *AUDITION_VOICES]):
        ok &= _voice(piper_dir, voice)

    whisper_dir = models / "whisper" / cfg.stt.model
    if not (whisper_dir / "model.bin").exists():   # put in place only once it is complete
        print(f"  whisper {cfg.stt.model}")
        from faster_whisper import download_model
        download_model(cfg.stt.model, output_dir=str(whisper_dir))
    if not ok:
        print("  A voice model could not be downloaded completely. Check your internet connection and run setup again.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
