"""Who announces an address, who is behind a number, over which carriers: sources whose terms allow a paid product. Nothing asks the internet."""
import gzip
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENG = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
sys.path.insert(0, ENG)
import bgp_resilience as B  # noqa: E402
import netfacts as N  # noqa: E402


def ip(s):
    import ipaddress
    return int(ipaddress.ip_address(s))


TABLE = "\n".join("%d\t%d\t%d\t%s\t%s" % r for r in ((ip("8.8.0.0"), ip("8.8.3.255"), 64500, "US", "ACME-NET"), (ip("8.8.4.0"), ip("8.8.4.255"), 0, "None", "Not routed"), (ip("9.9.9.0"), ip("9.9.9.255"), 64501, "DE", "OTHER")))
# The shape of the answers is copied from api.routeviews.org/docs, read on 1 Jan 2027.
PATHS = ["6447 64700 64601 64500 64500 64500", "64800 64602 64500", "64603 64500", "64700 64601 64500"]
WORLD = {"/asn/64500": ["8.8.0.0/22", "8.8.1.0/24", "2001:db8::/32"], "/prefix/8.8.0.0/22": [{"prefix": "8.8.0.0/22", "origin_asn": 64500, "reporting_peers": [{"as_path": p} for p in PATHS]}, {"prefix": "0.0.0.0/0", "origin_asn": 1, "reporting_peers": []}],
         "/prefix/8.8.1.0/24": [], "/prefix/2606:4700::1/128": [{"prefix": "2606:4700::/32", "origin_asn": 64502}],
         "/asns/64500": {"data": {"asn": {"asnName": "ACME-NET", "organization": {"orgName": "Acme Example Ltd"}}}},
         "/asnLinks/64500": {"data": {"asnLinks": {"edges": [{"node": {"asn1": {"asn": "64601"}, "relationship": "provider"}}, {"node": {"asn1": {"asn": "64602"}, "relationship": "peer"}}]}}}}


@pytest.fixture()
def net(tmp_path, monkeypatch):
    p = tmp_path / "t.gz"
    p.write_bytes(gzip.compress(TABLE.encode()))
    monkeypatch.setattr(N, "shelf", lambda: str(p))
    monkeypatch.setattr(N.time, "sleep", lambda s: None)
    world = dict(WORLD)

    def get(url, timeout=0):
        for base in (N.RV, N.CA):
            if url.startswith(base) and url[len(base):] in world:
                return world[url[len(base):]]
        raise OSError("down")
    monkeypatch.setattr(N, "_get", get)
    N._mem.clear()
    N._caida.cache_clear()
    yield world
    N._mem.clear()
    N._caida.cache_clear()


def test_an_address_its_network_and_its_holder(net):
    assert N.of_ip("8.8.1.77") == (64500, "8.8.0.0/22") and N.holder("AS64500") == "ACME-NET - Acme Example Ltd"
    assert N.of_ip("8.8.4.4") == (None, None) == N.of_ip("10.0.0.1") == N.of_ip("nonsense"), "not announced, private, no address"
    assert N.of_ip("2606:4700::1") == (64502, "2606:4700::/32")


def silent(url, **k):
    raise OSError("RIPEstat is silent")


def test_ripestat_is_asked_first_and_the_second_road_helps_when_it_is_silent(net, monkeypatch):
    import shodan_recon as R
    monkeypatch.setattr(R, "_get_json", lambda url, **k: {"data": {"asns": [{"asn": 7, "holder": "From RIPEstat"}], "resource": "8.8.0.0/16", "holder": "From RIPEstat", "prefixes": [{"prefix": "8.8.0.0/16"}]}} if url.startswith("https://stat.ripe.net/") else silent(url))
    assert R._ip_to_asn("8.8.1.77") == ("AS7", "8.8.0.0/16", "From RIPEstat") and R._ripe_prefixes("AS64500") == ["8.8.0.0/16"] and R._ripe_holder("AS64500") == "From RIPEstat"
    monkeypatch.setattr(R, "_get_json", silent)
    assert R._ip_to_asn("8.8.1.77") == ("AS64500", "8.8.0.0/22", "ACME-NET - Acme Example Ltd")
    assert R._ripe_prefixes("AS64500") == ["8.8.0.0/22", "8.8.1.0/24", "2001:db8::/32"] and R._ripe_holder("AS64500").endswith("Acme Example Ltd")


