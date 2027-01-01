"""What the stored public records say about AI servers, consoles, open storage, keys in pages and online services (cloudfacts.py). All invented."""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
for p in (SCRIPTS, os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)
import cloudfacts as F  # noqa: E402
import shodan_recon as R  # noqa: E402


def rec(title="", html="", data="", product="", port=443, **k):
    return dict({"port": port, "product": product, "data": data, "http": {"title": title, "html": html}, "ssl": {}}, **k)


def kinds(m):
    return {k: s for s, k in R.classify_all(m)}


@pytest.mark.parametrize("m,kind,sev,word", [
    (rec(data="HTTP/1.1 200 OK\r\n\r\nOllama is running", port=11434), "ai_exposed", "HIGH", "no login of its own"), (rec(title="Ray Dashboard", port=8265), "ai_exposed", "HIGH", "Ray"), (rec(title="Open WebUI"), "ai_exposed", "HIGH", "Open WebUI"),
    (rec(title="Argo CD"), "ops_console", "HIGH", "Argo CD"), (rec(title="Grafana"), "ops_console", "MEDIUM", "Grafana"), (rec(title="Dashboard [Jenkins]"), "ops_console", "HIGH", "Jenkins"), (rec(data="HTTP/1.1 200 OK\r\nDocker-Distribution-Api-Version: registry/2.0\r\n", port=5000), "ops_console", "HIGH", "Registry"),
    (rec(html="<?xml version='1.0'?><ListBucketResult xmlns='x'><Name>b</Name>"), "bucket_open", "HIGH", "list of files")])
def test_a_program_that_names_itself_is_found(m, kind, sev, word):
    assert kinds(m).get(kind) == sev and word in next(w for _s, k, w in F.service(m) if k == kind)
    assert kind in R.TEMPLATES and R.proof_state(m, kind) in ("observed", "visible")


@pytest.mark.parametrize("m", [rec(port=11434), rec(port=8265, data="HTTP/1.1 200 OK"), rec(title="Our new Grafana training course"), rec(title="Welcome", html="<p>We love Ollama and Jenkins. Ask us about MinIO</p>"), rec(title="Consultants Nomadic"), rec(title="Harbor Hotel"), rec(title="Trafficking"), rec(title="Sparkasse Login")])
def test_a_port_or_a_word_in_a_text_proves_nothing(m):
    assert F.service(m) == []


def test_a_key_in_a_page_is_named_and_never_repeated():
    full = "ghp_" + "a1B2" * 10
    half = "AKIA" + "Z9Y8X7W6V5U4T3S2"
    m = rec(html="<script>var t='%s'</script>" % full)
    assert kinds(m)["key_in_page"] == "CRITICAL" and full not in json.dumps(F.service(m)) and full[:8] not in json.dumps(F.service(m))
    assert kinds(rec(html=half))["key_in_page"] == "MEDIUM", "the number of a key without its second half opens nothing by itself"
    assert F.service(rec(html="AKIA" + "IOSFODNN7EXAMPLE")) == [], "the example of the manual"
    assert F.service(rec(html="https://x.example/a?sig=short")) == []


def test_what_the_domain_has_signed_up_for():
    txt = ["MS=ms1", "openai-domain-verification=x", "docusign=1", "random=1", "v=spf1 include:spf.protection.outlook.com include:mail.zendesk.com -all"]
    al = {"enterpriseenrollment.acme.com": ["enterpriseenrollment-s.manage.microsoft.com"], "selector1._domainkey.acme.com": ["selector1-acme-com._domainkey.acmegroup.onmicrosoft.com"], "sip.acme.com": ["pbx.acme.com"]}
    s = F.signed("acme.com", txt, ["acme-com.mail.protection.outlook.com"], lambda n: al.get(n, []))
    got = {r["name"]: r for r in s["rows"]}
    assert set(got) == {"Microsoft 365", "OpenAI ChatGPT", "DocuSign", "Zendesk", "Microsoft Intune"} and s["tenant_name"] == "acmegroup"
    assert got["Microsoft 365"]["how"] == ["may send mail in your name", "proof text", "receives your mail", "signs your mail"] and got["OpenAI ChatGPT"]["group"] == "AI services"
    assert F.signed("acme.com", None, [], lambda n: None) == {"rows": [], "tenant_name": ""}, "nobody could say is not a finding"


