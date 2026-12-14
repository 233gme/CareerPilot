"""Engine tests: pipeline order, statuses, agent-scored Match, rules errors."""

from filtering.engine import filter_job
from filtering.models import DecisionStatus

from fixtures import linkedin_job, scores_for, upwork_job


def test_pass_with_agent_score(config_dir):
    job = upwork_job()
    d = filter_job(job, "upwork", scores=scores_for(job, 100.0), config_dir=config_dir)
    assert d.status == DecisionStatus.PASS
    assert d.match.match_percent == 100.0


def test_match_boundary_69_skip_70_pass(config_dir):
    job = upwork_job()
    skip = filter_job(job, "upwork", scores=scores_for(job, 69.0), config_dir=config_dir)
    assert skip.status == DecisionStatus.SKIP
    assert skip.match.match_percent == 69.0
    assert "69.0%" in skip.reasons[0]

    pas = filter_job(job, "upwork", scores=scores_for(job, 70.0), config_dir=config_dir)
    assert pas.status == DecisionStatus.PASS
    assert pas.match.match_percent == 70.0


def test_blocker_overrides_high_match(config_dir):
    job = upwork_job()
    d = filter_job(
        job, "upwork",
        scores=scores_for(job, 100.0, blockers=["mandatory license not documented"]),
        config_dir=config_dir,
    )
    assert d.status == DecisionStatus.SKIP
    assert d.stage == "match"
    assert "critical blocker" in d.reasons[0]


def test_hard_fail_skips_regardless_of_score(config_dir):
    job = upwork_job(proposals=25)
    d = filter_job(job, "upwork", scores=scores_for(job, 100.0), config_dir=config_dir)
    assert d.status == DecisionStatus.SKIP
    assert d.stage == "hard"


def test_hard_unknown_is_pending_without_match(config_dir):
    job = upwork_job()
    del job["client"]["payment_verified"]  # missing data → Unknown
    d = filter_job(job, "upwork", scores=scores_for(job, 100.0), config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "hard"
    assert "payment_verified" in d.reasons[0]


def test_missing_score_is_pending(config_dir):
    d = filter_job(upwork_job(), "upwork", config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "match"
    assert "awaiting agent score" in d.reasons[0]


def test_invalid_score_entry_is_pending(config_dir):
    job = upwork_job()
    d = filter_job(job, "upwork", scores={job["url"]: {"match_percent": "high"}},
                   config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "match"
    assert "invalid score entry" in d.reasons[0]


def test_missing_rules_file_is_pending(tmp_path):
    d = filter_job(upwork_job(), "upwork", config_dir=tmp_path)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "rules"
    assert "rules error" in d.reasons[0]


def test_corrupt_rules_file_is_pending(config_dir):
    (config_dir / "Filters" / "UPWORK.md").write_text("| # | Criterion | Pass | Skip |\n", encoding="utf-8")
    from filtering.parser import base
    base.clear_cache()
    d = filter_job(upwork_job(), "upwork", config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "rules"


def test_unknown_source_is_pending(config_dir):
    d = filter_job(upwork_job(), "rabota", config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "rules"


def test_linkedin_pass(config_dir):
    job = linkedin_job()
    d = filter_job(job, "linkedin", scores=scores_for(job, 85.0), config_dir=config_dir)
    assert d.status == DecisionStatus.PASS


def test_reasons_preserved(config_dir):
    d = filter_job(
        upwork_job(proposals=30, client={"payment_verified": False,
                                         "hire_history": 0, "location": "DE"}),
        "upwork", scores=scores_for(upwork_job(), 100.0), config_dir=config_dir,
    )
    assert d.status == DecisionStatus.SKIP
    assert len(d.reasons) == 3  # every failed criterion has a reason
    assert all(d.reasons)