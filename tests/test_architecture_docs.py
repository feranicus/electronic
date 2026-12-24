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
