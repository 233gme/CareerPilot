"""Opt-in privacy gate (T012 / SC-006 / FR-014).

Enabled with CAREERPILOT_PRIVACY_GATE=1; skipped otherwise, so the default
suite stays green without the gate. The checker itself lives in
scripts/check_privacy.sh (tracked-files scan, no value output).
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
CHECKER = REPO / "scripts" / "check_privacy.sh"

pytestmark = pytest.mark.skipif(
    os.environ.get("CAREERPILOT_PRIVACY_GATE") != "1",
    reason="privacy gate is opt-in (CAREERPILOT_PRIVACY_GATE=1)",
)

FAKE_EMAIL = "privacy-fixture" + "@" + "example.org"
# Fake fixture identifiers are assembled from fragments at runtime so this
# tracked test file never contains a literal the privacy checker would match.
FAKE_PHONE = "+375" + " (29) 123-45-67"
FAKE_TOKEN = "123456789:" + "AAFakeTokenFakeTokenFakeTokenFakeToken123"


def run_checker(*args, cwd=None, script=None):
    return subprocess.run(
        ["bash", str(script or CHECKER), *args],
        cwd=cwd or REPO, capture_output=True, text=True,
    )


def make_fixture_repo(tmp_path: Path) -> Path:
    """Temp git repo with a tracked clean file and a tracked copy of the checker."""
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / "scripts" / "check_privacy.sh").write_text(CHECKER.read_text(encoding="utf-8"))
    (repo / "clean.txt").write_text("nothing personal here\n", encoding="utf-8")
    for cmd in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "fixture" + "@" + "example.org"],
        ["git", "config", "user.name", "Fixture"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "init"],
    ):
        subprocess.run(cmd, cwd=repo, check=True, capture_output=True)
    return repo


def test_negative_fixture_detected(tmp_path):
    """Fake identifiers in an explicit file list are detected; values not printed."""
    fake = tmp_path / "leak.txt"
    fake.write_text(
        f"contact {FAKE_EMAIL} tel {FAKE_PHONE} tok {FAKE_TOKEN}\n", encoding="utf-8"
    )
    r = run_checker(str(fake))
    assert r.returncode == 1
    assert "cat=email" in r.stdout and "cat=phone" in r.stdout and "cat=token" in r.stdout
    assert FAKE_EMAIL not in r.stdout
    assert FAKE_PHONE not in r.stdout
    assert FAKE_TOKEN not in r.stdout


def test_scope_is_tracked_files_only(tmp_path):
    """Untracked files with fake identifiers are NOT scanned (scope = git ls-files)."""
    repo = make_fixture_repo(tmp_path)
    (repo / "untracked.txt").write_text(f"x {FAKE_EMAIL}\n", encoding="utf-8")
    r = run_checker(cwd=repo, script=repo / "scripts" / "check_privacy.sh")
    assert r.returncode == 0, r.stdout
    assert FAKE_EMAIL not in r.stdout


def test_no_self_match(tmp_path):
    """The tracked checker (contains its own literals) does not match itself."""
    repo = make_fixture_repo(tmp_path)
    r = run_checker(cwd=repo, script=repo / "scripts" / "check_privacy.sh")
    assert r.returncode == 0, r.stdout
    assert "cat=name matches=0" in r.stdout


def test_real_repo_clean():
    """The actual tracked tree is clean."""
    r = run_checker()
    assert r.returncode == 0, r.stdout