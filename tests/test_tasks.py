"""Kaneo task board (tasks.herkos.net): the properties that keep it safe on the shared droplet.

Every assertion reads the file that SHIPS (compose.yml, the Caddy fragment, the rendered remote
script, ship.py's call site), never a comment about it (class 4).
"""
import ast
import importlib.util
import os
import re
import socket
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import tasks  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "tasks_agent", os.path.join(ROOT, "deploy", "tasks", "agent.py"))
agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent)


def _read(*p):
    with open(os.path.join(ROOT, *p), "rb") as fh:
        return fh.read().decode("utf-8")


def _code(text):
    return "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))


# ---- compose: isolated, pinned, nothing published -------------------------------------------
def test_compose_is_its_own_project_with_pinned_images_and_no_published_port():
    c = _code(_read("deploy", "tasks", "compose.yml"))
    assert re.search(r"^name:\s*tasks\s*$", c, re.M), "not its own compose project"
    imgs = re.findall(r"image:\s*(\S+)", c)
    assert imgs and all(":" in i and not i.endswith(":latest") for i in imgs), imgs
    assert "ghcr.io/usekaneo/kaneo:" in c
    assert "ports:" not in c, "nothing may be published on the host; Caddy reaches it by name"
    for name in re.findall(r"container_name:\s*(\S+)", c):
        assert name.startswith("tasks-"), name
    assert "colt-stack" not in c and "videodead_appnet" in c


def test_postgres_has_no_route_out_and_never_receives_the_app_secrets():
    c = _code(_read("deploy", "tasks", "compose.yml"))
    pg = c.split("  kaneo:")[0]
    assert "networks: [internal]" in pg
    assert "env_file" not in pg, "Postgres would receive AUTH_SECRET and the Google secret"
    assert re.search(r"internal:\s*\n\s*internal:\s*true", c)


def test_the_restore_image_is_the_same_major_as_the_live_database():
    c = _code(_read("deploy", "tasks", "compose.yml"))
    live = re.search(r"image:\s*postgres:(\d+)", c).group(1)
    assert agent.RESTORE_IMAGE.startswith("postgres:%s" % live)


# ---- the Caddy fragment ---------------------------------------------------------------------
def test_the_fragment_carries_exactly_its_own_markers_and_proxies_to_the_container():
    f = _read("deploy", "caddy", "tasks.caddy")
    assert len(re.findall(r"^# tasks:kaneo BEGIN", f, re.M)) == 1
    assert len(re.findall(r"^# tasks:kaneo END", f, re.M)) == 1
    body = _code(f)
    assert re.search(r"^tasks\.herkos\.net \{", body, re.M)
    assert "reverse_proxy tasks-kaneo:5173" in body
    assert body.count("{") == body.count("}")
    assert agent.FRAGMENT_NAME == "tasks:kaneo"


# ---- .env convergence -----------------------------------------------------------------------
def test_generated_secrets_are_created_once_and_never_replaced():
    env, changed = agent.converge({})
    for k in agent.GENERATED:
        assert len(env[k]) == 64
    again, changed2 = agent.converge(env)
    for k in agent.GENERATED:
        assert again[k] == env[k], "%s was regenerated - Postgres would lock Kaneo out" % k
    assert changed2 == []


def test_the_only_way_in_is_herkos_sign_in():
    """REWRITTEN 17 Dec 2026. It asserted Google SSO; the operator asked for herkos.net's own
    emailed code instead. The doctrine is unchanged: no guests, no local sign-up, no login form."""
    env, _ = agent.converge({})
    for k in ("DISABLE_GUEST_ACCESS", "DISABLE_PASSWORD_REGISTRATION", "DISABLE_LOGIN_FORM",
              "CUSTOM_OAUTH_AUTO_LOGIN"):
        assert env[k] == "true", k
    for k in ("CUSTOM_OAUTH_AUTHORIZATION_URL", "CUSTOM_OAUTH_TOKEN_URL",
              "CUSTOM_OAUTH_USER_INFO_URL"):
        assert env[k].startswith("https://tasks.herkos.net/api/gate/oidc/"), env[k]
    assert env["CUSTOM_OAUTH_CLIENT_ID"] == "kaneo"
    assert not any(k.startswith("GOOGLE_") for k in env)


def test_retired_google_keys_are_removed_and_a_missing_secret_keeps_the_old_one():
    env, _ = agent.converge({"GOOGLE_CLIENT_ID": "x", "GOOGLE_CLIENT_SECRET": "y"}, "a" * 64)
    assert "GOOGLE_CLIENT_ID" not in env and env["CUSTOM_OAUTH_CLIENT_SECRET"] == "a" * 64
    kept, changed = agent.converge(env, "")
    assert kept["CUSTOM_OAUTH_CLIENT_SECRET"] == "a" * 64 and changed == []


def test_only_the_proxy_itself_is_trusted_for_forwarded_for():
    env, _ = agent.converge({}, None, "172.19.0.13/32")
    assert env["TRUSTED_PROXIES"].endswith("/32")


