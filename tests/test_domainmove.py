"""test_domainmove.py - cybergod.ai -> herkos.net, and the two halves of a move this repo cannot edit.

12 Dec 2026: cybergod.ai was not renewed. Same droplet, same Caddy, new name, exactly like
jobhuntwow.com -> jobhw.org on 6 Dec. domainmove.py owns what is NOT in a committed file:
  * DNS at Squarespace (no API) - checked BEFORE anything deploys, because a vhost without a
    certificate makes the web deploy's verify restart the shared proxy for every domain;
  * Grafana's root URL in the VideoDead stack - rewritten on the box, proven from Grafana itself.

Every value is DERIVED from estate.py (class 32), so these tests pin the derivation, drive every
DNS branch through a stub resolver (no network, rule 18), check the remote script's safety
properties, and assert ship.py actually CALLS both verbs (class 9: behaviour AND wiring).
"""
import ast
import os
import re
import shutil
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import domainmove as dm  # noqa: E402

DROPLET = "64.225.108.200"


def _resolver(table):
    def r(host, _port, _family):
        ips = table.get(host)
        if not ips:
            raise OSError("NXDOMAIN %s" % host)
        return [(2, 1, 6, "", (ip, 0)) for ip in ips]
    return r


# ------------------------------------------------------------------ derived from estate.py

def test_the_move_is_derived_from_the_roster():
    assert dm.arrivals() == ["herkos.net", "www.herkos.net"]
    # 17 Dec 2026: cybergod.ai left LIVE (RETIRED, parked by the registrar), so nothing is
    # departing any more. This asserted ["cybergod.ai", "www.cybergod.ai"] during the hand-over.
    assert dm.departures() == []
    assert dm.grafana_root() == "https://herkos.net/observe/"
    # ...but Grafana's root_url is whatever somebody once typed, so the OLD marker must survive
    # the retirement: it is derived from DEPARTING, not from LIVE.
    assert dm.old_observe_markers() == ["cybergod.ai/observe"]


@pytest.fixture
def handover(monkeypatch):
    """The 13-17 Dec state (cybergod.ai still SERVED as a 308), so the Phase A/B branches of
    dns_report keep a test after the real roster moved on. Restored by monkeypatch."""
    live = dict(dm.estate.LIVE)
    live["cybergod.ai"] = ("https://cybergod.ai/", ("200", "301", "308"))
    live["www.cybergod.ai"] = ("https://www.cybergod.ai/", ("200", "301", "302", "308"))
    monkeypatch.setattr(dm.estate, "LIVE", live)
    assert dm.departures() == ["cybergod.ai", "www.cybergod.ai"], "the fixture did not take"


# ------------------------------------------------------------------ DNS, every branch

def _all_here(**over):
    t = {h: [DROPLET] for h in ("herkos.net", "www.herkos.net", "cybergod.ai", "www.cybergod.ai",
                                 "jobhw.org", "www.jobhw.org", "s4biz.io", "www.s4biz.io")}
    t.update(over)
    return t


def test_ready_when_every_arrival_points_here(handover):
    code, lines = dm.dns_report(_resolver(_all_here()), DROPLET)
    assert code == dm.OK, lines
    assert any("cybergod.ai" in l and "still resolves here" in l for l in lines)


def test_not_ready_stops_the_release_and_prints_the_records():
    # Squarespace defaults still in place: the name answers, but not with our address.
    code, lines = dm.dns_report(_resolver(_all_here(**{"herkos.net": ["198.185.159.144"]})),
                                DROPLET)
    assert code == dm.DNS_NOT_READY
    text = "\n".join(lines)
    assert "herkos.net" in text and "198.185.159.144" in text
    assert "A      @      %s" % DROPLET in text and "A      www    %s" % DROPLET in text
    assert "Squarespace Defaults" in text and "Nothing was deployed" in text


def test_no_record_at_all_is_also_not_ready():
    t = _all_here()
    del t["www.herkos.net"]
    code, lines = dm.dns_report(_resolver(t), DROPLET)
    assert code == dm.DNS_NOT_READY and any("(no A record)" in l for l in lines)


def test_a_machine_without_dns_says_unknown_not_not_ready():
    """CLASS 1. With no resolver every name 'does not point here'; that must not send the
    operator to the registrar to fix something that may already be right."""
    code, lines = dm.dns_report(_resolver({}), DROPLET)
    assert code == dm.UNKNOWN
    assert "UNKNOWN" in lines[0]


def test_a_departing_name_that_left_says_retire_it_and_does_not_block(handover):
    t = _all_here(**{"cybergod.ai": ["34.102.136.180"], "www.cybergod.ai": []})
    code, lines = dm.dns_report(_resolver(t), DROPLET)
    assert code == dm.OK, "Phase B is a finding, not a reason to refuse a release"
    gone = [l for l in lines if "NO LONGER RESOLVES HERE" in l]
    assert len(gone) == 2 and all("estate.RETIRED" in l for l in gone), lines


# ------------------------------------------------------------------ the remote script

