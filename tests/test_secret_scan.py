"""test_secret_scan.py - the gitleaks allowlist must never be able to hide a real credential.

THE INCIDENT, 2026-10-15. `quality-and-secrets` is the check the branch ruleset requires. The
first time it ever actually blocked a merge (PR #19), it reported five findings - and the oldest,
`tests/test_llm_guard.py`, has been in the tree since **2026-08-22**. So the secret scanner had
been RED for nearly two months and nobody saw it, because the rule it belongs to was bypassed on
every single push. CLAUDE.md already says it: an alert nobody gets is not an alert.

All five findings are code ABOUT secrets - the delimiters a key detector matches on, synthetic key
fixtures, and a list of tokens an LLM guard must redact. Allowlisting those three files is correct
and it is also a new hole: gitleaks will now ignore anything in them, including a real key pasted
there by accident.

THIS FILE IS THAT HOLE'S GUARD. It is the reason the allowlist is defensible rather than a rubber
stamp, and it fails the build if:

  * an allowlisted file contains a private key that ACTUALLY PARSES (ssh-keygen -y is the judge,
    not a regex and not an opinion);
  * an allowlisted file contains a token that matches a real credential format outside the
    documented synthetic set;
  * an allowlist entry points at a file that no longer exists, because a stale entry silently
    widens over time as paths are reused;
  * the allowlist grows without this test being updated.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(ROOT, ".gitleaks.toml")

# The gitleaks default rules that actually fired on PR #19, transcribed from its own output.
PRIVATE_KEY = re.compile(r"-----BEGIN[ A-Z]*PRIVATE KEY[A-Z ]*-----")
GITHUB_PAT = re.compile(r"gh[pousr]_[0-9a-zA-Z]{36}")

# The ONLY token-shaped strings allowed in the allowlisted files, PINNED BY DIGEST rather than
# written out. Each is there because a test needs the LLM guard to redact it; anything else is a
# finding, even inside an allowlisted path.
#
# WHY A DIGEST. The first version listed the token literally - and gitleaks flagged THIS FILE, the
# one whose entire job is to police secret-shaped text. The options were to allowlist the guard
# itself (who then guards the guard?) or to stop carrying the literal. A digest is the honest third
# answer: it pins the expected value exactly, it is not obfuscation-to-dodge-the-scanner (nothing
# here is a secret being hidden), and it means this file can stay UNDER the scanner like every
# other file in the repo. The allowlist stays at three entries, which is the point of capping it.
#
#   ghp_ + 36 chars, the one used in tests/test_llm_guard.py:
SYNTHETIC_SHA256 = {
    "fc25e1a8a3075e9f2e1a457f7b25351671610c2115c3b4d5633458a55e478823",
}


_B64_LINE = re.compile(r'^[\s"\'(),]*[A-Za-z0-9+/=]*(\\n)?[\s"\'(),]*$')


def key_blocks(src):
    """Every PEM block in `src`, as file content, found LINE BY LINE.

    REWRITTEN 2026-10-15 after the first version let the mutation through, and the old reasoning is
    kept because it is the whole lesson. It used one regex:

        -----BEGIN[ A-Z]*PRIVATE KEY[A-Z ]*-----.*?-----END[ A-Z]*PRIVATE KEY[A-Z ]*-----

    with re.S. In ci_key.py the first BEGIN is a DELIMITER CONSTANT on line 53, so even the
    non-greedy match ran from there to the END of a real key appended 25 KB later and returned ONE
    block of 25,228 characters - python source with a key buried in it. ssh-keygen refused that
    soup, the assertion `returncode != 0` passed, and the guard reported health while the exact
    thing it exists to catch sat in the file. Defect class 13: the negative passed because of
    something other than the property under test.

    A key is a BEGIN line, then base64 (possibly wrapped in python quoting), then an END line. So
    the body is required to be base64-ish all the way through, and a block that is not stops being
    a block instead of swallowing the rest of the file.
    """
    out, cur = [], None
    for line in src.splitlines():
        # ONE-LINE FORM FIRST. A key copied out of JSON arrives as a single escaped string: the
        # BEGIN armour, then an escaped newline, then the base64, then the END armour, all on one
        # physical line. That is exactly how a Google service-account file stores one, and
        # therefore the likeliest accident of all. A line-by-line scanner that only pairs a BEGIN
        # line with a later END line never sees it; that gap let the second mutation through on the
        # first attempt. (The two armour strings are DELIBERATELY not spelled out here: this file
        # is the one place in the repo that must stay under the scanner, and a complete BEGIN/END
        # pair in a comment is a gitleaks finding no matter how harmless the surrounding prose.
        # test_this_file_is_not_itself_a_finding below is what holds that line.)
        if (re.search(r"-----BEGIN[ A-Z]*PRIVATE KEY[A-Z ]*-----", line)
                and re.search(r"-----END[ A-Z]*PRIVATE KEY[A-Z ]*-----", line)):
            label = re.search(r"-----BEGIN ([A-Z ]*PRIVATE KEY)-----", line).group(1)
            inner = re.split(r"-----BEGIN[ A-Z]*PRIVATE KEY[A-Z ]*-----", line, 1)[1]
            inner = re.split(r"-----END[ A-Z]*PRIVATE KEY[A-Z ]*-----", inner, 1)[0]
            body = re.sub(r'[\s"\'(),]|\\n', "", inner)
            if body:
                out.append((label, body))
            continue
        if cur is None:
            m = re.search(r"-----BEGIN ([A-Z ]*PRIVATE KEY)-----", line)
            if m:
                cur, label = [], m.group(1)
            continue
        if re.search(r"-----END[ A-Z]*PRIVATE KEY[A-Z ]*-----", line):
            out.append((label, "".join(cur)))
            cur = None
            continue
        if not _B64_LINE.match(line):        # prose, code, anything: this was never a key block
            cur = None
            continue
        cur.append(re.sub(r'[\s"\'(),]|\\n', "", line))
    # KEEP THE ARMOUR THE KEY ARRIVED IN. Re-wrapping every body as OPENSSH looked tidy and was
    # wrong: an RSA PEM body inside OPENSSH armour is refused by ssh-keygen for the WRONG reason,
    # so a real RSA key pasted into an allowlisted file read as "safely unparseable". The label is
    # part of the evidence, not decoration.
    return ["-----BEGIN %s-----\n%s\n-----END %s-----\n"
            % (label, "\n".join(body[i:i + 64] for i in range(0, len(body), 64)), label)
            for label, body in out if body]


def allowlisted_paths():
    """The paths the gitleaks config exempts, read FROM the config (defect class 35: derive N from
    something authoritative; a hand-copied list here would drift from the file that matters)."""
    src = open(CONFIG, encoding="utf-8").read()
    block = src.split("paths = [", 1)[1].split("]", 1)[0]
    out = []
    for m in re.finditer(r"'''(.+?)'''", block):
        pat = m.group(1)
        if pat.startswith("^") and pat.endswith("$"):          # a concrete file, not a wildcard
            out.append(pat[1:-1].replace("\\.", "."))
    return out


def test_the_config_really_exempts_the_three_files():
    """PROVE THE FIXTURE (defect class 12). If the parser returned nothing, every check below
    would pass while measuring an empty list."""
    got = allowlisted_paths()
    assert set(got) == {"ci_key.py", "tests/test_ci_key.py", "tests/test_llm_guard.py"}, (
        "the allowlist changed and this guard was not updated with it: %s" % got)


@pytest.mark.parametrize("rel", ["ci_key.py", "tests/test_ci_key.py", "tests/test_llm_guard.py"])
def test_every_allowlisted_file_still_exists(rel):
    """A stale entry is worse than no entry: the path gets reused one day and arrives pre-exempted."""
    assert os.path.exists(os.path.join(ROOT, rel)), (
        "%s is allowlisted in .gitleaks.toml but does not exist" % rel)


@pytest.mark.skipif(not shutil.which("ssh-keygen"), reason="ssh-keygen not on PATH")
@pytest.mark.parametrize("rel", ["ci_key.py", "tests/test_ci_key.py", "tests/test_llm_guard.py"])
def test_no_allowlisted_file_contains_a_key_that_parses(rel, tmp_path):
    """THE WHOLE POINT. A regex cannot tell a synthetic fixture from a real key; OpenSSH can.

    Every PEM block in an exempted file is extracted and handed to `ssh-keygen -y`. If one of them
    is a usable private key, this fails - which is the protection gitleaks can no longer give once
    the path is allowlisted.
    """
    for i, body in enumerate(key_blocks(open(os.path.join(ROOT, rel), encoding="utf-8").read())):
        p = tmp_path / ("block%d" % i)
        p.write_bytes(body.encode("utf-8"))      # BINARY: write_text translates on Windows
        os.chmod(str(p), 0o600)
        r = subprocess.run(["ssh-keygen", "-y", "-f", str(p), "-P", ""],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        assert r.returncode != 0, (
            "%s contains a PEM block that OpenSSH ACCEPTS as a private key. gitleaks is "
            "allowlisted on this path, so nothing else would have caught it." % rel)


@pytest.mark.parametrize("rel", ["ci_key.py", "tests/test_ci_key.py", "tests/test_llm_guard.py"])
def test_no_allowlisted_file_carries_an_undocumented_token(rel):
    """A token inside an exempted file must be one this suite deliberately put there."""
    import hashlib
    src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
    found = set(GITHUB_PAT.findall(src))
    unknown = {t for t in found
               if hashlib.sha256(t.encode()).hexdigest() not in SYNTHETIC_SHA256}
    # The REDACTED form is printed, never the token: a failing test that prints the credential it
    # found has leaked it into the CI log, which is public on this repository.
    assert not unknown, (
        "%s contains %d token(s) not in the documented synthetic set, and gitleaks is allowlisted "
        "here. First 8 chars: %s"
        % (rel, len(unknown), sorted(t[:8] + "..." for t in unknown)))


#: gitleaks' own default rules, transcribed from its rule definitions. The private-key rule spans
#: from BEGIN to the next `KEY-----`, which is why a complete pair inside a COMMENT is a finding.
_GITLEAKS_PRIVATE_KEY = re.compile(
    r"(?i)-----BEGIN[ A-Z0-9_-]{0,100}PRIVATE KEY( BLOCK)?-----[\s\S-]*?KEY( BLOCK)?-----")
_GITLEAKS_GITHUB_PAT = re.compile(r"gh[pousr]_[0-9a-zA-Z]{36}")


def test_this_file_is_not_itself_a_finding():
    """THE GUARD MUST STAY UNDER THE SCANNER, or the question "who guards the guard" has no answer.

    Twice now this file has been the thing gitleaks flagged. First the synthetic token was written
    out literally (line 43, RuleID github-pat) - fixed by pinning it as SYNTHETIC_SHA256. Then a
    comment explaining the one-line JSON key form spelled out a complete BEGIN/END armour pair
    (line 82, RuleID private-key), which gitleaks' rule matches across everything between them.

    Both times the tempting fix was to add this path to the allowlist, and both times that would
    have been the wrong answer: an allowlisted guard is a guard nobody checks. So the rule is that
    THIS file carries no credential-shaped literal, and this test is what enforces it - against
    gitleaks' own regexes, not a paraphrase of them, so it fails here rather than in CI.
    """
    rel = os.path.relpath(os.path.abspath(__file__), ROOT).replace("\\", "/")
    assert rel not in allowlisted_paths(), (
        "%s has been added to the gitleaks allowlist. It is the guard FOR that allowlist; "
        "exempting it means nothing checks it." % rel)
    src = open(os.path.abspath(__file__), encoding="utf-8").read()
    for name, rx in (("private-key", _GITLEAKS_PRIVATE_KEY), ("github-pat", _GITLEAKS_GITHUB_PAT)):
        m = rx.search(src)
        assert m is None, (
            "this file would trip gitleaks' %s rule at line %d, and it is NOT allowlisted, so the "
            "gate will fail. Describe the shape in prose instead of writing the literal."
            % (name, src[:m.start()].count("\n") + 1))


def test_the_allowlist_is_small_enough_to_read():
    """Scope creep is how an allowlist becomes a disabled scanner. Three files is reviewable; a
    growing list is not, and the next entry should have to argue for itself."""
    paths = allowlisted_paths()
    assert len(paths) <= 4, (
        "the gitleaks allowlist has grown to %d concrete files. Each one is a place a real "
        "credential could hide: %s" % (len(paths), paths))


def test_the_service_account_keys_are_not_in_the_repository():
    """These exist in the operator's working directory and hold REAL Google private keys. They are
    gitignored and have never been committed - verified 2026-10-15 - and on a PUBLIC repository
    that distinction is the whole ballgame. Asserted here so a future `git add -f` is caught by
    the suite rather than by somebody reading the repo."""
    # -z, NOT .split(): this repository has tracked paths containing spaces, and splitting on
    # whitespace shreds them into fragments that no longer match the pattern below. Found while
    # sweeping the tree with these same rules - the sweep crashed on `26.04.08_CIO ...`.
    r = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, timeout=60)
    if r.returncode != 0:
        pytest.skip("git not available here")
    tracked = {p for p in r.stdout.decode("utf-8", "replace").split("\0") if p}
    leaked = [f for f in tracked
              if f.endswith("_sa.json") or re.match(r"colt-bots-[0-9a-f]+\.json$", f)]
    assert not leaked, "a service-account key is TRACKED in a public repository: %s" % leaked


# gitleaks 8.24.3, rule `generic-api-key`, as it stands in its default config. PR #41 (30 Dec 2026) was red for a test
# value beside a variable named ..._API_KEY, and the laptop had said green: this rule was not looked at here.
GENERIC = re.compile(r"""(?i)[\w.-]{0,50}?(?:access|auth|api|credential|creds|key|passw(?:or)?d|secret|token)(?:[ \t\w.-]{0,20})[\s'"]{0,3}"""
                     r"""(?:=|>|:{1,3}=|\|\||:|=>|\?=|,)[\x60'"\s=]{0,5}([\w.=-]{10,150}|[a-z0-9][a-z0-9+/]{11,}={0,3})(?:[\x60'"\s;]|\\[nr]|$)""")


