"""The CRM (warpdrive, crm.herkos.net): the properties that keep it safe on the shared droplet and
make its sign-in line up with crmgate (18 Dec 2026).

Every assertion reads the file that SHIPS (compose, fragment, VERSION, workflow, rendered remote
script, ship.py's call site), never a comment about it (class 4).
"""
import ast
import hashlib
import importlib.util
import io
import os
import re
import sys
import urllib.error

import pytest
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))

import crm                      # noqa: E402
from app import crmgate         # noqa: E402

_spec = importlib.util.spec_from_file_location("crm_agent", os.path.join(ROOT, "deploy", "crm",
                                                                          "agent.py"))
agent = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(agent)


def _read(*p):
    with open(os.path.join(ROOT, *p), "rb") as fh:
        return fh.read().decode("utf-8")


def _compose():
    return yaml.safe_load(_read("deploy", "crm", "compose.yml"))


# ---- compose: isolated, pinned, nothing published ------------------------------------------------
def test_compose_is_its_own_project_with_no_published_port_and_memory_caps():
    c = _compose()
    assert c["name"] == "crm"
    for name, svc in c["services"].items():
        assert "ports" not in svc, "%s publishes a port; Caddy reaches it by name" % name
        assert svc.get("mem_limit"), "%s has no memory cap on a shared 4 GB droplet" % name
        img = svc["image"]
        assert ":" in img and not img.endswith(":latest"), (name, img)
    assert "build" not in str(c), "the CRM must never be BUILT on the droplet"


def test_the_database_never_reaches_the_shared_proxy_network():
    c = _compose()
    assert c["networks"]["internal"].get("internal") is True
    assert c["services"]["postgres"]["networks"] == ["internal"]
    assert c["networks"]["proxy"]["name"] == "videodead_appnet"


def test_the_app_image_is_the_pinned_one_and_the_restore_image_matches_postgres():
    c = _compose()
    for svc in ("migrate", "app", "ws", "worker"):
        assert c["services"][svc]["image"] == "crm-warpdrive:${CRM_TAG}"
    assert c["services"]["postgres"]["image"] == agent.RESTORE_IMAGE
    assert agent.RESTORE_IMAGE in agent.PUBLIC_IMAGES
    for svc in ("postgres", "garage", "storagecors"):
        assert c["services"][svc]["image"] in agent.PUBLIC_IMAGES, svc


def test_sign_in_calls_are_pinned_to_the_shared_proxy_not_hairpin_nat():
    c = _compose()
    for svc in ("app", "worker"):
        assert "crm.herkos.net:${CADDY_IP}" in c["services"][svc]["extra_hosts"], svc


# ---- the pin: one home, read by CI and by the droplet --------------------------------------------
def test_the_workflow_and_the_agent_read_the_same_pin():
    p = crm.pin()
    assert re.fullmatch(r"v\d+\.\d+\.\d+", p["SOURCE_TAG"]) and re.fullmatch(r"[0-9a-f]{40}", p["COMMIT"])
    assert agent.pin(os.path.join(ROOT, "deploy", "crm", "VERSION")) == p
    wf = _read(".github", "workflows", "crm-image.yml")
    assert "deploy/crm/VERSION" in wf
    assert "rev-parse HEAD" in wf and "refusing to build" in wf, "the tag->commit check is gone"
    assert 'crm-warpdrive:${TAG}' in wf and 'TAG: ${{ steps.pin.outputs.tag }}' in wf
    assert "crm-warpdrive-$TAG" in wf
    url, sha = agent.asset_urls(p["TAG"])
    assert url.endswith("/crm-warpdrive-%s/warpdrive-%s.tar.gz" % (p["TAG"], p["TAG"]))


def test_a_changed_patch_is_always_a_new_image():
    """CI never rebuilds a published tag, so a patch edited under an old tag would never ship."""
    p = crm.pin()
    body = _read("deploy", "crm", "patches", p["PATCH"]).replace("\r\n", "\n").encode("utf-8")
    assert hashlib.sha256(body).hexdigest() == p["PATCH_SHA256"]
    assert p["TAG"] == "%s-%s" % (p["SOURCE_TAG"], p["PATCH_SHA256"][:7])
    wf = yaml.safe_load(_read(".github", "workflows", "crm-image.yml"))
    steps = [s.get("run", "") for s in wf["jobs"]["build"]["steps"]]
    at = {k: [i for i, r in enumerate(steps) if k in r]
          for k in ("sha256sum -c -", "git -C wd apply", "vitest run", "--target runtime")}
    order = [at[k][0] for k in ("sha256sum -c -", "git -C wd apply", "vitest run", "--target runtime")]
    assert order == sorted(set(order)), "checksum, patch, its tests, then the image: %s" % at
    assert "deploy/crm/patches/**" in wf[True]["push"]["paths"]


