r"""Per-user settings live outside the repo (%APPDATA%\Ivaren\config.toml) and are layered over the defaults."""
from pathlib import Path

from jarvis.config import load_config, user_config_path

ROOT = Path(__file__).resolve().parents[1]


def test_shipped_defaults_hold_no_personal_data():
    c = load_config(ROOT / "config.toml", user=False)
    assert c.protect.paths == () or list(c.protect.paths) == []
    assert list(c.protect.keywords) == []
    assert c.weather.label == ""
    assert "regedit.exe" in c.protect.programs  # system protections stay on for everyone


def test_user_layer_overrides_only_what_it_sets(tmp_path, monkeypatch):
    u = tmp_path / "config.toml"
    u.write_text('[protect]\nkeywords = ["Secret"]\n[stt]\nbeam_size = 3\n', encoding="utf-8")
    monkeypatch.setenv("JARVIS_USER_CONFIG", str(u))
    c = load_config()
    assert list(c.protect.keywords) == ["Secret"]
    assert c.stt.beam_size == 3
    assert "regedit.exe" in c.protect.programs and c.stt.cloud == ""  # untouched defaults survive


def test_default_user_config_is_under_appdata(monkeypatch):
    monkeypatch.delenv("JARVIS_USER_CONFIG")
    monkeypatch.setenv("APPDATA", r"C:\Users\x\AppData\Roaming")
    assert user_config_path() == Path(r"C:\Users\x\AppData\Roaming\Ivaren\config.toml")


def test_groq_requires_consent_even_with_key(tmp_path, monkeypatch):
    from jarvis.setup_user import update_user_config
    settings = tmp_path / "config.toml"
    monkeypatch.setenv("JARVIS_USER_CONFIG", str(settings))
    monkeypatch.setenv("GROQ_API_KEY", "test")
    assert load_config().stt.cloud == ""
    update_user_config(settings, cloud_speech=True)
    assert load_config().stt.cloud == "groq"
    update_user_config(settings, cloud_speech=False)
    assert load_config().stt.cloud == ""


def test_settings_preserve_quoted_keys_comments_and_array_tables(tmp_path):
    import tomllib
    from jarvis.setup_user import save_settings
    path = tmp_path / "config.toml"
    tables = "[[devices]]\n'name' = 'one'\n[[devices]]\nname = 'two' # second\n"
    path.write_text('["weather"] # location\n"label" = "Old#city"  # keep\n' + tables)
    save_settings(path, {"weather": {"label": "New#city", "lat": 1.5}})
    text = path.read_text()
    assert '["weather"] # location' in text and '"label" = "New#city"  # keep' in text
    assert text.endswith(tables)
    assert tomllib.loads(text)["weather"] == {"label": "New#city", "lat": 1.5}
