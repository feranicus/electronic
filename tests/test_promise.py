"""What we say we do, and what we do. Until 30 December 2026 our texts said "not one packet is sent to the company". A normal
run opens the public website, reads its certificate and looks up names, so that was not true. The promise now: no scan, no
login, no attack, public sources and the public website, under our own name. The old words must not come back."""
import io
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENG = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
sys.path.insert(0, ENG)
OLD = re.compile(r"not one packet|zero packets? (sent|to|mean)|without a single packet|entirely passive|no packets? (is |was |ever )?(ever )?(sent|reach)|not a single request|sets off an alarm|"
                 r"kein(en)? (einziges )?(daten)?paket|ни одного (пакета|запроса)|(aucun|un seul) paquet n|ningún paquete|un solo paquete|nessun pacchetto|un solo pacchetto|ani jeden pakiet|żaden pakiet|nenhum pacote", re.I)
# History tells what was said then. The partner contracts are signed papers: changing them is a talk, not a commit.
SKIP = re.compile(r"^(docs/decisions/|contracts/|preview/|docs/architecture/(versions/|CHANGELOG|parts\.json)|marketing/.*\.md$|tests/test_promise\.py|webapp/frontend/dist/)")
TEXT = (".py", ".js", ".jsx", ".mjs", ".json", ".html", ".md")


def files():
    try:
        out = subprocess.run(["git", "-C", ROOT, "ls-files", "-z"], capture_output=True, timeout=60).stdout.decode("utf-8", "replace").split("\0")
    except OSError:
        out = []
    if not any(out):
        out = [os.path.relpath(os.path.join(d, f), ROOT) for d, _s, fs in os.walk(ROOT) for f in fs if "node_modules" not in d and ".git" not in d]
    return [f.replace(os.sep, "/") for f in out if f.endswith(TEXT)]


def test_the_old_promise_is_gone_in_every_language():
    bad, seen = [], 0
    for f in files():
        if SKIP.match(f) or not os.path.exists(os.path.join(ROOT, f)):
            continue
        seen += 1
        with io.open(os.path.join(ROOT, f), encoding="utf-8", errors="replace") as fh:
            for i, ln in enumerate(fh, 1):
                if OLD.search(ln):
                    bad.append("%s:%d %s" % (f, i, ln.strip()[:100]))
    assert seen > 200, "the search saw nothing"
    assert not bad, "\n".join(bad[:20])


def test_our_requests_carry_one_name():
    import contact
    import group_discovery
    import shodan_recon
    assert group_discovery.UA == shodan_recon.UA["User-Agent"] == contact.NAME and contact.NAME.startswith("Herkos-Assessment/")
    for f in os.listdir(ENG):
        if f.endswith(".py"):
            s = open(os.path.join(ENG, f), encoding="utf-8").read()
            assert "cybergod-recon" not in s and "colt-shodan-recon" not in s, f


def test_what_we_open_stands_in_the_log(monkeypatch, capsys):
    import group_discovery
    import run_log
    import shodan_recon

    def closed(*a, **k):
        raise OSError("offline")
    monkeypatch.setattr(group_discovery.urllib.request, "urlopen", closed)
    monkeypatch.setattr(shodan_recon.socket, "create_connection", closed)
    monkeypatch.setitem(sys.modules, "mmh3", type(sys)("mmh3"))
    group_discovery._http("https://www.acme.example/about")
    shodan_recon._cert_info("acme.example")
    shodan_recon._favicon_hash("acme.example")
    raw = capsys.readouterr().err
    assert raw.count("CONTACT:") == 4, raw
    log = run_log.build(raw, "Acme", "en")
    assert "WHAT WE OPENED" in log and "www.acme.example/about" in log and "icon of the website" in log and "No scan, no login, no attack" in log
