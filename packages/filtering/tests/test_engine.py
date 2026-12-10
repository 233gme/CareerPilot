"""Engine tests: pipeline order, statuses, no-match-after-hard-fail, rules errors."""

from filtering.engine import filter_job
from filtering.models import DecisionStatus

from fixtures import FULL_MATCH, MATCH_69, MATCH_70, MockMatchClient, linkedin_job, upwork_job


class ExplodingClient(MockMatchClient):
    """Fails the test if the engine calls Match after a hard-filter failure."""

    def chat_json(self, prompt, system=None):
        self.calls += 1
        raise AssertionError("Match must NOT be computed when hard filters fail")

    def is_available(self) -> bool:
        return True


def test_pass(config_dir):
    client = MockMatchClient(dimensions=FULL_MATCH)
    d = filter_job(upwork_job(), "upwork", match_client=client, config_dir=config_dir)
    assert d.status == DecisionStatus.PASS
    assert d.match.match_percent == 100.0
    assert client.calls == 1


def test_match_boundary_69_skip_70_pass(config_dir):
    skip = filter_job(upwork_job(), "upwork",
                      match_client=MockMatchClient(dimensions=MATCH_69), config_dir=config_dir)
    assert skip.status == DecisionStatus.SKIP
    assert skip.match.match_percent == 69.0
    assert "69.0%" in skip.reasons[0]

    pas = filter_job(upwork_job(), "upwork",
                     match_client=MockMatchClient(dimensions=MATCH_70), config_dir=config_dir)
    assert pas.status == DecisionStatus.PASS
    assert pas.match.match_percent == 70.0


def test_blocker_overrides_high_match(config_dir):
    d = filter_job(
        upwork_job(), "upwork",
        match_client=MockMatchClient(dimensions=FULL_MATCH, blockers=["mandatory license not documented"]),
        config_dir=config_dir,
    )
    assert d.status == DecisionStatus.SKIP
    assert d.stage == "match"
    assert "critical blocker" in d.reasons[0]


def test_hard_fail_skips_without_match(config_dir):
    client = ExplodingClient()
    d = filter_job(upwork_job(proposals=25), "upwork", match_client=client, config_dir=config_dir)
    assert d.status == DecisionStatus.SKIP
    assert d.stage == "hard"
    assert client.calls == 0  # Match never computed


def test_hard_unknown_is_pending_without_match(config_dir):
    client = ExplodingClient()
    job = upwork_job()
    del job["client"]["payment_verified"]  # missing data → Unknown
    d = filter_job(job, "upwork", match_client=client, config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "hard"
    assert "payment_verified" in d.reasons[0]
    assert client.calls == 0


def test_match_unavailable_is_pending(config_dir):
    d = filter_job(upwork_job(), "upwork",
                   match_client=MockMatchClient(available=False), config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "match"
    assert "Match unknown" in d.reasons[0]


def test_match_invalid_reply_is_pending(config_dir):
    from lmstudio import LMStudioError

    d = filter_job(upwork_job(), "upwork",
                   match_client=MockMatchClient(raises=LMStudioError("empty content")),
                   config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "match"


def test_missing_rules_file_is_pending(tmp_path):
    d = filter_job(upwork_job(), "upwork", match_client=MockMatchClient(), config_dir=tmp_path)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "rules"
    assert "rules error" in d.reasons[0]


def test_corrupt_rules_file_is_pending(config_dir):
    (config_dir / "Filters" / "UPWORK.md").write_text("| # | Criterion | Pass | Skip |\n", encoding="utf-8")
    from filtering.parser import base
    base.clear_cache()
    d = filter_job(upwork_job(), "upwork", match_client=MockMatchClient(), config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "rules"


def test_unknown_source_is_pending(config_dir):
    d = filter_job(upwork_job(), "rabota", match_client=MockMatchClient(), config_dir=config_dir)
    assert d.status == DecisionStatus.PENDING
    assert d.stage == "rules"


def test_linkedin_pass(config_dir):
    client = MockMatchClient(dimensions=FULL_MATCH)
    d = filter_job(linkedin_job(), "linkedin", match_client=client, config_dir=config_dir)
    assert d.status == DecisionStatus.PASS


def test_reasons_preserved(config_dir):
    d = filter_job(upwork_job(proposals=30, client={"payment_verified": False,
                                                   "hire_history": 0, "location": "DE"}),
                   "upwork", match_client=ExplodingClient(), config_dir=config_dir)
    assert d.status == DecisionStatus.SKIP
    assert len(d.reasons) == 3  # every failed criterion has a reason
    assert all(d.reasons)