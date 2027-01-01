"""THE SERVER THAT RAN OUT OF MEMORY (1 Jan 2027). Every 6 hours the shield's review loaded the whole shared log: about 1 GB in 30 seconds.
Six times the server survived it, the seventh time all sites were away for half an hour. The test platform was green for five months: small log,
few minutes. So the file is big here, the limit is measured, and no other place in the code may do the same."""
import ast
import importlib.util
import json
import os
import re
import subprocess
import sys
import tracemalloc

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _load(name, *path):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, *path))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _read(*path):
    with open(os.path.join(ROOT, *path), encoding="utf-8") as fh:
        return fh.read()


def _tail():
    """tail() alone: the module itself needs the whole application."""
    src = _read("webapp", "backend", "app", "shield_panel.py")
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "tail")
    box = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "tail", "exec"), box)
    return box["tail"]


def _peak(fn):
    tracemalloc.start()
    try:
        got = fn()
        return got, tracemalloc.get_traced_memory()[1] / 2 ** 20
    finally:
        tracemalloc.stop()


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    p = tmp_path_factory.mktemp("log") / "events.log"
    row = json.dumps({"evt": "http", "ip": "198.51.100.7", "path": "/x", "ua": "a" * 200}) + "\n"
    with open(p, "wb") as fh:
        for _ in range(150):
            fh.write((row * 1000).encode())
        fh.write(b'{"evt": "last"}\n')
    return str(p)


def test_the_shield_review_reads_the_end_of_the_log_and_not_the_log(big):
    got, mb = _peak(lambda: _tail()(big, 4000))
    assert len(got) == 4000 and json.loads(got[-1])["evt"] == "last" and all(json.loads(x) for x in got)
    assert mb < 30, "%.0f MB" % mb

    def old():
        with open(big, encoding="utf-8") as fh:
            return fh.readlines()[-4000:]
    same, was = _peak(old)
    assert [x.strip() for x in same] == got and was > 40, "the fixture must be big enough to show the fault (%.0f MB)" % was


def test_a_small_log_keeps_its_first_line(tmp_path):
    p = tmp_path / "e.log"
    p.write_bytes(b"a\nb\n")
    assert _tail()(str(p), 9) == ["a", "b"] and _tail()(str(p), 1) == ["b"]


def test_the_review_uses_it():
    src = _read("webapp", "backend", "app", "shield_panel.py")
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "_evidence")
    assert any(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "tail" for n in ast.walk(fn))


def test_nobody_loads_a_whole_file_to_keep_its_end():
    """readlines() is how it happened twice: in perseus/incident.py (found in a draft) and here (found by an outage)."""
    bad, seen = [], 0
    for top in ("webapp/backend/app", "perseus", "hermes-skills/shodan-assessment/scripts", "assess-bot", "cassandra-bot", "deploy"):
        for d, _, files in os.walk(os.path.join(ROOT, *top.split("/"))):
            for f in files:
                if f.endswith(".py") and "node_modules" not in d:
                    seen += 1
                    for n in ast.walk(ast.parse(_read(os.path.relpath(os.path.join(d, f), ROOT)))):
                        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "readlines":
                            bad.append("%s:%d" % (f, n.lineno))
    assert seen > 100 and not bad, bad


def test_the_web_container_has_a_wall():
    import yaml
    web = yaml.safe_load(_read("docker-compose.web.yml"))["services"]["web"]
    assert web["mem_limit"] == "1400m" and web["memswap_limit"] == "1900m"


def test_the_server_ends_one_program_before_it_ends_all_sites():
    import import_dashboard as I
    s = I.script()
    assert "-m 5,3 -s 10,5" in s and "@AVOID@" not in s and "[ $GRC -eq 0 ] || RC=1" in s
    for name in ("caddy", "postgres", "dockerd", "containerd-shim", "sshd", "tailscaled", "redis-server"):
        assert re.match(I.AVOID, name), name
    for name in ("uvicorn", "python3", "python", "node", "loki", "grafana"):
        assert not re.match(I.AVOID, name), name
    assert s.index("earlyoom") < s.index("--grafana")


