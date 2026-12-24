"""The one road to production, for three developers (24 Dec 2026).

Measured the day before: every ship ran two whole deployments of one commit, the PC's and GitHub's. GitHub's run 85 had
waited for an approval since the day before; pressing yes would have put yesterday's version over today's."""
import json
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


def test_a_commit_nobody_deployed_gets_one_run(monkeypatch):
    rc, wrote = _pipeline(monkeypatch, [(None, None, {})] * 12 + [("completed", "success", {"production": "success"})])
    assert rc == 0 and [w[0].rsplit("/", 1)[1] for w in wrote] == ["dispatches"]


def test_the_owners_own_change_needs_no_second_person_but_a_developers_does(monkeypatch):
    calls = []

    def gh(args, **k):
        calls.append(args)
        return R("merged") if "--admin" in args else R("", 1, "At least 1 approving review is required")
    monkeypatch.setattr(shipflow, "_gh", gh)
    monkeypatch.setattr(shipflow, "is_admin", lambda: True)
    assert shipflow.merge_pr(5)[0]
    monkeypatch.setattr(shipflow, "is_admin", lambda: False)
    ok, words = shipflow.merge_pr(5)
    assert not ok and "review by the owner" in words


# ------------------------------------------------------------------------------------------- the rules

def _rules(monkeypatch, people=1, protection=None, envs=(), secrets=("DROPLET_SSH_KEY", "DO_API_TOKEN")):
    import ci_key
    wrote = []
    ans = {"collaborators": [{}] * people, "protection": protection, "environments": {"environments": list(envs)}, "user": {"id": 9}}
    monkeypatch.setattr(shipflow, "_json", lambda a: ans[a[1].split("?")[0].rsplit("/", 1)[-1]])
    monkeypatch.setattr(shipflow, "_write", lambda p, m, body=None: (wrote.append((p, body)), (True, ""))[1])
    monkeypatch.setattr(ci_key, "secret_names", lambda env=None, **k: set(secrets))
    return shipflow.governance(), wrote


def _env(name, reviewer=None):
    return {"name": name, "deployment_branch_policy": {"protected_branches": True, "custom_branch_policies": False},
            "protection_rules": [{"type": "required_reviewers", "reviewers": [{"type": "User", "reviewer": {"id": reviewer}}]}] if reviewer else []}


def test_the_rules_are_applied_once_and_then_left_alone(monkeypatch):
    changed, wrote = _rules(monkeypatch)
    body = {p.rsplit("/", 1)[-1]: b for p, b in wrote}
    assert set(body) == {"protection", "production", "droplets"} and len(changed) == 3
    assert body["production"]["reviewers"] == [{"type": "User", "id": 9}] and body["droplets"]["reviewers"] is None
    assert body["droplets"]["deployment_branch_policy"]["protected_branches"] is True, "a developer's branch cannot use the key"
    p = body["protection"]
    now = dict(p, required_status_checks={"strict": False, "contexts": ["quality-and-secrets"]},
               **{k: {"enabled": p[k]} for k in ("enforce_admins", "allow_force_pushes", "allow_deletions", "required_conversation_resolution")})
    assert _rules(monkeypatch, protection=now, envs=[_env("production", 9), _env("droplets")]) == ([], [])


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
    for rc, want in ((0, 0), (3, 0), (5, 1), (6, 1), (2, 1)):
        monkeypatch.setattr(ship.subprocess, "run", lambda *a, **k: R(returncode=rc))
        assert ship.do_remediate() == want, rc
    monkeypatch.setattr(ship, "do_databases", lambda: 4)
    assert ship.do_remediate() == 2
