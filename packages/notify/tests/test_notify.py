"""notify package tests: config gating and payload shape (no real network)."""

import json
import urllib.request

import notify


def test_missing_config_returns_false(monkeypatch, capsys):
    monkeypatch.delenv("CAREERPILOT_TG_BOT_TOKEN", raising=False)
    monkeypatch.delenv("CAREERPILOT_TG_CHAT_ID", raising=False)
    monkeypatch.setenv("HOME", "/nonexistent-home")
    assert notify.send_telegram("hello") is False
    assert "not set" in capsys.readouterr().err


def test_hermes_env_fallback(monkeypatch, tmp_path):
    # Credentials may live in ~/.hermes/.env (user's convention, 2026-12-13)
    monkeypatch.delenv("CAREERPILOT_TG_BOT_TOKEN", raising=False)
    monkeypatch.delenv("CAREERPILOT_TG_CHAT_ID", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    hermes_env = tmp_path / ".hermes" / ".env"
    hermes_env.parent.mkdir()
    hermes_env.write_text("CAREERPILOT_TG_BOT_TOKEN=tok\nCAREERPILOT_TG_CHAT_ID=42\n")
    assert notify._config() == ("tok", "42")


def test_send_posts_payload(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_TG_BOT_TOKEN", "tok123")
    monkeypatch.setenv("CAREERPILOT_TG_CHAT_ID", "42")
    captured = {}

    class FakeResp:
        def read(self):
            return json.dumps({"ok": True}).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["payload"] = json.loads(req.data.decode())
        return FakeResp()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert notify.send_telegram("cloudflare alert") is True
    assert captured["url"] == "https://api.telegram.org/bottok123/sendMessage"
    assert captured["payload"] == {"chat_id": "42", "text": "cloudflare alert"}


def test_network_error_returns_false(monkeypatch):
    monkeypatch.setenv("CAREERPILOT_TG_BOT_TOKEN", "tok")
    monkeypatch.setenv("CAREERPILOT_TG_CHAT_ID", "42")

    def boom(req, timeout=None):
        raise OSError("network down")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    assert notify.send_telegram("x") is False