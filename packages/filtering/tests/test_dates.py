"""D2a fix tests: ISO 8601 support in parse_relative_days + relative forms."""

from datetime import datetime, timedelta, timezone

from filtering.hard.base import parse_relative_days


def test_relative_forms_unchanged():
    assert parse_relative_days("2 hours ago") == 2 / 24
    assert parse_relative_days("3 days ago") == 3.0
    assert parse_relative_days("1 week ago") == 7.0
    assert parse_relative_days("just posted") == 0.0
    assert parse_relative_days(None) is None
    assert parse_relative_days("sometime") is None


def test_russian_relative_forms():
    # LinkedIn guest pages may render in RU locale
    assert parse_relative_days("5 дней назад") == 5.0
    assert parse_relative_days("1 день назад") == 1.0
    assert parse_relative_days("2 дня назад") == 2.0
    assert parse_relative_days("2 часа назад") == 2 / 24
    assert parse_relative_days("2 недель назад") == 14.0
    assert parse_relative_days("вчера") == 1.0
    assert parse_relative_days("только что") == 0.0


def test_iso_date_only():
    three_days_ago = (datetime.now(timezone.utc) - timedelta(days=3)).strftime("%Y-%m-%d")
    result = parse_relative_days(three_days_ago)
    assert result is not None
    # date-only parses as midnight UTC → age = 3 days + fraction of today
    assert 3.0 <= result < 4.0


def test_iso_timestamp_z():
    ts = (datetime.now(timezone.utc) - timedelta(hours=12)).strftime("%Y-%m-%dT%H:%M:%SZ")
    result = parse_relative_days(ts)
    assert result is not None
    assert 0.4 <= result <= 0.6


def test_iso_timestamp_with_offset():
    now = datetime.now(timezone.utc)
    ts = (now - timedelta(days=1)).isoformat()  # includes +00:00 offset
    result = parse_relative_days(ts)
    assert result is not None
    assert 0.9 <= result <= 1.1


def test_iso_future_date_is_zero_not_negative():
    future = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")
    assert parse_relative_days(future) == 0.0


def test_iso_invalid_returns_none():
    assert parse_relative_days("2026-13-45") is None
    assert parse_relative_days("not-a-date") is None


def test_real_remoteok_iso_sample():
    # Exact format observed in E2E run B: '2026-12-11T00:20:21+00:00'
    result = parse_relative_days("2026-12-11T00:20:21+00:00")
    # Whatever today is, the value must be a non-negative float, not None
    assert result is not None
    assert result >= 0.0