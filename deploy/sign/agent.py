#!/usr/bin/env python3
"""sign - document signing for the team (Documenso), on the test platform, awake only while somebody uses it.

Runs ON the test droplet, put there by deploy/sign/run.py (`python ship.py --sign`). Verbs:

    install     stdin: what production lent us (JSON). Secrets, certificate, images, first start, backup + restore proof
    open        the web front on 80/443 and the waker
    status      awake or asleep, how many documents wait for a signature, the last backup
    off         backup, then everything stops. Nothing is deleted
    backup      dump -> restored into an empty database and counted -> encrypted -> outside this server
    restore     the newest backup back into the live database, after a backup of what is there now
    serve       the waker (systemd): wakes the service, puts it to sleep, does the nightly backup

WHY A WAKER. A signing link in somebody's mailbox must open next week too, so the service cannot simply be off. It also must
not take memory from the release tests. So only the front (Caddy) and this waker always run. A visit starts the rest in under
a minute; an hour without use stops it again. The page wakes it from JavaScript: scanners, which only fetch, do not.
"""
import datetime
import glob
import hashlib
import hmac
import http.server
import json
import os
import re
import secrets
import shutil
import socketserver
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.environ.get("SIGN_ROOT", "/opt/sign")
HOST = "sign.herkos.net"
SOCK, LOGF, STATE = (os.path.join(ROOT, *p) for p in (("run", "wake.sock"), ("logs", "access.log"), ("state.json",)))
BACKUPS = os.path.join(ROOT, "backups")
IDLE_S = 3600                 # asleep after an hour without use
TICK_S = 1200                 # the daily 20 minutes awake: Documenso sends reminders and closes expired requests every 15
BACKUP_H, TICK_H = 3, 6       # UTC
NEED_MB = 900                 # less memory than this free: a release test is running, wait
USE = ("/api/trpc", "/api/files", "/api/auth", "/sign/", "/d/", "/_wake")      # what a person does; a scanner gets 401 or 404
STACK = ["app", "mail", "db"]


def log(msg):
    print(msg, flush=True)


def sh(cmd, timeout=120, data=None, stdout=None):
    try:
        p = subprocess.run(cmd, input=data, stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
        return p.returncode, (p.stdout or b"").decode("utf-8", "replace"), (p.stderr or b"").decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 124, "", "%s" % type(e).__name__


def dc(*args, **kw):
    return sh(["docker", "compose", "-p", "sign", "--project-directory", ROOT, "-f", os.path.join(ROOT, "compose.yml")] + list(args), **kw)


def write(name, data, mode=0o600):
    """Whole or not at all, and never readable by others even for a moment."""
    path = os.path.join(ROOT, name)
    tmp = path + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data if isinstance(data, bytes) else data.encode())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    return path


def read_env(name):
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
            return dict(ln.rstrip("\n").split("=", 1) for ln in fh if "=" in ln and not ln.startswith("#"))
    except OSError:
        return {}


def env_text(d):
    for k, v in d.items():
        if not re.fullmatch(r"[\w.+/=:@-]*", v):
            raise ValueError("%s has a character an env file cannot carry" % k)
    return "".join("%s=%s\n" % kv for kv in d.items())


