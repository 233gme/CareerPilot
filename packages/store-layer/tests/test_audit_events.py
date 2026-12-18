"""T010: аудиторные события карантина (FR-013/SC-009): одна запись на run,
dedup (run_dir, url), reasons[] additive merge, без дублей при retry/crash.
Изолированный CAREERPILOT_CONFIG_DIR."""
import pytest

from store_layer.api import append_audit_event, audit_record_complete, audit_record_for


@pytest.fixture()
def cfg(tmp_path, monkeypatch):
    d = tmp_path / "config"
    d.mkdir()
    monkeypatch.setenv("CAREERPILOT_CONFIG_DIR", str(d))
    return d


def test_one_record_multiple_urls(cfg):
    append_audit_event("run1", [
        {"url": "https://x/a", "reasons": ["hard-skip: salary"]},
        {"url": "https://x/b", "reasons": ["hard-skip: remote"]},
    ])
    rec = audit_record_for("run1")
    assert rec is not None
    assert rec["type"] == "audit_quarantine_delete"
    assert [e["url"] for e in rec["entries"]] == ["https://x/a", "https://x/b"]
    assert rec["entries"][0]["reasons"] == ["hard-skip: salary"]


def test_multiple_reasons_per_url(cfg):
    append_audit_event("run1", [{"url": "https://x/a", "reasons": ["r1"]}])
    append_audit_event("run1", [{"url": "https://x/a", "reasons": ["r2"]}])
    rec = audit_record_for("run1")
    assert len(rec["entries"]) == 1
    assert rec["entries"][0]["reasons"] == ["r1", "r2"]  # additive, существующая не перезаписана


def test_duplicate_reason_not_added(cfg):
    append_audit_event("run1", [{"url": "https://x/a", "reasons": ["r1", "r2"]}])
    append_audit_event("run1", [{"url": "https://x/a", "reasons": ["r1"]}])
    rec = audit_record_for("run1")
    assert rec["entries"][0]["reasons"] == ["r1", "r2"]


def test_repeat_same_set_noop_single_record(cfg):
    payload = [{"url": "https://x/a", "reasons": ["r1"]}]
    append_audit_event("run1", payload)
    append_audit_event("run1", payload)  # retry/crash повтор
    rec = audit_record_for("run1")
    assert len(rec["entries"]) == 1
    assert rec["entries"][0]["reasons"] == ["r1"]


def test_new_urls_merge_into_same_record(cfg):
    append_audit_event("run1", [{"url": "https://x/a", "reasons": ["r1"]}])
    append_audit_event("run1", [{"url": "https://x/c", "reasons": ["r3"]}])
    rec = audit_record_for("run1")
    assert len(rec["entries"]) == 2  # одна запись на run, merge в ту же
    assert {e["url"] for e in rec["entries"]} == {"https://x/a", "https://x/c"}


def test_separate_records_per_run(cfg):
    append_audit_event("run1", [{"url": "https://x/a", "reasons": ["r1"]}])
    append_audit_event("run2", [{"url": "https://x/b", "reasons": ["r2"]}])
    assert audit_record_for("run1")["entries"][0]["url"] == "https://x/a"
    assert audit_record_for("run2")["entries"][0]["url"] == "https://x/b"


def test_completeness_gate(cfg):
    append_audit_event("run1", [{"url": "https://x/a", "reasons": ["r1"]}])
    assert audit_record_complete("run1", ["https://x/a"]) is True
    assert audit_record_complete("run1", ["https://x/a", "https://x/b"]) is False
    assert audit_record_complete("run_missing", ["https://x/a"]) is False