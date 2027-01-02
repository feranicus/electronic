"""The three architecture documents are generated from the code, and every ship refreshes them.

Operator, 21 Dec 2026: "always 3 documents: Visio diagram in SVG, white paper in doc and md ... we
keep adding all the time things". A hand-drawn diagram is wrong a week later; these tests prove the
generator reads its facts from their ONE HOME and that ship.py runs it before every commit.
"""
import ast
import os
import re
import sys
import xml.dom.minidom

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "docs", "architecture"))
import archgen  # noqa: E402

F = archgen.measure()


def test_facts_come_from_their_one_home():
    sys.path.insert(0, ROOT)
    import estate
    assert F["models"] == archgen._list_literal(
        os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts", "enrich.py"), "_FALLBACKS")
    assert len(F["models"]) == 4
    assert F["live"] == sorted(estate.LIVE)
    assert F["routes"] > 40 and "main.py" in F["routes_by_file"]
    assert F["tests"] > 50 and F["deck_builders"] and F["perseus"]


def test_the_svg_is_valid_and_names_what_it_measured():
    svg = archgen.render_svg(F)
    xml.dom.minidom.parseString(svg.encode("utf-8"))           # well-formed, or a browser shows nothing
    for m in F["models"]:
        assert m in svg
    for h in F["live"]:
        assert h in svg
    assert "videodead-caddy-1" in svg and "64.225.108.200" in svg
    # flows are drawn BEHIND the boxes (never over a word) and explained in the legend
    assert svg.index("<path d='M") < svg.index("Users (browser")
    assert "Flows (numbered badges" in svg


def test_the_white_paper_has_a_generated_facts_block_and_it_round_trips(tmp_path, monkeypatch):
    md = open(archgen.MD, encoding="utf-8").read()
    assert archgen.BEGIN in md and archgen.END in md
    p = tmp_path / "W.md"
    p.write_bytes(("# t\n\nnarrative stays\n\n%s\nold\n%s\n\ntail stays\n" % (archgen.BEGIN, archgen.END)).encode())
    monkeypatch.setattr(archgen, "MD", str(p))
    stale, new = archgen.update_md(F)
    assert stale and "narrative stays" in new and "tail stays" in new and "old" not in new.split(archgen.BEGIN)[1]
    assert "`enrich._FALLBACKS`" in new
    stale2, _ = archgen.update_md(F, check=True)
    assert stale2 is False, "a second run with the same facts must not be stale (no churn)"


def test_unmeasurable_facts_say_so_instead_of_guessing():
    f = dict(F, running=None, stagegate=None, cve=None)
    md = archgen.facts_md(f)
    assert "n/a (no scan on this machine)" in md and "| Staging gate | n/a |" in md


def test_ship_refreshes_the_documents_before_the_commit():
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    fn = {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
    assert '"archgen.py"' in fn["refresh_documents"]
    assert "if not DRY and not GATES_OFFLINE:" in fn["refresh_documents"], "never in CI or a dry run"
    assert fn["main"].index("refresh_documents()") < fn["main"].index("do_git("), "before the commit that carries them"
    assert fn["do_road"].index("refresh_documents()") < fn["do_road"].index("flow.run(message)")
    # three people regenerating the same three files in every branch would conflict on every merge
    assert fn["do_road"].index("if owner:") < fn["do_road"].index("refresh_documents()")


def test_the_generator_is_stdlib_except_word():
    tree = ast.parse(open(os.path.join(ROOT, "docs", "architecture", "archgen.py"), encoding="utf-8").read())
    top = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))]
    mods = {a.name.split(".")[0] for n in top for a in getattr(n, "names", [])} | \
        {(n.module or "").split(".")[0] for n in top if isinstance(n, ast.ImportFrom)}
    assert mods <= {"ast", "datetime", "glob", "html", "json", "os", "re", "subprocess", "sys"}, mods
    req = open(os.path.join(ROOT, "docs", "architecture", "requirements.txt"), encoding="utf-8").read()
    assert re.search(r"^python-docx==\d", req, re.M), "the one extra dependency is pinned"


