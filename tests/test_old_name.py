"""Until 0.3.1 the app was called Jarvis. Updating must keep the folders, sign-in and key of whoever used it then."""
from pathlib import Path

import pytest

from jarvis.claude.auth import own_key
from jarvis.codex.server import codex_home
from jarvis.config import load_config, user_config_path
from jarvis.tools.policy import classify_tool_call, mentions_secret


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData" / "Roaming"))
    monkeypatch.delenv("JARVIS_USER_CONFIG", raising=False)
    return tmp_path


def places(home: Path) -> list[str]:
    paths = load_config().paths
    return [p.relative_to(home).as_posix() for p in (user_config_path(), codex_home(), paths.workspace, paths.vault)]


NEW = ["AppData/Roaming/Ivaren/config.toml", ".ivaren/codex", "IvarenWorkspace", "IvarenVault"]
OLD = ["AppData/Roaming/Jarvis/config.toml", ".jarvis/codex", "JarvisWorkspace", "JarvisVault"]


def make(home: Path, names: list[str]) -> None:
    for name in names:
        path = home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("followup_seconds = 7\n") if path.suffix else path.mkdir()


def test_new_users_get_the_new_folders(home):
    assert places(home) == NEW


def test_old_users_keep_their_folders_and_settings(home):
    make(home, OLD)
    assert places(home) == OLD and load_config().followup_seconds == 7


def test_the_new_folders_win_when_both_exist(home):
    make(home, OLD + NEW)
    assert places(home) == NEW


def test_a_folder_the_user_chose_is_used_as_it_is(home):
    make(home, OLD)
    (home / OLD[0]).write_text('[paths]\nvault = "~/Notes"\n')
    assert places(home) == [*OLD[:3], "Notes"]


def test_the_old_key_still_works_and_the_new_one_wins():
    assert own_key({}) == ""
    assert own_key({"JARVIS_ANTHROPIC_API_KEY": "old"}) == "old"
    assert own_key({"JARVIS_ANTHROPIC_API_KEY": "old", "IVAREN_ANTHROPIC_API_KEY": "new"}) == "new"


@pytest.mark.parametrize("name", ["Ivaren", "Jarvis"])
def test_settings_and_sign_in_stay_off_limits_under_both_names(name):
    home = Path(r"C:\Users\tester")
    for path in (rf"~\.{name.lower()}\codex\auth.json", rf"~\AppData\Roaming\{name}\config.toml"):
        assert classify_tool_call("Read", {"file_path": path}, home=home, cwd=home).action == "block"
        assert mentions_secret(f"type {path}")
