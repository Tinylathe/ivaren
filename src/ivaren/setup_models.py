"""Download the local voice models named in config.toml (called by setup.ps1)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from ivaren.config import load_config
from ivaren.wake import own_model

# Extra British male voices downloaded for auditioning (python -m ivaren.voice_demo --all).
AUDITION_VOICES = ["en_GB-alan-medium", "en_GB-northern_english_male-medium"]


def _complete(model: Path) -> bool:
    """An interrupted download leaves a file that exists but can't be used, so really open it."""
    import onnxruntime
    try:
        onnxruntime.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        return True
    except Exception:
        return False


WAKE_PARTS = ("melspectrogram.onnx", "embedding_model.onnx", "silero_vad.onnx")  # needed next to every wake word


def _wake_word(model: str, folder: Path | None = None) -> bool:
    import openwakeword.utils
    folder = folder or Path(openwakeword.utils.__file__).parent / "resources" / "models"
    needed = list(WAKE_PARTS)
    if own := own_model(model):   # comes with the app
        if not _complete(own):
            return False
    elif entry := openwakeword.MODELS.get(model):
        needed.append(Path(entry["download_url"]).with_suffix(".onnx").name)
    else:
        return False
    for _ in range(2):
        openwakeword.utils.download_models([model], str(folder))   # always gets the parts too
        broken = [folder / name for name in needed if not _complete(folder / name)]
        if not broken:
            return True
        for f in broken:   # openWakeWord downloads both kinds again when the .tflite is missing
            f.unlink(missing_ok=True)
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
    # through "import ivaren", which loads the C++ libraries piper needs
    run = "import ivaren, runpy; runpy.run_module('piper.download_voices', run_name='__main__')"
    subprocess.run([sys.executable, "-c", run, voice, "--data-dir", str(folder)])
    return _voice_complete(model)


def _whisper_complete(folder: Path) -> bool:
    """Without its small files the model loads and then fails, or hears nonsense."""
    try:
        for name in ("config.json", "tokenizer.json"):
            json.loads((folder / name).read_text(encoding="utf-8"))
        if not any(f.stat().st_size for f in folder.glob("vocabulary.*")):
            return False
        from faster_whisper import WhisperModel
        WhisperModel(str(folder), device="cpu", compute_type="int8", local_files_only=True)
        return True
    except Exception:
        return False


def _whisper(folder: Path, model: str) -> bool:
    if _whisper_complete(folder):
        return True
    print(f"  whisper {model}")
    from faster_whisper import download_model
    # The model name comes from user settings. Never clear a user-supplied directory.
    if not model or model in (".", "..") or Path(model).name != model or folder.is_symlink():
        return False
    for name in ("model.bin", "config.json", "tokenizer.json", "vocabulary.txt", "vocabulary.json", "preprocessor_config.json"):
        (folder / name).unlink(missing_ok=True)
    try:
        download_model(model, output_dir=str(folder))
    except Exception as e:
        print(f"  {type(e).__name__}: {e}")
        return False
    return _whisper_complete(folder)


def main() -> int:
    cfg = load_config()
    models = cfg.paths.models

    print("  wake word + VAD (openWakeWord)")
    ok = _wake_word(cfg.wake.model)

    piper_dir = cfg.tts.voice.parent
    piper_dir.mkdir(parents=True, exist_ok=True)
    for voice in dict.fromkeys([cfg.tts.voice.stem, *AUDITION_VOICES]):
        ok &= _voice(piper_dir, voice)

    ok &= _whisper(models / "whisper" / cfg.stt.model, cfg.stt.model)
    if not ok:
        print("  A voice model could not be downloaded completely. Check your internet connection and run setup again.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