def test_the_warning_comes_before_the_crash():
    a = _load("estate_agent_mem", "deploy", "estate", "agent.py")
    # 27 December, 10:23 UTC, as Prometheus had it: nobody was told.
    f = {"jump": 1311, "least": 175, "swap": 0, "who": "colt-web", "grew": 922}
    kind, words = a.memory_alarm(f, {}, 1e9)
    assert kind == "floor" and "175 MB" in words and "colt-web: plus 922 MB" in words
    kind, words = a.memory_alarm(dict(f, least=900), {}, 1e9)
    assert kind == "jump" and "1311 MB" in words
    assert a.memory_alarm(f, {"floor": 1e9 - 3600}, 1e9) == ("", ""), "once in 6 hours"
    assert a.memory_alarm({"jump": 120, "least": 1100, "swap": 30}, {}, 1e9) == ("", ""), "a quiet server says nothing"
    assert "was" not in a.memory_alarm({"jump": 900, "least": 900, "who": "x", "grew": 5}, {}, 1e9)[1].split("Look")[0].split("time.")[1], "no name without growth"


def test_it_is_written_down_only_when_it_arrived(tmp_path, monkeypatch):
    a = _load("estate_agent_mem2", "deploy", "estate", "agent.py")
    monkeypatch.setattr(a, "MEM_TOLD", str(tmp_path / "t.json"))
    monkeypatch.setattr(a, "container_url", lambda s, p: ("x", "http://p"))
    answers = {"AnonPages": 950, "MemAvailable": 217, "SwapFree": 0, "topk": 700}

    def http(url, **kw):
        from urllib.parse import unquote
        q = unquote(url)
        v = next(v for k, v in answers.items() if k in q)
        return 200, json.dumps({"data": {"result": [{"metric": {"name": "colt-web"}, "value": [0, str(v)]}]}})
    monkeypatch.setattr(a, "http", http)
    said = []
    monkeypatch.setattr(a, "tell_him", lambda t: said.append(t) or len(said) > 1)
    assert a.memory()["alarm"] == "floor" and a.memory()["alarm"] == "floor" and a.memory()["alarm"] == "" and len(said) == 2
    monkeypatch.setattr(a, "http", lambda url, **kw: (0, ""))
    with pytest.raises(RuntimeError):
        a.memory()                                   # blind is said, never "quiet"
    assert 'take("memory", memory)' in _read("deploy", "estate", "agent.py")


def test_the_test_platform_runs_the_job_with_a_big_log():
    import stagegate
    s = stagegate.health_script(True)
    for name in ("big_log_memory", "memory_wall"):
        assert "chk %s yes" % name in s and "chk %s no" % name in s, name
    body = s.split("<<'BIGLOG'")[1].split("| tail -1\n", 1)[1].split("\nBIGLOG\n")[0]
    compile(body, "biglog", "exec")
    assert "_evidence()" in body and "400 * 2**20" in body


@pytest.mark.skipif(sys.platform == "win32", reason="needs resource; the gate runs it")
@pytest.mark.parametrize("bad", [False, True])
def test_that_check_says_no_to_the_old_code(tmp_path, bad):
    """The check itself, with today's tail() and with the line that caused the outage."""
    import stagegate
    body = stagegate.health_script(True).split("<<'BIGLOG'")[1].split("| tail -1\n", 1)[1].split("\nBIGLOG\n")[0]
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "__init__.py").write_text("")
    src = _read("webapp", "backend", "app", "shield_panel.py")
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == "tail")
    take = "open(p, encoding='utf-8').readlines()[-4000:]" if bad else "tail(p, 4000)"
    (tmp_path / "app" / "shield_panel.py").write_text("import os\n" + ast.get_source_segment(src, fn) + "\ndef _evidence():\n    p = os.environ['EVENTS_LOG']\n    return {'http_events_scanned': len(%s)}\n" % take)
    r = subprocess.run([sys.executable, "-"], input=body, text=True, capture_output=True, cwd=tmp_path, env=dict(os.environ, TMPDIR=str(tmp_path), PYTHONPATH=str(tmp_path)))
    assert r.stdout.startswith("BAD" if bad else "OK"), (r.stdout, r.stderr[-300:])
