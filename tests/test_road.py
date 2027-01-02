"""The one road to production, for three developers (24 Dec 2026).

Measured the day before: every ship ran two whole deployments of one commit, the PC's and GitHub's. GitHub's run 85 had
waited for an approval since the day before; pressing yes would have put yesterday's version over today's."""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "deploy", "pipeline"))
import promote  # noqa: E402
import shipflow  # noqa: E402


class R:
    def __init__(self, stdout="", returncode=0, stderr=""):
        self.stdout, self.returncode, self.stderr = stdout, returncode, stderr


# ------------------------------------------------------------------------------------------- production

class Server:
    def __init__(self, fail="", head="a" * 40, main="a" * 40, kept=True, back=True):
        self.fail, self.head, self.main, self.kept, self.back, self.did = fail, head, main, kept, back, []

    def run(self, cmd, **kw):
        if cmd[0] == "git":
            return R(self.head if "rev-parse" in cmd else "%s\trefs/heads/main" % self.main if self.main else "", 0)
        self.did.append(cmd[1])
        return R(returncode=1 if self.fail == cmd[1] else 0)

    def ssh(self, script, timeout=0):
        self.did.append("keep" if script == promote.REMEMBER else "back")
        return ("KEPT_OK" if self.kept else "") if script == promote.REMEMBER else ("BACK_OK" if self.back else "")

    def verify(self):
        self.did.append("verify")
        if self.fail == "exit":
            raise SystemExit("model missing")
        return self.fail != "verify"

    # the lock
    def __enter__(self):
        self.did.append("lock")
        return self.fail != "lock"

    def __exit__(self, *a):
        self.did.append("unlock")

    def go(self, **kw):
        return promote.go("abc", "ghcr.io/x/y", self.verify, self.ssh, run=self.run, lock=self, **kw)


def test_a_good_version_goes_live_and_the_old_one_is_kept_first():
    s = Server()
    assert s.go() == 0 and s.did == ["lock", "keep", "deploy_web_direct.py", "deploy.py", "verify", "unlock"]


@pytest.mark.parametrize("fail", ["deploy_web_direct.py", "deploy.py", "verify", "exit"])
def test_whatever_fails_production_goes_back_by_itself(fail):
    s = Server(fail=fail)
    assert s.go() == 1 and s.did[-2:] == ["back", "unlock"]
    s = Server(fail=fail, back=False)
    assert s.go() == 3, "a way back that failed is its own answer"


def test_yesterdays_approval_cannot_replace_todays_version(capsys):
    s = Server(main="b" * 40)
    assert s.go() == 2 and s.did == [] and "newer version exists" in capsys.readouterr().out
    assert Server(main="").go() == 2, "not knowing which is newest is not a yes"
    assert Server(main="b" * 40).go(rollback=True) == 0, "going back on purpose is allowed"


def test_without_a_way_back_or_the_lock_nothing_starts():
    s = Server(kept=False)
    assert s.go() == 2 and "deploy_web_direct.py" not in s.did
    s = Server(fail="lock")
    assert s.go() == 2 and s.did == ["lock"]


def test_the_scripts_for_the_server_are_valid_shell_and_never_build():
    for text in (promote.REMEMBER, promote.BACK):
        assert "docker build" not in text and "--build" not in text
        if os.name != "nt":
            assert subprocess.run(["bash", "-n"], input=text.encode(), capture_output=True).returncode == 0
    assert "--no-build --pull never" in promote.BACK and "--project-directory /opt/colt-stack" in promote.BACK
    sys.path.insert(0, os.path.join(ROOT, "deploy", "estate"))
    import storage
    assert storage.WAY_BACK.search("colt-rollback/colt-web:previous"), "the nightly cleaning must keep the way back"