def test_the_microsoft_organisation_three_answers():
    ok = json.dumps({"issuer": "https://login.microsoftonline.com/00000000-1111-2222-3333-444444444444/v2.0", "tenant_region_scope": "EU"})
    assert F.tenant("acme.com", lambda u: (200, ok)) == {"id": "00000000-1111-2222-3333-444444444444", "region": "EU"}
    assert F.tenant("acme.com", lambda u: (400, "{}")) == {} and F.tenant("acme.com", lambda u: (503, "busy")) is None


def test_pages_name_their_storage_and_nothing_is_opened():
    m = rec(html='<img src="https://acme-media.s3.eu-central-1.amazonaws.com/logo.png"><script src="https:\\/\\/storage.googleapis.com\\/acme-bucket\\/a.js"></script><a href="https://fonts.googleapis.com/x">')
    got = F.loads({"192.0.2.1": [m, m]})
    assert [(r["name"], r["provider"], r["on"]) for r in got] == [("acme-media.s3.eu-central-1.amazonaws.com", "AWS", ["192.0.2.1"]), ("storage.googleapis.com/acme-bucket", "Google Cloud", ["192.0.2.1"])]
    with open(os.path.join(SCRIPTS, "cloudfacts.py"), encoding="utf-8") as fh:
        asked = re.findall(r'https://[^"\s]+', fh.read())
    assert {u.split("/")[2] for u in asked} == {"login.microsoftonline.com", "herkos.net)"}, "one public document of Microsoft, and our own name"


def test_the_slide_in_four_languages(tmp_path):
    from test_countries import deck_input, slides
    c = {"rows": [], "gone": [], "through": [], "services": [{"group": "AI services", "name": "OpenAI ChatGPT", "how": ["proof text"]}, {"group": "Development", "name": "Postman", "how": ["proof text"]}], "tenant": {"name": "acmegroup", "region": "EU"}, "loads": [{"name": "acme.blob.core.windows.net", "provider": "Microsoft Azure"}]}
    for lang, head in (("en", "ONLINE SERVICES"), ("de", "ONLINE-DIENSTE"), ("pt", "SERVI\u00c7OS ONLINE"), ("ru", "\u041e\u041d\u041b\u0410\u0419\u041d")):
        s = slides(tmp_path, dict(deck_input(), cloud=c), lang)
        at = [x for x in s if head in x]
        assert len(at) == 1 and "OpenAI ChatGPT" in at[0] and "acmegroup" in at[0] and "acme.blob" in at[0]
        assert lang == "en" or not re.search(r"AI services|Development|proof text|Your pages|Your Microsoft|HOW WE", at[0]), at[0]
        assert {m for x in s for m in re.findall(r"/(\d+)$", x)} == {str(len(s))}


def test_every_sentence_of_the_new_findings_is_translated():
    words = set(F.GROUPS) | {"receives your mail", "may send mail in your name", "signs your mail", "alias in DNS", "proof text"}
    for k in ("ai_exposed", "ops_console", "bucket_open", "key_in_page"):
        t, why, rem, _f = R.TEMPLATES[k]
        words |= {t} | set(why) | {r[q] for r in rem for q in ("title", "body")}
    for lang in ("de", "pt", "ru"):
        with open(os.path.join(SCRIPTS, "i18n", lang + ".json"), encoding="utf-8") as fh:
            have = json.load(fh)["strings"]
        assert not words - set(have), (lang, sorted(words - set(have))[:5])
    with open(os.path.join(ROOT, "ship.py"), encoding="utf-8") as fh:
        assert '"scripts/cloudfacts.py"' in fh.read()