def state():
    try:
        with open(STATE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def remember(**kw):
    d = state()
    d.update(kw)
    write("state.json", json.dumps(d))


# ------------------------------------------------------------------------------------ install

def merge_env(have, lent, new=lambda: secrets.token_hex(32)):
    """Our own secrets are made once and never change: the encryption keys open what is in the database."""
    d = {k: have.get(k) or new() for k in ("NEXTAUTH_SECRET", "ENCRYPTION_KEY", "ENCRYPTION_SECONDARY_KEY", "POSTGRES_PASSWORD", "CERT_PASSPHRASE")}
    d.update(SIGN_HOST=HOST, OIDC_WELL_KNOWN=lent["issuer"] + "/.well-known/openid-configuration",
             OIDC_CLIENT_SECRET=lent["client_secret"], MAIL_FROM=lent["mail"]["GMAIL_SENDER"])
    return d


def certificate(passphrase):
    """Our own signing certificate, ten years, made once. It proves that a PDF was not changed; the name of the person is proved by the
    mail link and the audit page. uid 1001 is Documenso's user in its container."""
    path = os.path.join(ROOT, "cert.p12")
    if not os.path.exists(path):
        key, crt = path + ".key", path + ".crt"
        try:
            for cmd in (["openssl", "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "3650", "-keyout", key, "-out", crt,
                         "-subj", "/O=S4Biz Group/CN=Herkos Sign", "-addext", "keyUsage=critical,digitalSignature,nonRepudiation"],
                        ["openssl", "pkcs12", "-export", "-inkey", key, "-in", crt, "-out", path + ".new", "-passout", "stdin"]):
                rc, _, err = sh(cmd, data=(passphrase + "\n").encode())
                if rc != 0:
                    raise RuntimeError("openssl: " + err.strip()[-200:])
            os.replace(path + ".new", path)
        finally:
            for f in (key, crt):
                if os.path.exists(f):
                    os.remove(f)
        log("   signing certificate made (10 years)")
    os.chmod(path, 0o400)
    if hasattr(os, "chown") and os.geteuid() == 0:
        os.chown(path, 1001, 1001)


def ports_taken():
    """Who else listens on 80 or 443. Ours does not count."""
    rc, out, _ = sh(["docker", "ps", "--filter", "name=^sign-web$", "--format", "{{.Names}}"])
    if out.strip():
        return ""
    _, out, _ = sh(["ss", "-Hltnp"])
    return "; ".join(ln.strip() for ln in out.splitlines() if re.search(r":(80|443)\s", ln))


def app_state():
    """asleep | starting | ready | broken"""
    rc, out, _ = sh(["docker", "inspect", "-f", "{{.State.Status}} {{.State.Health.Status}}", "sign-app"], timeout=20)
    w = (out.split() + ["", ""])[:2] if rc == 0 else ["", ""]
    if w[0] == "running":
        return {"healthy": "ready", "unhealthy": "broken"}.get(w[1], "starting")
    return "asleep"


def wake(wait=0, fresh=False):
    """-> "" or why not. `wait` seconds until it answers. `fresh`: new containers, because a mounted file was replaced."""
    rc, _, err = dc("up", "-d", *(["--force-recreate"] if fresh else []), "app", "mail", timeout=900)
    if rc != 0:
        return "start: " + err.strip()[-300:]
    end = time.time() + wait
    while wait and time.time() < end:
        s = app_state()
        if s == "ready":
            return ""
        if s == "asleep":
            break
        time.sleep(3)
    if wait:
        _, out, err = sh(["docker", "logs", "--tail", "15", "sign-app"])
        return "it does not answer; its log: " + (out + err).strip()[-900:]
    return ""


def install(lent):
    os.chmod(ROOT, 0o700)
    for d in ("run", "logs", "backups"):
        os.makedirs(os.path.join(ROOT, d), mode=0o700, exist_ok=True)
    busy = ports_taken()
    if busy:
        log("   [X] ports 80/443 of the test platform are used by something else: " + busy)
        return 1
    free = shutil.disk_usage(ROOT).free / 1e9
    if free < 5:
        log("   [X] only %.1f GB free here, 5 are needed" % free)
        return 1
    have = read_env(".env")
    write(".env", env_text(merge_env(have, lent)))
    write("mail.env", env_text(lent["mail"]))
    write("spaces.env", env_text(lent["spaces"]))
    write(".backupkey", lent["backup_key"])
    certificate(read_env(".env")["CERT_PASSPHRASE"])
    rc, _, err = dc("config", "-q")
    if rc != 0:
        log("   [X] compose: " + err.strip()[-300:])
        return 1
    if have and has_data() and backup() != 0:         # a new version changes the database: never without a way back
        log("   [X] no proven backup of the documents, so nothing was changed")
        return 1
    log("   loading the images (the first time about 600 MB)")
    rc, _, err = dc("pull", "-q", timeout=1800)
    if rc != 0:
        log("   [X] images: " + err.strip()[-300:])
        return 1
    rc, _, err = dc("run", "--rm", "--no-deps", "-T", "web", "caddy", "validate", "--config", "/etc/caddy/Caddyfile", timeout=120)
    if rc != 0:
        log("   [X] web front: " + err.strip()[-400:])
        return 1
    t = time.time()
    why = wake(420, fresh=True)
    if why:
        log("   [X] " + why)
        return 1
    log("   Documenso answers after %d s, %d MB of memory left" % (time.time() - t, mem_mb()))
    rc, out, _ = sh(["docker", "exec", "sign-app", "wget", "-q", "-O", "-", "http://127.0.0.1:3000/api/certificate-status"])
    if '"isAvailable":true' not in out.replace(" ", ""):
        log("   [X] Documenso cannot read the signing certificate")
        return 1
    rc, out, err = sh(["docker", "exec", "sign-mail", "node", "/mail/mail.js", "--check"])
    if rc != 0:
        # The words of the container itself. "is not running" names no reason (30 Dec 2026).
        _, o2, e2 = sh(["docker", "logs", "--tail", "15", "sign-mail"])
        said = (o2 + e2).strip()
        log("   [X] mail: " + (err or out).strip()[-300:] + ("\n       its own log: " + said[-700:].replace("\n", "\n       ") if said else ""))
        return 1
    log("   signing certificate and mail are ready")
    return backup()


def open_():
    rc, _, err = dc("up", "-d", "--force-recreate", "web", timeout=300)       # it reads its config file only when it starts
    if rc != 0:
        log("   [X] web front: " + err.strip()[-300:])
        return 1
    for cmd in (["systemctl", "daemon-reload"], ["systemctl", "enable", "sign-waker.service"], ["systemctl", "restart", "sign-waker.service"]):
        rc, _, err = sh(cmd)
        if rc != 0:
            log("   [X] waker: " + err.strip()[-200:])
            return 1
    log("   the web front and the waker run")
    return 0


# ------------------------------------------------------------------------------------ data

def psql(sql, ct="sign-db"):
    return sh(["docker", "exec", "-i", ct, "psql", "-U", "sign", "-d", "sign", "-At", "-F", " ", "-v", "ON_ERROR_STOP=1"], data=sql.encode())


COUNT = """SELECT table_name, (xpath('/row/c/text()', query_to_xml(format('select count(*) as c from %I.%I', table_schema, table_name),
false, true, '')))[1]::text FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY 1;"""
OPEN = """SELECT count(*) FROM "Envelope" WHERE type = 'DOCUMENT' AND status = 'PENDING' AND "deletedAt" IS NULL;"""


def has_data():
    return sh(["docker", "volume", "inspect", "sign_pgdata"])[0] == 0


def with_db(fn):
    """Runs fn with the database up and leaves it as it was."""
    was = sh(["docker", "ps", "-q", "--filter", "name=^sign-db$"])[1].strip()
    rc, _, err = dc("up", "-d", "--wait", "db", timeout=300)
    if rc != 0:
        log("   [X] the database does not start: " + err.strip()[-300:])
        return 1
    try:
        return fn()
    finally:
        if not was and app_state() == "asleep":
            dc("stop", "db")


def sigv4(method, url, body, env, now=None):
    """AWS Signature v4 for one object, so that this server needs no extra package."""
    u = urllib.parse.urlsplit(url)
    t = now or datetime.datetime.now(datetime.timezone.utc)
    amz, day, region = t.strftime("%Y%m%dT%H%M%SZ"), t.strftime("%Y%m%d"), env.get("SPACES_REGION") or "fra1"
    h = {"host": u.netloc, "x-amz-content-sha256": hashlib.sha256(body).hexdigest(), "x-amz-date": amz}
    names = ";".join(sorted(h))
    creq = "\n".join([method, u.path, "", "".join("%s:%s\n" % (k, h[k]) for k in sorted(h)), names, h["x-amz-content-sha256"]])
    scope = "%s/%s/s3/aws4_request" % (day, region)
    key = ("AWS4" + env["SPACES_SECRET"]).encode()
    for part in (day, region, "s3", "aws4_request"):
        key = hmac.new(key, part.encode(), hashlib.sha256).digest()
    sig = hmac.new(key, "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(creq.encode()).hexdigest()]).encode(), hashlib.sha256).hexdigest()
    h["Authorization"] = "AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s" % (env["SPACES_KEY"], scope, names, sig)
    return h


def spaces(method, name, body=b""):
    """One object of ours in the private bucket. -> bytes, or raises."""
    env = read_env("spaces.env")
    base = env.get("SPACES_ENDPOINT") or "https://%s.digitaloceanspaces.com" % (env.get("SPACES_REGION") or "fra1")
    url = "%s/%s/sign/%s" % (base.rstrip("/"), env["SPACES_BUCKET"], name)
    req = urllib.request.Request(url, data=body if method == "PUT" else None, method=method, headers=sigv4(method, url, body, env))
    with urllib.request.urlopen(req, timeout=300) as r:
        got = r.read()
        if method == "PUT" and r.headers.get("ETag", "").strip('"') != hashlib.md5(body).hexdigest():
            raise RuntimeError("the copy outside is not the same file")
        return got


def crypt(src, dst, back=False):
    return sh(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt", "-pass", "file:" + os.path.join(ROOT, ".backupkey"),
               "-in", src, "-out", dst] + (["-d"] if back else []), timeout=600)


def prove(dump, image):
    """Restores the dump into an empty throw-away database without network. -> its row counts or why not."""
    sh(["docker", "rm", "-fv", "sign-restoretest"])
    try:
        rc, _, err = sh(["docker", "run", "-d", "--name", "sign-restoretest", "--network", "none", "--memory", "300m", "--cpu-shares", "256",
                         "-e", "POSTGRES_USER=sign", "-e", "POSTGRES_DB=sign", "-e", "POSTGRES_PASSWORD=test", image], timeout=300)
        if rc != 0:
            return None, err.strip()[-200:]
        # -h 127.0.0.1: the first, private start of the image answers on its socket only and then goes away again.
        for _ in range(60):
            if sh(["docker", "exec", "sign-restoretest", "pg_isready", "-h", "127.0.0.1", "-U", "sign"])[0] == 0:
                break
            time.sleep(1)
        with open(dump, "rb") as fh:
            rc, _, err = sh(["docker", "exec", "-i", "sign-restoretest", "pg_restore", "-U", "sign", "-d", "sign", "--exit-on-error"], timeout=900, data=fh.read())
        if rc != 0:
            return None, err.strip()[-300:]
        rc, out, err = psql(COUNT, "sign-restoretest")
        return (out, "") if rc == 0 else (None, err.strip()[-200:])
    finally:
        sh(["docker", "rm", "-fv", "sign-restoretest"])


def backup():
    rc = with_db(_backup)
    if rc != 0:
        alert("The backup of the signed documents failed on the test platform. `python ship.py --sign status` shows more.")
    return rc


def _backup():
    stamp = datetime.datetime.now(datetime.timezone.utc)
    work = os.path.join(BACKUPS, "work")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, mode=0o700)
    dump = os.path.join(work, "db.dump")
    try:
        image = sh(["docker", "inspect", "-f", "{{.Config.Image}}", "sign-db"])[1].strip()
        for _ in range(3):                    # somebody may sign in this very second: then the two counts differ, once more
            before = psql(COUNT)
            with open(dump, "wb") as fh:
                rc, _, err = sh(["docker", "exec", "sign-db", "pg_dump", "-U", "sign", "-d", "sign", "-Fc"], timeout=900, stdout=fh)
            after = psql(COUNT)
            if rc != 0 or before[0] != 0 or after[0] != 0:
                log("   [X] dump: " + (err or before[2] or after[2]).strip()[-300:])
                return 1
            if before[1] == after[1]:
                break
        got, why = prove(dump, image)
        if got is None or got not in (before[1], after[1]):
            log("   [X] the backup could NOT be restored to the same rows. " + why)
            return 1
        rows = [int(ln.rsplit(" ", 1)[1]) for ln in got.splitlines()]
        # Without the encryption keys and the certificate the dump alone would not bring the service back.
        bundle = os.path.join(work, "bundle.tar.gz")
        with tarfile.open(bundle, "w:gz") as t:
            t.add(dump, "db.dump")
            for f in (".env", "cert.p12"):
                t.add(os.path.join(ROOT, f), f)
        final = os.path.join(BACKUPS, "sign-%s.enc" % stamp.strftime("%Y%m%d-%H%M%S"))
        rc, _, err = crypt(bundle, final + ".part")
        if rc != 0:
            log("   [X] encryption: " + err.strip()[-200:])
            return 1
        os.replace(final + ".part", final)
        for f in sorted(glob.glob(os.path.join(BACKUPS, "sign-*.enc")))[:-7]:
            os.remove(f)
        log("   backup restored and counted: %d tables, %d rows, %d kB" % (len(rows), sum(rows), os.path.getsize(final) // 1024))
        with open(final, "rb") as fh:
            body = fh.read()
        try:                                  # seven days and twelve months: each name is written over by itself
            for name in ("day-%s.enc" % stamp.strftime("%a").lower(), "month-%s.enc" % stamp.strftime("%m"), "latest.enc"):
                spaces("PUT", name, body)
        except Exception as e:
            log("   [X] the copy outside this server failed: %s %s" % (type(e).__name__, str(e)[:160]))
            return 1
        remember(backup=stamp.isoformat(timespec="minutes"), rows=sum(rows))
        log("   encrypted copy outside this server: ok")
        return 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def restore():
    files = sorted(glob.glob(os.path.join(BACKUPS, "sign-*.enc")))
    try:
        if files:
            with open(files[-1], "rb") as fh:
                body = fh.read()
        else:
            body = spaces("GET", "latest.enc")
    except Exception as e:
        log("   [X] no backup here and none outside (%s)" % type(e).__name__)
        return 1
    log("   using %s" % (os.path.basename(files[-1]) if files else "latest.enc from outside this server"))
    # Taken BEFORE the backup of today, which would otherwise be the newest one.
    if files and backup() != 0:
        log("   [X] what is there now could not be saved first, so nothing was changed")
        return 1
    return with_db(lambda: _restore(body))


def _restore(body):
    work = os.path.join(BACKUPS, "work")
    shutil.rmtree(work, ignore_errors=True)
    os.makedirs(work, mode=0o700)
    try:
        with open(os.path.join(work, "in.enc"), "wb") as fh:
            fh.write(body)
        rc, _, err = crypt(os.path.join(work, "in.enc"), os.path.join(work, "in.tar.gz"), back=True)
        if rc != 0:
            log("   [X] it cannot be decrypted with today's key")
            return 1
        with tarfile.open(os.path.join(work, "in.tar.gz")) as t:
            for m in t.getmembers():
                if m.name in ("db.dump", ".env", "cert.p12") and m.isfile():
                    with open(os.path.join(work, m.name), "wb") as fh:
                        fh.write(t.extractfile(m).read())
        dc("stop", "app", "mail")
        with open(os.path.join(work, "db.dump"), "rb") as fh:
            rc, _, err = sh(["docker", "exec", "-i", "sign-db", "pg_restore", "-U", "sign", "-d", "sign", "--clean", "--if-exists",
                             "--single-transaction", "--exit-on-error"], timeout=900, data=fh.read())
        if rc != 0:
            log("   [X] nothing was changed: " + err.strip()[-300:])
            return 1
        env = read_env(".env")
        with open(os.path.join(work, ".env"), encoding="utf-8") as fh:
            old = dict(ln.rstrip("\n").split("=", 1) for ln in fh if "=" in ln)
        env.update({k: old[k] for k in ("NEXTAUTH_SECRET", "ENCRYPTION_KEY", "ENCRYPTION_SECONDARY_KEY", "CERT_PASSPHRASE")})
        write(".env", env_text(env))
        with open(os.path.join(work, "cert.p12"), "rb") as fh:
            write("cert.p12", fh.read())
        certificate(env["CERT_PASSPHRASE"])
        why = wake(300, fresh=True)
        log("   [X] " + why if why else "   the backup is back and Documenso answers")
        return 1 if why else 0
    finally:
        shutil.rmtree(work, ignore_errors=True)


def alert(text):
    dc("up", "-d", "mail", timeout=120)
    rc, out, err = sh(["docker", "exec", "-i", "sign-mail", "node", "/mail/mail.js", "--alert"], data=text.encode())
    log("   " + ("a mail about it was sent" if rc == 0 else "[!] and the mail about it failed: " + (err or out).strip()[-160:]))


def waiting():
    rc, out, _ = psql(OPEN)
    return int(out) if rc == 0 and out.strip().isdigit() else -1


def status():
    n = []
    if has_data():
        with_db(lambda: n.append(waiting()) or 0)
    s = state()
    web = sh(["docker", "ps", "-q", "--filter", "name=^sign-web$"])[1].strip()
    log("   web front   %s" % ("on" if web else "OFF"))
    log("   Documenso   %s" % app_state())
    log("   waiting for a signature: %s" % (n[0] if n and n[0] >= 0 else "unknown"))
    log("   last proven backup: %s UTC, %s rows" % (s.get("backup", "NONE"), s.get("rows", "?")))
    log("   memory free here: %d MB" % mem_mb())
    return 0


def off():
    if has_data():
        n = []
        with_db(lambda: n.append(waiting()) or 0)
        if n and n[0] > 0:
            log("   [!] %d document(s) still wait for a signature. Their links do not open until `python ship.py --sign`." % n[0])
        if backup() != 0:
            log("   [X] no proven backup, so it stays on")
            return 1
    sh(["systemctl", "disable", "--now", "sign-waker.service"])
    rc, _, err = dc("stop", timeout=180)
    log("   everything is stopped, nothing is deleted" if rc == 0 else "   [X] " + err.strip()[-200:])
    return 0 if rc == 0 else 1


# ------------------------------------------------------------------------------------ the waker

def mem_mb(path="/proc/meminfo"):
    try:
        with open(path, encoding="ascii") as fh:
            return int(re.search(r"MemAvailable:\s+(\d+)", fh.read()).group(1)) // 1024
    except (OSError, AttributeError):
        return 0


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Herkos Sign</title><style>
body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0f172a;color:#e2e8f0;font:16px/1.5 system-ui,sans-serif}
main{max-width:26rem;padding:2rem;text-align:center}h1{font-size:1.4rem;margin:0 0 .5rem;color:#fff}p{margin:.4rem 0;color:#cbd5e1}
.bar{height:4px;border-radius:2px;background:#1e293b;overflow:hidden;margin:1.5rem 0}.bar i{display:block;height:100%;width:40%;background:#22d3ee;animation:m 1.6s ease-in-out infinite alternate}
@keyframes m{from{margin-left:0}to{margin-left:60%}}@media(prefers-reduced-motion:reduce){.bar i{animation:none;width:100%}}
button{font:inherit;padding:.6rem 1.2rem;border:0;border-radius:.5rem;background:#22d3ee;color:#0f172a;cursor:pointer}</style></head>
<body><main><h1>Herkos Sign is starting</h1><div class="bar"><i></i></div><p id="m" role="status">Your document opens here by itself, usually in less than a minute.</p>
<noscript><form method="post" action="/_wake"><button>Open</button></form></noscript></main><script>
const m=document.getElementById("m"),say=t=>{m.textContent=t};let n=0;
async function look(first){try{const r=await fetch("/_wake",{method:first||n%15===0?"POST":"GET",cache:"no-store"});const s=(await r.json()).state;
if(s==="ready"){location.reload();return}
if(s==="busy")say("The server is busy with a test. This page tries again by itself, please leave it open.");
else if(s==="broken")say("It does not start. We have been told. Please try again later, your document is safe.")}catch(e){}
n++;setTimeout(look,2500)}look(true);</script></body></html>"""


class Waker:
    """What the web front asks, and the clock."""

    def __init__(self, now=time.time):
        self.now, self.lock, self.busy = now, threading.Lock(), False
        self.last, self.pos, self.told = now(), None, False

    def ask(self):
        """Somebody is here. -> the state for the page."""
        s = app_state()
        self.last = self.now()
        if s == "broken":
            if not self.told:
                self.told = True
                threading.Thread(target=alert, args=("Documenso runs but does not answer. `python ship.py --sign` repairs it.",), daemon=True).start()
            return s
        if s != "asleep":
            self.told = self.told and s != "ready"
            return s
        with self.lock:
            if self.busy:
                return "starting"
            if mem_mb() < NEED_MB:
                return "busy"
            self.busy = True
        threading.Thread(target=self._start, daemon=True).start()
        return "starting"

    def _start(self):
        try:
            why = wake()
            log("awake" if not why else "NOT awake: " + why)
        finally:
            self.busy = False

    def read_use(self, path=None):
        """Reads the new lines of the front's log. A use is a request that worked and that only a person makes."""
        try:
            path = path or LOGF
            size = os.path.getsize(path)
            if self.pos is None or size < self.pos:       # the first look, or a new file
                self.pos = size if self.pos is None else 0
            with open(path, "rb") as fh:
                fh.seek(self.pos)
                chunk = fh.read()
            cut = chunk.rfind(b"\n") + 1
            self.pos += cut
        except OSError:
            return
        for ln in chunk[:cut].splitlines():
            try:
                d = json.loads(ln)
                if int(d.get("status", 500)) < 400 and d["request"]["uri"].startswith(USE):
                    self.last = max(self.last, float(d["ts"]))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue

    def tick(self):
        """Once a minute."""
        self.read_use()
        t = datetime.datetime.fromtimestamp(self.now(), datetime.timezone.utc)
        today, s = t.date().isoformat(), state()
        if t.hour >= BACKUP_H and s.get("backup_day") != today:
            remember(backup_day=today)                    # before it: a failing one tells once, not every minute
            backup()
        elif t.hour >= TICK_H and s.get("tick_day") != today and mem_mb() >= NEED_MB:
            remember(tick_day=today)
            if app_state() == "asleep":
                log("the daily look: reminders and expired requests")
                self.last = self.now() - IDLE_S + TICK_S
                self._start()
        elif not self.busy and self.now() - self.last > IDLE_S and app_state() != "asleep":
            dc("stop", *STACK, timeout=180)
            log("asleep, nobody used it for an hour")


def handler(w):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def address_string(self):
            return "front"

        def log_message(self, *a):
            pass

        def answer(self, code, body, kind):
            self.send_response(code)
            for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"), ("Connection", "close"),
                         ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; form-action 'self'")):
                self.send_header(k, v)
            if code == 503:
                self.send_header("Retry-After", "20")
            self.end_headers()
            self.close_connection = True
            if self.command != "HEAD":
                self.wfile.write(body)

        def any(self):
            if self.path.split("?")[0] != "/_wake":                    # the front could not reach Documenso
                return self.answer(503, PAGE.encode(), "text/html; charset=utf-8")
            if self.command == "POST":
                s = w.ask()
                if "text/html" in self.headers.get("Accept", ""):      # the button, without JavaScript
                    return self.answer(503, (PAGE.replace("<head>", "<head><meta http-equiv=\"refresh\" content=\"20;url=/\">")).encode(), "text/html; charset=utf-8")
            else:
                s = "starting" if w.busy else app_state()
            return self.answer(200, json.dumps({"state": s}).encode(), "application/json")
        do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = any
    return H


class Server(socketserver.ThreadingMixIn, getattr(socketserver, "UnixStreamServer", socketserver.TCPServer)):
    daemon_threads = True


def serve():
    w = Waker()
    if os.path.exists(SOCK):
        os.remove(SOCK)
    srv = Server(SOCK, handler(w))
    os.chmod(SOCK, 0o600)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log("the waker listens")
    while True:
        try:
            w.tick()
        except Exception as e:
            log("tick: %s: %s" % (type(e).__name__, str(e)[:200]))
        time.sleep(60)


def main(argv):
    verb = argv[0] if argv else ""
    if verb == "install":
        return install(json.load(sys.stdin))
    f = {"open": open_, "status": status, "off": off, "backup": backup, "restore": restore, "serve": serve}.get(verb)
    if not f:
        log(__doc__)
        return 2
    return f()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