# ---- the route fails closed -----------------------------------------------------------------
def test_no_route_without_a_client_secret(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "ENV", str(tmp_path / ".env"))
    agent.write_env({"POSTGRES_PASSWORD": "x"}, agent.ENV)
    calls = []
    monkeypatch.setattr(agent, "sh", lambda *a, **k: calls.append(a) or (0, "", ""))
    assert agent.cmd_route() == 1
    assert not any("write" in c[0] for c in calls)


def test_no_route_when_the_gate_does_not_refuse(monkeypatch, tmp_path):
    """An old colt-web image has no gate: /api/gate/check answers 404. Publishing then would
    publish the board UNGATED."""
    monkeypatch.setattr(agent, "ENV", str(tmp_path / ".env"))
    agent.write_env({"CUSTOM_OAUTH_CLIENT_SECRET": "a" * 64}, agent.ENV)
    calls = []

    def fake(cmd, **k):
        calls.append(cmd)
        if cmd[:3] == ["docker", "ps", "--format"]:
            return 0, "videodead-caddy-1\n", ""
        return 1, "", "HTTP/1.1 404 Not Found"
    monkeypatch.setattr(agent, "sh", fake)
    assert agent.cmd_route() == 1
    assert not any("/opt/caddyguard/agent.py" in " ".join(c) for c in calls)


def test_the_route_is_written_when_the_gate_refuses(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "ENV", str(tmp_path / ".env"))
    monkeypatch.setattr(agent, "FRAGMENT", str(tmp_path / "t.caddy"))
    (tmp_path / "t.caddy").write_bytes(b"x")
    agent.write_env({"CUSTOM_OAUTH_CLIENT_SECRET": "a" * 64}, agent.ENV)
    calls = []

    def fake(cmd, **k):
        calls.append(cmd)
        if cmd[:3] == ["docker", "ps", "--format"]:
            return 0, "videodead-caddy-1\n", ""
        if "wget" in cmd:
            return 0, "", "  HTTP/1.1 302 Found\n"
        return 0, "ok", ""
    monkeypatch.setattr(agent, "sh", fake)
    assert agent.cmd_route() == 0
    assert any("/opt/caddyguard/agent.py" in " ".join(c) for c in calls)


def test_the_script_routes_after_install_and_before_the_backup():
    s = tasks.build_script()
    assert s.index("agent.py install") < s.index("agent.py route") < s.index("agent.py backup") \
        < s.index("agent.py verify-restore")
    assert "GOOGLE" not in s


def test_dns_is_measured_never_assumed():
    assert tasks.dns_points_here(lambda *a: [(0, 0, 0, "", ("64.225.108.200", 0))]) is True

    def nx(h, *a):
        if h == tasks.NAME:
            raise socket.gaierror("nx")
        return [(0, 0, 0, "", ("1.2.3.4", 0))]
    assert tasks.dns_points_here(nx) is False

    def dead(*a):
        raise socket.gaierror("no resolver")
    assert tasks.dns_points_here(dead) is None, "no resolver is UNKNOWN, never a pass"


# ---- verdicts -------------------------------------------------------------------------------
def test_verdicts():
    ok = {"install": 0, "route": 0, "backup": 0, "restore": 0}
    gated = ((302, "/api/gate/login?next=/", ""), (401, "", ""))
    assert tasks.verdict(ok, gated, True)[0] == tasks.OK
    open_ = ((200, "", ""), (200, "", ""))
    assert tasks.verdict(ok, open_, True)[0] == tasks.FAILED, "an ungated board is a failure"
    blind = ((0, "", "URLError"), (0, "", "URLError"))
    assert tasks.verdict(ok, blind, False)[0] == tasks.WAITING
    assert tasks.verdict(ok, blind, True)[0] == tasks.FAILED
    assert tasks.verdict(dict(ok, restore=1), gated, True)[0] == tasks.FAILED
    assert tasks.verdict(dict(ok, route=1), gated, True)[0] == tasks.FAILED
    assert tasks.verdict({}, gated, True)[0] == tasks.FAILED, "no RESULT line is not a pass"
    assert tasks.parse_result("x\n#### RESULT install=0 route=3 backup=0 restore=1\n") == \
        {"install": 0, "route": 3, "backup": 0, "restore": 1}


def test_restore_counts_must_fall_between_before_and_after():
    assert agent.counts_within({"t": 5}, {"t": 5}, {"t": 6})[0]
    assert not agent.counts_within({"t": 9}, {"t": 5}, {"t": 6})[0]
    assert not agent.counts_within({"t": 5, "x": 1}, {"t": 5}, {"t": 5})[0]
    assert not agent.counts_within(None, {"t": 5}, {"t": 5})[0]


def test_the_restore_runs_with_no_network_and_is_always_removed():
    src = _read("deploy", "tasks", "agent.py")
    fn = src[src.index("def cmd_verify_restore"):src.index("def main")]
    assert '"--network", "none"' in fn
    assert "finally:" in fn and '"rm", "-f", name' in fn
    assert "--exit-on-error" in fn


