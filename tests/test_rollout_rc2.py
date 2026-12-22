"""perseus --rollout: exit 2 means EITHER "look at the UI" OR "staging NO-GO"; the run's own log decides.
22 Dec 2026: three staging failures were summarised as "3 awaiting a look"."""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import importlib.util  # noqa: E402

# `import perseus` finds the perseus/ PACKAGE (the hub), not this script: load the file itself.
_spec = importlib.util.spec_from_file_location("perseus_cli", os.path.join(ROOT, "perseus.py"))
perseus = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(perseus)


def _log(tmp_path, body):
    d = tmp_path / "release-logs"
    d.mkdir(exist_ok=True)
    (d / "run.log").write_bytes(body.encode())
    return str(tmp_path)


def test_a_staging_no_go_is_a_failure_not_a_look(tmp_path):
    root = _log(tmp_path, "tests ok\n  STAGING GATE: NO-GO\n[X] REFUSING TO PROMOTE\n")
    why = perseus.rc2_reason(root, time.time() - 1)
    assert why != "look" and "NO-GO" in why


def test_the_ui_gate_is_a_look_even_when_tests_printed_no_go(tmp_path):
    root = _log(tmp_path, "fixture prints NO-GO\n  STOP — the frontend has not been looked at.\n")
    assert perseus.rc2_reason(root, time.time() - 1) == "look"


def test_no_log_of_this_run_is_never_a_look(tmp_path):
    root = _log(tmp_path, "the frontend has not been looked at")
    old = time.time() - 3600
    os.utime(os.path.join(root, "release-logs", "run.log"), (old, old))
    assert perseus.rc2_reason(root, time.time()) != "look"
    assert perseus.rc2_reason(str(tmp_path / "nowhere"), time.time()) != "look"


def test_the_rollout_asks_the_log_before_calling_it_a_look():
    src = open(os.path.join(ROOT, "perseus.py"), encoding="utf-8").read()
    body = src[src.index("def cmd_rollout"):]
    assert "rc2_reason(root, started)" in body
    assert body.index("started = time.time()") < body.index("rc = subprocess.run")
    # The branch that files a project under NEEDS A LOOK must be guarded by the log's verdict.
    import ast
    fn = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name == "cmd_rollout")
    look = [n for n in ast.walk(fn) if isinstance(n, ast.If)
            and any("needlook.append" in ast.unparse(b) for b in n.body)]
    assert look and all("why == 'look'" in ast.unparse(n.test) for n in look), \
        "a project is filed as NEEDS A LOOK only when its own log says the UI gate stopped it"