def test_the_bots_compose_file_travels_with_the_bots():
    import deploy
    assert "docker-compose.ghcr.yml" in deploy.BOTS_INCLUDE
    with open(os.path.join(ROOT, "docker-compose.ghcr.yml"), encoding="utf-8") as fh:
        assert "grafana/alloy" in fh.read()


# ------------------------------------------------------------------------------------------- the developer's side

def _pipeline(monkeypatch, states, can_approve=True):
    """states: [(run status, conclusion, {job: conclusion})] one per look; the last one stays."""
    look, wrote = [0], []

    def gh(path):
        i = min(look[0], len(states) - 1)
        st, con, jobs = states[i]
        if "/runs?head_sha" in path:
            look[0] += 1
            return {"workflow_runs": [] if st is None else [{"id": 7, "status": st, "conclusion": con, "html_url": "u"}]}
        if path.endswith("pending_deployments"):
            return [{"environment": {"id": 3}, "current_user_can_approve": can_approve}]
        st, con, jobs = states[max(0, min(look[0] - 1, len(states) - 1))]
        return {"jobs": [{"name": n, "conclusion": c, "status": "completed", "steps": [{"name": "Deploy", "conclusion": c}]} for n, c in jobs.items()]}
    monkeypatch.setattr(shipflow, "_json", lambda args: gh(args[1]))
    monkeypatch.setattr(shipflow, "_write", lambda path, m, body=None: (wrote.append((path, body)), (True, ""))[1])
    t = [0.0]
    rc = shipflow.follow("c" * 40, sleep=lambda s: t.__setitem__(0, t[0] + s), now=lambda: t[0])
    return rc, wrote


def test_ship_follows_to_production_and_says_yes_for_the_owner_once(monkeypatch, capsys):
    rc, wrote = _pipeline(monkeypatch, [("in_progress", None, {"gate": "success"}), ("waiting", None, {}), ("waiting", None, {}),
                                        ("completed", "success", {"production": "success"})])
    assert rc == 0 and len(wrote) == 1 and wrote[0][1]["state"] == "approved" and wrote[0][1]["environment_ids"] == [3]
    assert "LIVE" in capsys.readouterr().out


def test_a_developer_waits_for_the_owner(monkeypatch, capsys):
    rc, wrote = _pipeline(monkeypatch, [("waiting", None, {}), ("completed", "success", {})], can_approve=False)
    assert rc == 0 and wrote == [] and "waits for the owner" in capsys.readouterr().out


def test_a_failure_names_the_step_and_what_production_runs(monkeypatch, capsys):
    rc, _ = _pipeline(monkeypatch, [("in_progress", None, {}), ("in_progress", None, {"scan": "success"}),
                                    ("completed", "failure", {"production": "failure"})])
    out = capsys.readouterr().out
    assert rc == 1 and "production: Deploy" in out and "went back" in out


def test_a_failed_aftercare_is_not_a_failed_release(monkeypatch, capsys):
    """24 Dec 2026: production ran the new version, one dashboard query failed after it, and this PC skipped the keys and
    the reports."""
    rc, _ = _pipeline(monkeypatch, [("in_progress", None, {"gate": "success"}), ("completed", "failure", {"production": "success", "aftercare (x)": "failure"})])
    assert rc == shipflow.LIVE_NOT_CLEAN and "IS live" in capsys.readouterr().out
    import ship
    did = []

    class Flow:
        LIVE_NOT_CLEAN = shipflow.LIVE_NOT_CLEAN
        is_admin = staticmethod(lambda: True)
        governance = staticmethod(lambda: None)
        leave_merged_branch = staticmethod(lambda: (True, ""))
        run = staticmethod(lambda m: (True, {"merge_sha": "c" * 40}))
        follow = staticmethod(lambda sha: rc)
        isolate_keys = staticmethod(lambda: did.append("keys"))
    import ui_preview_stamp
    monkeypatch.setattr(ui_preview_stamp, "record_shipped", lambda: did.append("stamp"))
    for name in ("refresh_documents", "_clear_stale_git_locks"):
        monkeypatch.setattr(ship, name, lambda *a, **k: None)
    monkeypatch.setattr(ship, "collaboration_guards", lambda deploying: None)
    monkeypatch.setattr(ship, "on_this_pc", lambda: did.append("reports"))
    monkeypatch.setattr(ship, "DRY", False)
    assert ship.do_road("m", Flow) == 3 and did == ["stamp", "keys", "reports"]