def test_a_carrier_hands_routes_on_and_a_peer_does_not(net):
    assert N.carriers_in(PATHS, 64500) == ({64601, 64602}, {64603})
    c = N.carriers("AS64500")
    assert c["upstreams"] == [64601] and c["others"] == [64602, 64603] and c["from"] == "RouteViews and CAIDA", "CAIDA says 64602 is only a peer"
    del net["/asnLinks/64500"]
    assert N.carriers("AS64500")["upstreams"] == [64601, 64602]


def test_no_answer_is_unknown_and_never_a_finding(net, monkeypatch):
    net.clear()
    monkeypatch.setattr(B, "_get_json", lambda url, **k: B._FETCH_ERRORS.append({"url": url}) or {})
    assert N.carriers("AS64500") is None
    r = B.assess(["AS64500"], "Acme")
    assert r["rag"] == "UNKNOWN" and not r["nis2"]["gap"], r["why"]


def test_the_carriers_come_over_the_second_road_when_ripestat_is_silent(net, monkeypatch):
    monkeypatch.setattr(B, "_get_json", lambda url, **k: B._FETCH_ERRORS.append({"url": url}) or {})
    assert B.assess(["AS64500"], "Acme")["all_upstreams"] == [64601]


def test_ripestat_and_peeringdb_answer_as_before(net, monkeypatch):
    def get(url, **k):
        return {"data": {"neighbours": [{"asn": 1, "type": "left"}, {"asn": 2, "type": "left"}, {"asn": 3, "type": "right"}]}} if "asn-neighbours" in url else {"data": [{"ix_id": 1, "name": "IX"}]} if "netixlan" in url else {"data": {}}
    monkeypatch.setattr(B, "_get_json", get)
    r = B.assess(["AS64500"], "Acme")
    assert r["all_upstreams"] == [1, 2] and r["ix_presence"] == 1


def test_without_the_table_the_routes_answer(net, monkeypatch, tmp_path):
    monkeypatch.setattr(N, "shelf", lambda: str(tmp_path / "none"))
    net["/prefix/8.8.1.77/32"] = net["/prefix/8.8.0.0/22"]
    assert N.of_ip("8.8.1.77") == (64500, "8.8.0.0/22")


def test_no_source_went_away():
    """His decision of 1 January 2027: RIPEstat and PeeringDB stay. The new table is one more, not one instead."""
    import asn_sources
    src = open(os.path.join(ENG, "asn_sources.py"), encoding="utf-8").read()
    assert all(callable(getattr(asn_sources, f)) and '("%s", %s)' % (n, f) in src for n, f in (("ripestat", "ripestat"), ("he_net", "he_net"), ("ripe-db", "ripe_db"), ("caida", "caida"), ("peeringdb", "peeringdb"), ("bgpview", "bgpview"), ("table", "table")))


def test_the_daily_round_keeps_the_table(tmp_path, monkeypatch):
    import clouds
    import leakwatch
    monkeypatch.setattr(leakwatch, "_dir", lambda: str(tmp_path))
    monkeypatch.setitem(clouds.LEAST, "networks", 0)
    raw = gzip.compress((TABLE + "\n%d\t%d\t14061\tUS\tDIGITALOCEAN-ASN" % (ip("9.9.10.0"), ip("9.9.10.255"))).encode())

    def get(u):
        if "iptoasn" in u:
            return raw
        raise OSError("down")
    assert clouds.renew(get=get, now=2e9) == ["networks"]
    assert (tmp_path / "ip2asn-v4.tsv.gz").read_bytes() == raw


def test_the_decks_name_the_source():
    js = open(os.path.join(ENG, "build_findings_deck.js"), encoding="utf-8").read()
    assert "RouteViews (www.routeviews.org, CC BY 4.0)" in js
