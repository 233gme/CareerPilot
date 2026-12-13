"""D6 fix tests: structured budget parsing for the filtering contract."""

from upwork_mcp.tools.jobs import parse_budget


def test_hourly_range():
    result = parse_budget("Hourly: $10-$40")
    assert result == {"budget_type": "hourly", "hourly_range": {"min": 10.0, "max": 40.0}}


def test_hourly_single():
    result = parse_budget("Hourly: $30")
    assert result["budget_type"] == "hourly"
    assert result["hourly_range"] == {"min": 30.0, "max": 30.0}


def test_hourly_range_reversed_order():
    result = parse_budget("$40-$10 hourly")
    assert result["hourly_range"] == {"min": 10.0, "max": 40.0}


def test_fixed_with_amount():
    result = parse_budget("Fixed: $500")
    assert result == {"budget_type": "fixed", "fixed_amount": 500.0}


def test_fixed_without_amount():
    result = parse_budget("Fixed-price")
    assert result == {"budget_type": "fixed", "fixed_amount": None}


def test_empty_and_unrecognised():
    assert parse_budget("") == {}
    assert parse_budget("Negotiable") == {}
    assert parse_budget(None) == {}


def test_thousands_separator():
    result = parse_budget("Fixed: $1,500")
    assert result["fixed_amount"] == 1500.0