def test_the_mail_patch_waits_on_googles_403_and_keeps_its_progress():
    """25 Dec 2026: ~300 refused calls an hour for days, because only 429 meant 'wait'."""
    added = "\n".join(ln[1:] for ln in _read("deploy", "crm", "patches", crm.pin()["PATCH"])
                      .splitlines() if ln.startswith("+") and not ln.startswith("+++"))
    for reason in ("rateLimitExceeded", "userRateLimitExceeded"):
        assert '"%s"' % reason in added
    for call in ("await saveCheckpoint(", "await notYetStored(", "syncOrFailure(accountId",
                 "pacedGmailClient(createGmailClient("):
        assert call in added, call


def test_the_checksum_is_uploaded_last():
    wf = _read(".github", "workflows", "crm-image.yml")
    assert wf.rindex('"$F.sha256" --clobber') > wf.rindex('"$F" --clobber'), (
        "the droplet treats the checksum as 'complete'; uploading it first lets it load half a file")


def test_a_checksum_mismatch_is_never_loaded(monkeypatch, tmp_path):
    monkeypatch.setattr(agent, "CACHE", str(tmp_path))
    calls = []

    def fake_sh(cmd, **kw):
        calls.append(cmd)
        return (1, "", "") if cmd[:3] == ["docker", "image", "inspect"] else (0, "", "")

    def fake_fetch(url, dest=None, timeout=60):
        if dest is None:
            return b"a" * 64 + b"\n"
        open(dest, "wb").write(b"not the image")
        return hashlib.sha256(b"not the image").hexdigest()

    monkeypatch.setattr(agent, "sh", fake_sh)
    monkeypatch.setattr(agent, "_fetch", fake_fetch)
    assert agent.ensure_image("v9.9.9") == 1
    assert not [c for c in calls if "docker load" in " ".join(c)], "a mismatched image was loaded"
    assert not list(tmp_path.iterdir()), "the rejected download was left on disk"


def test_an_unpublished_image_is_waiting_not_failed(monkeypatch):
    monkeypatch.setattr(agent, "sh", lambda cmd, **kw: (1, "", ""))

    def missing(url, dest=None, timeout=60):
        raise urllib.error.HTTPError(url, 404, "nf", {}, io.BytesIO())
    monkeypatch.setattr(agent, "_fetch", missing)
    assert agent.ensure_image("v9.9.9") == 3


def test_ship_waits_for_the_ci_build_then_gives_up_cleanly():
    seen = []

    def opener(req, timeout=20):
        seen.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, io.BytesIO())
    assert crm.wait_for_image("v1.2.3", wait_s=0, opener=opener, sleep=lambda s: None) is False
    assert seen and seen[0].endswith("crm-warpdrive-v1.2.3/warpdrive-v1.2.3.tar.gz.sha256")


# ---- .env: the agent's OIDC settings ARE crmgate's ------------------------------------------------
def test_the_oidc_settings_match_the_provider_exactly():
    env, _ = agent.converge({}, "s" * 64, "172.18.0.2", "v1.0.0", "boss@s4biz.io")
    assert env["OIDC_ISSUER_URL"] == crmgate.ISSUER
    assert env["OIDC_CLIENT_ID"] == crmgate.CLIENT_ID
    assert env["OIDC_ALLOWED_GROUPS"] == crmgate.GROUP
    assert env["BASE_URL"] + "/auth/callback/oidc" == crmgate.REDIRECT_URI
    assert env["GOOGLE_SIGNIN_ENABLED"] == "false" and env["ALLOW_FIRST_LOGIN_ADMIN"] == "false"
    assert env["MCP_ENABLED"] == "false" and env["OAUTH_REGISTRATION"] == "disabled"
    assert env["SEED_ADMIN_EMAIL"] == "boss@s4biz.io"


def test_generated_secrets_are_valid_and_never_replaced():
    import base64
    env1, _ = agent.converge({}, "s" * 64, "172.18.0.2", "v1.0.0", "boss@s4biz.io")
    assert re.fullmatch(r"GK[0-9a-f]{24}", env1["S3_ACCESS_KEY"]), "not a Garage key ID"
    for k in ("TOKEN_ENCRYPTION_KEY", "OAUTH_SIGNING_KEY"):
        assert len(base64.b64decode(env1[k])) == 32, k
    assert len(env1["WS_TICKET_SECRET"]) >= 32
    env2, changed = agent.converge(env1, "s" * 64, "172.18.0.2", "v1.0.0", "boss@s4biz.io")
    assert env2 == env1 and changed == []
    env3, _ = agent.converge(env1, None, None, None, None)        # colt-web did not answer
    for k in ("OIDC_CLIENT_SECRET", "CADDY_IP", "SEED_ADMIN_EMAIL", "POSTGRES_PASSWORD"):
        assert env3[k] == env1[k], "%s was blanked by a failed read" % k
    assert env1["POSTGRES_PASSWORD"] in env1["DATABASE_URL"]


