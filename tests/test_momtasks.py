"""MOM deck action items -> Kaneo tasks (momtasks.py on the PC, app.mom_tasks in colt-web).

The deck fixture is a real .pptx ZIP written with the stdlib, in the SAME layout make_deck.py
produces (positioned text boxes, no table), measured from the 21 Dec Valery Levchenko deck. Its
file names run AGAINST the slide order, so a reader that trusts names over presentation.xml fails. Kaneo is a fake that
answers in the shapes of its v2.49.0 OpenAPI routes. No network, no droplet.
"""
import ast
import json
import os
import sys
import zipfile
from xml.sax.saxutils import escape

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))

import momtasks  # noqa: E402
import pctask  # noqa: E402
from app import mom_tasks  # noqa: E402

FOOT = "S4BIZ GROUP · VALERY LEVCHENKO · CONFIDENTIAL · 21 DECEMBER 2026"
ROWS = [("EVGENY", "Build the demo environment.", "BEFORE 4 JAN"),
        ("VALERY", "Load synthetic data into the demo.", "THIS WEEK"),
        ("OUTREACH LEAD", "Start outreach and log it in the CRM.", "FROM 4 JAN")]


P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _sp(left, top, text):
    paras = "".join('<a:p><a:r><a:t>%s</a:t></a:r></a:p>' % escape(line) for line in text.split("\n"))
    return ('<p:sp><p:spPr><a:xfrm><a:off x="%d" y="%d"/><a:ext cx="2000000" cy="222024"/></a:xfrm></p:spPr>'
            '<p:txBody><a:bodyPr/>%s</p:txBody></p:sp>' % (left, top, paras))


def _slide(boxes):
    return ('<?xml version="1.0" encoding="UTF-8"?><p:sld xmlns:p="%s" xmlns:a="%s"><p:cSld><p:spTree>%s'
            '</p:spTree></p:cSld></p:sld>' % (P, A, "".join(_sp(*b) for b in boxes))).encode("utf-8")


def _deck(path, rows=ROWS, continued=()):
    slides = [[(502920, 457200, "WHO DOES WHAT: COVER, NOT AN ACTION SLIDE"), (502920, 6437376, FOOT)]]
    for title, rws in (("MINUTES · ACTION ITEMS", rows), ("MINUTES · ACTION ITEMS · CONTINUED", continued)):
        if not rws:
            continue
        b = [(502920, 457200, title), (457200, 749808, "WHO DOES WHAT\nNEXT."),
             (502920, 2194560, "OWNER"), (2880360, 2194560, "ACTION"), (9948672, 2194560, "DUE")]
        for i, (o, a, d) in enumerate(rws):
            top = 2596896 + i * 450624
            b += [(502920, top, o), (2880360, top, a), (9948672, top, d)]
        b += [(502920, 6437376, FOOT), (10908792, 6437376, ">> 04")]
        slides.append(b)
    n = len(slides)
    files = ["slide%d.xml" % (n - i) for i in range(n)]          # names run backwards on purpose
    with zipfile.ZipFile(str(path), "w") as z:
        z.writestr("ppt/presentation.xml", '<p:presentation xmlns:p="%s" xmlns:r="%s"><p:sldIdLst>%s</p:sldIdLst>'
                   '</p:presentation>' % (P, R, "".join('<p:sldId id="%d" r:id="rId%d"/>' % (256 + i, i) for i in range(n))))
        z.writestr("ppt/_rels/presentation.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
                   % "".join('<Relationship Id="rId%d" Target="slides/%s"/>' % (i, f) for i, f in enumerate(files)))
        for f, b in zip(files, slides):
            z.writestr("ppt/slides/" + f, _slide(b))
    return str(path)


# ------------------------------------------------------------------ reading the delivered deck

def test_every_row_of_the_action_slides_and_nothing_else(tmp_path):
    p = _deck(tmp_path / "S4biz_ValeryLevchenko_MOM_2026-12-21_EN.pptx",
              continued=[("EVGENY", "Approach telcos.", "JANUARY")])
    meta, items = momtasks.read_deck(p)
    assert meta == {"deck": os.path.basename(p), "client": "Valery Levchenko", "date": "2026-12-21"}
    assert [(i["owner"], i["action"], i["due_text"]) for i in items] == ROWS + [("EVGENY", "Approach telcos.", "JANUARY")]
    assert all(">>" not in i["action"] and "S4BIZ GROUP" not in i["action"] for i in items)
    assert [i["due"] for i in items] == ["2027-01-04", None, "2027-01-04", None]
    assert [i["slide"] for i in items] == [2, 2, 2, 3], "slide order must come from presentation.xml"


@pytest.mark.parametrize("text,want", [
    ("BEFORE 4 JAN", "2027-01-04"), ("4 JAN", "2027-01-04"), ("28 DEC", "2026-12-28"),
    ("15 January 2027", "2027-01-15"), ("2027-02-01", "2027-02-01"),
    ("THIS WEEK", None), ("JANUARY", None), ("TBD", None), ("", None), ("31 FEB", None)])
