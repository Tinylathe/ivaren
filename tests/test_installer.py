"""The Windows setup scripts: they parse, and connecting Obsidian never damages an existing list of vaults."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = sorted([*ROOT.glob("*.ps1"), *(ROOT / "scripts").glob("*.ps1"), *(ROOT / "installer").glob("*.ps1")])
pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell only")


def powershell(*args):
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", *map(str, args)],
                          capture_output=True, text=True, errors="replace", timeout=60)


def connect(vault, config):
    return powershell("-File", ROOT / "scripts" / "setup-obsidian.ps1", "-NoInstall", "-Vault", vault,
                      "-ConfigDir", config)


def vaults(config):
    return json.loads((config / "obsidian.json").read_text(encoding="utf-8"))["vaults"]


def test_scripts_parse_and_are_plain_ascii():
    for s in SCRIPTS:
        s.read_bytes().decode("ascii")  # Windows PowerShell reads other characters wrongly without a BOM
    files = ",".join(f"'{s}'" for s in SCRIPTS)
    r = powershell("-Command", f"foreach($f in {files}) {{ $e=$null; [void][Management.Automation.Language.Parser]::"
                               "ParseFile($f,[ref]$null,[ref]$e); if ($e) { \"$f $e\" } }")
    assert r.returncode == 0 and r.stdout.strip() == ""


def test_obsidian_first_vault_is_opened_and_running_again_changes_nothing(tmp_path):
    vault, config = tmp_path / "My Notes Été", tmp_path / "config"
    assert connect(vault, config).returncode == 0
    (entry,) = vaults(config).values()
    assert entry["path"] == str(vault) and entry["open"] is True and entry["ts"] > 1e12
    assert json.loads((vault / ".obsidian" / "daily-notes.json").read_text()) == {"folder": "Daily"}
    before = (config / "obsidian.json").read_bytes()
    assert connect(str(vault).upper(), config).returncode == 0
    assert (config / "obsidian.json").read_bytes() == before


def test_obsidian_keeps_other_vaults_and_settings(tmp_path):
    vault, config = tmp_path / "notes", tmp_path / "config"
    config.mkdir()
    (vault / ".obsidian").mkdir(parents=True)  # the user's own settings for this folder
    old = {"vaults": {"abc": {"path": "C:\\Work", "ts": 1, "open": True}}, "updateDisabled": True, "list": [1],
           "deep": {"a": {"b": {"c": [{"d": 1}]}}}}
    (config / "obsidian.json").write_text(json.dumps(old), encoding="utf-8")
    assert connect(vault, config).returncode == 0
    new = json.loads((config / "obsidian.json").read_text(encoding="utf-8"))
    assert {k: v for k, v in new.items() if k != "vaults"} == {k: v for k, v in old.items() if k != "vaults"}
    assert new["vaults"].pop("abc") == old["vaults"]["abc"]
    (entry,) = new["vaults"].values()
    assert entry["path"] == str(vault) and "open" not in entry
    assert json.loads((config / "obsidian.json.before-jarvis").read_text(encoding="utf-8")) == old
    assert not list((vault / ".obsidian").iterdir())


def test_obsidian_list_that_cannot_be_read_is_left_alone(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "obsidian.json").write_text("{broken", encoding="utf-8")
    assert connect(tmp_path / "notes", config).returncode != 0
    assert (config / "obsidian.json").read_text(encoding="utf-8") == "{broken"


@pytest.mark.parametrize("item", ["personal.txt", "src/other.py", ".venv/keep.txt", "models/keep.bin"])
def test_terminal_install_refuses_foreign_folder(tmp_path, monkeypatch, item):
    keep = tmp_path / item
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_text("keep")
    monkeypatch.setenv("JARVIS_INSTALL_DIR", str(tmp_path))
    monkeypatch.setenv("JARVIS_INSTALL_ZIP", "invalid://never-download")
    result = powershell("-File", ROOT / "install.ps1")
    assert result.returncode and "nothing was changed" in result.stderr
    assert keep.read_text() == "keep"
