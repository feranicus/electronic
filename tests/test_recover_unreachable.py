"""recover.py when the DROPLET is silent (2026-12-20): every site timed out while ping answered and the twin
answered. A timeout is not a refusal - the ssh steps cannot run - so recover.py asks DigitalOcean, and power-cycles
ONLY after the operator types the confirmation. No network: socket, API and input are stubs."""
import io
import json
import os
import socket
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import recover as R  # noqa: E402


def _connect(states):
    def c(addr, timeout=None):
        st = states[addr[1]]
        if st == "open":
            return io.BytesIO()
        if st == "refused":
            raise ConnectionRefusedError()
        raise socket.timeout()
    return c


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _api(calls, status="active"):
    def opener(req, timeout=None):
        calls.append((req.get_method(), req.full_url, json.loads(req.data) if req.data else None,
                      req.headers.get("Authorization")))
        if req.full_url.endswith("/v2/droplets?per_page=200"):
            body = {"droplets": [{"id": 7, "name": "other", "status": "active",
                                  "networks": {"v4": [{"ip_address": "10.0.0.1", "type": "public"}]}},
                                 {"id": 42, "name": "prod", "status": status, "memory": 4096, "vcpus": 2,
                                  "region": {"slug": "fra1"},
                                  "networks": {"v4": [{"ip_address": R.HOST, "type": "public"}]}}]}
        elif "/actions?per_page" in req.full_url:
            body = {"actions": [{"type": "reboot", "status": "completed", "started_at": "2026-12-20T04:22:00Z"}]}
        else:
            body = {"action": {"id": 99, "type": (json.loads(req.data) or {}).get("type")}}
        return _Resp(json.dumps(body).encode())
    return opener


class A:
    dry = False


def test_states():
    assert R.tcp_state("h", 1, connect=_connect({1: "open"})) == "open"
    assert R.tcp_state("h", 1, connect=_connect({1: "refused"})) == "refused"
    assert R.tcp_state("h", 1, connect=_connect({1: "timeout"})) == "timeout"
    assert R.host_unreachable({22: "timeout", 443: "timeout"})
    assert not R.host_unreachable({22: "open", 443: "timeout"}), "ssh alive: the inside steps can run"
    assert not R.host_unreachable({22: "timeout", 443: "refused"}), "a REFUSAL is the proxy, not the host"


def test_token_from_local_env_file_never_printed(tmp_path, capsys):
    f = tmp_path / ".env"
    f.write_bytes(b"OTHER=1\nDO_API_TOKEN=dop_v1_" + b"x" * 20 + b"\n")
    tok, where = R.do_token(env={}, files=(str(f),))
    assert tok.startswith("dop_v1_") and ".env" in where
    assert R.do_token(env={}, files=(str(tmp_path / "missing"),))[0] == ""


def test_find_and_verdict():
    d = R.find_droplet(json.loads(_api([])(type("Q", (), {"get_method": lambda s: "GET", "full_url": R.DO_API + "/v2/droplets?per_page=200", "data": None, "headers": {}})()).read()), R.HOST)
    assert d["id"] == 42
    assert R.droplet_verdict(d, {22: "timeout", 443: "timeout"})[0] == "power_cycle"
    assert R.droplet_verdict(dict(d, status="off"), {22: "timeout", 443: "timeout"})[0] == "power_on"
    assert R.droplet_verdict({}, {22: "timeout", 443: "timeout"})[0] == "none"


def _run(monkeypatch, typed, states, status="active", dry=False):
    calls, out = [], io.StringIO()
    monkeypatch.setenv("DO_API_TOKEN", "dop_v1_" + "y" * 20)
    seq = {"n": 0}

    def connect(addr, timeout=None):
        seq["n"] += 1
        return _connect(states if seq["n"] <= 4 else {22: "open", 443: "open"})(addr, timeout)
    a = A()
    a.dry = dry
    monkeypatch.setattr(sys, "stdout", out)
    rc = R.unreachable_flow(a, connect=connect, opener=_api(calls, status), ask=lambda p: typed, sleep=lambda s: None)
    return rc, calls, out.getvalue()


def test_no_power_cycle_without_the_typed_yes(monkeypatch):
    rc, calls, out = _run(monkeypatch, "yes", {22: "timeout", 443: "timeout"})
    assert rc == 1 and not any(m == "POST" for m, *_ in calls), "'yes' is not the confirmation"
    assert "dop_v1_" not in out, "the token value is never printed"
    assert "not Caddy" in out


def test_power_cycle_on_typed_confirmation_then_waits_for_443(monkeypatch):
    rc, calls, out = _run(monkeypatch, "power cycle", {22: "timeout", 443: "timeout"})
    posts = [(u, b) for m, u, b, _ in calls if m == "POST"]
    assert rc == 0 and posts == [(R.DO_API + "/v2/droplets/42/actions", {"type": "power_cycle"})]
    assert ":443 answers again" in out


def test_powered_off_droplet_is_powered_on(monkeypatch):
    rc, calls, out = _run(monkeypatch, "POWER ON", {22: "timeout", 443: "timeout"}, status="off")
    assert [b for m, u, b, _ in calls if m == "POST"] == [{"type": "power_on"}]


def test_dry_and_reachable_change_nothing(monkeypatch):
    rc, calls, out = _run(monkeypatch, "POWER CYCLE", {22: "timeout", 443: "timeout"}, dry=True)
    assert rc == 1 and not any(m == "POST" for m, *_ in calls)
    rc, calls, out = _run(monkeypatch, "POWER CYCLE", {22: "open", 443: "timeout"})
    assert rc == -1 and calls == [], "ssh answers: hand over to the inside view, never touch the API"


def test_main_runs_the_silent_host_check_before_ssh():
    src = open(os.path.join(HERE, "recover.py"), encoding="utf-8").read()
    m = src[src.index("def main():"):]
    assert m.index("unreachable_flow(a)") < m.index("ssh_script(DIAGNOSE)")
