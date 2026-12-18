"""This repository is PUBLIC, so no spreadsheet of people may be tracked in it (2026-12-18).

Seven files sat in the tree for months: Colt-era event leads (CIO & CISO Xseries Germany, the
EDS stakeholder lists v2-v4), an AE recipient list (csv + xlsx) and the LinkedIn verifier's output
(verified.xlsx). Names, titles, companies, emails and profile URLs. They were removed from the tree
and stay on the operator's disk; .gitignore ignores every spreadsheet.

The rule is about the FORMAT, not a list of names: a list of seven names is the version of this
test that passes while the eighth file is committed. A spreadsheet the product genuinely needs must
be argued into ALLOWED here, in review, with the reason beside it.
"""
import os
import subprocess

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPREADSHEET = (".xlsx", ".xls", ".xlsm", ".csv", ".ods")
ALLOWED = {}            # path -> why it is safe to publish. Empty on purpose.


def _tracked():
    try:
        r = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, timeout=60)
    except OSError as exc:                       # class 2: no git -> skip, never crash
        pytest.skip("git is not runnable here: %s" % exc)
    if r.returncode != 0:
        pytest.skip("not a git checkout (%s)" % r.stderr.decode("utf-8", "replace")[:120])
    # -z, because tracked paths here contain spaces and `.split()` shreds them.
    return [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]


def test_no_spreadsheet_is_tracked():
    tracked = _tracked()
    assert tracked, "git ls-files returned nothing - the check would be blind"
    bad = [p for p in tracked if p.lower().endswith(SPREADSHEET) and p not in ALLOWED]
    assert not bad, ("spreadsheets are tracked in a PUBLIC repo (people's data must not be): %s"
                     % bad)


# The same people in non-spreadsheet formats, found by sweeping the tree for addresses and profile
# URLs on the same day. Named, because a format rule cannot see them.
NAMED = ("verifier.log", "verifier_checkpoint.json", "MEDDPICC STEP UP/DropletDocker/recipients.json")


# Whole folders from the Colt years. Its code, templates and env example carry Colt AE addresses.
FOLDERS = ("MEDDPICC STEP UP/",)


def test_the_named_people_files_are_not_tracked():
    tracked = set(_tracked())
    assert not tracked & set(NAMED), sorted(tracked & set(NAMED))


def test_the_colt_era_folders_are_not_tracked():
    bad = [p for p in _tracked() if p.startswith(FOLDERS)]
    assert not bad, bad[:5]


def test_gitignore_keeps_them_out():
    with open(os.path.join(ROOT, ".gitignore"), "rb") as fh:
        lines = {ln.strip() for ln in fh.read().decode("utf-8").splitlines()}
    for ext in ("*.xlsx", "*.xls", "*.csv"):
        assert ext in lines, "%s is not ignored" % ext
