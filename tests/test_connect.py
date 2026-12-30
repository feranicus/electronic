"""Keys and webhooks (webapp/backend/app/connect.py). Nothing here reaches the internet."""
import asyncio
import inspect
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
fastapi = pytest.importorskip("fastapi")

ME, OTHER = "eva@acme.example", "tom@zeta.example"


@pytest.fixture()
def K(tmp_path, monkeypatch):
    from app import connect
    monkeypatch.setattr(connect, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(connect, "_calls", {})
    return connect


def app_of(K, tmp_path, allowed=lambda e: True, who=ME, started=None):
    jobs = {"j1": {"job_id": "j1", "email": ME, "company": "Acme", "status": "done", "created": 0, "summary": {"high": 2}},
            "j2": {"job_id": "j2", "email": OTHER, "company": "Zeta", "status": "done", "created": 0, "summary": {}}}

    async def start(email, company, lang, request):
        started.append((email, company, lang))
        return {"job_id": "j9"}
    app = fastapi.FastAPI()
    app.include_router(K.build_router(signed_in=lambda r: who, allowed=allowed, runs=lambda e: [j for j in jobs.values() if j["email"] == e], run_of=jobs.get,
                                      folder=lambda e, i: Path(tmp_path), start=start))
    return app


def call(app, method, path, key="", body=None):
    raw, q = (json.dumps(body).encode() if body is not None else b""), path.partition("?")
    hd = [(b"host", b"t"), (b"content-type", b"application/json")] + ([(b"authorization", ("Bearer " + key).encode())] if key else [])
    got, sent = {"b": b""}, []

    async def receive():
        if sent:
            return {"type": "http.disconnect"}
        sent.append(1)
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(m):
        if m["type"] == "http.response.start":
            got["s"], got["h"] = m["status"], dict(m["headers"])
        else:
            got["b"] += m.get("body", b"")
    asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http", "path": q[0], "raw_path": q[0].encode(), "root_path": "",
                     "query_string": q[2].encode(), "headers": hd, "client": ("192.0.2.1", 1), "server": ("t", 80)}, receive, send))
    try:
        return got["s"], json.loads(got["b"])
    except ValueError:
        return got["s"], got["b"].decode("utf-8-sig")


def test_a_key_is_shown_once_and_only_its_hash_is_kept(K, tmp_path):
    app = app_of(K, tmp_path)
    key = call(app, "POST", "/api/connect/keys", body={"name": "SIEM"})[1]["key"]
    assert K.owner("Bearer " + key) == ME and not K.owner("Bearer " + key[:-1] + ("a" if key[-1] != "a" else "b")) and not K.owner(key) and not K.owner(None)
    board = json.dumps(call(app, "GET", "/api/connect")[1])
    assert key not in board and "hash" not in board and key[-4:] in board
    assert key.encode() not in (tmp_path / "connect.sqlite").read_bytes()
    i = json.loads(board)["keys"][0]["id"]
    call(app_of(K, tmp_path, who=OTHER), "DELETE", "/api/connect/keys/" + i)
    assert K.owner("Bearer " + key) == ME                              # a stranger deletes nothing
    call(app, "DELETE", "/api/connect/keys/" + i)
    assert not K.owner("Bearer " + key)


def test_five_keys_and_no_more(K):
    for _ in range(K.MAX_KEYS):
        K.new_key(ME, "x")
    with pytest.raises(ValueError):
        K.new_key(ME, "x")


def test_what_a_key_can_and_can_not(K, tmp_path):
    key, started = K.new_key(ME, "x"), []
    app = app_of(K, tmp_path, started=started)
    for m, p in (("GET", "/api/v1/assessments"), ("GET", "/api/v1/assessments/j1"), ("GET", "/api/v1/assessments/j1/findings"), ("POST", "/api/v1/assessments")):
        assert call(app, m, p, body={"company": "Acme"} if m == "POST" else None)[0] == 401
        assert call(app_of(K, tmp_path, allowed=lambda e: False, started=started), m, p, key, {"company": "A"} if m == "POST" else None)[0] == 401      # blocked account
    assert not started
    s, d = call(app, "GET", "/api/v1/assessments", key)
    assert s == 200 and [x["id"] for x in d["assessments"]] == ["j1"]
    assert call(app, "GET", "/api/v1/assessments/j1", key)[1]["counts"]["high"] == 2
    assert call(app, "GET", "/api/v1/assessments/j2", key)[0] == 404 == call(app, "GET", "/api/v1/assessments/j2/findings", key)[0]              # somebody else's
    assert call(app, "GET", "/api/v1/assessments/j1/findings", key)[0] == 409
    (tmp_path / "Acme_Herkos_Findings.json").write_text('{"n": 1}')
    (tmp_path / "Acme_Herkos_Findings.csv").write_text("a,b")
    assert call(app, "GET", "/api/v1/assessments/j1/findings", key)[1] == {"n": 1} and call(app, "GET", "/api/v1/assessments/j1/findings?format=csv", key)[1] == "a,b"
    (tmp_path / "v2_Acme_Herkos_Findings.json").write_text('{"n": 2}')
    assert call(app, "GET", "/api/v1/assessments/j1/findings", key)[1] == {"n": 2} and call(app, "GET", "/api/v1/assessments/j1/findings?format=xml", key)[0] == 400
    assert call(app, "POST", "/api/v1/assessments", key, {"company": "Acme", "lang": "de"}) == (202, {"id": "j9", "status": "running"}) and started == [(ME, "Acme", "de")]