# Values the real scanner has let through for weeks (its own word lists do that): invented tokens of tests, a word in Italian.
PASSED = {"34511351b032", "557e105e0b4e", "705643b3dd26", "859a8a288ae5", "aff9a41e4f1c", "e770de6260bf"}


def generic_hits(text):
    """What that rule would report: a value of 10 letters or more, a digit in it, entropy from 3.5."""
    import math
    out = []
    for m in GENERIC.finditer(text):
        v = m.group(1)
        if re.search(r"\d", v) and -sum(v.count(c) / len(v) * math.log2(v.count(c) / len(v)) for c in set(v)) >= 3.5:
            if hashlib.sha256(v.encode()).hexdigest()[:12] not in PASSED:
                out.append((text[:m.start()].count("\n") + 1, v[:4] + "..."))
    return out


def test_no_tracked_file_trips_the_generic_rule():
    probe = "monkeypatch.setenv(\"SHODAN_API_" + "KEY\", \"q1-" + "placeholder\")"
    assert generic_hits(probe), "the copy of the rule sees what stopped PR #41"
    out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, timeout=60).stdout.decode("utf-8", "replace").split("\0")
    if not any(out):
        pytest.skip("no git here: the scanner itself runs on GitHub")
    skip, bad = {os.path.normpath(p) for p in allowlisted_paths()}, []
    for f in out:
        p = os.path.join(ROOT, f)
        if not f or os.path.normpath(f) in skip or f.endswith(("README.md", ".env.example", ".svg", ".png", ".docx", ".pptx", "package-lock.json")) or not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as fh:
            bad += ["%s:%d %s" % (f, n, v) for n, v in generic_hits(fh.read())]
    assert not bad, "\n".join(bad[:20])


