"""Until 0.3.1 the app was called Jarvis. Setup gives the new name to everything that is left from then, and loses nothing."""
import json
from pathlib import Path

import pytest

from ivaren import old_name
from ivaren.claude.auth import own_key, without_keys
from ivaren.codex.server import codex_home
from ivaren.config import load_config, user_config_path
from ivaren.tools.policy import classify_tool_call, mentions_secret


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.delenv("IVAREN_USER_CONFIG", raising=False)
    monkeypatch.setattr(old_name, "_obsidian_is_open", lambda: False)
    return tmp_path


OLD = {"AppData/Jarvis/config.toml": "followup_seconds = 7\n", ".jarvis/codex/auth.json": "signed in",
       "JarvisWorkspace/outputs/letter.txt": "my letter", "JarvisVault/Daily/today.md": "I asked Jarvis"}
NEW = [name.replace("Jarvis", "Ivaren").replace("jarvis", "ivaren") for name in OLD]


def make(home: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(text)


def left(home: Path) -> list[str]:
    return sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file())


def test_everything_gets_the_new_name_and_nothing_else_changes(home):
    make(home, OLD)
    assert old_name.main() == 0
    assert left(home) == sorted(NEW)
    assert [(home / n).read_text() for n in NEW] == list(OLD.values())   # what a note says stays as it was
    paths = load_config().paths
    assert (user_config_path(), codex_home(), paths.workspace, paths.vault) == (
        home / "AppData/Ivaren/config.toml", home / ".ivaren/codex", home / "IvarenWorkspace", home / "IvarenVault")
    assert load_config().followup_seconds == 7
    assert old_name.main() == 0 and left(home) == sorted(NEW)   # again: nothing to do


def test_a_new_user_gets_nothing(home):
    assert old_name.main() == 0 and left(home) == []


def test_a_folder_with_the_new_name_is_never_replaced(home):
    make(home, {**OLD, "IvarenVault/mine.md": "newer", "AppData/Ivaren/config.toml": "followup_seconds = 9\n"})
    assert old_name.main() == 0
    assert (home / "IvarenVault/mine.md").read_text() == "newer" and load_config().followup_seconds == 9
    assert (home / "JarvisVault/Daily/today.md").exists() and (home / "AppData/Jarvis/config.toml").exists()


def test_a_folder_the_user_chose_stays(home):
    chosen = '[paths]\nvault = "~/JarvisVault/"\nworkspace = "~/Work"\n'
    make(home, {**OLD, "AppData/Jarvis/config.toml": chosen})
    assert old_name.main() == 0
    assert (home / "JarvisVault/Daily/today.md").exists() and (home / "JarvisWorkspace").exists()
    assert load_config().paths.vault == home / "JarvisVault"


def test_notes_that_are_open_in_obsidian_stay_and_are_still_used(home, monkeypatch):
    make(home, OLD)
    monkeypatch.setattr(old_name, "_obsidian_is_open", lambda: True)
    assert old_name.main() == 0
    assert load_config().paths.vault == home / "JarvisVault" and (home / "JarvisVault/Daily/today.md").exists()
    assert load_config().paths.workspace == home / "IvarenWorkspace" and load_config().followup_seconds == 7


def test_settings_in_use_stop_the_setup_before_anything_is_lost(home, monkeypatch):
    make(home, OLD)
    monkeypatch.setattr(old_name.os, "rename", lambda *a: (_ for _ in ()).throw(PermissionError("in use")))
    assert old_name.main() == 1
    assert left(home) == sorted(OLD)


@pytest.mark.parametrize("slash", ["", "/"])
def test_obsidian_finds_the_notes_under_the_new_name(home, slash):
    vaults = {"a": {"path": str(home / "Été"), "ts": 1}, "b": {"path": str(home / "JarvisVault") + slash, "ts": 2, "open": True}}
    make(home, {**OLD, "AppData/obsidian/obsidian.json": json.dumps({"vaults": vaults, "theme": "x"})})
    assert old_name.main() == 0
    folder = home / "AppData/obsidian"
    vaults["b"]["path"] = str(home / "IvarenVault")
    assert json.loads((folder / "obsidian.json").read_text("utf-8")) == {"vaults": vaults, "theme": "x"}
    assert "JarvisVault" in (folder / "obsidian.json.before-ivaren").read_text()


@pytest.mark.parametrize("text", ["", "[]", '{"vaults": 3}', '{"vaults": {"a": 1}}', "{broken"])
def test_a_list_from_obsidian_we_cannot_read_is_left_alone(home, text):
    make(home, {**OLD, "AppData/obsidian/obsidian.json": text})
    assert old_name.main() == 0
    assert (home / "AppData/obsidian/obsidian.json").read_text() == text and (home / "IvarenVault").is_dir()


def test_an_old_log_no_longer_looks_like_the_one_that_is_safe_to_share(home, tmp_path, monkeypatch):
    make(home, {**OLD, "AppData/Jarvis/config.toml": f"[paths]\nlogs = {json.dumps(str(tmp_path / 'logs'))}\n",
                "logs/jarvis.log": "a", "logs/jarvis.log.1": "b", "logs/ivaren.log": "c"})
    assert old_name.main() == 0
    assert sorted(p.name for p in (tmp_path / "logs").iterdir()) == ["before-0.4.0.log", "before-0.4.0.log.1", "ivaren.log"]


def test_the_old_key_works_until_windows_passes_on_the_new_one():
    assert own_key({}) == ""
    assert own_key({"JARVIS_ANTHROPIC_API_KEY": "old"}) == "old"
    assert own_key({"JARVIS_ANTHROPIC_API_KEY": "old", "IVAREN_ANTHROPIC_API_KEY": "new"}) == "new"
    assert without_keys({"JARVIS_ANTHROPIC_API_KEY": "old", "IVAREN_ANTHROPIC_API_KEY": "new", "PATH": "x"}) == {"PATH": "x"}


@pytest.mark.parametrize("name", ["Ivaren", "Jarvis"])
def test_settings_and_sign_in_stay_off_limits_under_both_names(name):
    home = Path(r"C:\Users\tester")
    for path in (rf"~\.{name.lower()}\codex\auth.json", rf"~\AppData\Roaming\{name}\config.toml"):
        assert classify_tool_call("Read", {"file_path": path}, home=home, cwd=home).action == "block"
        assert mentions_secret(f"type {path}")
