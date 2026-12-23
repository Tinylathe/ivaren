"""The Windows setup scripts: they parse, and connecting Obsidian never damages an existing list of vaults."""
import functools
import http.server
import json
import shutil
import subprocess
import sys
import threading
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
    assert json.loads((config / "obsidian.json.before-ivaren").read_text(encoding="utf-8")) == old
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
    monkeypatch.setenv("IVAREN_INSTALL_DIR", str(tmp_path))
    monkeypatch.setenv("IVAREN_INSTALL_ZIP", "invalid://never-download")
    result = powershell("-File", ROOT / "install.ps1")
    assert result.returncode and "nothing was changed" in result.stderr
    assert keep.read_text() == "keep"


def write(folder, *names):
    for name in names:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("exit 0" if name.endswith(".ps1") else "")


PROGRAM = ("src/ivaren/__init__.py", "setup.ps1", "scripts/stop-ivaren.ps1", "Install-Ivaren.bat")
FROM_BEFORE = ("src/jarvis/__init__.py", "setup.ps1", "scripts/stop-jarvis.ps1", "assets/jarvis.ico", "Install-Jarvis.bat")   # until 0.3.1
MINE = ("data/index.db", ".venv/Scripts/pythonw.exe", "models/voice.bin")


@pytest.fixture
def install(tmp_path, monkeypatch):
    """Runs install.ps1 with a download made here. Returns what is then in Programs."""
    write(tmp_path / "zip" / "ivaren-main", *PROGRAM)
    shutil.make_archive(str(tmp_path / "web" / "main"), "zip", tmp_path / "zip")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=tmp_path / "web")
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.delenv("IVAREN_INSTALL_DIR", raising=False)
        monkeypatch.setenv("IVAREN_INSTALL_ZIP", f"http://127.0.0.1:{server.server_port}/main.zip")

        def run():
            result = powershell("-File", ROOT / "install.ps1")
            assert result.returncode == 0, result.stderr
            programs = tmp_path / "Programs"
            return {p.relative_to(programs).as_posix() for p in programs.rglob("*") if p.is_file()}
        yield run
        server.shutdown()


def under(folder, *groups):
    return {f"{folder}/{name}" for names in groups for name in names}


def test_terminal_install_and_update(tmp_path, install):
    assert install() == under("Ivaren", PROGRAM)
    write(tmp_path / "Programs/Ivaren", "src/ivaren/gone.py", *MINE)
    assert install() == under("Ivaren", PROGRAM, MINE)


def test_terminal_install_gives_an_old_copy_the_new_name(tmp_path, install):
    write(tmp_path / "Programs/Jarvis", *FROM_BEFORE, *MINE)
    assert install() == under("Ivaren", PROGRAM, MINE)


def test_terminal_install_finishes_an_update_that_was_cut_short(tmp_path, install):
    write(tmp_path / "Programs/Ivaren", *FROM_BEFORE, *MINE)
    assert install() == under("Ivaren", PROGRAM, MINE)


@pytest.mark.parametrize("sign", ["unins000.exe", ".git/HEAD"])
def test_terminal_install_leaves_other_old_copies_alone(tmp_path, install, sign):
    """One from the installer is updated by the installer, and one from git by its owner."""
    write(tmp_path / "Programs/Jarvis", *FROM_BEFORE, *MINE, sign)
    after = under("Jarvis", FROM_BEFORE, MINE, [sign])
    assert install() == (after if sign == "unins000.exe" else after | under("Ivaren", PROGRAM))
