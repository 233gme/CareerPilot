"""D6 fix tests: structured budget parsing for the filtering contract.

Also covers D5 parse helpers (client spendings, proposals tier).
T046: перенесено из packages/upwork-mcp/tests/test_budget.py; импорты адаптированы
к adapter_upwork.tools.jobs (D5/D6 покрытие сохранено).
"""

from adapter_upwork.tools.jobs import parse_budget, parse_proposals_tier, parse_spendings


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


# --- D5 helpers ---

def test_parse_spendings():
    assert parse_spendings("$9K+ spent") is True
    assert parse_spendings("$1.5M spent") is True
    assert parse_spendings("$0 spent") is False
    assert parse_spendings("$0") is False
    assert parse_spendings("") is None
    assert parse_spendings("no data") is None


def test_parse_proposals_tier():
    assert parse_proposals_tier("10 to 15") == {"min": 10, "max": 15}
    assert parse_proposals_tier("More than 20") == {"more_than": 20}
    assert parse_proposals_tier("20+") == {"more_than": 20}
    assert parse_proposals_tier("0 to 5") == {"min": 0, "max": 5}
    assert parse_proposals_tier("") is None
    assert parse_proposals_tier("unknown") is None