# ---------------------------------------------------------------- versions and the change log
# Operator, 30 Dec 2026: "the architecture file is rewritten to the same file all the time ... each time
# new version and updated architecture and separate log what changed".

def _docs(tests=122, extra_section="", box="Joplin"):
    f = dict(F, generated="2026-12-30 10:00 UTC", commit="abc1234", commit_date="2026-12-30", version=None)
    md = "# t\n\n## 9. Business tools\n\n- CRM\n%s\n%s\n" % (extra_section, archgen.facts_md(f))
    md = md.replace("| Test files | %d |" % F["tests"], "| Test files | %d |" % tests)
    cv = archgen.Canvas(400)
    cv.box("a", 0, 0, 300, "CRM", ["line"], "#000")
    if box:
        cv.box("b", 0, 60, 300, box, ["line"], "#000")
    svg = cv.svg(200)
    return f, {archgen.SNAP[0]: md, archgen.SNAP[1]: svg, archgen.SNAP[2]: svg}


def _isolate(tmp_path, monkeypatch):
    monkeypatch.setattr(archgen, "VERSIONS", str(tmp_path / "versions"))
    monkeypatch.setattr(archgen, "CHANGELOG", str(tmp_path / "CHANGELOG.md"))
    monkeypatch.setattr(archgen, "_committed", lambda new: ({}, ""))   # no git, as on the CI runner