@pytest.fixture(scope="module")
def script():
    return dm.grafana_script(dm.grafana_root(), dm.old_observe_markers())


def test_the_script_parses_as_bash(script):
    if not shutil.which("bash"):
        pytest.skip("no bash here")
    try:
        r = subprocess.run(["bash", "-n"], input=script.encode("utf-8"), capture_output=True,
                           timeout=20)
    except OSError as e:          # class 2: an absent tool must skip, not crash
        pytest.skip("bash unusable here: %s" % e)
    if b"WSL" in r.stderr or b"\x00" in r.stderr:
        pytest.skip("bash here is WSL's launcher, not a POSIX shell")
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")


def test_the_script_touches_only_grafana_beside_the_shared_proxy(script):
    code = "\n".join(l for l in script.splitlines() if not l.strip().startswith("#"))
    assert 'com.docker.compose.service=grafana' in code
    assert 'com.docker.compose.project=$PROJ' in code, "must be the proxy's own stack"
    assert "up -d --no-deps --no-build --force-recreate grafana" in code
    for banned in ("docker restart", "down", "rm -f", "prune", "iptables", "ufw", "nft "):
        assert banned not in code.replace("--no-deps", ""), banned


def test_the_script_writes_in_place_after_a_size_floor_and_a_backup(script):
    """Class 54: a bind-mounted file follows its inode; an empty substitution must not blank it."""
    i_bak, i_floor, i_write = (script.index('.bak.'), script.index('old / 2'),
                               script.index("printf '%s\\n' \"$NEWTXT\" > \"$f\""))
    assert i_bak < i_floor < i_write
    assert "sed -i" not in script


def test_the_script_rewrites_the_old_observe_url_to_the_new_one(script):
    m = re.search(r"sed -E '([^']*)'", script)
    assert m, "no substitution found"
    expr = m.group(1)
    if not shutil.which("sed"):
        pytest.skip("no sed here")
    try:
        r = subprocess.run(["sed", "-E", expr],
                           input=b"GF_SERVER_ROOT_URL=https://cybergod.ai/observe/\n"
                                 b"root_url = https://www.cybergod.ai/observe\nother=cybergod.ai\n",
                           capture_output=True, timeout=10)
    except OSError as e:
        pytest.skip("sed unusable here: %s" % e)
    out = r.stdout.decode()
    assert "GF_SERVER_ROOT_URL=https://herkos.net/observe/" in out
    assert "root_url = https://www.herkos.net/observe" in out
    assert "other=cybergod.ai" in out, "only the /observe URL is Grafana's; nothing else moves"


def test_the_verdict_comes_from_grafana_not_from_the_file(script):
    after = script.split("#### AFTER", 1)[1]
    assert "/observe/api/frontend/settings" in after and "appUrl" in after


def test_a_missing_verdict_is_unknown_never_ok():
    calls = []

    def fake(s, timeout=0):
        calls.append(s)
        return "#### FIND\ncaddy= project= grafana=\n", "", 0
    assert dm.grafana(ssh_script=fake) == dm.UNKNOWN and calls

    for out, want in (("#### VERDICT\nOK grafana appUrl is x\n", dm.OK),
                      ("#### VERDICT\nFAILED grafana still answers y\n", dm.FAILED),
                      ("#### VERDICT\nUNKNOWN no grafana found\n", dm.UNKNOWN)):
        assert dm.grafana(ssh_script=lambda s, timeout=0, o=out: (o, "", 0)) == want
    assert dm.grafana(ssh_script=lambda s, timeout=0: ("", "Permission denied", 255)) == dm.UNKNOWN


# ------------------------------------------------------------------ wiring (class 9)

def _ship_calls():
    src = open(os.path.join(ROOT, "ship.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    # The check is a function of its own since 24 Dec 2026 (the pipeline runs it too): it counts where main calls it.
    checks = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "model_and_domain_checks")
    assert "domainmove.py" in ast.get_source_segment(src, checks)
    found = [(n.lineno, False) for n in ast.walk(main) if getattr(getattr(n, "func", None), "id", "") == "model_and_domain_checks"]
    for node in ast.walk(main):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "run":
            seg = ast.get_source_segment(src, node) or ""
            if "domainmove.py" in seg:
                found.append((node.lineno, "--grafana" in seg))
    calls = {}
    for node in ast.walk(main):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") in (
                "do_web", "do_verify"):
            calls.setdefault(node.func.id, node.lineno)
    staging = src.index("---- STAGING GATE")
    staging_line = src[:staging].count("\n") + 1
    return found, calls, staging_line


def test_ship_checks_dns_before_staging_and_moves_grafana_after_the_web_deploy():
    found, calls, staging_line = _ship_calls()
    dns = [ln for ln, g in found if not g]
    graf = [ln for ln, g in found if g]
    assert dns and graf, "ship.py does not call both verbs: %r" % found
    assert dns[0] < staging_line, "the DNS check must run before anything moves"
    assert calls["do_web"] < graf[0] < calls["do_verify"], (calls, graf)