def test_something_to_repair_reaches_the_person_who_shipped(monkeypatch):
    import shiplog
    lines = b"\n".join(shiplog.public_lines(b"  [!] TO REPAIR, nothing is down: Grafana at 10.0.0.1\n  DONE in 5s\n")).decode()
    title = lines.split("title=")[1].split("::")[0]
    assert "Grafana" not in lines and "1 thing(s) to repair" in lines
    monkeypatch.setattr(shipflow, "_json", lambda a: [{"title": title, "message": "x"}, {"title": "", "message": "node"}])
    assert shipflow._after_notes([{"name": "aftercare (y)", "id": 5}]) == ["x"]


def test_a_job_that_waits_long_is_said_once(monkeypatch, capsys):
    job, t, looks = {"id": 1, "name": "test platform + reboot", "status": "queued", "conclusion": None}, [0.0], [0]

    def js(args):
        if "/runs?" in args[1]:
            looks[0] += 1
            done = looks[0] > 40
            return {"workflow_runs": [{"id": 7, "status": "completed" if done else "in_progress", "conclusion": "success", "html_url": "u"}]}
        return {"jobs": [job]} if "/jobs" in args[1] else []
    monkeypatch.setattr(shipflow, "_json", js)
    assert shipflow.follow("c" * 40, sleep=lambda s: t.__setitem__(0, t[0] + s), now=lambda: t[0]) == 0
    assert capsys.readouterr().out.count("waits in GitHub's queue") == 1


def test_the_first_file_keeps_its_first_letter(monkeypatch, capsys):
    import ship
    monkeypatch.setattr(ship, "_git", lambda *a, **k: (0, "main" if a[0] == "rev-parse" else "0 0" if a[0] == "rev-list" else
                                                         "M ci_key.py\n M ship.py\n?? tests/new.py" if a[0] == "status" else ""))
    ship.collaboration_guards(False)
    out = capsys.readouterr().out
    assert "ci_key.py" in out and "ship.py" in out and "new.py" in out


def test_a_restart_that_happens_by_itself_is_information():
    import secaudit
    f = secaudit.parse("kernel_stale: no\nreboot_required: YES\nsecurity: 0\npatchwatch_timer: enabled\n"
                       "  next: Fri 2026-12-25 04:17:00 UTC 18h Tue 2026-12-22 04:17:06 UTC\n")
    bad, warn = secaudit.verdict("production", f)
    assert bad == [] and "Fri 2026-12-25 04:17:00 UTC" in warn[0]
    assert secaudit.verdict("production", dict(f, patchwatch="absent"))[0], "a restart nobody will do is a fault"


def test_a_commit_nobody_deployed_gets_one_run(monkeypatch):
    rc, wrote = _pipeline(monkeypatch, [(None, None, {})] * 12 + [("completed", "success", {"production": "success"})])
    assert rc == 0 and [w[0].rsplit("/", 1)[1] for w in wrote] == ["dispatches"]


# GitHub's answer on 24 Dec 2026, word for word. The first version of this test had invented one that contained "review",
# so the code looked for that word, and the first real run stopped at the merge.
REFUSED = ("X Pull request feranicus/electronic#27 is not mergeable: the base branch policy prohibits the merge.\n"
           "To have the pull request merged after all the requirements have been met, add the `--auto` flag.\n"
           "To use administrator privileges to immediately merge the pull request, add the `--admin` flag.")


