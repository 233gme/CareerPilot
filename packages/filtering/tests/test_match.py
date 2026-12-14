"""Match module tests: MD weight/threshold parsing only (no model server)."""

import pytest

from filtering.match import MatchRulesError, parse_match_rules

from fixtures import MATCH_MD


def test_parse_match_rules(config_dir):
    rules = parse_match_rules(config_dir)
    assert rules.threshold == 69
    assert len(rules.weights) == 5
    assert abs(sum(rules.weights.values()) - 1.0) < 1e-9
    assert rules.md_text == MATCH_MD


def test_missing_match_rules_file(tmp_path):
    with pytest.raises(MatchRulesError):
        parse_match_rules(tmp_path)


def test_no_threshold_raises(tmp_path):
    (tmp_path / "MATCH_FILTER.md").write_text(
        "| Dimension | Weight |\n|---|---|\n| Skills | 100% |\n", encoding="utf-8"
    )
    with pytest.raises(MatchRulesError, match="threshold"):
        parse_match_rules(tmp_path)


def test_no_weights_raises(tmp_path):
    (tmp_path / "MATCH_FILTER.md").write_text(
        "Match > 69%\nno table here\n", encoding="utf-8"
    )
    with pytest.raises(MatchRulesError, match="weight table"):
        parse_match_rules(tmp_path)