# ---- wiring ---------------------------------------------------------------------------------
def test_ship_calls_tasks_after_the_web_deploy_and_before_the_release_notes():
    src = _read("ship.py")
    tree = ast.parse(src)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and any(isinstance(a, ast.Constant) and a.value == "tasks.py"
                     for a in ast.walk(n))]
    assert calls, "ship.py never runs tasks.py"
    line = calls[0].lineno
    web = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call)
           and getattr(n.func, "id", "") == "do_web"]
    notes = src.index('"--failures", "\\n".join(VERIFY_FAILURES)')
    assert web and min(web) < line
    assert line < src[:notes].count("\n") + 1


def test_the_fragment_puts_the_gate_in_front_of_every_request():
    body = _code(_read("deploy", "caddy", "tasks.caddy"))
    assert "handle /api/gate/*" in body and "reverse_proxy colt-web:8000" in body
    gated = body[body.index("handle {"):]
    assert gated.index("forward_auth colt-web:8000") < gated.index("reverse_proxy tasks-kaneo")
    assert "uri /api/gate/check" in gated
    assert body.count("reverse_proxy tasks-kaneo") == 1, "a second, ungated route to Kaneo"


# ---- image pull: a stale ghcr login must not deny a PUBLIC image (2026-12-17) ----------------
def test_images_are_pulled_anonymously_without_logging_the_droplet_out(monkeypatch):
    """The first install died on `denied` for a public package: docker sent the droplet's stale
    ghcr.io credential. A logout would break colt-web's private pulls, so each pull gets an EMPTY
    DOCKER_CONFIG of its own and compose is told not to pull again with the old one."""
    calls = []

    def fake_sh(cmd, timeout=120, stdin=None, env=None):
        calls.append((cmd, env))
        if cmd[:2] == ["docker", "compose"]:
            return 0, "postgres:16-alpine\nghcr.io/usekaneo/kaneo:2.49.0\n", ""
        cfg = os.path.join((env or {}).get("DOCKER_CONFIG", "/nonexistent"), "config.json")
        with open(cfg, "rb") as fh:            # the stub CONSULTS the config it was handed
            assert fh.read() == b"{}", "the pull was given a config holding credentials"
        return 0, "", ""

    monkeypatch.setattr(agent, "sh", fake_sh)
    assert agent.pull_images() == 0
    pulls = [(c, e) for c, e in calls if c[:2] == ["docker", "pull"]]
    assert {c[-1] for c, _ in pulls} == {"postgres:16-alpine", "ghcr.io/usekaneo/kaneo:2.49.0"}
    assert all(e and e.get("DOCKER_CONFIG") for _, e in pulls), "a pull used the droplet's login"
    assert not any("logout" in c for c, _ in calls), "logging out breaks colt-web's private pulls"

    src = ast.unparse(ast.parse(_read("deploy", "tasks", "agent.py")))
    install = src[src.index("def cmd_install"):]
    install = install[:install.index("\ndef ", 10)]
    assert "pull_images()" in install, "install no longer uses the anonymous pull"
    assert "'--pull', 'never'" in install, "compose up would re-pull with the stale credential"
    assert "'pull', '--quiet'" not in install, "compose pull (with the droplet's login) is back"


def test_a_failed_pull_stops_the_install_and_names_the_image(monkeypatch, capsys):
    def fake_sh(cmd, timeout=120, stdin=None, env=None):
        if cmd[:2] == ["docker", "compose"]:
            return 0, "ghcr.io/usekaneo/kaneo:2.49.0\n", ""
        return 1, "", "denied"
    monkeypatch.setattr(agent, "sh", fake_sh)
    assert agent.pull_images() == 1
    assert "ghcr.io/usekaneo/kaneo:2.49.0" in capsys.readouterr().out


def test_route_names_why_the_browser_gets_a_tls_error(monkeypatch, capsys):
    """ERR_SSL_PROTOCOL_ERROR = Caddy holds no certificate for the name. The route step must say
    which hop is missing (running config vs certificate) and must never fail because of it."""
    def fake_sh(cmd, timeout=120, stdin=None, env=None):
        if "2019" in " ".join(cmd):
            return 0, '{"apps":{"http":{"servers":{"srv0":{"routes":[{"match":[{"host":["tasks.herkos.net"]}]}]}}}}}', ""
        if cmd[:2] == ["docker", "logs"]:
            return 0, "", 'error obtaining certificate {"identifier":"tasks.herkos.net","error":"NXDOMAIN"}'
        return 1, "", ""
    monkeypatch.setattr(agent, "sh", fake_sh)
    agent.tls_report("videodead-caddy-1")
    out = capsys.readouterr().out
    assert "running proxy config: yes" in out
    assert "certificate on disk: NO" in out
    assert "NXDOMAIN" in out, "the ACME reason was not shown"

    def broken(*a, **k):
        raise OSError("docker gone")
    monkeypatch.setattr(agent, "sh", broken)
    agent.tls_report("videodead-caddy-1")             # must not raise
    assert "could not be measured" in capsys.readouterr().out
    src = _read("deploy", "tasks", "agent.py")
    route = src[src.index("def cmd_route"):src.index("def tls_report")]
    assert "tls_report(c)" in route, "the route step no longer reports the TLS state"
