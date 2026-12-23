"""23 Dec 2026: critfix replaced parse5 inside the CRM's image with a release that needs a newer entities. Every page
answered 500, /api/health said healthy, and the ship said OK. These tests are that day."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
_s = importlib.util.spec_from_file_location("critfix_agent_pages", os.path.join(ROOT, "deploy", "critfix", "agent.py"))
agent = importlib.util.module_from_spec(_s)
_s.loader.exec_module(agent)
NODE = shutil.which("node")


def _pkg(nm, name, version, code, deps=None):
    d = os.path.join(str(nm), name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "package.json"), "w", encoding="utf-8") as fh:
        json.dump({"name": name, "version": version, "type": "module", "main": "i.js", "dependencies": deps or {}}, fh)
    with open(os.path.join(d, "i.js"), "w", encoding="utf-8") as fh:
        fh.write(code)
    return d


@pytest.mark.skipif(not NODE, reason="node is not on this machine")
@pytest.mark.parametrize("nested", [False, True])
def test_a_replaced_package_must_still_load_with_everything_that_uses_it(tmp_path, nested):
    nm = tmp_path / "app" / "node_modules"
    _pkg(nm, "entities", "8.0.0", "export const EntityDecoder = 1;")
    d = _pkg(nm, "parse5", "8.0.1", "import {EntityDecoder} from 'entities'; export default 1;", {"entities": "^8"})
    _pkg(nm, "jsdom", "29.1.1", "import p from 'parse5'; export default p;", {"parse5": "^8"})
    _pkg(nm, "other", "1.0.0", "throw new Error('never loaded, before or after');", {"parse5": "^8"})
    prove, state = tmp_path / "prove.mjs", str(tmp_path / "state.json")
    prove.write_bytes(agent.PROVE.encode())

    def run(phase):
        p = subprocess.run([NODE, str(prove), phase, state] + ([d] if phase == "before" else []), capture_output=True, timeout=120)
        return p.returncode, p.stdout.decode("utf-8", "replace") + p.stderr.decode("utf-8", "replace")
    rc, out = run("before")
    assert rc == 0 and "CRITFIX_LOADS 2" in out, out
    shutil.rmtree(d)
    _pkg(nm, "parse5", "8.1.1", "import {HtmlEntityDecoder} from 'entities'; export default 1;", {"entities": "^9"})
    if nested:
        _pkg(os.path.join(d, "node_modules"), "entities", "9.0.0", "export const HtmlEntityDecoder = 1;")
    rc, out = run("after")
    if nested:
        assert rc == 0, out
    else:
        assert rc == 1 and out.count("CRITFIX_BAD") == 2 and "jsdom no longer loads" in out and "HtmlEntityDecoder" in out


def _crit(pkg, path):
    return {"id": "CVE-1", "pkg": pkg, "severity": "HIGH", "installed": "1.0.0", "fixed": "1.0.1", "status": "fixed",
            "class": "lang-pkgs", "type": "node-pkg", "path": path + "/package.json"}


def test_a_patch_that_breaks_something_is_left_out_and_the_rest_is_made(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "s.json"))
    monkeypatch.setattr(agent, "image_id", lambda ref: "")
    built = []

    def build(tag, df):
        built.append(df)
        return (1, "#9 1.2 CRITFIX_BAD /app/node_modules/a | jsdom no longer loads: SyntaxError: x") if "a@1.0.1" in df else (0, "")
    monkeypatch.setattr(agent, "_build", build)
    crits = [_crit("a", "app/node_modules/a"), _crit("b", "app/node_modules/b")]
    ref, note = agent.derive("crm:1", crits, "node")
    assert ref and len(built) == 2 and "b@1.0.1" in built[1] and "a@1.0.1" not in built[1]
    assert "a left as it is: jsdom no longer loads" in note
    agent.save_json(agent.STATE, {"banned": {ref: "crm-app"}})
    assert agent.derive("crm:1", crits[1:], "node")[0] == "", "a banned image is never made again"


def test_an_image_of_the_old_method_is_recognised_and_its_original_is_the_start(monkeypatch):
    monkeypatch.setattr(agent, "sh", lambda a, **k: (0, "RUN /bin/sh -c rm -rf '/x'; tar xzf '/tmp/critfix-npm/parse5-8.1.1.tgz'\n"
                                                     if a[1] == "history" else "", ""))
    assert agent.old_npm_patch("critfix/crm:1") and not agent.old_npm_patch("crm:1")
    new = agent.dockerfile_for("x", "", [], [("parse5", "8.1.1", "/app/node_modules/parse5")], "node")
    assert agent.OLD_PATCH not in new, "the new method must not be mistaken for the old one"
    monkeypatch.setattr(agent, "old_npm_patch", lambda r: r == "critfix/crm:1")
    monkeypatch.setattr(agent, "keep_rollback", lambda c: "")
    monkeypatch.setattr(agent, "pull", lambda r: (False, "denied"))
    monkeypatch.setattr(agent, "image_id", lambda r: {"critfix/crm:1": "old"}.get(r, "id-" + r))
    monkeypatch.setattr(agent, "scan", lambda r: ([_crit("a", "x")] if r == "crm:1" else [], ""))
    monkeypatch.setattr(agent, "derive", lambda base, *a: ("critfix/new:1", "ok") if base == "crm:1" else pytest.fail("built on " + base))
    monkeypatch.setattr(agent, "swap", lambda c, p, reason="": (True, p["image"]))
    c = _ctr(ref="critfix/crm:1", image_id="old", origin="crm:1")
    assert agent.remedy_image(c, [])["to"] == "critfix/new:1", "replaced although it shows no finding"


def _ctr(**kw):
    return dict({"name": "crm-app", "ref": "critfix/crm:1", "origin": "crm:1", "image_id": "old", "project": "crm", "service": "app",
                 "workdir": "", "files": [], "has_health": True, "env": [], "cmd": [], "entrypoint": [], "mounts": [], "user": "",
                 "status": "running", "health": "healthy", "restarts": 0}, **kw)


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(agent, "STATE", str(tmp_path / "state.json"))
    monkeypatch.setattr(agent, "OVR_DIR", str(tmp_path / "ovr"))
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)
    monkeypatch.setattr(agent, "last_words", lambda n, k=4: "")
    monkeypatch.setattr(agent, "healthy", lambda *a, **k: (True, "running, healthy"))
    monkeypatch.setattr(agent, "project_image", lambda c: "crm:1")
    monkeypatch.setattr(agent, "image_id", lambda r: "id-" + r)
    monkeypatch.setattr(agent, "containers", lambda **k: [_ctr(), _ctr(name="crm-ws", service="ws")])
    agent.write_ovr("crm", {"services": {s: {"image": "critfix/crm:1", "labels": {"critfix.for": "crm:1"}} for s in ("app", "ws")}})
    w = {"up": [], "app_works_on_own": True}

    def codes(name):
        patched = "app" in agent.read_ovr("crm")["services"]
        return {"8080": 404} if name == "crm-ws" else {"3000": 500 if patched or not w["app_works_on_own"] else 307, "8080": 0}
    monkeypatch.setattr(agent, "pages", codes)
    monkeypatch.setattr(agent, "compose_up", lambda c, service=None: (w["up"].append(service or c["service"]), (0, "", ""))[1])
    return w


def test_a_page_our_image_broke_goes_back_to_its_own_image_and_ours_is_banned(world):
    res = agent.heal_pages()
    assert res["crm-app"]["ok"] and "repaired" in res["crm-app"]["detail"] and "crm-ws" not in res
    assert world["up"] == ["app", "ws"], "the other service on the same image goes back too"
    assert agent.read_ovr("crm")["services"] == {} and "critfix/crm:1" in agent.load_json(agent.STATE, {})["banned"]
    assert agent.heal_pages() == {}


def test_a_page_broken_for_another_reason_keeps_its_image_and_is_reported(world):
    world["app_works_on_own"] = False
    assert not agent.heal_pages()["crm-app"]["ok"]
    assert agent.read_ovr("crm")["services"]["app"]["image"] == "critfix/crm:1" and world["up"] == ["app", "app"]
    agent.heal_pages()
    assert world["up"] == ["app", "app"], "tried once, not every hour"
    assert agent.heal_pages({"crm"}) == {}, "without its database no page works, that is reported elsewhere"


def test_a_swap_that_breaks_the_page_is_rolled_back_even_when_healthy(world, monkeypatch):
    agent.write_ovr("crm", {"services": {}})
    ok, detail = agent.swap(_ctr(ref="crm:1", image_id="id-crm:1"), {"image": "critfix/crm:2"})
    assert not ok and "worked before and is broken now: 3000=500" in detail and agent.read_ovr("crm")["services"] == {}


def test_ship_and_the_crm_check_look_at_the_page():
    def read(*p):
        with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
            return fh.read()
    assert "critfix.PAGE_BROKEN" in read("ship.py") and "if _cf.returncode == 5" in read("ship.py")
    import critfix
    assert critfix.PAGE_BROKEN == 5
    assert critfix.print_pages({"pages": {"a": {"ok": False, "detail": "d"}, "b": {"ok": True, "detail": "d"}}}) == ["a"]
    crm = read("deploy", "crm", "agent.py")
    assert crm.index("the CRM's front page answers %s\" % (code or") > crm.index("def cmd_health")
