"""`python ship.py --sign`, the operator's side: the team's document signing on the TEST platform. A BUILDING BLOCK, never run by hand.

    python ship.py --sign             install, update or repair; at the end this PC opens the page itself
    python ship.py --sign status      awake or asleep, how many documents wait, the last backup
    python ship.py --sign off         backup, then stop everything
    python ship.py --sign restore     the last backup back into the live service

What this server needs from production is read there and handed over inside ssh, never printed and never stored on this PC.
docs/SIGNING.md is the guide for the team."""
import base64
import json
import os
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REMOTE = "/opt/sign"
HOST = "sign.herkos.net"
VERBS = ("on", "status", "off", "restore")
FILES = ("agent.py", "compose.yml", "Caddyfile", "mail.js")
# Mounted into a container, so a user who is not root reads them (Documenso's is uid 1001). Nothing secret stands in them.
# 30 Dec 2026: umask 077 made mail.js root's own, node could not open it, and the mail container ended at once.
SHARED = ("Caddyfile", "mail.js")
DNS_PAGE = "https://account.squarespace.com/domains/managed/herkos.net/dns/dns-settings"
SERVICE = """[Unit]
Description=Herkos Sign: starts Documenso when somebody comes, stops it after an hour without use
After=docker.service
[Service]
ExecStart=/usr/bin/python3 -u /opt/sign/agent.py serve
Restart=always
RestartSec=10
MemoryMax=300M
[Install]
WantedBy=multi-user.target
"""
# Inside production's colt-web, which holds the two derived secrets. The Spaces lines come from the host's own file.
LEND = r"""
docker exec colt-web python3 -c '
import json, os
from app import crmgate as c
print("LENT " + json.dumps({"issuer": c.ISSUER, "client_secret": c.client_secret("documenso"), "backup_key": c.sign_backup_key(),
    "mail": {k: os.environ.get(k, "") for k in ("GMAIL_SENDER", "GMAIL_SA_B64")}}))' </dev/null
echo "SPACES $(grep -E '^SPACES_(KEY|SECRET|BUCKET|REGION|ENDPOINT)=' /etc/patchwatch/patchwatch.env | base64 -w0)"
"""


def files():
    d = {}
    for n in FILES:
        with open(os.path.join(HERE, n), "rb") as fh:
            d[REMOTE + "/" + n] = fh.read().replace(b"\r\n", b"\n")
    d["/etc/systemd/system/sign-waker.service"] = SERVICE.encode()
    return d


def put():
    out = ["set -eu", "umask 077", "mkdir -p " + REMOTE]
    for path, data in files().items():
        mode = "644" if path.startswith(REMOTE + "/") and path.rsplit("/", 1)[1] in SHARED else "600"
        out.append("echo '%s' | base64 -d > %s.new && chmod %s %s.new && mv %s.new %s" % (
            base64.b64encode(data).decode(), path, mode, path, path, path))
    out.append("chmod 644 /etc/systemd/system/sign-waker.service")
    return "\n".join(out) + "\n"


def parse_lent(text):
    """-> (what production lends, "") or (None, why). Names what is missing, never a value."""
    lent, box = None, {}
    for ln in text.splitlines():
        if ln.startswith("LENT "):
            lent = json.loads(ln[5:])
        elif ln.startswith("SPACES "):
            for kv in base64.b64decode(ln[7:]).decode("utf-8", "replace").splitlines():
                k, _, v = kv.partition("=")
                box[k.strip()] = v.strip().strip("\"'")
    if not lent:
        return None, "production's colt-web does not know the signing service yet"
    lent["spaces"] = box
    gone = [k for k in ("GMAIL_SENDER", "GMAIL_SA_B64") if not lent["mail"].get(k)] + \
        [k for k in ("SPACES_KEY", "SPACES_SECRET", "SPACES_BUCKET") if not box.get(k)]
    return (None, "missing on production: " + ", ".join(gone)) if gone else (lent, "")


