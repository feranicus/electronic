"""Inside a cloud account (K10). Accounts, companies and servers are invented; the shape of the file is the one Prowler 5.55.0 wrote on 1 Jan 2027."""
import base64
import gzip
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "webapp", "backend"))
NOW = 1798800000.0
OK = {"company": "Acme Example", "by": "Ana Example, IT manager", "ref": "letter of 2 January 2027", "until": "2027-02-01", "accounts": ""}
PLAIN = "a word that must not survive"


def finding(check="s3_bucket_public_access", sev="Critical", status="FAIL", res="demo-exports", acc="123456789012", muted=False):
    return {"message": "m", "metadata": {"event_code": check, "product": {"name": "Prowler", "uid": "prowler", "vendor_name": "Prowler", "version": "5.55.0"}, "profiles": ["cloud"], "version": "1.5.0"}, "severity_id": 5, "severity": sev,
            "status": "Suppressed" if muted else "New", "status_code": status, "status_detail": "Bucket %s is open." % res, "unmapped": {"compliance": {"ISO27001-2022": ["A.5.15", "A.8.3"], "CIS-5.0": ["2.1"]}, "provider": "aws"},
            "finding_info": {"title": "Bucket is not public " + check, "desc": "d"}, "resources": [{"name": res, "uid": "arn:" + res, "region": "eu-central-1", "group": {"name": "s3"}, "data": {"metadata": {"env": [{"name": "DB_PASSWORD", "value": PLAIN}]}}}],
            "cloud": {"account": {"uid": acc, "name": ""}, "provider": "aws", "region": "eu-central-1"}, "remediation": {"desc": "Block public access.", "references": ["javascript:alert(1)", "https://docs.example/s3"]}, "risk_details": "Anybody can read it.", "time_dt": "2027-01-01T10:00:00"}


@pytest.fixture()
def I(tmp_path, monkeypatch):
    from app import inside
    monkeypatch.setattr(inside, "DATA_DIR", tmp_path)
    return inside


def test_the_file_becomes_cards_and_no_setting_survives(I, tmp_path):
    raw = json.dumps([finding(), finding(res="b2"), finding("iam_no_mfa", "High"), finding("fine", status="PASS"), finding("quiet", muted=True)], indent=4).encode()
    for data in (raw, gzip.compress(raw)):
        r = I.look(OK, data, "eva@s4biz.io", now=NOW)
        assert [(c["check"], c["sev"], c["n"]) for c in r["cards"]] == [("s3_bucket_public_access", "Critical", 2), ("iam_no_mfa", "High", 1)]
    page = open(tmp_path / "inside" / r["id"] / "report.html", encoding="utf-8").read()
    everything = "".join(open(os.path.join(d, f), encoding="utf-8").read() for d, _x, fs in os.walk(tmp_path) for f in fs)
    assert PLAIN not in everything and "javascript:" not in page and "https://docs.example/s3" in page and "A.8.3" in page and "Ana Example" in page


def test_one_finding_after_the_other_also_across_the_edge_of_a_block(I):
    raw = json.dumps([finding(res="r%d" % i) for i in range(3000)]).encode()
    assert len(raw) > 2 << 20 and sum(1 for _ in I.rows(raw)) == 3000


@pytest.mark.parametrize("raw", [b"", b"hello", b"[1, 2]", b'{"a": 1}', b"[", json.dumps([dict(finding(), metadata={"product": {"name": "Other"}})]).encode()])
def test_another_file_is_refused_with_a_reason(I, raw):
    with pytest.raises(I.No):
        I.look(OK, raw, "x", now=NOW)
    assert I.every() == []


@pytest.mark.parametrize("bad", [{"company": ""}, {"by": "Ana"}, {"ref": ""}, {"until": "soon"}, {"until": "2026-12-01"}])
def test_without_a_permission_nothing_is_read(I, bad):
    def never():
        pytest.fail("it was read")
        yield
    with pytest.raises(I.No):
        I.look(dict(OK, **bad), never, "x", own=True, now=NOW)


def test_an_account_nobody_named_is_refused(I):
    raw = json.dumps([finding()]).encode()
    with pytest.raises(I.No, match="does not name this account"):
        I.look(dict(OK, accounts="999999999999"), raw, "x", now=NOW)
    assert I.look(dict(OK, accounts="999999999999, 123456789012"), raw, "x", now=NOW)["cards"]


def test_new_and_repaired_since_the_last_look(I):
    I.look(OK, json.dumps([finding(), finding("old_one")]).encode(), "x", now=NOW)
    r = I.look(OK, json.dumps([finding(), finding("new_one")]).encode(), "x", now=NOW + 100)
    assert r["new"] == ["new_one"] and [c["check"] for c in r["repaired"]] == ["old_one"] and r["before"] == NOW


