"""Unified Cloudflare guard tests (workflow rule 2026-12-12)."""

import asyncio

import shared_browser.cloudflare as cf


CF_DICT = {"error": "challenge", "code": "bot_challenge"}
CF_LIST = [CF_DICT]
OK_LIST = [{"title": "job", "url": "u"}]


def test_is_cloudflare_detects_codes():
    assert cf.is_cloudflare(CF_DICT) is True
    assert cf.is_cloudflare({"code": "cloudflare"}) is True
    assert cf.is_cloudflare(CF_LIST) is True
    assert cf.is_cloudflare({"code": "soft_block"}) is True  # empty-listing heuristic
    assert cf.is_cloudflare(OK_LIST) is False
    assert cf.is_cloudflare({"title": "x"}) is False
    assert cf.is_cloudflare([]) is False
    assert cf.is_cloudflare(None) is False


def test_is_cloudflare_html():
    assert cf.is_cloudflare_html("<html>Just a moment...</html>") is True
    assert cf.is_cloudflare_html("cf-turnstile placeholder") is True
    assert cf.is_cloudflare_html("<rss><item>ok</item></rss>") is False


def _run(factory, monkeypatch):
    sleeps = []
    notes = []
    monkeypatch.setattr(cf, "send_telegram", lambda text: notes.append(text) or True)

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(cf.asyncio, "sleep", fake_sleep)

    async def main():
        return await cf.with_cloudflare_retry(factory, source="test")

    result = asyncio.run(main())
    return result, sleeps, notes


def test_no_challenge_no_retry(monkeypatch):
    calls = {"n": 0}

    async def factory():
        calls["n"] += 1
        return OK_LIST

    result, sleeps, notes = _run(factory, monkeypatch)
    assert result == OK_LIST
    assert calls["n"] == 1
    assert sleeps == []
    assert notes == []


def test_challenge_clears_on_first_retry(monkeypatch):
    calls = {"n": 0}

    async def factory():
        calls["n"] += 1
        return CF_LIST if calls["n"] == 1 else OK_LIST

    result, sleeps, notes = _run(factory, monkeypatch)
    assert result == OK_LIST
    assert calls["n"] == 2
    assert sleeps == [90]
    assert len(notes) == 1  # encounter notification only


def test_challenge_persists_two_retries_then_moves_on(monkeypatch):
    calls = {"n": 0}

    async def factory():
        calls["n"] += 1
        return CF_LIST

    result, sleeps, notes = _run(factory, monkeypatch)
    assert result == CF_LIST  # challenge returned so caller moves on
    assert calls["n"] == 3  # initial + 2 retries
    assert sleeps == [90, 120]  # within 5 minutes
    assert len(notes) == 2  # encounter + give-up notification
    assert "moving on" in notes[1]