def test_nothing_starts_without_sign_in_and_an_admin():
    assert not agent.ready_to_run({"OIDC_CLIENT_SECRET": "x", "CADDY_IP": "1.2.3.4"})
    assert agent.ready_to_run({"OIDC_CLIENT_SECRET": "x", "CADDY_IP": "1.2.3.4",
                               "SEED_ADMIN_EMAIL": "a@s4biz.io"})


def test_no_route_unless_the_gate_refuses(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    agent.write_env({"OIDC_CLIENT_SECRET": "x", "CADDY_IP": "1", "SEED_ADMIN_EMAIL": "a@s4biz.io"},
                    str(env))
    monkeypatch.setattr(agent, "ENV", str(env))
    monkeypatch.setattr(agent, "caddy_container", lambda: "videodead-caddy-1")
    monkeypatch.setattr(agent, "gate_answers", lambda c: False)
    wrote = []
    monkeypatch.setattr(agent, "sh", lambda cmd, **kw: wrote.append(cmd) or (0, "", ""))
    assert agent.cmd_route() == 1
    assert not [c for c in wrote if "write" in c], "the CRM was published without its gate"


# ---- the proxy fragment -------------------------------------------------------------------------
def _caddy_code():
    return "\n".join(l.split("#", 1)[0] for l in _read("deploy", "caddy", "crm.caddy").splitlines())


def test_the_fragment_has_markers_and_puts_the_gate_in_front_of_everything():
    raw = _read("deploy", "caddy", "crm.caddy")
    assert raw.startswith("# crm:warpdrive BEGIN") and raw.rstrip().endswith("# crm:warpdrive END")
    code = _caddy_code()
    block = code[code.index("crm.herkos.net {"):code.index("s3.crm.herkos.net {")]
    route = block[block.index("route {"):]
    assert route.index("forward_auth colt-web:8000") < route.index("reverse_proxy crm-app:3000")
    assert route.index("forward_auth") < route.index("reverse_proxy @ws crm-ws:8080")
    assert "uri /api/crmgate/check" in route
    assert "handle /api/crmgate/*" in block
    assert "reverse_proxy crm-garage:3900" in code[code.index("s3.crm.herkos.net {"):]
    assert "sandbox" in code[code.index("s3.crm.herkos.net {"):], "stored files could render"


def test_caddyguard_watches_the_committed_fragment():
    src = _read("caddyguard.py")
    assert "crm__warpdrive.caddy" in src and '"__CRM_B64__", _b64(os.path.join(HERE, "deploy", ' \
        '"caddy", "crm.caddy"))' in src


# ---- the remote run and ship.py's call site ------------------------------------------------------
def test_the_script_backs_up_installs_routes_and_proves_the_restore_in_order():
    """Until 23 Dec 2026 the backup came AFTER the install. No backup, no change."""
    s = crm.build_script()
    order = [s.index(x) for x in ("agent.py backup", '[X] no backup, no change', "agent.py install", "agent.py route",
                                  "agent.py verify-restore", "enable --now crm-backup.timer")]
    assert order == sorted(order)
    for f in ("/opt/crm/compose.yml", "/opt/crm/garage.toml", "/opt/crm/VERSION",
              "/opt/crm/agent.py", "/opt/crm/crm.caddy"):
        assert f in s, f


def test_verdicts():
    good = {"install": 0, "route": 0, "backup": 0, "restore": 0}
    gated = ((302, "/api/crmgate/login?next=/", ""), (401, "", ""))
    assert crm.verdict(good, gated, True)[0] == crm.OK
    assert crm.verdict(dict(good, install=3), gated, True)[0] == crm.WAITING
    assert crm.verdict(dict(good, backup=1), gated, True)[0] == crm.FAILED
    assert crm.verdict(good, ((200, "", ""), (200, "", "")), True)[0] == crm.FAILED, \
        "an ungated CRM must FAIL the step"
    assert crm.verdict(good, ((0, "", "dns"), (0, "", "dns")), False)[0] == crm.WAITING


def test_ship_runs_the_crm_after_the_task_board():
    src = _read("ship.py")
    tree = ast.parse(src)
    calls = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call)
             and "os.path.join(HERE, 'crm.py')" in ast.unparse(n)]
    assert calls, "ship.py never calls crm.py"
    assert src.index('os.path.join(HERE, "tasks.py")') < src.index('os.path.join(HERE, "crm.py")')


def test_the_oidc_group_has_one_value():
    assert agent.OIDC_GROUP == crmgate.GROUP