CLOUD = {
    "/v2/account": {"account": {"uuid": "acc-1"}},
    "/v2/droplets?per_page=200": {"droplets": [{"id": 1, "name": "web", "features": ["backups", "monitoring"], "tags": [], "region": {"slug": "fra1"}}, {"id": 2, "name": "old", "features": [], "tags": ["t"], "region": {"slug": "fra1"}}]},
    "/v2/firewalls?per_page=200": {"firewalls": [{"name": "fw", "droplet_ids": [1], "tags": [], "inbound_rules": [{"protocol": "tcp", "ports": "22", "sources": {"addresses": ["0.0.0.0/0"]}}, {"protocol": "tcp", "ports": "5000-6000", "sources": {"addresses": ["::/0"]}},
                                                                                                             {"protocol": "tcp", "ports": "6379", "sources": {"addresses": ["10.0.0.0/8"]}}]}]},
    "/v2/databases?per_page=200": {"databases": [{"id": "d1", "name": "main", "num_nodes": 2}]}, "/v2/databases/d1/firewall": {"rules": []},
    "/v2/kubernetes/clusters?per_page=200": {"kubernetes_clusters": []}, "/v2/load_balancers?per_page=200": {"load_balancers": []},
    "/v2/spaces/keys?per_page=200": {"keys": [{"name": "all", "grants": [{"bucket": "", "permission": "fullaccess"}]}, {"name": "one", "grants": [{"bucket": "b", "permission": "read"}]}]},
}


def test_our_own_cloud_and_no_answer_is_never_fine(I):
    def get(p):
        return (200, CLOUD[p]) if p in CLOUD else (403, {})
    lines, blind = I.digitalocean(get)
    bad = {(x["check"], x["resource"]) for x in lines if x["fail"]}
    assert bad == {("do_droplet_firewall", "old"), ("do_droplet_backup", "old"), ("do_droplet_monitoring", "old"), ("do_ssh_open", "fw"), ("do_data_port_open", "fw"), ("do_database_sources", "main"), ("do_storage_key", "all")}
    assert blind == ["policies (403)"] and not any(x["check"] == "do_no_alarm" for x in lines)
    assert next(x for x in lines if x["check"] == "do_data_port_open")["detail"].endswith("5432, 5601"), "6379 is open to the private network only"
    with pytest.raises(I.No, match="no answer"):
        I.look(OK, lambda p: (401, {}), "x", own=True, now=NOW)


def test_only_questions_are_asked(I):
    src = open(os.path.join(ROOT, "webapp", "backend", "app", "inside.py"), encoding="utf-8").read()
    assert "requests.get(" in src and not any("requests.%s(" % v in src for v in ("post", "put", "patch", "delete"))


def test_the_model_adds_no_number(I):
    raw = json.dumps([finding()]).encode()
    a = I.look(OK, raw, "x", write=lambda p: "One store is open to everybody and holds 900 files of customers. Close it first.", now=NOW)
    b = I.look(OK, raw, "x", write=lambda p: "One file store is public. Anybody can read it, so block public access first.", now=NOW)
    assert "900" not in a["said"] and "block public access first" in b["said"]


def test_the_doors_of_the_page(I, monkeypatch):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient
    who = {"u": "eva@s4biz.io"}

    def admin():
        raise HTTPException(status_code=403)
    app = FastAPI()
    app.include_router(I.build_router(view=lambda: who["u"], admin=admin))
    from app.campaign import door
    monkeypatch.setattr(door, "write", lambda *a, **k: "")
    c = TestClient(app)
    head = {"X-Permit": base64.b64encode(json.dumps(dict(OK, until="2099-01-01")).encode()).decode()}
    raw = json.dumps([finding()]).encode()
    assert c.post("/api/inside/file", content=raw).status_code == 400, "no permission, no reading"
    i = c.post("/api/inside/file", content=raw, headers=head).json()["id"]
    assert "Acme Example" in c.get("/api/inside/%s/report" % i).text and c.get("/api/inside/../x/report").status_code == 404
    assert c.post("/api/inside/own", json={}).status_code == 403
    who["u"] = "rival@reseller.example"
    assert [c.get("/api/inside").status_code, c.get("/api/inside/%s/report" % i).status_code, c.post("/api/inside/file", content=raw, headers=head).status_code, c.post("/api/inside/%s/delete" % i).status_code] == [404] * 4
    who["u"] = "eva@s4biz.io"
    assert c.post("/api/inside/%s/delete" % i).status_code == 200 and c.get("/api/inside").json()["runs"] == []


def test_the_commands_read_only_and_pin_the_version(I):
    for x in I.COMMANDS:
        assert "prowler==" + I.PROWLER in x["run"] and "--status FAIL -M json-ocsf" in x["run"] and x["right"]