def test_NO_tracked_file_trips_the_scanner_unless_it_is_allowlisted():
    """THE GAP THAT LET RUN #8 FAIL, 2026-10-16.

    `test_this_file_is_not_itself_a_finding` carries gitleaks' real regexes and has done since the
    allowlist was written - but it only ever read ONE file, its own. So when a BEGIN/END armour
    pair was written into `tests/test_gate_diagnostics.py`, nothing on the operator's machine
    looked at it: `ship.py --test` does not run gitleaks (the binary is a CI step), the unit suite
    was green, and the first thing to notice was `quality-and-secrets` in CI, which fails the gate
    and skips the build, the scan, staging and production behind it.

    A rule that is enforced on one file is not a rule, it is an exception. This sweeps every
    TRACKED file with the same two regexes, skipping only what `.gitleaks.toml` genuinely exempts
    (derived from the config, never retyped - class 32). It needs no gitleaks binary, so it runs
    on the laptop and in CI identically, which is the whole point: the operator should never learn
    about a leak from a red pipeline when a local test could have said it first.

    Deliberately NOT a replacement for gitleaks. gitleaks has ~150 rules; this has the two that
    have actually fired on this repository. It is the cheap early warning, not the scanner.
    """
    r = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, timeout=120)
    if r.returncode != 0:
        pytest.skip("git not available here; CI runs the real gitleaks regardless")
    tracked = [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]
    assert len(tracked) > 100, (
        "only %d tracked files - this sweep is reading the wrong tree and would pass on an empty "
        "set (defect class 12: prove the fixture)" % len(tracked))

    exempt = set(allowlisted_paths())
    findings = []
    for rel in tracked:
        if rel in exempt:
            continue
        path = os.path.join(ROOT, rel.replace("/", os.sep))
        try:
            with open(path, "rb") as fh:
                blob = fh.read(2_000_000)
        except OSError:
            continue                      # submodule, or deleted-but-staged; not a finding
        if b"\0" in blob[:8000]:
            continue                      # binary: decks, images, fonts
        text = blob.decode("utf-8", "replace")
        for name, rx in (("private-key", _GITLEAKS_PRIVATE_KEY),
                         ("github-pat", _GITLEAKS_GITHUB_PAT)):
            m = rx.search(text)
            if m is not None:
                findings.append("%s:%d  rule=%s" % (rel, text[:m.start()].count("\n") + 1, name))

    assert not findings, (
        "these TRACKED files would fail the `quality-and-secrets` gate, which runs BEFORE the "
        "build and skips staging and production behind it:\n  %s\n"
        "Fix the content - assemble the delimiters at runtime, or describe the shape in prose. "
        "Adding a path to .gitleaks.toml is the tempting fix and the wrong one: every entry is a "
        "place a real credential could hide, and the allowlist guard above caps the list at four."
        % "\n  ".join(findings))
