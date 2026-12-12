import pytest

from hass_tui.config import ConfigError, load_config, normalize_url, write_template


def test_load_from_toml(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('url = "http://ha.local:8123/"\ntoken = "abc"\nnotify_domains = ["light"]\n', encoding="utf-8")
    config = load_config(cfg)
    assert config.url == "http://ha.local:8123"
    assert config.token == "abc"
    assert config.notify_domains == ("light",)
    assert config.ws_url == "ws://ha.local:8123/api/websocket"


def test_https_becomes_wss():
    assert normalize_url("homeassistant.example.com") == "http://homeassistant.example.com"
    config = load_config(url="https://ha.example.com", token="t")
    assert config.ws_url == "wss://ha.example.com/api/websocket"


def test_env_overrides(monkeypatch, tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text('url = "http://from-file:8123"\ntoken = "from-file"\n', encoding="utf-8")
    monkeypatch.setenv("HASS_URL", "http://from-env:8123")
    monkeypatch.setenv("HASS_TOKEN", "from-env")
    config = load_config(cfg)
    assert config.url == "http://from-env:8123"
    assert config.token == "from-env"


def test_cli_args_beat_env(monkeypatch, tmp_path):
    monkeypatch.setenv("HASS_URL", "http://from-env:8123")
    monkeypatch.setenv("HASS_TOKEN", "from-env")
    config = load_config(None, url="http://cli:8123", token="cli-token")
    assert config.url == "http://cli:8123"
    assert config.token == "cli-token"


def test_missing_url_raises():
    with pytest.raises(ConfigError, match="URL"):
        load_config("/nonexistent/config.toml")


def test_placeholder_token_raises(tmp_path):
    cfg = tmp_path / "c.toml"
    cfg.write_text('url = "http://ha:8123"\ntoken = "COLLEZ_VOTRE_JETON_ICI"\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="[Jj]eton"):
        load_config(cfg)


def test_write_template(tmp_path):
    path = write_template(tmp_path / "sub" / "config.toml")
    assert path.exists()
    with pytest.raises(ConfigError):
        write_template(path)