def resolve(host=HOST, opener=urllib.request.urlopen):
    """What the world sees, asked over HTTPS: this PC may still remember that the name did not exist."""
    for url in ("https://dns.google/resolve?name=%s&type=A", "https://cloudflare-dns.com/dns-query?ct=application/dns-json&name=%s&type=A"):
        try:
            with opener(urllib.request.Request(url % host, headers={"Accept": "application/dns-json"}), timeout=15) as r:
                return [a["data"] for a in json.loads(r.read().decode()).get("Answer", []) if a.get("type") == 1]
        except Exception:
            continue
    return None


def wait_dns(ip, look=resolve, opener=webbrowser.open, sleep=time.sleep, minutes=40, say=print):
    got = look()
    if got == [ip]:
        return True
    if got:
        say("  [X] %s points to %s. It must be %s and nothing else." % (HOST, ", ".join(got), ip))
    say("\n  >>> ONE THING ONLY YOU CAN DO. Squarespace opens now: herkos.net, DNS, Custom records, Add record:")
    say("  >>>     Type A     Name sign     Data %s" % ip)
    say("  >>> Save it. This window waits up to %d minutes and continues by itself." % minutes)
    say("  >>> %s\n" % DNS_PAGE)
    opener(DNS_PAGE)
    for i in range(minutes * 3):
        sleep(20)
        if look() == [ip]:
            say("  the address is there")
            return True
        if i and i % 15 == 0:
            say("  still waiting, %d min" % (i // 3))
    return False


def port_open(ip, port, timeout=8):
    try:
        with socket.create_connection((ip, port), timeout=timeout):
            return True
    except OSError:
        return False


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def http(ip, path, method="GET", timeout=20, host=HOST):
    """One request from THIS PC to the server's own address, with the real name and its real certificate.
    -> (status, text, Location)."""
    import http.client

    class Direct(http.client.HTTPSConnection):
        def connect(self):
            raw = socket.create_connection((ip, 443), self.timeout)
            ctx = ssl.create_default_context()
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            self.sock = ctx.wrap_socket(raw, server_hostname=host)
    c = Direct(host, timeout=timeout)
    try:
        c.request(method, path, headers={"User-Agent": "ship.py --sign", "Accept": "*/*", "Content-Length": "0"} if method == "POST"
                  else {"User-Agent": "ship.py --sign", "Accept": "*/*"})
        r = c.getresponse()
        return r.status, r.read(200000).decode("utf-8", "replace"), r.getheader("Location") or ""
    finally:
        c.close()


def client_known(opener=None):
    """Does production's sign-in already know this service? True, False, or None when production does not answer."""
    q = urllib.parse.urlencode({"client_id": "documenso", "redirect_uri": "https://%s/api/auth/callback/oidc" % HOST, "response_type": "code",
                                "state": "x", "code_challenge": "x" * 43, "code_challenge_method": "S256"})
    op = opener or urllib.request.build_opener(_Stay()).open
    try:
        op(urllib.request.Request("https://crm.herkos.net/api/crmgate/oidc/authorize?" + q, headers={"User-Agent": "ship.py --sign"}), timeout=20)
        return None                                           # nobody is signed in here, so a page is not an answer
    except urllib.error.HTTPError as e:
        return True if e.code == 302 else False if e.code == 400 else None
    except Exception:
        return None


def look(ip, req=http, sleep=time.sleep, now=time.time, say=print):
    """The proof, from this PC: certificate, waker, Documenso itself, and the way to our sign-in. -> "" or why not."""
    end, err = now() + 240, ""
    while now() < end:                                        # the certificate is made at the first visit
        try:
            code, text, _ = req(ip, "/_wake", "POST")
            if code == 200:
                break
            err = "HTTP %s" % code
        except Exception as e:
            err = "%s: %s" % (type(e).__name__, str(e)[:120])
        sleep(8)
    else:
        return "https://%s does not answer (%s)" % (HOST, err)
    say("  certificate ok, the waker answers: %s" % json.loads(text).get("state"))
    end = now() + 300
    while now() < end:
        if json.loads(req(ip, "/_wake")[1]).get("state") == "ready":
            break
        sleep(4)
    else:
        return "Documenso did not wake up within five minutes"
    code, text, _ = req(ip, "/api/health")
    if code != 200 or '"status":"ok"' not in text.replace(" ", ""):
        return "Documenso's own health page says HTTP %s %s" % (code, text[:160])
    code, text, _ = req(ip, "/signin")
    if code != 200 or "documenso" not in text.lower():
        return "the sign-in page answers HTTP %s" % code
    return ""


def go(verb="on", ssh_cmd=None, call=None, ask=input, known=client_known, dns=wait_dns, probe=look, opened=port_open):
    """-> 0 done, 1 not, 3 production must be shipped first."""
    if verb not in VERBS:
        print("  --sign knows: " + ", ".join(VERBS))
        return 1
    print("\n" + "-" * 74 + "\n  HERKOS SIGN - document signing on the test platform (%s)\n" % verb + "-" * 74)
    sys.path[:0] = [ROOT, os.path.join(ROOT, "deploy", "joplin")]
    import cvewatch
    import stagegate
    import teamlock
    if ssh_cmd is None:
        ssh_cmd = cvewatch.default_ssh()[0]
    if call is None:
        import run as joplin                                  # its stream(): one ssh session, every line as it arrives. ONE HOME.
        call = joplin.stream
    twin, prod, ip = "root@" + stagegate.STAGING, "root@" + stagegate.PROD, stagegate.STAGING

    def tell(ln):
        print("  " + ln, flush=True)

    def agent(v, data=b"", limit=600):
        return call(list(ssh_cmd) + [twin, "python3 -u %s/agent.py %s" % (REMOTE, v)], data, tell, limit)
    if verb == "status":
        return agent("status")
    if verb == "restore" and ask("  Type restore to put the last backup over what is there now: ").strip() != "restore":
        print("  nothing was changed")
        return 1
    if verb == "on" and known() is False:
        return 3
    # Before the lock: his console may take half an hour, and a release must not wait for it.
    if verb == "on" and not dns(ip):
        print("  [X] the record is not there yet. Nothing was changed. The same command continues later.")
        return 1
    runner = teamlock.runner_for(ip)
    # The same lock as every release test and jobhw.org: nobody reboots this server while we work on it.
    ok, info = teamlock.wait_acquire(runner=runner, stale_s=teamlock.TWIN_STALE_S, lock=teamlock.TWIN_LOCK)
    if not ok:
        print("  [X] the test platform is still used by %s" % info.get("HOLDER"))
        return 1
    try:
        if verb in ("off", "restore"):
            return agent(verb, limit=3600)
        heard = []
        rc = call(list(ssh_cmd) + [prod, "bash -s"], LEND.encode(), heard.append, 120)
        lent, why = parse_lent("\n".join(heard))
        if not lent:
            print("  [X] %s (rc %s)" % (why, rc))
            return 1
        print("  production lent the sign-in secret, the mail access and the backup access")
        if call(list(ssh_cmd) + [twin, "bash -s"], put().encode(), tell, 120) != 0 or \
                agent("install", json.dumps(lent).encode(), 5400) != 0:
            print("  [X] not installed. The line above names the reason. Production and the release tests are not touched.")
            return 1
        if agent("open") != 0:
            return 1
    finally:
        teamlock.release(runner=runner, lock=teamlock.TWIN_LOCK)
    shut = [p for p in (80, 443) if not opened(ip, p)]
    if shut:
        print("  [X] the service runs, but port %s of %s cannot be reached from outside. DigitalOcean, Networking, Firewalls:" %
              (" and ".join(map(str, shut)), ip))
        print("      the firewall of the test droplet needs HTTP and HTTPS inbound from everywhere.")
        return 1
    why = probe(ip)
    if why:
        print("  [X] " + why)
        return 1
    print("\n  OK  https://%s works. Sign in with your @s4biz.io address, like on crm.herkos.net." % HOST)
    print("      It sleeps after an hour without use and wakes when somebody opens a link. Guide: docs/SIGNING.md")
    return 0