def _merge(monkeypatch, admin=True, author="owner", decision="REVIEW_REQUIRED", threads=(), readable=True):
    calls = []

    def gh(args, **k):
        calls.append(args)
        return R("merged") if "--admin" in args else R("", 1, REFUSED)

    def js(args):
        if args[0] == "pr":
            return {"author": {"login": author}, "reviewDecision": decision}
        if args[1] == "user":
            return {"login": "owner"}
        nodes = [{"isResolved": done, "comments": {"nodes": [{"author": {"login": who, "__typename": kind}}]}} for who, kind, done in threads]
        return {"data": {"repository": {"pullRequest": {"reviewThreads": {"nodes": nodes}}}}} if readable else None
    monkeypatch.setattr(shipflow, "_gh", gh)
    monkeypatch.setattr(shipflow, "_json", js)
    monkeypatch.setattr(shipflow, "is_admin", lambda: admin)
    return shipflow.merge_pr(27), any("--admin" in c for c in calls)


def test_the_owners_own_change_needs_no_second_person(monkeypatch):
    assert _merge(monkeypatch) == ((True, "merged"), True)
    assert _merge(monkeypatch, threads=[("github-advanced-security", "Bot", False), ("anna", "User", True)])[1]


@pytest.mark.parametrize("case,words", [
    (dict(admin=False), "waits for a review"), (dict(author="anna"), "waits for a review"),
    (dict(decision="CHANGES_REQUESTED"), "asked for changes"), (dict(threads=[("anna", "User", False)]), "open question by anna"),
    (dict(readable=False), "could not be read")])
def test_nobody_elses_no_is_ever_waived(monkeypatch, case, words):
    (ok, said), forced = _merge(monkeypatch, **case)
    assert not ok and words in said and not forced


def _checks(monkeypatch, looks):
    n = [0]

    def js(args):
        n[0] += 1
        return looks[min(n[0], len(looks)) - 1]
    monkeypatch.setattr(shipflow, "_json", js)
    t = [0.0]
    return shipflow.other_checks("c", sleep=lambda s: t.__setitem__(0, t[0] + s), now=lambda: t[0])


def _run(name, conclusion="success"):
    return {"name": name, "status": "completed" if conclusion else "in_progress", "conclusion": conclusion, "html_url": "u"}


def test_a_green_gate_does_not_hide_a_red_scanner(monkeypatch):
    """24 Dec 2026: quality-and-secrets passed, CodeQL reported 5 high findings, and the ship went on to the merge."""
    early = {"check_runs": [_run(shipflow.GATE), _run("analyze (python)")]}
    red = {"check_runs": early["check_runs"] + [_run("CodeQL", "failure")]}
    assert _checks(monkeypatch, [early, red]) == [("CodeQL", "u")], "its verdict comes later than its analysis"
    assert _checks(monkeypatch, [{"check_runs": [_run("scan", None)]}, {"check_runs": [_run("scan")]}]) == []
    assert "no answer from: scan" in _checks(monkeypatch, [{"check_runs": [_run("scan", None)]}])[0][0]
    assert _checks(monkeypatch, [None]), "GitHub not answering is not a pass"
    with open(os.path.join(ROOT, "shipflow.py"), encoding="utf-8") as fh:
        body = fh.read().split("def run(message", 1)[1]
    assert body.index("wait_for_gate(sha)") < body.index("other_checks(sha)") < body.index("merge_pr(num)")


def test_a_red_check_says_what_and_where(monkeypatch):
    """28 Dec 2026: "[X] CodeQL" and a link. The finding was one line in one file, and nobody could see it here."""
    note = [{"path": "deploy/sign/run.py", "start_line": 139, "title": "Use of insecure SSL/TLS version", "message": "TLSv1 allowed\nby x"}]
    asked = []
    monkeypatch.setattr(shipflow, "_json", lambda args: asked.append(args[1]) or note)
    url = "https://github.com/o/r/runs/161993966562"
    assert shipflow.reasons(url) == ["deploy/sign/run.py:139  Use of insecure SSL/TLS version TLSv1 allowed by x"]
    assert asked[0].endswith("/check-runs/161993966562/annotations")
    monkeypatch.setattr(shipflow, "_json", lambda args: None)
    assert shipflow.reasons(url) == shipflow.reasons("") == [], "no answer never stops the report"


