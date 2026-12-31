"""Names, and patience with Shodan (31 Dec 2026: the long pass broke the server's name service and then found nobody)."""
import os
import socket
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts"))
import audit_fp as A  # noqa: E402
import names as N  # noqa: E402
import shodan_recon as R  # noqa: E402


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(N, "_cache", {})
    monkeypatch.setattr(N, "_state", {"good": 0, "bad": 0})
    monkeypatch.setattr(N, "_known", {})


def ans(*rows, st=0):
    return {"Status": st, "Answer": [{"type": t, "data": d} for t, d in rows]}


def test_one_answer_holds_addresses_and_aliases():
    d = ans((5, "acme.mail.protection.outlook.com."), (1, "52.97.1.1"), (1, "52.97.1.1"))
    assert N.read("autodiscover.acme.example", d) == ("found", ["52.97.1.1"], ["acme.mail.protection.outlook.com"])
    assert N.read("x", ans(st=3))[0] == "none" and N.read("x", ans(st=2))[0] == "unknown" and N.read("x", None)[0] == "unknown" and N.read("x", ans())[0] == "none"


def test_thousands_of_names_never_touch_the_servers_resolver(monkeypatch):
    monkeypatch.setattr(N, "_https", lambda k, n: ans((1, "192.0.2.1")) if n.startswith("a") else ans(st=3))
    monkeypatch.setattr(N, "_system", lambda n: pytest.fail("the server's own resolver was asked"))
    got = R._resolve_many(["%s%d.acme.example" % (c, i) for c in "ab" for i in range(1500)])
    assert len(got) == 1500


def test_unknown_is_not_none_and_one_dead_way_is_not_the_end(monkeypatch):
    seen = []

    def https(k, n):
        seen.append(k)
        if k == 0:
            raise OSError("down")
        return ans((1, "192.0.2.7"))
    monkeypatch.setattr(N, "_https", https)
    monkeypatch.setattr(N, "_system", lambda n: ("unknown", [], []))
    assert N.addresses("a.acme.example") == ["192.0.2.7"]
    monkeypatch.setattr(N, "_https", lambda k, n: ans(st=2))
    assert N.aliases("b.acme.example") is None and "b.acme.example" not in N._cache              # asked again next time


def test_a_closed_way_is_not_tried_five_thousand_times(monkeypatch):
    n = []
    monkeypatch.setattr(N, "_https", lambda k, x: n.append(1) or (_ for _ in ()).throw(OSError("closed")))
    monkeypatch.setattr(N, "_system", lambda x: ("none", [], []))
    for i in range(200):
        N.addresses("n%d.acme.example" % i)
    assert len(n) <= N.GIVE_UP + 1


def test_nobody_knows_whose_it_is_so_it_is_not_claimed(monkeypatch):
    monkeypatch.setattr(N, "look", lambda n: ("unknown", [], []))
    assert R._is_saas_tenancy("autodiscover.acme.example") is True
    monkeypatch.setattr(N, "look", lambda n: ("found", ["192.0.2.1"], []))
    assert R._is_saas_tenancy("vpn.acme.example") is False


def test_our_sources_are_still_found_when_the_name_service_pauses(monkeypatch):
    real, down = socket.getaddrinfo, []

    def service(host, port, *a, **k):
        if down:
            raise socket.gaierror(socket.EAI_AGAIN, "pause")
        return [(2, 1, 6, "", ("192.0.2.5", port))]
    monkeypatch.setattr(socket, "getaddrinfo", service)
    monkeypatch.setattr(N, "_real", None)
    monkeypatch.setattr(N, "look", lambda n: ("found", ["192.0.2.9"], []) if n == "crt.example" else ("unknown", [], []))
    N.steady()
    try:
        first = socket.getaddrinfo("api.example", 443)
        down.append(1)
        assert socket.getaddrinfo("api.example", 443) == first and socket.getaddrinfo("crt.example", 443)[0][4] == ("192.0.2.9", 443)
        with pytest.raises(socket.gaierror):
            socket.getaddrinfo("nobody.example", 443)
    finally:
        socket.getaddrinfo = real
        N._real = None


class Line:
    def __init__(self, fails, text="Unable to connect to Shodan"):
        self.n, self.text = fails, text

    def _go(self):
        if self.n:
            self.n -= 1
            raise RuntimeError(self.text)

    def search_cursor(self, q):
        self._go()
        yield from (1, 2, 3)

    def host(self, ip):
        self._go()
        return {"ip_str": ip}


def test_patience_with_the_line_and_only_with_the_line():
    waits = []
    assert list(R.Patient(Line(2), waits.append).search_cursor("q")) == [1, 2, 3] and waits == [3, 10]
    assert R.Patient(Line(1), waits.append).host("192.0.2.1")["ip_str"] == "192.0.2.1"
    waits.clear()
    with pytest.raises(RuntimeError):
        R.Patient(Line(1, "Access denied (403)"), waits.append).host("x")                     # an answer is an answer
    assert not waits
    p = R.Patient(Line(10**6), waits.append)
    for _ in range(50):
        with pytest.raises(RuntimeError):
            p.host("x")
    assert sum(waits) <= 180, "a dead line costs three minutes in a run, not three for each question"


def test_a_finding_that_names_the_customer_is_not_thrown_out():
    fj = {"target": {"owned": {"domains": ["acme.example"], "brand_tokens": ["acme"]}}, "summary": {}, "findings": [
        {"id": "M1", "sev": "MEDIUM", "evidence": ["192.0.2.1:443"], "proof": {"owner": ["certificate or host name"]}}, {"id": "M2", "sev": "MEDIUM", "evidence": ["192.0.2.2:443"], "proof": {"owner": []}}]
        + [{"id": "L%d" % i, "sev": "LOW", "evidence": ["acme.example"]} for i in range(5)]}
    _, dropped, refused = A.apply_fixes(fj, [{"id": "M1"}, {"id": "M2"}])
    assert dropped == ["M2"] and refused == ["M1"]


def test_the_run_uses_it():
    with open(os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts", "run_assessment.py"), encoding="utf-8") as fh:
        s = fh.read()
    assert s.index("names.steady()") < s.index("R.resolve_identity(a.seed")
    with open(R.__file__, encoding="utf-8") as fh:
        assert 'api = Patient(shodan.Shodan(os.environ["SHODAN_API_KEY"]))' in fh.read()