def test_a_due_date_is_set_only_when_the_slide_names_a_day(text, want):
    import datetime
    assert momtasks.parse_due(text, datetime.date(2026, 12, 21)) == want


def test_the_key_survives_a_rebuilt_deck_and_changes_with_the_words(tmp_path):
    a = momtasks.read_deck(_deck(tmp_path / "S4biz_X_MOM_2026-12-21_EN.pptx"))[1]
    b = momtasks.read_deck(_deck(tmp_path / "S4biz_X_MOM_2026-12-21_EN_2.pptx"))[1]
    assert [i["key"] for i in a] == [i["key"] for i in b], "a _2 rebuild would duplicate every task"
    c = momtasks.read_deck(_deck(tmp_path / "S4biz_X_MOM_2026-12-21_EN_3.pptx",
                                 rows=[("EVGENY", "Build the demo environment today.", "4 JAN")]))[1]
    assert c[0]["key"] != a[0]["key"]


def test_a_deck_with_no_action_slide_is_named_not_skipped(tmp_path):
    _deck(tmp_path / "S4biz_Y_MOM_2026-12-21_EN.pptx", rows=[])
    (tmp_path / "notes.pptx").write_bytes(b"not a deck")
    decks, problems = momtasks.collect(str(tmp_path))
    assert len(decks) == 1 and decks[0]["items"] == []
    assert any("no ACTION slide" in p for p in problems)


def test_one_ssh_session_and_the_content_rides_on_stdin(tmp_path):
    seen = {}

    class R:
        returncode, stdout, stderr = 0, b"mom_tasks: ok created 3", b""

    def runner(cmd, **kw):
        seen.update(cmd=cmd, input=kw.get("input"))
        return R()
    decks = [dict(momtasks.read_deck(_deck(tmp_path / "S4biz_Z_MOM_2026-12-21_EN.pptx"))[0],
                  items=momtasks.read_deck(str(tmp_path / "S4biz_Z_MOM_2026-12-21_EN.pptx"))[1])]
    ok, _ = momtasks.push(decks, runner=runner, ssh_cmd=["ssh"], target="root@x")
    assert ok
    assert seen["cmd"][-1] == "docker exec -i colt-web python3 -m app.mom_tasks"
    assert "demo" not in " ".join(seen["cmd"]), "deck content in argv"
    assert json.loads(seen["input"])["decks"][0]["items"][0]["action"] == ROWS[0][1]


# ------------------------------------------------------------------ colt-web half

class Kaneo:
    """Answers like Kaneo v2.49.0: /workspace, /project, /task/tasks/{id}, /task/import/{id}."""

    def __init__(self, workspaces=({"id": "w1", "name": "S4biz"},), projects=(), fail_titles=()):
        self.ws, self.projects, self.fail = list(workspaces), list(projects), set(fail_titles)
        self.calls, self.imported = [], []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path, body))
        if path == "/workspace":
            return 200, self.ws
        if path.startswith("/project?workspaceId="):
            return 200, self.projects
        if method == "POST" and path == "/project":
            p = {"id": "p-mom", "name": body["name"], "slug": body["slug"]}
            self.projects.append(p)
            return 200, p
        if path.startswith("/task/tasks/"):
            return 200, {"data": {"columns": [
                {"slug": "done", "isFinal": True, "position": 3},
                {"slug": "in-progress", "isFinal": False, "position": 1},
                {"slug": "to-do", "isFinal": False, "position": 0}]}}
        if path.startswith("/task/import/"):
            out = []
            for t in body["tasks"]:
                ok = t["title"] not in self.fail
                out.append({"success": ok, "task": {"id": "t%d" % len(self.imported)}} if ok else {"success": False, "error": "x"})
                if ok:
                    self.imported.append(t)
            return 200, {"results": {"total": len(out), "successful": sum(o["success"] for o in out),
                                     "failed": sum(not o["success"] for o in out), "tasks": out}}
        return 404, {"message": "no route " + path}


def _payload(tmp_path):
    p = _deck(tmp_path / "S4biz_ValeryLevchenko_MOM_2026-12-21_EN.pptx")
    meta, items = momtasks.read_deck(p)
    return {"decks": [dict(meta, items=items)], "drive_folder": momtasks.DRIVE_MOM_FOLDER}


def test_tasks_are_created_once_assigned_to_the_admin_in_the_first_open_column(tmp_path):
    k, led, lines = Kaneo(), {}, []
    pl = _payload(tmp_path)
    assert mom_tasks.run(pl, "KEY", call=k, ledger=led, save=lambda x: None,
                         who="admin@example.org", out=lines.append) == 0
    assert len(k.imported) == 3 and all(t["userId"] == "admin@example.org" for t in k.imported)
    assert {t["status"] for t in k.imported} == {"to-do"}, "the first OPEN column, by position"
    assert k.imported[0]["title"] == "EVGENY: Build the demo environment."
    assert k.imported[0]["dueDate"].startswith("2027-01-04") and "dueDate" not in k.imported[1]
    assert "mom-key: " + pl["decks"][0]["items"][0]["key"] in k.imported[0]["description"]
    assert ("POST", "/project") in [(m, p) for m, p, _ in k.calls], "the MOM project was not created"
    assert "mom_tasks: ok created 3" in lines[-1]
    before = len(k.calls)
    assert mom_tasks.run(pl, "KEY", call=k, ledger=led, save=lambda x: None,
                         who="admin@example.org", out=lines.append) == 0
    assert len(k.imported) == 3 and len(k.calls) == before, "the second run touched Kaneo"
    assert "nothing new" in lines[-1]