def test_a_failed_secret_write_says_a_fixed_sentence_never_the_answer():
    import ci_key
    assert "signed in" in ci_key.why("gh is installed but not authenticated (gh auth login)")
    assert "abc-value" not in ci_key.why("HTTP 422 abc-value")
    assert ci_key.places([("environment:droplets", 1, 2), ("repository", 1, 2), ("odd", 1, 2)]) == ["repository", "environment:droplets"]


def test_the_key_made_for_github_is_found_before_the_one_with_a_passphrase(monkeypatch):
    import ci_key
    assert ci_key.CI_KEY in ci_key.CANDIDATES
    monkeypatch.setattr(ci_key.os.path, "exists", lambda p: True)
    monkeypatch.setattr(ci_key, "parses", lambda p: (p.endswith("colt_deploy"), ""))
    assert ci_key.find_key().endswith("colt_deploy")
    monkeypatch.setattr(ci_key, "parses", lambda p: (False, "passphrase"))
    assert ci_key.find_key() == ci_key.CANDIDATES[0], "none is usable: the first is named so its fault can be told"


# ------------------------------------------------------------------------------------------- the rules

def _rules(monkeypatch, people=1, protection=None, envs=(), secrets=("DROPLET_SSH_KEY", "DO_API_TOKEN"), private=False):
    import ci_key
    wrote = []
    ans = {"collaborators": [{}] * people, "protection": protection, "environments": {"environments": list(envs)}, "user": {"id": 9}, shipflow.REPO.split("/")[1]: {"private": private}}
    monkeypatch.setattr(shipflow, "_json", lambda a: ans[a[1].split("?")[0].rsplit("/", 1)[-1]])
    monkeypatch.setattr(shipflow, "_write", lambda p, m, body=None: (wrote.append((p, body)), (True, ""))[1])
    monkeypatch.setattr(ci_key, "secret_names", lambda env=None, **k: set(secrets))
    monkeypatch.setattr(shipflow, "agent_keys", lambda c: [])            # has its own test (test_ai_developers.py); here it would read the real .env of the PC
    monkeypatch.setattr(ci_key, "check", lambda k: False)
    return shipflow.governance(), wrote


def _env(name, reviewer=None):
    return {"name": name, "deployment_branch_policy": {"protected_branches": True, "custom_branch_policies": False},
            "protection_rules": [{"type": "required_reviewers", "reviewers": [{"type": "User", "reviewer": {"id": reviewer}}]}] if reviewer else []}


def test_the_rules_are_applied_once_and_then_left_alone(monkeypatch):
    changed, wrote = _rules(monkeypatch)
    body = {p.rsplit("/", 1)[-1]: b for p, b in wrote}
    assert set(body) == {"protection", "production", "droplets", "agents"} and len(changed) == 4
    assert body["production"]["reviewers"] == [{"type": "User", "id": 9}] and body["droplets"]["reviewers"] is None
    assert body["droplets"]["deployment_branch_policy"]["protected_branches"] is True, "a developer's branch cannot use the key"
    p = body["protection"]
    now = dict(p, required_status_checks={"strict": False, "contexts": ["quality-and-secrets"]},
               **{k: {"enabled": p[k]} for k in ("enforce_admins", "allow_force_pushes", "allow_deletions", "required_conversation_resolution")})
    assert _rules(monkeypatch, protection=now, envs=[_env("production", 9), _env("droplets"), _env("agents")]) == ([], [])


