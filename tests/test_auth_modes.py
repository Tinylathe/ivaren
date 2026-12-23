"""Sign-in modes: Claude account (subscription, never an API key) or an Anthropic API key (opt-in)."""
import pytest

from jarvis.claude import auth
from jarvis.config import load_config

KEY = "sk-ant-api03-" + "x" * 40


def test_default_mode_is_claude_account():
    assert load_config().auth.mode == "claude-account"


def test_account_mode_never_passes_a_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("JARVIS_ANTHROPIC_API_KEY", KEY)
    assert "ANTHROPIC_API_KEY" not in auth.sdk_env("claude-account")


@pytest.mark.parametrize("name", ["IVAREN_ANTHROPIC_API_KEY", "JARVIS_ANTHROPIC_API_KEY"])  # the second: until 0.3.1
def test_key_mode_passes_only_the_apps_own_key(monkeypatch, name):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv(name, KEY)
    env = auth.sdk_env("anthropic-key")
    assert env["ANTHROPIC_API_KEY"] == KEY
    assert not env[name]  # the CLI only needs the standard name


def test_key_mode_login_check(monkeypatch):
    for name in (auth.KEY_VAR, auth.OLD_KEY_VAR):
        monkeypatch.delenv(name, raising=False)
    st = auth.check_login("anthropic-key")
    assert not st.ok and "IVAREN_ANTHROPIC_API_KEY" in st.message
    monkeypatch.setenv("IVAREN_ANTHROPIC_API_KEY", KEY)
    st = auth.check_login("anthropic-key")
    assert st.ok and KEY not in st.message


def test_unknown_mode_refused():
    assert not auth.check_login("something-else").ok


def test_cli_falls_back_to_the_sdk_bundled_claude(monkeypatch):
    monkeypatch.setattr(auth.shutil, "which", lambda name: None)
    p = auth.cli_path()
    assert p and p.lower().endswith("claude.exe")
