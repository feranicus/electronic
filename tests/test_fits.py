"""The files of a release have to fit together, and a crash must not be reported as an open door (release #56, 2 Jan 2027)."""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "deploy", "pipeline"))
import fits  # noqa: E402


def tree(folder, files):
    for n, t in files.items():
        p = folder / "app" / n
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(t, encoding="utf-8")
    return fits.check(str(folder), (("app",),))


def test_the_files_of_this_release_fit_together():
    assert fits.check() == []


def test_an_old_neighbour_is_found_without_running_anything(tmp_path):
    bad = tree(tmp_path / "1", {"mind.py": "from .ways import KINDS, OLD\nraise SystemExit('never run')\n", "ways.py": "OLD = 1\n"})
    assert len(bad) == 1 and "takes KINDS from" in bad[0] and "ways.py" in bad[0]
    assert "this file is not there" in tree(tmp_path / "2", {"mind.py": "from .gone import X\n"})[0]
    assert "can not be read" in tree(tmp_path / "3", {"mind.py": "def (\n"})[0]


def test_what_is_right_is_not_reported(tmp_path):
    a = "from . import b, sub\nfrom .sub import c\nfrom .sub.c import f\nfrom .b import one, two, path\nfrom .lazy import anything\nimport os\nfrom json import dumps\n"
    assert tree(tmp_path, {"__init__.py": "", "a.py": a, "b.py": "import os.path as path\ntry:\n    one = 1\nexcept OSError:\n    one = 2\nfor two in (1,):\n    pass\n",
                           "sub/__init__.py": "", "sub/c.py": "def f():\n    pass\n", "abc.py": "", ".venv/x.py": "from .gone import y\n", "a2.py": "from abc import ABC\n", "lazy.py": "def __getattr__(n):\n    return 1\n"}) == []


def test_an_event_of_the_board_reaches_the_log(monkeypatch):
    sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
    from app import pipeline, telemetry
    got = []
    monkeypatch.setattr(telemetry, "emit", lambda **k: got.append(k))
    pipeline._log(evt="pipeline_test", deal=1)
    assert got == [{"evt": "pipeline_test", "deal": 1}]


def test_ship_looks_before_it_pushes_and_names_a_crash():
    with open(os.path.join(ROOT, "ship.py"), encoding="utf-8") as fh:
        src = fh.read()
    road = ast.unparse(next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "do_road"))
    assert road.index("fits.check()") < road.index("flow.run(message)") and "return 2" in road[road.index("fits.check()"):road.index("collaboration_guards")]
    az = src[src.index("'authz_audit.py'), '--local'"):]
    assert az.index("the web application does not start") < az.index("a route served content")
