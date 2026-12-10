"""Match module tests: MD weight parsing, reply validation, percent computation."""

import json

import httpx
import pytest

from filtering.match import MatchEvaluator, MatchRulesError, parse_match_rules
from lmstudio import LMStudioClient

from fixtures import MATCH_MD


def make_client(reply: dict | str, status: int = 200) -> LMStudioClient:
    if isinstance(reply, dict):
        content = "```json\n" + json.dumps(reply) + "\n```"
    else:
        content = reply
    transport = httpx.MockTransport(
        lambda req: httpx.Response(status, json={
            "model": "prism-ml/bonsai-27b",
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        })
    )
    http_client = httpx.Client(base_url="http://lm.test", transport=transport, timeout=5)
    return LMStudioClient(model="prism-ml/bonsai-27b", client=http_client)


def test_parse_match_rules(config_dir):
    rules = parse_match_rules(config_dir)
    assert rules.threshold == 69
    assert len(rules.weights) == 5
    assert abs(sum(rules.weights.values()) - 1.0) < 1e-9


def test_missing_match_rules_file(tmp_path):
    with pytest.raises(MatchRulesError):
        parse_match_rules(tmp_path)


def test_no_threshold_raises(tmp_path):
    (tmp_path / "MATCH_FILTER.md").write_text(
        "| Dimension | Weight |\n|---|---|\n| Skills | 100% |\n", encoding="utf-8"
    )
    with pytest.raises(MatchRulesError, match="threshold"):
        parse_match_rules(tmp_path)


def test_evaluate_computes_percent_from_md_weights(config_dir):
    rules = parse_match_rules(config_dir)
    reply = {
        "dimensions": {
            "Required technical skills and core stack": 1.0,   # 40
            "Responsibilities and relevant delivery experience": 1.0,  # 30
            "Seniority, leadership, and scope": 0.0,
            "Domain and product experience": 0.0,
            "Language, location, and work-format constraints": 0.0,
        },
        "blockers": [],
    }
    result = MatchEvaluator(make_client(reply), rules).evaluate({"url": "x"})
    assert result["match_percent"] == 70.0
    assert result["blockers"] == []


def test_evaluate_rejects_unknown_dimension(config_dir):
    rules = parse_match_rules(config_dir)
    reply = {"dimensions": {"Skills": 1.0}, "blockers": []}
    with pytest.raises(ValueError, match="missing"):
        MatchEvaluator(make_client(reply), rules).evaluate({"url": "x"})


def test_evaluate_rejects_ratio_out_of_range(config_dir):
    rules = parse_match_rules(config_dir)
    dims = {k: 1.0 for k in rules.weights}
    dims["Domain and product experience"] = 1.5
    reply = {"dimensions": dims, "blockers": []}
    with pytest.raises(ValueError, match="out of"):
        MatchEvaluator(make_client(reply), rules).evaluate({"url": "x"})


def test_evaluate_rejects_missing_blockers(config_dir):
    rules = parse_match_rules(config_dir)
    reply = {"dimensions": {k: 0.5 for k in rules.weights}}
    with pytest.raises(ValueError, match="blockers"):
        MatchEvaluator(make_client(reply), rules).evaluate({"url": "x"})


def test_evaluate_propagates_model_error(config_dir):
    rules = parse_match_rules(config_dir)
    transport = httpx.MockTransport(lambda req: httpx.Response(500, json={"error": "boom"}))
    http_client = httpx.Client(base_url="http://lm.test", transport=transport, timeout=5)
    client = LMStudioClient(model="prism-ml/bonsai-27b", client=http_client)
    from lmstudio import LMStudioError
    with pytest.raises(LMStudioError):
        MatchEvaluator(client, rules).evaluate({"url": "x"})