def test_sixty_calls_a_minute(K):
    assert not any(K.too_fast(ME, 1000.0) for _ in range(K.PER_MIN))
    assert K.too_fast(ME, 1001.0) and not K.too_fast(OTHER, 1001.0) and not K.too_fast(ME, 1061.5)


def net(*ips):
    return lambda *a, **k: [(0, 0, 0, "", (i, 443)) for i in ips]


@pytest.mark.parametrize("url,ips", [("http://a.example/", ["1.1.1.1"]), ("https://u:p@a.example/", ["1.1.1.1"]), ("https://a.example/", ["127.0.0.1"]), ("https://a.example/", ["1.1.1.1", "10.0.0.5"]),
                                     ("https://a.example/", ["169.254.169.254"]), ("https://a.example/", ["::ffff:172.17.0.1"]), ("https://a.example/", ["fd00::1"]), ("https://a.example/", []),
                                     ("https://a.example/x y", ["1.1.1.1"]), ("https://a.example:99999/", ["1.1.1.1"]), ("", ["1.1.1.1"])])
def test_a_webhook_never_points_inside(K, url, ips):
    with pytest.raises(ValueError):
        K.target(url, net(*ips))
    with pytest.raises(ValueError):
        K.new_hook(ME, url, net(*ips))


class Conn:
    code, seen = 200, []

    def __init__(self, host, port, addr):
        self.to = (host, port, addr)

    def request(self, m, path, body, headers):
        Conn.seen.append((self.to, m, path, body, headers))

    def getresponse(self):
        return type("R", (), {"status": Conn.code})()

    def close(self):
        pass


def test_the_message_goes_to_the_checked_address_and_is_signed(K):
    Conn.seen, Conn.code = [], 200
    assert K.post("https://a.example/h?x=1", "s3", {"id": "j1"}, now=5, open_=Conn, resolve=net("1.1.1.1")) == ""
    to, m, path, body, hd = Conn.seen[0]
    assert to == ("a.example", 443, "1.1.1.1") and (m, path) == ("POST", "/h?x=1") and hd["X-Herkos-Signature"] == K.sign("s3", 5, body) != K.sign("s3", 6, body)
    Conn.code = 302
    assert "302" in K.post("https://a.example/", "s", {}, open_=Conn, resolve=net("1.1.1.1"))                         # a redirect is a no
    n = len(Conn.seen)
    assert "public" in K.post("https://a.example/", "s", {}, open_=Conn, resolve=net("10.0.0.1")) and len(Conn.seen) == n      # moved inside later: nothing is sent


def test_three_tries_and_the_page_shows_why(K):
    K.new_hook(ME, "https://a.example/", net("1.1.1.1"))
    n, waits = [], []
    K.tell(ME, {}, sleep=waits.append, send=lambda *a: n.append(1) or "the server answered 500")
    assert len(n) == 3 and waits == list(K.TRIES) and K._q("SELECT state FROM hooks")[0]["state"] == "the server answered 500"
    K.tell(ME, {}, sleep=waits.append, send=lambda *a: "")
    assert K._q("SELECT state FROM hooks")[0]["state"] == "ok"


def test_the_message_holds_counts_and_no_finding(K, monkeypatch):
    got = []
    monkeypatch.setattr(K.threading, "Thread", lambda target, args, **k: type("T", (), {"start": lambda s: got.append(args)})())
    K.finished(ME, "j1", "Acme", "done", {"critical": 1, "findings": ["192.0.2.1"]})
    assert not got                                                      # no webhook, no thread
    K.new_hook(ME, "https://a.example/", net("1.1.1.1"))
    K.finished(ME.upper(), "j1", "Acme", "done", {"critical": 1, "findings": ["192.0.2.1"]})
    assert got[0][1]["counts"] == {"critical": 1, "high": 0, "medium": 0, "low": 0} and "192.0.2.1" not in json.dumps(got[0][1])


def test_the_wiring():
    from app import main
    assert "return await _start_assessment(" in inspect.getsource(main.assess) and "return await _start_assessment(" in inspect.getsource(main._start_by_key)
    assert "_enforce_quota(" in inspect.getsource(main._start_assessment)          # the same limits for a key
    s = inspect.getsource(main._run_job)
    assert s.index('store.finish_job(job_id, decks, summary, status="done")') < s.index("connect.finished(")
    assert main._key_allowed("nobody@unknown.example") is False
