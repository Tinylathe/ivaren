"""Until 0.3.1 the app was called Jarvis. Setup gives the new name to everything that is left from then, and loses nothing."""
import json
from pathlib import Path

import pytest

from ivaren import old_name
from ivaren.claude.auth import own_key, without_keys
from ivaren.codex.server import codex_home
from ivaren.config import WakeCfg, load_config, user_config_path
from ivaren.memory.vault import Vault
from ivaren.tools.policy import classify_tool_call, mentions_secret


@pytest.fixture
def home(tmp_path, monkeypatch):
    for name in ("USERPROFILE", "HOME"):
        monkeypatch.setenv(name, str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "AppData"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    monkeypatch.setattr(old_name, "ROOT", tmp_path / "Local/Programs/Ivaren")
    monkeypatch.setattr(old_name, "APPDATA", tmp_path / "AppData")
    monkeypatch.setattr(old_name, "UNFINISHED", tmp_path / "AppData/Ivaren.unfinished")
    monkeypatch.delenv("IVAREN_USER_CONFIG", raising=False)
    monkeypatch.setattr(old_name, "_obsidian_is_open", lambda: False)
    return tmp_path


OLD = {"AppData/Jarvis/config.toml": "followup_seconds = 7\n", ".jarvis/codex/auth.json": "signed in",
       "JarvisWorkspace/outputs/letter.txt": "my letter", "JarvisVault/Daily/today.md": "I asked Jarvis"}
NEW = [name.replace("Jarvis", "Ivaren").replace("jarvis", "ivaren") for name in OLD]


def make(home: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text(text, encoding="utf-8")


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


def locked(monkeypatch, *names):
    """These folders and files are in use: Windows then refuses to rename them."""
    for f in ("rename", "replace"):
        real = getattr(old_name.os, f)

        def refuse(a, b, real=real):
            if Path(a).name in names or Path(b).name in names:
                raise PermissionError(13, "in use", str(a))
            return real(a, b)
        monkeypatch.setattr(old_name.os, f, refuse)


def test_two_folders_become_one_and_both_versions_of_a_file_stay(home):
    make(home, {**OLD, "IvarenVault/Daily/today.md": "newer", ".ivaren/codex/auth.json": "new sign-in",
                "IvarenWorkspace/outputs/letter (before 0.4.0).txt": "x", "IvarenWorkspace/outputs/letter.txt": "y"})
    assert old_name.main() == 0
    assert left(home) == sorted([*NEW, "IvarenVault/Daily/today (before 0.4.0).md", ".ivaren/codex/auth (before 0.4.0).json",
                                 "IvarenWorkspace/outputs/letter (before 0.4.0).txt", "IvarenWorkspace/outputs/letter (before 0.4.0) 2.txt"])
    assert (home / "IvarenVault/Daily/today.md").read_text() == "newer"
    assert (home / "IvarenVault/Daily/today (before 0.4.0).md").read_text() == "I asked Jarvis"
    assert (home / "IvarenWorkspace/outputs/letter (before 0.4.0) 2.txt").read_text() == "my letter"


def test_an_app_that_was_opened_too_early_gets_the_notes_after_all(home):
    make(home, {**OLD, "JarvisVault/About Me.md": "# About Me\n\n- likes tea\n"})
    Vault(home / "IvarenVault").ensure()   # what the app makes when it starts
    assert old_name.main() == 0
    assert left(home) == sorted([*NEW, "IvarenVault/About Me.md"])
    assert Vault(home / "IvarenVault").about_me() == "- likes tea"


def test_facts_from_both_are_remembered(home):
    make(home, {**OLD, "JarvisVault/About Me.md": "- likes tea\n- has a cat\n", "IvarenVault/About Me.md": "- has a cat\n- new fact"})
    assert old_name.main() == 0
    assert Vault(home / "IvarenVault").about_me() == "- has a cat\n- new fact\n- likes tea"


def test_a_link_to_another_folder_is_moved_and_not_what_is_in_it(home):
    make(home, {**OLD, "Photos/cat.jpg": "cat", "IvarenVault/Photos/dog.jpg": "dog"})
    (home / "JarvisVault/Photos").symlink_to(home / "Photos", target_is_directory=True)
    assert old_name.main() == 0
    assert (home / "Photos/cat.jpg").read_text() == "cat" and (home / "IvarenVault/Photos/dog.jpg").exists()
    assert (home / "IvarenVault/Photos (before 0.4.0)").is_symlink()


def test_two_settings_files_become_one_and_private_folders_add_up(home):
    make(home, {**OLD, "AppData/Jarvis/config.toml": """followup_seconds = 7
[auth]
mode = "chatgpt-account"
[protect]
paths = ["~/Taxes", "~/JarvisVault/Private"]
[claude.tiers.hard]
model = "big"
effort = "high"
""", "AppData/Ivaren/config.toml": '[auth]\nmode = "claude-account"\n[protect]\npaths = ["~/Work"]\n'})
    assert old_name.main() == 0
    cfg = load_config()
    assert cfg.followup_seconds == 7 and cfg.auth.mode == "claude-account" and cfg.claude.tiers["hard"].model == "big"
    assert cfg.protect.paths == (home / "Taxes", home / "IvarenVault/Private", home / "Work")
    assert (home / "AppData/Ivaren/config (before 0.4.0).toml").exists() and not (home / "AppData/Jarvis").exists()


def test_settings_follow_the_folders(home):
    h = home.as_posix()
    before = f"""# mine
[paths]
vault = '{h}/JarvisWorkspace/notes'   # inside
[protect]
paths = [
    "~/JarvisWorkspace/Payslips",   # private
    "~/JarvisWorkspaces",
    "D:/JarvisVault",
]
[nightly]
exclude_paths = ["{h}/JarvisWorkspace"]
[wake]
model = "hey_jarvis"
[stt]
prompt = "Jarvis, Rabat"
"""
    make(home, {**OLD, "AppData/Jarvis/config.toml": before})
    assert old_name.main() == 0
    for old, new in ((f"'{h}/JarvisWorkspace/notes'", json.dumps(str(home / "IvarenWorkspace/notes"))),
                     (f'"{h}/JarvisWorkspace"', json.dumps(str(home / "IvarenWorkspace"))),
                     ("~/JarvisWorkspace/", "~/IvarenWorkspace/"), ("hey_jarvis", "hey_ivaren"), ("Jarvis, ", "Ivaren, ")):
        assert before.count(old) == 1
        before = before.replace(old, new)
    assert user_config_path().read_text(encoding="utf-8") == before   # comments and layout stay
    cfg = load_config()
    assert cfg.paths.vault == home / "IvarenWorkspace/notes" and cfg.nightly.exclude_paths == (home / "IvarenWorkspace",)
    assert cfg.protect.paths[:2] == (home / "IvarenWorkspace/Payslips", home / "JarvisWorkspaces")


@pytest.mark.parametrize("text", ["oops = ", '[protect]\npaths = ["C:\\Users\\me"]\n', 'followup_seconds = "soon"\n',
                                  '[claude.overrides]\n"go" = "no such tier"\n'])
def test_settings_that_need_help_stop_before_anything_moves(home, text, capsys):
    make(home, {**OLD, "AppData/Jarvis/config.toml": text})
    assert old_name.main() == 2
    assert left(home) == sorted([*OLD, "AppData/Ivaren.unfinished"])   # and the app doesn't start without its private list
    assert "Nothing was moved" in capsys.readouterr().out
    make(home, {"AppData/Jarvis/config.toml": "followup_seconds = 7\n"})
    assert old_name.main() == 0 and left(home) == sorted(NEW)


@pytest.mark.parametrize("text", ['[protect]\npaths = ["~/Jarvis\\u0056ault/x"]\n', "protect = { paths = [\'\'\'~/JarvisVault/x\'\'\'] }\n",
                                  '\ufeff[protect]\npaths = ["~/JarvisVault/x"]\n', 'protect.paths = ["~/JarvisVault/./x"]\nstt.prompt = "~/JarvisVault/./x"\n'])
def test_any_layout_works_and_the_old_settings_are_kept(home, text):
    make(home, {**OLD, "AppData/Jarvis/config.toml": text})
    assert old_name.main() == 0
    assert load_config().protect.paths == (home / "IvarenVault/x",)
    assert (home / "AppData/Ivaren/config (before 0.4.0).toml").read_text(encoding="utf-8") == text


def test_both_versions_of_a_private_file_stay_private(home):
    make(home, {**OLD, "JarvisVault/diary.md": "secret", "IvarenVault/diary.md": "new", "JarvisWorkspace/tax/a.txt": "secret", "IvarenWorkspace/tax": "a file",
                "AppData/Jarvis/config.toml": '[protect]\npaths = ["~/JarvisVault/Diary.md", "~/JarvisWorkspace/tax/a.txt"]\n'
                                              '[nightly]\nexclude_paths = ["~/JarvisVault/diary.md"]\n'})
    assert old_name.main() == 0
    cfg = load_config()
    for path in ("IvarenVault/diary (before 0.4.0).md", "IvarenWorkspace/tax (before 0.4.0)/a.txt"):
        assert (home / path).read_text() == "secret" and home / path in cfg.protect.paths
    assert cfg.nightly.exclude_paths == (home / "IvarenVault/diary.md", home / "IvarenVault/diary (before 0.4.0).md")
    assert old_name.main() == 0 and load_config().protect == cfg.protect


def test_words_that_blocked_the_old_name_block_the_new_one_too(home):
    make(home, {**OLD, "AppData/Jarvis/config.toml": '[protect]\nkeywords = ["JarvisVault", "bank"]\n[nightly]\nexclude_dirs = ["jarvisvault"]\n'})
    assert old_name.main() == 0
    assert load_config().protect.keywords == ("JarvisVault", "IvarenVault", "bank")
    assert load_config().nightly.exclude_dirs == ("jarvisvault", "ivarenvault")


def test_a_linked_folder_is_not_emptied(home, capsys):
    make(home, {**OLD, "OneDrive/Notes/n.md": "mine", "IvarenVault/new.md": "new"})
    (home / "JarvisVault/Daily/today.md").unlink()
    (home / "JarvisVault/Daily").rmdir()
    (home / "JarvisVault").rmdir()
    (home / "JarvisVault").symlink_to(home / "OneDrive/Notes", target_is_directory=True)
    for _ in range(2):
        assert old_name.main() == 0
        assert (home / "OneDrive/Notes/n.md").read_text() == "mine" and load_config().paths.vault == home / "JarvisVault"
        assert f"There are also notes in {home / 'IvarenVault'}" in capsys.readouterr().out


def test_another_program_with_the_old_name_is_left_alone(home):
    files = {"AppData/Jarvis/config.toml": "[server]\nport = 1\n", "AppData/Jarvis/Preferences": "{}", "AppData/Jarvis/config.json": "{}", ".jarvis/memory.db": "x",
             "Local/Programs/Jarvis/Jarvis.exe": "x", "Local/Programs/Jarvis/data/user.db": "x", "Local/Programs/Ivaren/setup.ps1": ""}
    make(home, files)
    assert old_name.main() == 0 and left(home) == sorted(files)
    make(home, OLD)   # both on one PC: only what belongs to this app moves
    assert old_name.main() == 0
    assert (home / "AppData/Jarvis/Preferences").exists() and (home / "AppData/Jarvis/config.json").exists() and (home / ".jarvis/memory.db").exists()
    assert (home / "AppData/Ivaren/config.toml").exists() and (home / ".ivaren/codex/auth.json").exists()


def test_settings_written_by_hand_count_even_if_everything_else_is_elsewhere(home):
    for extra in ("", "[a_typing_mistake]\n"):
        make(home, {"AppData/Jarvis/config.toml": '[paths]\nvault = "~/Notes"\n[protect]\npaths = ["~/Taxes"]\n' + extra, "Notes/n.md": "n"})
        assert old_name.main() == 0
        assert load_config().protect.paths == (home / "Taxes",) and load_config().paths.vault == home / "Notes"
    make(home, {"AppData/Jarvis/config.toml": "[protect]\npaths = [~/Taxes]\n"})
    assert old_name.main() == 2


@pytest.mark.parametrize("written", ["../../../JarvisVault/Private", "~/Pictures/../JarvisVault/Private"])
def test_a_private_folder_is_followed_however_it_is_written(home, written):
    make(home, {**OLD, "AppData/Jarvis/config.toml": f'[protect]\npaths = ["{written}"]\n'})
    assert old_name.main() == 0
    assert load_config().protect.paths == (home / "IvarenVault/Private",)


def test_a_private_folder_on_a_locked_drive_is_no_problem(home, monkeypatch):
    make(home, {**OLD, "AppData/Jarvis/config.toml": f'[protect]\npaths = ["{home.as_posix()}/Locked/Private"]\n'})
    real = Path.is_dir

    def is_dir(self):
        if "Locked" in self.parts:
            raise OSError(22, "locked")
        return real(self)
    monkeypatch.setattr(Path, "is_dir", is_dir)
    assert old_name.main() == 0 and load_config().protect.paths == (home / "Locked/Private",)


def test_a_folder_that_windows_marked_read_only_can_go(home, monkeypatch):
    make(home, {**OLD, "IvarenVault/Daily/new.md": "new"})
    real, unlocked = {f: getattr(old_name.os, f) for f in ("rmdir", "chmod")}, []

    def rmdir(p, *a, **k):
        if Path(p) not in unlocked:
            raise PermissionError(13, "read-only", str(p))
        return real["rmdir"](p, *a, **k)

    def chmod(p, *a, **k):
        unlocked.append(Path(p))
        return real["chmod"](p, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(old_name.os, "rmdir", rmdir)
        m.setattr(old_name.os, "chmod", chmod)
        assert old_name.main() == 0
    assert left(home) == sorted([*NEW, "IvarenVault/Daily/new.md"]) and not (home / "JarvisVault").exists()


@pytest.mark.parametrize("text", ["", 'paths = { workspace = "~/JarvisWorkspace" }\n'])
def test_notes_in_use_keep_their_name_with_any_layout(home, monkeypatch, text):
    make(home, {**OLD, "AppData/Jarvis/config.toml": text + "followup_seconds = 7\n"})
    locked(monkeypatch, "JarvisVault")
    for _ in range(2):
        assert old_name.main() == 0
        cfg = load_config()
        assert (cfg.paths.vault, cfg.paths.workspace, cfg.followup_seconds) == (home / "JarvisVault", home / "IvarenWorkspace", 7)


def test_a_folder_that_can_not_be_read_is_not_taken_for_an_empty_one(home, monkeypatch):
    make(home, OLD)
    real = {f: getattr(old_name.os, f) for f in ("scandir", "listdir")}
    with monkeypatch.context() as m:
        for f in real:
            def refuse(p=".", f=f):
                if Path(p).name == "Jarvis":
                    raise PermissionError(13, "no", str(p))
                return real[f](p)
            m.setattr(old_name.os, f, refuse)
        assert old_name.main() == 3
    assert old_name.main() == 0 and left(home) == sorted(NEW)


def test_a_file_that_is_locked_for_a_moment_is_not_a_mistake_in_it(home, monkeypatch):
    make(home, OLD)
    real = Path.read_text

    def read(self, *a, **k):
        if self.name == "config.toml" and self.parent.name == "Jarvis":
            raise PermissionError(13, "in use")
        return real(self, *a, **k)
    with monkeypatch.context() as m:
        m.setattr(Path, "read_text", read)
        assert old_name.main() == 3
    assert old_name.main() == 0 and left(home) == sorted(NEW)


PRIVATE = '[protect]\npaths = ["~/Taxes"]\n[nightly]\nexclude_paths = ["~/Taxes"]\napproved = true\n[wake]\nthreshold = 0.6\n'


def test_another_copy_keeps_its_settings_and_only_the_private_list_counts_for_both(home):
    make(home, {**OLD, "AppData/Jarvis/config.toml": PRIVATE})
    assert old_name.main(other_copy=True) == 0
    assert left(home) == sorted([*OLD, "AppData/Ivaren/config.toml"])
    cfg = load_config()
    assert cfg.protect.paths == cfg.nightly.exclude_paths == (home / "Taxes",)
    assert cfg.wake.threshold == 0.85 and not cfg.nightly.approved
    make(home, {"AppData/Ivaren/config.toml": 'followup_seconds = 9\n[protect]\npaths = ["~/Work"]\n'})
    assert old_name.main(other_copy=True) == 0
    assert load_config().protect.paths == (home / "Taxes", home / "Work") and load_config().followup_seconds == 9


def test_a_move_that_was_started_is_finished_even_if_another_copy_shows_up(home, monkeypatch):
    make(home, OLD)
    with monkeypatch.context() as m:
        locked(m, "codex")
        assert old_name.main() == 3
    assert old_name.main(other_copy=True) == 0 and left(home) == sorted(NEW)


TUNED = "threshold = 0.6\nspeaking_threshold = 0.8\ncandidate_threshold = 0.4\n"


def levels(wake) -> tuple[float, float, float]:
    return wake.threshold, wake.speaking_threshold, wake.candidate_threshold


@pytest.mark.parametrize("text", [
    "[wake]\n" + TUNED + "refractory_seconds = 2.0\n",   # the older version's own wake word, not written down
    '[wake]\nmodel = "hey_jarvis"  # mine\n' + TUNED + "refractory_seconds = 2.0\n",
    'wake = { model = "hey_jarvis_v0.1", threshold = 0.6, speaking_threshold = 0.8, candidate_threshold = 0.4, refractory_seconds = 2.0 }\n',
    "wake.threshold = 0.6\nwake.speaking_threshold = 0.8\nwake.candidate_threshold = 0.4\nwake.refractory_seconds = 2.0\n",
])
def test_sensitivity_tuned_for_the_old_wake_word_is_not_carried_over(home, capsys, text):
    make(home, {**OLD, "AppData/Jarvis/config.toml": "followup_seconds = 7\n" + text})
    assert old_name.main() == 0
    cfg = load_config()
    assert levels(cfg.wake) == levels(WakeCfg()) and cfg.wake.model == "hey_ivaren"
    assert cfg.wake.refractory_seconds == 2.0 and cfg.followup_seconds == 7   # everything else comes along
    assert "threshold" not in user_config_path().read_text(encoding="utf-8")
    assert (home / "AppData/Ivaren/config (before 0.4.0).toml").read_text(encoding="utf-8") == "followup_seconds = 7\n" + text
    assert "old sensitivity settings" in capsys.readouterr().out
    make(home, {"AppData/Ivaren/config.toml": "[wake]\nthreshold = 0.7\n"})   # tuned for the new wake word
    assert old_name.main() == 0 and load_config().wake.threshold == 0.7


def test_sensitivity_for_a_wake_word_of_your_own_stays(home, capsys):
    text = '[wake]\nmodel = "alexa"\n' + TUNED
    make(home, {**OLD, "AppData/Jarvis/config.toml": text})
    assert old_name.main() == 0
    assert levels(load_config().wake) == (0.6, 0.8, 0.4)
    assert user_config_path().read_text(encoding="utf-8") == text
    assert "old sensitivity settings" not in capsys.readouterr().out


@pytest.mark.parametrize("older, newer, wanted", [
    ("", "[wake]\nthreshold = 0.7\n", (0.7, 0.9, 0.25)),                        # set for the new wake word
    ('[wake]\nmodel = "alexa"\n', '[wake]\nmodel = "hey_ivaren"\n', (0.85, 0.9, 0.25)),   # the own word is given up
    ('[wake]\nmodel = "alexa"\n', "followup_seconds = 7\n", (0.6, 0.8, 0.4)),     # the own word stays in use
])
def test_two_settings_files_keep_only_the_sensitivity_that_still_fits(home, older, newer, wanted):
    make(home, {**OLD, "AppData/Jarvis/config.toml": (older or "[wake]\n") + TUNED, "AppData/Ivaren/config.toml": newer})
    assert old_name.main() == 0
    assert levels(load_config().wake) == wanted


def test_sensitivity_is_dropped_also_when_the_move_was_interrupted(home, monkeypatch):
    make(home, {**OLD, "AppData/Jarvis/config.toml": "[wake]\n" + TUNED})
    with monkeypatch.context() as m:
        locked(m, "codex")
        assert old_name.main() == 3
    assert old_name.main() == 0 and levels(load_config().wake) == levels(WakeCfg())


def test_the_app_does_not_start_before_the_update_is_finished(home, monkeypatch, capsys):
    from ivaren.__main__ import main
    make(home, {"AppData/Ivaren.unfinished": ""})
    monkeypatch.setattr("sys.argv", ["ivaren", "--no-ui"])
    with pytest.raises(SystemExit) as stop:
        main()
    assert stop.value.code == 1 and old_name.UNFINISHED_TEXT in capsys.readouterr().out


def test_notes_inside_the_files_folder_stay_connected_to_obsidian(home):
    make(home, {**OLD, "JarvisWorkspace/notes/a.md": "a", "AppData/Jarvis/config.toml": '[paths]\nvault = "~/JarvisWorkspace/notes"\n',
                "AppData/obsidian/obsidian.json": json.dumps({"vaults": {"a": {"path": str(home / "JarvisWorkspace/notes")}}})})
    assert old_name.main() == 0
    assert load_config().paths.vault == home / "IvarenWorkspace/notes"
    assert json.loads((home / "AppData/obsidian/obsidian.json").read_text())["vaults"]["a"]["path"] == str(home / "IvarenWorkspace/notes")


def test_a_folder_the_user_chose_stays(home):
    make(home, {**OLD, "AppData/Jarvis/config.toml": '[paths]\nvault = "~/Notes"\nworkspace = "~/Work"\n'})
    assert old_name.main() == 0
    assert (home / "JarvisVault/Daily/today.md").exists() and (home / "JarvisWorkspace").exists()
    assert load_config().paths.vault == home / "Notes"


def test_notes_that_are_open_in_obsidian_stay_in_use_until_the_next_time(home, monkeypatch):
    make(home, {**OLD, "AppData/obsidian/obsidian.json": json.dumps({"vaults": {"a": {"path": str(home / "JarvisVault")}}})})
    monkeypatch.setattr(old_name, "_obsidian_is_open", lambda: True)
    assert old_name.main() == 0
    assert load_config().paths.vault == home / "JarvisVault" and (home / "JarvisVault/Daily/today.md").exists()
    assert load_config().paths.workspace == home / "IvarenWorkspace" and load_config().followup_seconds == 7
    monkeypatch.setattr(old_name, "_obsidian_is_open", lambda: False)
    assert old_name.main() == 0
    assert load_config().paths.vault == home / "IvarenVault" and (home / "IvarenVault/Daily/today.md").exists()
    assert "IvarenVault" in (home / "AppData/obsidian/obsidian.json").read_text()


def test_open_obsidian_with_other_notes_is_no_problem(home, monkeypatch):
    make(home, OLD)
    monkeypatch.setattr(old_name, "_obsidian_is_open", lambda: True)
    assert old_name.main() == 0 and left(home) == sorted(NEW)


@pytest.mark.parametrize("busy", ["Jarvis", ".jarvis", "obsidian.json", "today.md", "letter.txt", "jarvis.log"])
@pytest.mark.parametrize("opened", [False, True])
def test_whatever_is_in_use_the_next_run_finishes_it(home, monkeypatch, busy, opened):
    vaults = json.dumps({"vaults": {"a": {"path": str(home / "JarvisVault")}}})
    make(home, {**OLD, "AppData/obsidian/obsidian.json": vaults,
                "AppData/Jarvis/config.toml": f'followup_seconds = 7\n[paths]\nlogs = "{home.as_posix()}/logs"\n[protect]\npaths = ["~/JarvisVault/P"]\n',
                "logs/jarvis.log": "a"})
    if opened:   # the app already made its own folders
        Vault(home / "IvarenVault").ensure()
        make(home, {"IvarenWorkspace/x.txt": "", ".ivaren/codex/config.toml": ""})
    with monkeypatch.context() as m:
        locked(m, busy)
        code = old_name.main()
        assert code == 3 or not old_name.UNFINISHED.exists()   # the app may only start when its settings are right
        if code == 0:
            assert load_config().protect.paths == (home / "IvarenVault/P",)
            assert (load_config().paths.vault / "Daily/today.md").exists()
    assert old_name.main() == 0 and not old_name.UNFINISHED.exists()
    files = left(home)
    assert set(NEW) <= set(files) and not [f for f in files if "jarvis" in f.lower() and f != "logs/jarvis.log"]
    assert load_config().protect.paths == (home / "IvarenVault/P",) and load_config().followup_seconds == 7


def test_settings_in_use_stop_the_setup_before_anything_is_lost(home, monkeypatch):
    make(home, OLD)
    monkeypatch.setattr(old_name.os, "rename", lambda *a: (_ for _ in ()).throw(PermissionError("in use")))
    assert old_name.main() == 3 and old_name.UNFINISHED.exists()
    assert left(home) == sorted([*OLD, "AppData/Ivaren.unfinished"])


def test_chats_that_the_old_uninstaller_left_come_along(home):
    make(home, {"Local/Programs/Jarvis/data/chats.db": "old", "Local/Programs/Jarvis/logs/jarvis.log": "x", "Local/Programs/Ivaren/setup.ps1": ""})
    assert old_name.main() == 0
    assert left(home) == ["Local/Programs/Ivaren/data/chats.db", "Local/Programs/Ivaren/logs/jarvis.log", "Local/Programs/Ivaren/setup.ps1"]


@pytest.mark.parametrize("sign", ["setup.ps1", ".git/HEAD", "src/jarvis/__init__.py"])
def test_a_copy_that_still_works_keeps_its_chats(home, sign):
    files = {"Local/Programs/Jarvis/data/chats.db": "old", f"Local/Programs/Jarvis/{sign}": ""}
    make(home, files)
    assert old_name.main() == 0 and left(home) == sorted(files)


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