def test_an_existing_reviewer_is_kept(monkeypatch):
    env = dict(_env("production", 43), deployment_branch_policy=None)
    _, wrote = _rules(monkeypatch, envs=[env])
    assert dict((p.rsplit("/", 1)[-1], b) for p, b in wrote)["production"]["reviewers"] == [{"type": "User", "id": 43}]


def test_from_the_second_developer_on_a_change_needs_a_review():
    one, three = shipflow.protection(1), shipflow.protection(3)
    assert one["required_pull_request_reviews"]["required_approving_review_count"] == 0, "nobody can review himself"
    assert three["required_pull_request_reviews"] == {"required_approving_review_count": 1, "require_code_owner_reviews": True,
                                                      "dismiss_stale_reviews": True}
    for p in (one, three):
        assert p["required_status_checks"]["checks"] == [{"context": "quality-and-secrets"}] and p["allow_force_pushes"] is False


def test_the_key_leaves_the_repository_only_when_nothing_reads_it_there(monkeypatch):
    import ci_key
    gone = []
    monkeypatch.setattr(shipflow, "_gh", lambda a, **k: (gone.append(a[2]), R())[1])
    monkeypatch.setattr(ci_key, "secret_names", lambda env=None, **k: {"DROPLET_SSH_KEY"} if env else {"DROPLET_SSH_KEY", "DO_API_TOKEN"})
    monkeypatch.setattr(ci_key, "jobs_without_environment", lambda *a: ["x.yml"])
    assert shipflow.isolate_keys() == [] and gone == []
    monkeypatch.setattr(ci_key, "jobs_without_environment", lambda *a: [])
    assert shipflow.isolate_keys() == ["DROPLET_SSH_KEY"], "only what the environment really has"
    monkeypatch.setattr(ci_key, "secret_names", lambda env=None, **k: None)
    assert shipflow.isolate_keys() == []


def test_a_job_that_reads_the_key_without_an_environment_is_found(tmp_path):
    import ci_key
    wf = tmp_path / ".github" / "workflows"
    wf.mkdir(parents=True)
    (wf / "a.yml").write_bytes(b"on: push\njobs:\n  good:\n    environment: droplets\n    env: {K: secrets.DROPLET_SSH_KEY}\n"
                               b"  bad:\n    env: {K: secrets.DROPLET_SSH_KEY}\n")
    assert ci_key.jobs_without_environment(str(tmp_path)) == ["a.yml"]
    (wf / "a.yml").write_bytes(b"on: push\njobs:\n  good:\n    environment: droplets\n    env: {K: secrets.DROPLET_SSH_KEY}\n")
    assert ci_key.jobs_without_environment(str(tmp_path)) == []


def test_only_a_real_login_is_invited(monkeypatch):
    monkeypatch.setattr(shipflow, "_write", lambda *a, **k: pytest.fail("asked GitHub"))
    assert shipflow.add_developer("bad name; rm") == 2
    with open(os.path.join(ROOT, ".github", "CODEOWNERS"), encoding="utf-8") as fh:
        owners = fh.read()
    for path in ("/.github/", "/deploy/", "/ship*.py", "/ci_key.py", "/colt_auth.py"):
        assert path in owners, path


def test_the_morning_repair_wakes_a_person_only_when_one_is_needed(monkeypatch):
    import ship
    monkeypatch.setattr(ship, "do_databases", lambda: 0)
    monkeypatch.setattr(ship, "do_twin_os", lambda: True)
    monkeypatch.setattr(ship, "do_security_audit", lambda why: None)
    for rc, want in ((0, 0), (3, 0), (5, 1), (6, 1), (2, 1)):
        monkeypatch.setattr(ship.subprocess, "run", lambda *a, **k: R(returncode=rc))
        assert ship.do_remediate() == want, rc
    monkeypatch.setattr(ship, "do_databases", lambda: 4)
    assert ship.do_remediate() == 2