def test_a_version_is_frozen_and_logged_only_when_the_substance_moves(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    f, new = _docs()
    assert archgen.next_version(new) == 1
    assert archgen.cut_version(f, new) == "v001_2026-12-30"
    for n in archgen.SNAP:      # the copy is self-contained: the white paper's diagram links resolve beside it
        assert (tmp_path / "versions" / "v001_2026-12-30" / n).read_bytes().decode("utf-8") == new[n]
    # the generation stamp (time, commit) alone is NOT a new version
    f2 = dict(f, generated="2026-12-31 09:00 UTC", commit="def5678")
    _, same = _docs()
    same = {k: v.replace("2026-12-30 10:00 UTC", "2026-12-31 09:00 UTC").replace("abc1234", "def5678")
            for k, v in same.items()}
    assert archgen.next_version(same) == 1 and archgen.cut_version(f2, same) is None
    assert len(archgen.versions()) == 1
    # the same version cut again (a repeated or retried run) is never logged twice
    import shutil
    shutil.rmtree(str(tmp_path / "versions" / "v001_2026-12-30"))
    archgen.cut_version(f, new)
    assert (tmp_path / "CHANGELOG.md").read_bytes().decode("utf-8").count("## v001 ") == 1


def test_the_change_log_names_what_changed_newest_first(tmp_path, monkeypatch):
    _isolate(tmp_path, monkeypatch)
    f, v1 = _docs()
    archgen.cut_version(f, v1)
    f2, v2 = _docs(tests=999, extra_section="\n## 18. Joplin\n\nprivate notes", box="Estate agent")
    f2["generated"] = "2026-12-31 09:00 UTC"
    assert archgen.next_version(v2) == 2
    assert archgen.cut_version(f2, v2, "weekly review") == "v002_2026-12-31"
    log = (tmp_path / "CHANGELOG.md").read_bytes().decode("utf-8")
    assert log.index("## v002") < log.index("## v001"), "newest first"
    entry = log.split("## v001")[0]
    assert "| Test files | %d | 999 |" % 122 in entry, entry
    assert "**18. Joplin**: new section" in entry
    assert "new box 'Estate agent'" in entry and "box removed 'Joplin'" in entry
    assert "**Summary:** weekly review" in entry and "Compared with v001_2026-12-30" in entry
    assert "| Model chain |" not in entry, "an unchanged fact is not a change"


def test_the_white_paper_carries_its_version_and_a_new_number_is_not_ignored():
    f = dict(F, version=7)
    assert "Version v007" in archgen.facts_md(f) and "Version v" not in archgen.facts_md(dict(F, version=None))
    src = open(os.path.join(ROOT, "docs", "architecture", "archgen.py"), encoding="utf-8").read()
    main = {n.name: ast.get_source_segment(src, n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}["main"]
    assert main.index("next_version(") < main.index("update_md(f)") < main.index("cut_version("), \
        "the number is measured before the white paper is written, the copy is frozen after"


# ---- every part, at every release (archparts.py, 30 Dec 2026): Jev was live and the diagram did not know it ----
import archparts as AP  # noqa: E402


@pytest.fixture()
def repo(tmp_path):
    """A tiny repository with the same folders."""
    def put(path, text):
        p = tmp_path / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode())
    put(AP.ENGINE + "/enrich.py", '"""enrich.py - writes the prose of a report, with four models."""\n_FALLBACKS = ["deepseek-x", "b"]\n')
    put(AP.APP + "/store.py", '"""store.py - keeps the jobs of a person in a small database."""\n')
    put("docs/decisions/2026-12-judge.md", "# The judge\nA judge reads every report now.\n")
    return tmp_path, put, str(tmp_path / "parts.json")


def test_a_new_part_is_found_without_anybody_remembering_it(repo):
    root, put, store = repo
    _, r = AP.refresh(None, root=str(root), store=store)
    assert len(r["new"]) == 2
    put(AP.ENGINE + "/judge.py", '"""judge.py - a small judge that answers yes or no about a finding."""\nimport os\nMODEL = os.environ.get("J_MODEL", "judge-1.0")\n')
    put(AP.APP + "/deep/__init__.py", '"""deep - the second and longer look at a company."""\n')
    put("deploy/sign/agent.py", '"""sign - signs documents for the whole team."""\n')
    d, r = AP.refresh(None, root=str(root), store=store, commit="abc")
    assert set(r["new"]) == {"engine:judge.py", "model:judge-1.0", "app:deep/", "agent:sign/"}, r
    p = d["parts"]["engine:judge.py"]
    assert p["text"] == "a small judge that answers yes or no about a finding." and AP.is_new(p) and p["by"] == "code"
    assert not AP.is_new(d["parts"]["app:store.py"]), "the first filling is no news"
    assert "judge.py" in d["history"][0]["lines"][0] and d["history"][0]["after"] == "abc"
    before = open(store, "rb").read()
    _, r = AP.refresh(None, root=str(root), store=store)
    assert not r["new"] + r["changed"] + r["gone"] and open(store, "rb").read() == before, "no churn"
    os.remove(os.path.join(str(root), AP.ENGINE, "judge.py"))
    d, r = AP.refresh(None, root=str(root), store=store)
    assert set(r["gone"]) == {"engine:judge.py", "model:judge-1.0"} and "Gone" in d["history"][0]["lines"][0]


def test_the_model_writes_and_code_decides_what_is_printed(repo):
    root, put, store = repo
    AP.refresh(None, root=str(root), store=store)
    put(AP.ENGINE + "/judge.py", '"""judge.py - a small judge, sure from 80 percent on."""\n')
    put(AP.ENGINE + "/other.py", '"""other.py - looks up the country of a company."""\n')
    asked = []

    def ask(prompt):
        asked.append(prompt)
        if '"parts"' in prompt:
            return {"parts": {"engine:judge.py": "Answers yes or no about a finding when it is 80 percent sure.",
                              "engine:other.py": "Works with ghost.py to look up 99 countries.", "engine:invented.py": "Does not exist at all."}}
        return {"changes": ["A judge reads every report now.", "It is 42 times faster than before.", "See https://evil.example for more of it."]}
    ask.model = "deepseek-x"
    d, r = AP.refresh(ask, root=str(root), store=store)
    P = d["parts"]
    assert P["engine:judge.py"]["text"].startswith("Answers yes") and P["engine:judge.py"]["by"] == "deepseek-x"
    assert P["engine:other.py"]["text"] == "looks up the country of a company. " .strip() and P["engine:other.py"]["by"] == "code"
    assert "engine:invented.py" not in P and any("ghost.py" in x for x in r["refused"])
    assert d["history"][0]["lines"] == ["A judge reads every report now."] and "A judge reads every report now" in asked[-1]


def test_a_dead_model_leaves_no_hole_and_is_asked_again_next_time(repo):
    root, put, store = repo

    def dead(prompt):
        raise TimeoutError("no answer")
    d, _ = AP.refresh(dead, root=str(root), store=store)
    assert all(p["text"] and p["by"] == "code" for p in d["parts"].values())

    def ask(prompt):
        return {"parts": {"app:store.py": "Keeps the jobs of each person in a small database."}}
    ask.model = "deepseek-x"
    d, _ = AP.refresh(ask, root=str(root), store=store)
    assert d["parts"]["app:store.py"]["by"] == "deepseek-x"


def test_the_model_has_only_so_much_time(repo):
    root, put, store = repo
    n = []
    clock = iter([0] + [AP.WALL_S + 1] * 50)
    AP.refresh(lambda p: n.append(p) or {}, root=str(root), store=store, clock=lambda: next(clock))
    assert not n


def test_the_diagram_and_the_paper_show_every_part_of_this_repository():
    data = AP.load()
    svg = archgen.render_svg(dict(F, parts=data))
    xml.dom.minidom.parseString(svg.encode("utf-8"))
    paper = AP.md(data, "nothing")
    for k in data["parts"]:
        assert k.split(":", 1)[1] in svg and "`%s`" % k.split(":", 1)[1] in paper, k
    for must in ("jev.py", "deep/", "campaign/", "sign/", "langgraph"):
        assert must in svg, must
    assert F["jev"] in svg and "campaign/api.py" in F["routes_by_file"]


def test_no_model_is_asked_in_the_gate(monkeypatch):
    sys.path.insert(0, os.path.join(ROOT, *AP.ENGINE.split("/")))
    import enrich
    monkeypatch.setattr(enrich, "KEY", "a key is here")
    monkeypatch.setenv("SHIP_GATES_OFFLINE", "1")
    assert AP.deepseek() is None
    monkeypatch.delenv("SHIP_GATES_OFFLINE")
    seen = []
    monkeypatch.setattr(enrich, "_call", lambda text, model=None, timeout=None: seen.append((text, model)) or ('{"parts": {}}', {}))
    ask = AP.deepseek()
    assert ask("hello") == {"parts": {}} and seen == [("hello", ask.model)]
    assert ask.model == next(m for m in F["models"] if m.startswith("deepseek")), "the deepseek of the chain, never typed here"


# ---------------------------------------------------------------- the business process
# Operator, 30 Dec 2026: "Why the business logic is not on the architecture? like for jobhw.org, where is documento?!!!"

def _pictured():
    import html
    return re.sub(r"\s+", " ", " ".join(html.unescape(t) for t in re.findall(r">([^<>]+)</text>", archgen.render_svg(F))))


def test_the_business_process_stands_on_top_with_every_step_and_documenso_by_name():
    import archflow
    pic = _pictured()
    assert pic.index("THE BUSINESS PROCESS") < pic.index("STEP 6 IN DETAIL") < pic.index("PRODUCTION DROPLET")
    for _, _, steps in archflow.bands():
        assert len(steps) >= 9
        for t, lines, ai, who, _, _ in steps:
            assert t in pic and lines and ai and who, t
    assert "DOCUMENSO, sign.herkos.net" in pic and "DOCUMENSO - signing" in pic
    assert pic.count("AI: ") >= 18 and pic.count("Decides: ") >= 18


def test_the_stages_are_the_process_map_word_for_word():
    import archflow
    codes = [s[1] for _, _, st in archflow.stages() for s in st]
    assert codes == ["R%d" % i for i in range(1, 7)] + ["H%d" % i for i in range(10)] + ["P%d" % i for i in range(11)]
    text = archflow.md(F)
    for _, _, st in archflow.stages():
        for s in st:
            assert "%s %s" % (s[1], s[2]) in text
    pink = {s[1] for _, _, st in archflow.stages() for s in st if archflow.signs(s)}
    assert {"R2", "R4", "H2", "H5", "H7", "P2", "P4", "P7"} <= pink and not {"H0", "H8", "P0", "P5", "P9", "P10"} & pink


def test_every_file_the_process_names_exists():
    import archflow
    missing = [p for _, _, steps in archflow.bands() for s in steps for p in s[5] if not os.path.exists(os.path.join(ROOT, p))]
    assert not missing, missing


def test_the_white_paper_carries_the_same_process():
    import archflow
    md = open(archgen.MD, encoding="utf-8").read()
    assert archflow.md(F).split("\n") == (archflow.B1 + md.split(archflow.B1, 1)[1].split(archflow.E1, 1)[0]
                                          + archflow.E1).replace("\r\n", "\n").split("\n")


# ---------------------------------------------------------------- the business steps renew themselves (30 Dec 2026)
def _flow(tmp_path, digest="1", more=()):
    import archflow as F
    ps = {f: {"path": f, "digest": digest, "text": "Does the work of this file for the customer.", "since": ""} for b in F.BANDS for s in b[2] for f in s[5]}
    ps.update({p: {"path": p, "digest": "n", "text": t, "since": "2027-01-02"} for p, t in more})
    return F, ps, str(tmp_path / "process.json")


def test_a_step_is_written_again_when_its_parts_change_and_only_then(tmp_path):
    F, ps, store = _flow(tmp_path)
    asked = []

    def ask(prompt):
        asked.append(prompt)
        return {"lines": ["Now a robot calls the partner and asks for a day.", "The meeting stands in the calendar of both."]}
    assert F.renew(ps, ask, AP.sound, store) == [] and not asked, "the first run keeps the words of a person"
    assert F.bands(store)[0][2][1][1] == F.CUSTOMER[2][1][1]
    before = open(store, "rb").read()
    assert F.renew(ps, ask, AP.sound, store) == [] and not asked and open(store, "rb").read() == before, "no churn"
    f = F.CUSTOMER[2][3][5][0]
    ps[f] = dict(ps[f], digest="2")
    assert F.renew(ps, None, AP.sound, store) == [], "without a model the old words stay"
    got = F.renew(ps, ask, AP.sound, store)
    assert "customer: " + F.CUSTOMER[2][3][0] in got and "robot" in F.bands(store)[0][2][3][1][0]
    assert F.renew(ps, ask, AP.sound, store) == []


@pytest.mark.parametrize("lines", [["one line that is alone here"], ["See https://evil.example now", "and a second line here"], ["It saves 4711 hours a year.", "and a second line here"], []])
def test_bad_words_never_reach_the_picture(tmp_path, lines):
    F, ps, store = _flow(tmp_path)
    F.renew(ps, None, AP.sound, store)
    ps = {k: dict(v, digest="2") for k, v in ps.items()}
    assert F.renew(ps, lambda p: {"lines": lines}, AP.sound, store) == []
    assert [s[1] for s in F.bands(store)[0][2]] == [s[1] for s in F.CUSTOMER[2]]


def test_a_new_part_finds_its_step_by_itself(tmp_path):
    F, ps, store = _flow(tmp_path)
    F.renew(ps, None, AP.sound, store)
    new, room, odd = F.APP + "phonecall.py", F.APP + "cleaner.py", F.APP + "odd.py"
    _, ps, _ = _flow(tmp_path, more=((new, "Calls a partner."), (room, "Cleans old logs."), (odd, "Something.")))
    step = "customer: " + F.CUSTOMER[2][3][0]

    def ask(prompt):
        if "NEW PARTS" in prompt:
            return {"parts": {new: step, room: "none", odd: "a step nobody knows", "../../etc/passwd": step}}
        return {"lines": ["A partner gets a call from us.", "A day for the meeting is found."]}
    assert F.renew(ps, ask, AP.sound, store) == [step]
    b = F.bands(store)[0][2]
    assert new in b[3][5] and "call" in b[3][1][0] and not any(room in s[5] or odd in s[5] for s in b)
    assert set(F._load(store)["placed"]) == {new, room}


def test_the_words_of_a_person_win_again_when_he_edits_a_step(tmp_path, monkeypatch):
    F, ps, store = _flow(tmp_path)
    F.renew(ps, None, AP.sound, store)
    F.renew({k: dict(v, digest="2") for k, v in ps.items()}, lambda p: {"lines": ["Words of a model stand here.", "And here a second line."]}, AP.sound, store)
    assert "model" in F.bands(store)[0][2][3][1][0]
    s = F.CUSTOMER[2][3]
    mine = (F.CUSTOMER[0], F.CUSTOMER[1], F.CUSTOMER[2][:3] + [(s[0], ["edited by a person"]) + s[2:]] + F.CUSTOMER[2][4:])
    monkeypatch.setattr(F, "CUSTOMER", mine)
    monkeypatch.setattr(F, "BANDS", (mine, F.ASSESSMENT))
    assert F.bands(store)[0][2][3][1] == ["edited by a person"]


def test_the_picture_shows_what_is_new_and_the_alarm_watch():
    f = archgen.measure()
    f["parts"] = {"parts": {}, "history": [{"date": "2027-01-02", "after": "", "lines": ["A new watch looks after big companies."], "new": [], "changed": [], "gone": []}]}
    svg = archgen.render_svg(f)
    import archflow
    f2 = {"parts": {"parts": {"app:w.py": {"text": "Watches the gate."}}, "history": [{"date": "2027-01-02", "lines": ["New: w.py"], "new": ["app:w.py"]}]}}
    assert archflow.news(f2) == [("2027-01-02", "w.py: Watches the gate.")]
    assert "WHAT IS NEW" in svg and "A new watch looks after big companies." in svg and "WATCH THE WORLD" in svg
    src = open(os.path.join(ROOT, "docs", "architecture", "archgen.py"), encoding="utf-8").read()
    main = src[src.index("def main("):]
    assert main.index("archflow.renew(") < main.index("render_svg(f), render_road(f)"), "renewed after the picture was drawn is one release late"


def test_every_job_with_a_graph_draws_its_own_process():
    """2 Jan 2027: the red alerts ran live and the picture of the business process did not know them."""
    import archflow
    fl = archflow.flows()
    assert {f for f in archflow.graphs() if f not in archflow.ELSEWHERE} == {p.split("backend/app/", 1)[1] for _t, _a, _s, p in fl}
    red = next(s for t, _a, s, _p in fl if t.startswith("RED ALERTS"))
    assert [x[4] for x in red].count(True) == 9 and red[0][0] == "COLLECT" and any("Jev" in x[2] for x in red) and red[-3][0] == "A PERSON DECIDES"
    for t, about, steps, _p in fl:
        for name, lines, ai, who, _in in steps:
            assert name and ai and who and lines and all(len(x.split()) <= 26 and "\u2014" not in x for x in lines), (t, name)
    f = dict(F)

    svg, text = archgen.render_svg(f), archflow.md(f)
    for t, _a, _s, _p in fl:
        assert archgen.esc(t) in svg, t
    assert "Red alerts in detail" in text and "Mail reputation in detail" in text and "outside the graph" in text


def test_a_graph_without_words_stops_the_build(tmp_path):
    import archflow
    import pytest
    d = tmp_path / "webapp" / "backend" / "app"
    d.mkdir(parents=True)
    (d / "new.py").write_text("STEPS = ('a', 'b')\nsteps.run(x, y)\n", encoding="utf-8")
    with pytest.raises(ValueError, match="add FLOW"):
        archflow.flows(str(tmp_path))
    (d / "new.py").write_text("STEPS = ('a', 'b')\nFLOW = {'title': 't', 'about': 'a', 'before': [], 'who': {'a': [['x'], 'no AI', 'code']}, 'after': []}\nsteps.run(x, y)\n", encoding="utf-8")
    with pytest.raises(ValueError, match="same steps"):
        archflow.flows(str(tmp_path))
