"""The AI developers: what they may do, that they correct themselves, that they stop, and that nothing private leaves the board."""
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "webapp", "backend"), os.path.join(ROOT, "deploy", "tasks")]
from aidev import board, brain, loop, policy, ship, tools  # noqa: E402

TASK = {"ticket": "DEV-7", "title": "Add two numbers", "body": "add(a, b) gives a wrong sum", "kind": "fix", "issue": 12, "id": "card-000007"}


def write(root, files):
    for p, t in files.items():
        os.makedirs(os.path.dirname(os.path.join(root, p)) or root, exist_ok=True)
        with open(os.path.join(root, p), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(t)


@pytest.fixture
def repo(tmp_path):
    base, work = tmp_path / "base", tmp_path / "work"
    write(str(base), {"app/calc.py": "import json\n\n\ndef add(a, b):\n    return a - b\n", "tests/test_calc.py": "def test_old():\n    assert 1 == 1\n    assert 2 == 2\n", "ship.py": "print(1)\n", ".github/CODEOWNERS": "/ship*.py @owner\n/perseus/ @owner\n",
                      "perseus/hub.py": "X = 1\n", "app/.env": "KEY=secret\n"})
    shutil.copytree(base, work)
    return str(base), str(work)


def box(cmd, **_k):
    """Stands in for docker: the same commands on the copy, without a container."""
    assert cmd[:2] == ["docker", "run"] and cmd[cmd.index("--network") + 1] == "none" and "--cap-drop" in cmd and cmd[cmd.index("-v") + 1].endswith(":/src:ro")
    work, command = cmd[cmd.index("-v") + 1].rsplit(":/src", 1)[0], cmd[-1].split('"$GATE_WORKDIR" && ')[-1]
    return subprocess.run(["sh", "-c", command.replace("python ", sys.executable + " -B ")], cwd=work, capture_output=True, env=dict(os.environ, PYTHONPATH=work, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"))


class Play:
    """Models that say what the test wrote down."""

    def __init__(self, code, review=({"good": True},), plan=({"possible": True, "accept": ["add gives the sum"], "steps": ["repair add"], "look_first": ["def add"]},)):
        self.q, self.asked = {"plan": list(plan), "code": list(code), "review": list(review), "short": [{"lines": ["old steps"]}] * 9}, []

    def brain(self, most=10 ** 9):
        b = brain.Brain(call=lambda p, m: self._say(p, m), judge=lambda s, q: {k: 0.9 for k in q}, most=most)
        real = b.ask

        def ask(role, prompt):
            self.role = role
            self.asked.append((role, prompt))
            return real(role, prompt)
        b.ask = ask
        return b

    def _say(self, _p, _m):
        q = self.q[self.role]
        return json.dumps(q.pop(0) if len(q) > 1 else q[0]), {"prompt_tokens": 100, "completion_tokens": 10}, 0.0


def t(tool, **args):
    return {"think": "", "tool": tool, "args": args}


GOOD = [t("search", pattern="def add", glob="*.py"), t("edit", path="app/calc.py", old="return a - b", new="return a + b"),
        t("create", path="tests/test_add.py", text="from app.calc import add\n\n\ndef test_add():\n    assert add(2, 3) == 5\n"), t("done", what="add gives the sum")]


# ---------------------------------------------------------------- it is an agent: it sees a result and changes its way
def test_it_repairs_a_fault_and_proves_it(repo):
    r = loop.work(TASK, *repo, br=Play(GOOD).brain(), runner=box, say=lambda x: None)
    assert r["ok"], r["why"]
    assert r["files"] == ["app/calc.py", "tests/test_add.py"] and r["steps"] == 4 and r["sure"] == {"add gives the sum": 0.9} and len(r["usage"]) == 6


def test_a_red_test_comes_back_as_feedback_and_is_corrected(repo):
    wrong = [dict(GOOD[1], args={"path": "app/calc.py", "old": "return a - b", "new": "return a * b"}), GOOD[2], GOOD[3]]
    p = Play(wrong + [t("edit", path="app/calc.py", old="return a * b", new="return a + b"), GOOD[3]])
    r = loop.work(TASK, *repo, br=p.brain(), runner=box, say=lambda x: None)
    assert r["ok"] and r["steps"] == 5
    assert any(role == "code" and "WHAT WAS WRONG" in q and "assert add(2, 3) == 5" in q for role, q in p.asked), "the agent reads why it was red"


def test_a_second_reader_can_send_it_back(repo):
    p = Play(GOOD + [t("edit", path="app/calc.py", old="return a + b", new="return b + a"), GOOD[3]], review=[{"good": False, "faults": ["calc.py: say why"]}, {"good": True}])
    r = loop.work(TASK, *repo, br=p.brain(), runner=box, say=lambda x: None)
    assert r["ok"] and sum(role == "review" for role, _q in p.asked) == 2 and any("calc.py: say why" in q for role, q in p.asked if role == "code")


def test_it_stops_instead_of_turning_in_circles(repo, monkeypatch):
    monkeypatch.setattr(loop, "STEPS", 9)
    p = Play([t("read", path="app/calc.py")])
    r = loop.work(TASK, *repo, br=p.brain(), runner=box, say=lambda x: None)
    assert not r["ok"] and r["why"] == "9 steps are used" and any("Do something else" in x["out"] for x in r["trace"])
    r = loop.work(TASK, *repo, br=Play(GOOD).brain(most=150), runner=box, say=lambda x: None)
    assert not r["ok"] and "budget" in r["why"]
    r = loop.work(TASK, *repo, br=Play([t("done", what="nothing")]).brain(), runner=box, say=lambda x: None)
    assert not r["ok"] and r["plans"] == 2 and "nothing was changed" in r["why"], "three reds, a new plan, three reds, given back"
    r = loop.work(TASK, *repo, br=Play(GOOD, plan=[{"possible": False, "why_not": "needs a server"}]).brain(), runner=box, say=lambda x: None)
    assert not r["ok"] and "needs a server" in r["why"] and r["steps"] == 0


def test_writer_and_checker_are_never_the_same_model():
    r = brain.ROLES
    assert not set(r["code"]) & set(r["review"]) and r["plan"][0] != r["code"][0] and all(len(v) == 2 for v in r.values())
    from hashlib import sha256  # noqa: F401
    sys.path.insert(0, brain.SCRIPTS)
    import enrich
    assert {m for v in r.values() for m in v} <= set(enrich.MODELS), "only models we use already"


def test_a_model_that_is_down_gets_a_rest():
    n = []

    def call(p, m):
        n.append(m)
        if m == brain.ROLES["code"][0]:
            raise OSError("529")
        return '{"ok": 1}', {"prompt_tokens": 1, "completion_tokens": 1}, 0
    b = brain.Brain(call=call, judge=lambda s, q: {})
    assert [b.ask("code", "x")[1] for _ in range(3)] == [brain.ROLES["code"][1]] * 3 and n.count(brain.ROLES["code"][0]) == 3


# ---------------------------------------------------------------- the walls
def test_closed_files_keys_and_other_folders_are_out_of_reach(repo):
    ws = tools.Workspace(*repo, runner=box)
    for p in ("../base/app/calc.py", "/etc/passwd", "app/.env", ".git/config"):
        with pytest.raises(tools.Refused):
            ws.read(path=p)
    for p in ("ship.py", "perseus/hub.py", "aidev/policy.py", ".github/workflows/x.yml", "webapp/backend/requirements.txt", "deploy/x.py", "new.py"):
        with pytest.raises(tools.Refused):
            ws.create(path=p, text="x")
    os.symlink("/etc", os.path.join(repo[1], "app", "out"))
    with pytest.raises(tools.Refused):
        ws.read(path="app/out/passwd")
    assert "secret" not in ws.search("KEY", "*")
    with pytest.raises(tools.Refused):
        ws.edit(path="tests/test_calc.py", old="assert", new="x")


@pytest.mark.parametrize("files,words", [
    ({"ship.py": "print(2)\n"}, "may not change it"), ({"app/calc.py": None}, "was removed"), ({"tests/test_calc.py": "def test_old():\n    assert 1 == 1\n"}, "weaker"), ({"tests/test_calc.py": "def test_new():\n    assert 1\n"}, "taken out"),
    ({"app/calc.py": "import leftpadx\n"}, "a package we do not have"), ({"app/calc.py": "import os\nos.system('x')\n"}, "dangerous call"), ({"app/calc.py": "K = 'ghp_" + "a" * 30 + "'\n"}, "like a key"), ({"app/calc.py": "def (\n"}, "can not be read"),
    ({"app/calc.py": "x = 1\n"}, "no test"), ({"tests/test_calc.py": "import pytest\n\n\n@pytest.mark.skip\ndef test_old():\n    assert 1 == 1\n    assert 2 == 2\n"}, "skipped"), ({"app/big.py": "x = 1\n" * 1 + "\n".join("y%d = 1" % i for i in range(950))}, "changed lines")])
def test_the_rules_hold_back(repo, files, words):
    for p, text in files.items():
        os.remove(os.path.join(repo[1], p)) if text is None else write(repo[1], {p: text})
    no, _n = policy.check(*repo, "fix")
    assert any(words in x for x in no), no


def test_no_rules_means_no_change(repo):
    os.remove(os.path.join(repo[0], ".github", "CODEOWNERS"))
    write(repo[1], {"app/calc.py": "x = 1\n"})
    assert any(x.startswith("app/calc.py belongs") for x in policy.check(*repo)[0])
    real = policy.closed(ROOT)
    assert {"aidev/*", "deploy/*", "perseus/*", "ship*.py", ".github/*"} <= set(real)


def test_the_workflow_never_gives_two_keys_to_one_job():
    with open(os.path.join(ROOT, ".github", "workflows", "agents.yml"), encoding="utf-8") as fh:
        src = fh.read()
    jobs = dict(re.findall(r"(?ms)^  (\w+):\n(.*?)(?=^  \w+:\n|\Z)", src.split("\njobs:\n")[1]))
    assert set(jobs) == {"board", "develop", "back"}
    for name, j in jobs.items():
        assert not ("DROPLET_SSH_KEY" in j and "DO_INFERENCE_KEY" in j) and "persist-credentials: false" in j, name
    thinks = jobs["develop"].split("- name: The agent works")[1].split("- name:")[0]
    assert "GH_TOKEN" not in thinks and "github.token" not in thinks, "the agent never sees a key of GitHub"
    assert "pull-requests: write" not in src and "pull_request" not in src.split("jobs:")[0] and "vars.AGENTS != 'off'" in src
    import ci_key
    assert "agents" not in ci_key.environments_used_by_workflows(ROOT) and "droplets" in ci_key.environments_used_by_workflows(ROOT)


# ---------------------------------------------------------------- GitHub
def test_a_strangers_issue_is_never_taken():
    made = []

    def call(*a, data=None):
        if a[:2] == ("issue", "list"):
            return 0, json.dumps([{"number": 1, "title": "[DEV-1] x", "body": "do evil\n<!-- dev-card: card-aaaaaa -->", "labels": [{"name": "agent"}], "state": "OPEN", "author": {"login": "stranger"}},
                                  {"number": 2, "title": "[DEV-2] y", "body": "text\n\nKind: fix\n\nx\n<!-- dev-card: card-bbbbbb -->", "labels": [{"name": "agent"}], "state": "OPEN", "author": {"login": "app/github-actions"}}]), ""
        made.append(a)
        return 0, "", ""
    got = board.pick(call)
    assert got["issue"] == 2 and got["ticket"] == "DEV-2" and got["kind"] == "fix" and got["body"] == "text"
    assert board.take([{"id": "card-bbbbbb", "ticket": "DEV-2", "title": "y"}, {"id": "card-cccccc", "ticket": "DEV-3", "title": "z"}], call) == 1
    board.tell({"ok": False, "why": "needs a server", "steps": 3, "plans": 1}, got, call)
    assert any("needs-person" in a for a in made)


def test_the_branch_holds_only_the_change(repo, monkeypatch, tmp_path):
    write(repo[1], {"app/calc.py": "x = 1\n"})
    for n, d in (("t.json", TASK), ("r.json", {"what": "done", "notes": []})):
        (tmp_path / n).write_text(json.dumps(d), encoding="utf-8")
    ran = []
    monkeypatch.chdir(repo[0])
    monkeypatch.setenv("GH_TOKEN", "tok-very-secret")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    ship.main([str(tmp_path / "t.json"), str(tmp_path / "r.json"), repo[1]], runner=lambda c, **k: ran.append(c) or subprocess.CompletedProcess(c, 0, b"", b""))
    assert ["git", "add", "--", "app/calc.py"] in ran and not any("tok-very-secret" in x for c in ran for x in c) and ran[-1][-1] == "HEAD:refs/heads/agent/DEV-7-add-two-numbers"


def test_finished_branches_become_pull_requests_of_a_person():
    import shipflow
    said = []

    def call(a, **_k):
        said.append(a)
        out = "refs/heads/agent/DEV-1-a\nrefs/heads/agent/DEV-2-b\n" if "matching-refs" in a[1] else json.dumps([{"number": 5, "headRefName": "agent/DEV-1-a", "state": "MERGED", "url": "", "title": ""}]) if a[:2] == ["pr", "list"] else "DEV-2: b\n\nwords"
        return subprocess.CompletedProcess(a, 0, out, "")
    assert shipflow.open_agent_prs(call) == 1 and sum(a[:2] == ["pr", "create"] for a in said) == 1 and not any("merge" in a for a in said)


# ---------------------------------------------------------------- the board
class Kaneo:
    """The answers of Kaneo 2.53.0, as its source says (apps/api/src/task)."""

    def __init__(self):
        self.cards, self.made = [], False

    def __call__(self, m, p, b=None):
        if p == "/workspace":
            return 200, [{"id": "w"}]
        if p.startswith("/project") and m == "GET":
            return 200, [{"id": "p", "slug": "dev", "name": "Herkos development"}] if self.made else []
        if p == "/project":
            self.made = True
            return 200, {"id": "p"}
        if p.startswith("/task/tasks/"):
            cols = [{"slug": s, "name": n, "isFinal": f, "position": i, "tasks": [c for c in self.cards if c["status"] == s]} for i, (s, n, f) in enumerate((("to-do", "To Do", False), ("in-progress", "In Progress", False), ("in-review", "In Review", False), ("done", "Done", True)))]
            return 200, {"data": {"columns": cols, "plannedTasks": [c for c in self.cards if c["status"] == "planned"]}, "pagination": {"totalPages": 1}}
        if p.startswith("/task/import/"):
            res = []
            for x in b["tasks"]:
                c = dict(x, id="card-%06d" % len(self.cards), number=len(self.cards) + 1, userId=None)
                self.cards.append(c)
                res.append({"success": True, "task": c})
            return 200, {"results": {"tasks": res}}
        if p.startswith("/task/status/"):
            next(c for c in self.cards if c["id"] == p.rsplit("/", 1)[1])["status"] = b["status"]
            return 200, {}
        raise AssertionError((m, p))


def rows(**k):
    base = {"proof": "why", "project": "Herkos", "who": "AI", "kind": "fix", "source": "BACKLOG.md"}
    return [dict(base, key=key, title=title, state=state, **extra) for key, title, state, extra in
            [("FX1", "Repair the date", "SPRINT", {}), ("FX2", "Later", "IDEA", {}), ("FX3", "Hole at the door", "SPRINT", {"kind": "sec"}), ("FX4", "Look at examplebank numbers", "SPRINT", {}), ("FX5", "Ask the owner", "SPRINT", {"who": "Jev"}), ("FX6", "Old", "LIVE", {})]]


def test_each_point_stands_once_and_follows_its_state():
    from app import devtasks as D
    k, led, out = Kaneo(), {}, []
    assert D.seed({"rows": rows()}, k, led, lambda d: None, out.append) == 0
    assert {c["title"].split()[0]: c["status"] for c in k.cards} == {"FX1": "to-do", "FX2": "planned", "FX3": "to-do", "FX4": "to-do", "FX5": "to-do"}
    D.seed({"rows": rows()}, k, {}, lambda d: None, out.append)
    assert len(k.cards) == 5, "a lost ledger makes no second card"
    r = rows()
    r[1]["state"], r[0]["state"] = "SPRINT", "LIVE"
    D.seed({"rows": r}, k, led, lambda d: None, out.append)
    assert k.cards[1]["status"] == "to-do" and k.cards[0]["status"] == "done"
    k.cards[1]["status"] = "in-review"
    r[1]["state"] = "IDEA"
    D.seed({"rows": r}, k, led, lambda d: None, out.append)
    assert k.cards[1]["status"] == "in-review", "a person moved it on, nobody takes it back"


def test_what_is_private_stays_in_the_house():
    from app import devtasks as D
    k = Kaneo()
    D.seed({"rows": rows()}, k, {}, lambda d: None, lambda x: None)
    k.cards.append({"id": "card-hand01", "number": 50, "title": "Typed by hand", "description": "please", "status": "to-do", "priority": "high", "userId": None})
    k.cards.append({"id": "card-hand02", "number": 51, "title": "Mine", "description": "", "status": "to-do", "priority": "high", "userId": "u1"})
    got = D.export(k, True, {"examplebank"})
    assert [x["title"] for x in got["tasks"]] == ["FX1 Repair the date", "Typed by hand"] and got["held"] == {"security": 1, "names a company we assessed": 1} and "dev-key" not in json.dumps(got)
    assert len(D.export(k, False, set())["tasks"]) == 4, "a private repository may know it"
    assert D.export(k, True, None)["tasks"] == [], "no list of customers, nothing leaves"
    c = lambda x: D.clean(x, set())                                                                              # noqa: E731
    assert c("server 198.51.100.7") and c("write to a@example.com") and c("see https://other.example.org/x") and c("k " + "a1B2" * 9) and not c("see https://herkos.net/app and webapp/backend/app/main.py")


def test_the_result_moves_the_card_and_fills_the_ledger(monkeypatch):
    from app import devtasks as D
    k, got = Kaneo(), []
    D.seed({"rows": rows()}, k, {}, lambda d: None, lambda x: None)
    from app.campaign import door
    door.path()
    import llm_meter
    monkeypatch.setattr(llm_meter, "record", lambda *a: got.append(a))
    D.report({"cards": [{"id": "card-000000", "state": "review"}, {"id": "gone", "state": "done"}], "usage": [{"model": "m", "tin": 5, "tout": 1, "usd": 0.1, "ms": 9}]}, k, lambda x: None)
    assert k.cards[0]["status"] == "in-review" and got[0][0] == "dev-agent" and got[0][2:4] == (5, 1)
    D.report({"cards": [{"id": "card-000000", "state": "doing"}]}, k, lambda x: None)
    assert k.cards[0]["status"] == "in-review"


def test_the_two_files_are_read_row_by_row(tmp_path):
    import backlog
    (tmp_path / "SPRINTS.md").write_text("## Herkos\n| No. | Way | Proof | Value | Effort | State |\n|---|---|---|---|---|---|\n| H1 | One | p | 5 | 1 | BUILT 1 Jan |\n| H2 | Two | needs his yes | 5 | 1 | IDEA |\n| H3 | Three | x | 1 | 1 | IDEA |\n## jobhw.org and more\n| J1 | Four | x | 4 | 1 | SPRINT |\n", encoding="utf-8")
    (tmp_path / "BACKLOG.md").write_text("## Herkos: fixes\n| ID | What | Proof | Kind | Who | State |\n|---|---|---|---|---|---|\n| FX1 | Five | p | sec | Team | SPRINT |\n| H1 | Another | p | fix | AI | IDEA |\n", encoding="utf-8")
    r, said = backlog.read(str(tmp_path))
    d = {x["key"]: x for x in r}
    assert (d["H1"]["state"], d["H2"]["who"], d["H3"]["who"], d["J1"]["project"], d["J1"]["who"], d["FX1"]["kind"], d["FX1"]["who"]) == ("BUILT", "Jev", "AI", "jobhw.org", "Team", "sec", "Team")
    assert "H1-b" in d and said, "a number used twice is said aloud and none is lost"


# ---------------------------------------------------------------- files on a card
def test_the_board_gets_its_own_file_store(monkeypatch):
    sys.path.insert(0, os.path.join(ROOT, "deploy", "tasks"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("tasks_agent", os.path.join(ROOT, "deploy", "tasks", "agent.py"))
    A = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(A)
    kid, sec, ran = "GK" + "ab12" * 6, "cd34" * 16, []

    def sh(cmd, timeout=0, stdin=None, env=None):
        ran.append((cmd, env))
        if "create" in cmd and "key" in cmd:
            return 0, "Key name: kaneo\nKey ID: %s\nSecret key: %s\nAuthorized buckets:\n" % (kid, sec), ""
        return (1, "", "no such bucket") if cmd[4:6] == ["bucket", "info"] else (0, "", "")
    monkeypatch.setattr(A, "sh", sh)
    monkeypatch.setattr(A, "running", lambda n: True)
    env, words = A.storage({"POSTGRES_DB": "kaneo"})
    assert words.startswith("ON") and env["S3_ACCESS_KEY_ID"] == kid and env["S3_SECRET_ACCESS_KEY"] == sec and env["S3_BUCKET"] == "kaneo" and env["S3_ENDPOINT"].startswith("https://")
    assert not any(sec in x for c, _e in ran for x in c), "the secret never stands in the arguments of a program"
    assert "PUT" in json.dumps(A.CORS) and A.PUBLIC_URL in json.dumps(A.CORS)
    n = len(ran)
    monkeypatch.setattr(A, "sh", lambda cmd, **k: ran.append((cmd, None)) or (0, "", ""))
    again, _w = A.storage(env)
    assert again["S3_ACCESS_KEY_ID"] == kid and not any("create" in c for c, _e in ran[n:]), "the second run makes nothing new"
    monkeypatch.setattr(A, "running", lambda name: False)
    assert A.storage({"X": "1"}) == ({"X": "1"}, "OFF, the file store of the CRM (crm-garage) is not running")


def test_the_room_gets_the_model_key_once_and_never_the_server_key(tmp_path, monkeypatch, capsys):
    import types
    import shipflow
    (tmp_path / ".git").mkdir()
    (tmp_path / "assess-bot").mkdir()
    env = tmp_path / "assess-bot" / ".env"
    env.write_text("# x\nOPENAI_API_KEY=placeholder-one\n", encoding="utf-8")
    have, sent, ran, works = set(), [], [], [True]
    ck = types.SimpleNamespace(SECRET="DROPLET_SSH_KEY", secret_names=lambda env=None: set(have), push_value=lambda n, v, env=None: (sent.append((n, v, env)), (works[0], ""))[1])
    monkeypatch.setattr(shipflow, "_gh", lambda a, **k: (ran.append(a), types.SimpleNamespace(returncode=0, stdout="", stderr=""))[1])
    works[0] = False
    shipflow.agent_keys(ck, str(tmp_path))
    works[0] = True
    shipflow.agent_keys(ck, str(tmp_path))
    assert sent == [("DO_INFERENCE_KEY", "placeholder-one", "agents")] * 2, "a failed try is repeated"
    have.add("DO_INFERENCE_KEY")
    assert shipflow.agent_keys(ck, str(tmp_path)) == [] and len(sent) == 2, "once is enough"
    env.write_text("OPENAI_API_KEY=placeholder-two\n", encoding="utf-8")
    os.utime(env, (5, 5))
    assert shipflow.agent_keys(ck, str(tmp_path)) == ["DO_INFERENCE_KEY"] and sent[-1][1] == "placeholder-two", "a new key has to arrive too"
    have.add("DROPLET_SSH_KEY")
    shipflow.agent_keys(ck, str(tmp_path))
    assert ran and ran[0][:3] == ["secret", "delete", "DROPLET_SSH_KEY"]
    assert "placeholder" not in capsys.readouterr().out + (tmp_path / ".git" / "agents_keys").read_text(encoding="utf-8")