def test_an_existing_project_is_reused(tmp_path):
    k = Kaneo(projects=[{"id": "p9", "name": "MOM", "slug": "mom"}])
    mom_tasks.run(_payload(tmp_path), "KEY", call=k, ledger={}, save=lambda x: None, who="a@b.co", out=lambda s: None)
    assert ("POST", "/project") not in [(m, p) for m, p, _ in k.calls]
    assert any(p == "/task/import/p9" for _, p, _ in k.calls)


def test_a_refused_task_stays_out_of_the_ledger_so_the_next_run_retries(tmp_path):
    k = Kaneo(fail_titles={"VALERY: Load synthetic data into the demo."})
    led, lines = {}, []
    rc = mom_tasks.run(_payload(tmp_path), "KEY", call=k, ledger=led, save=lambda x: None, who="a@b.co", out=lines.append)
    assert rc == 1 and len(led) == 2 and "failed 1" in lines[-1] and lines[-1].startswith("mom_tasks: FAILED")


def test_no_key_creates_nothing_and_says_how_to_fix_it(tmp_path):
    k, lines = Kaneo(), []
    rc = mom_tasks.run(_payload(tmp_path), "", call=k, ledger={}, save=lambda x: None, who="a@b.co", out=lines.append)
    assert rc == 1 and k.calls == []
    assert "set_secret.py KANEO_API_KEY" in lines[-1] and "3 task(s) waiting" in lines[-1]


def test_two_workspaces_and_no_choice_is_a_refusal_not_a_guess(tmp_path, monkeypatch):
    monkeypatch.delenv("KANEO_WORKSPACE", raising=False)
    k, lines = Kaneo(workspaces=[{"id": "w1", "name": "A"}, {"id": "w2", "name": "B"}]), []
    assert mom_tasks.run(_payload(tmp_path), "KEY", call=k, ledger={}, save=lambda x: None,
                         who="a@b.co", out=lines.append) == 1
    assert "KANEO_WORKSPACE" in lines[-1] and k.imported == []
    monkeypatch.setenv("KANEO_WORKSPACE", "B")
    assert mom_tasks.run(_payload(tmp_path), "KEY", call=k, ledger={}, save=lambda x: None,
                         who="a@b.co", out=lines.append) == 0
    assert any(p == "/project?workspaceId=w2" for _, p, _ in k.calls)


def test_the_assignee_is_the_committed_admin_and_no_address_is_in_the_code(monkeypatch):
    monkeypatch.delenv("MOM_ASSIGNEE", raising=False)
    import colt_auth
    assert mom_tasks.assignee() == sorted(colt_auth.ADMIN_EMAILS)[0]
    src = open(mom_tasks.__file__, encoding="utf-8").read()
    assert "s4biz.io" not in src


def test_the_ledger_is_written_atomically(tmp_path):
    p = str(tmp_path / "tasks" / "mom_ledger.json")
    mom_tasks.save_ledger({"k": {"deck": "d"}}, p)
    assert mom_tasks.load_ledger(p) == {"k": {"deck": "d"}}
    assert os.listdir(tmp_path / "tasks") == ["mom_ledger.json"]


# ------------------------------------------------------------------ wiring

def test_no_model_is_called_on_either_half():
    for path in (os.path.join(ROOT, "momtasks.py"), mom_tasks.__file__):
        tree = ast.parse(open(path, encoding="utf-8").read())
        mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert not mods & {"enrich", "openai", "anthropic", "llm_meter"}, path


def test_ship_runs_it_after_every_release():
    tree = ast.parse(open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read())
    calls = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and "momtasks.py" in ast.unparse(n)]
    assert calls, "ship.py must run momtasks.py"


def test_the_hourly_pc_task_does_not_reinstall_itself():
    xml = pctask.task_xml("d", r"C:\Py\pythonw.exe", r"C:\x\momtasks.py", "--no-install", "00:50", hourly=True)
    assert "<Interval>PT1H</Interval>" in xml and '"C:\\x\\momtasks.py" --no-install' in xml
    assert "<StartWhenAvailable>true</StartWhenAvailable>" in xml
    seen = {}

    class R:
        returncode, stdout, stderr = 0, b"SUCCESS", b""

    def runner(cmd, **kw):
        seen["cmd"] = cmd
        return R()
    assert "every hour at :50" in momtasks.install_task(runner=runner, is_windows=True)
    assert seen["cmd"][:4] == ["schtasks", "/Create", "/TN", momtasks.PC_TASK]
