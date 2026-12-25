#!/usr/bin/env python3
"""joplin - the operator's private notes server, on production, reachable only inside his own Tailscale network.

Runs ON the droplet, put there by deploy/joplin/run.py (`python ship.py --joplin`). One verb per ssh session:

    connect         join the operator's Tailscale network: with the key jobhw.org already uses, else he confirms in his browser
    install         back up, new version, share it inside the network. Without a single note in it the database starts empty;
                    with notes the new version is first tried on a copy of them
    password        stdin: {"id": ..., "email": ..., "password": ...} - his account, never in argv, never printed
    nightly         backup, off-box copy, restore test, health, and how long the network key is still valid

THE STACK IN /opt/joplin IS OLDER THAN THIS REPOSITORY. Its compose file and passwords stay as they are; what changes is in
one file of ours beside it (OVERRIDE), and the image patches of critfix still go on top.

THE ADDRESS. The old one belonged to the Amnezia VPN and went away with it. Now the container listens on 127.0.0.1 only,
which exists on every boot, and tailscaled forwards the port to it. Nothing depends on an address that can disappear.
"""
import datetime
import importlib.util
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time

ROOT = os.environ.get("JOPLIN_ROOT", "/opt/joplin-herkos")
OVERRIDE = os.path.join(ROOT, "compose.herkos.yml")
BACKUPS = os.environ.get("JOPLIN_BACKUPS", "/var/backups/joplin")
IMAGE = "joplin/server:3.8.1"             # critfix may put a patched build of 3.8 on top (CANDIDATES there)
PORT = 22300
TAILNET = "s4biz.io"                      # the operator's network; the server was in an older one until Dec 2026
MACHINE = "herkos-server"
KEEP_LOCAL, KEEP_REMOTE = 7, 30
KEY_WARN_DAYS = 21
HOSTNAME = socket.gethostname()


def log(msg):
    print(msg, flush=True)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def critfix():
    """critfix's own backup, rehearsal and compose handling. ONE HOME; run.py sends this checkout's copy along."""
    return load("critfix_agent", os.path.join(ROOT, "critfix_agent.py"))


def dbbackup():
    """Spaces client and Telegram, or None."""
    try:
        sys.path.insert(0, "/opt/cybergod")
        return load("dbbackup_agent", "/opt/dbbackup/agent.py")
    except Exception as e:
        log("   [!] dbbackup's module did not load (%s): no off-box copy, no alert" % type(e).__name__)
        return None


# ------------------------------------------------------------------------------ the private network

def ts_status(cf):
    rc, out, _ = cf.sh(["tailscale", "status", "--json"], timeout=30)
    try:
        d = json.loads(out)
    except ValueError:
        d = {}
    net, me = d.get("CurrentTailnet") or {}, d.get("Self") or {}
    return {"state": d.get("BackendState", "unreadable"), "tailnet": net.get("Name", ""), "magic": bool(net.get("MagicDNSEnabled")),
            "name": (me.get("DNSName") or "").rstrip("."), "ips": me.get("TailscaleIPs") or [], "expires": me.get("KeyExpiry") or ""}


def in_network(st):
    return st["state"] == "Running" and st["tailnet"].lower() == TAILNET


def current_profile(cf):
    """The id of the profile in use, so a login that is not finished can be undone."""
    rc, out, _ = cf.sh(["tailscale", "switch", "--list"], timeout=30)
    for ln in out.splitlines() if rc == 0 else []:
        if ln.rstrip().endswith("*"):
            return ln.split()[0]
    return ""


KEY_FILE = os.path.join(ROOT, ".tskey")


def join_with_key(cf):
    """The key he gave for jobhw.org's twin. A used-up or old one is refused, and then the browser is asked."""
    if not os.path.exists(KEY_FILE):
        return False
    try:
        rc, _, _ = cf.sh(["tailscale", "login", "--auth-key=file:" + KEY_FILE, "--hostname=" + MACHINE, "--accept-dns=false",
                          "--accept-routes=false", "--timeout=45s"], timeout=90)
    finally:
        os.remove(KEY_FILE)
    ok = rc == 0 and in_network(ts_status(cf))
    log("   the key of jobhw.org's twin %s" % ("was accepted, no sign-in needed" if ok else "is used up or expired"))
    return ok


def connect(cf, popen=subprocess.Popen, wait=600):
    st = ts_status(cf)
    if in_network(st):
        log("   already in %s as %s" % (TAILNET, st["name"]))
        if os.path.exists(KEY_FILE):
            os.remove(KEY_FILE)
        return 0
    log("   Tailscale here: %s, network %s" % (st["state"], "another one" if st["tailnet"] else "none"))
    before = current_profile(cf)
    if join_with_key(cf):
        return 0
    # A second profile: the old network stays known, `tailscale switch` goes back to it. The server's own DNS and routes
    # are not touched.
    p = popen(["tailscale", "login", "--hostname=" + MACHINE, "--accept-dns=false", "--accept-routes=false", "--timeout=%ds" % wait],
              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    for raw in iter(p.stdout.readline, b""):
        m = re.search(r"https://login\.tailscale\.com/\S+", raw.decode("utf-8", "replace"))
        if m:
            log("LOGIN_URL " + m.group(0))
    p.wait()
    for _ in range(12):
        st = ts_status(cf)
        if in_network(st):
            log("   joined %s as %s" % (TAILNET, st["name"]))
            return 0
        time.sleep(5)
    log("   [X] the server is not in %s (state %s)" % (TAILNET, st["state"]))
    if before:
        rc, _, _ = cf.sh(["tailscale", "switch", before], timeout=60)
        log("   the network of before is %s" % ("in use again" if rc == 0 else "NOT back: tailscale switch " + before))
    return 1


def base_url(st):
    return "http://%s:%d" % (st["name"] if st["magic"] and st["name"] else st["ips"][0], PORT)


def share(cf):
    """tailscaled takes the port inside the network and hands it to 127.0.0.1. It survives restarts (--bg)."""
    rc, out, err = cf.sh(["tailscale", "serve", "--bg", "--yes", "--tcp=%d" % PORT, "tcp://127.0.0.1:%d" % PORT], timeout=60)
    if rc != 0:
        return "tailscale serve: %s" % (err or out).strip()[-200:]
    rc, out, _ = cf.sh(["tailscale", "serve", "status", "--json"], timeout=30)
    return "" if "127.0.0.1:%d" % PORT in out else "tailscale serve does not show the port"


# ------------------------------------------------------------------------------ the stack

def stack(cf):
    """(application, database) as critfix's rows, running or not. None for what is not there."""
    rows = cf.containers(include_stopped=True)
    app = next((c for c in rows if c["name"] == "joplin-server" or cf.repo_of(c.get("origin") or c["ref"]) == "joplin/server"), None)
    db = next((c for c in rows if app and c["project"] == app["project"] and "postgres" in cf.repo_of(c.get("origin") or c["ref"])), None)
    return app, db


def override_text(service, url):
    return ("# Written by ship.py --joplin. The stack's own compose file is not touched.\n"
            "services:\n  %s:\n    image: %s\n    restart: unless-stopped\n"
            "    ports: !override\n      - \"127.0.0.1:%d:%d\"\n"
            # Joplin writes two events for every background task and never deletes them by itself: millions of rows, no note.
            "    environment:\n      APP_PORT: \"%d\"\n      APP_BASE_URL: \"%s\"\n      EVENTS_AUTO_DELETE_ENABLED: \"1\"\n"
            "    logging:\n      driver: json-file\n      options: {max-size: \"20m\", max-file: \"3\"}\n") % (
                service, IMAGE, PORT, PORT, PORT, url)


def ping(cf, url, where="127.0.0.1"):
    """Joplin's own answer. The Host header matters: it refuses every address but its own."""
    rc, out, _ = cf.sh(["curl", "-s", "--max-time", "15", "-H", "Host: " + url.split("//", 1)[1],
                        "http://%s:%d/api/ping" % (where, PORT)], timeout=30)
    try:
        return json.loads(out).get("status") == "ok"
    except (ValueError, AttributeError):
        return False


def wait_for(cf, name, url, minutes=20):
    """The first start changes the database to the new version, which takes time with a lot of notes."""
    for i in range(minutes * 6):
        if ping(cf, url):
            return ""
        rc, out, _ = cf.sh(["docker", "inspect", "-f", "{{.State.Status}} {{.RestartCount}}", name])
        state = (out.split() + ["?", "0"])[:2]
        if state[0] not in ("running", "restarting") or (state[1].isdigit() and int(state[1]) > 5):
            return "it is %s after %s restarts%s" % (state[0], state[1], cf.last_words(name, 8))
        if i and i % 6 == 0:
            log("   starting, %d min" % (i // 6))
        time.sleep(10)
    return "no answer after %d minutes%s" % (minutes, cf.last_words(name, 8))


def psql(cf, db, sql, variables=None):
    user = cf._env(db, "POSTGRES_USER", "postgres")
    args = ["docker", "exec", "-i", db["name"], "psql", "-U", user, "-d", cf._env(db, "POSTGRES_DB", "") or user,
            "-At", "-F", "|", "-v", "ON_ERROR_STOP=1"]
    for k, v in (variables or {}).items():
        args += ["-v", "%s=%s" % (k, v)]
    return cf.sh(args, timeout=300, input=sql.encode())


# jop_type 1 is a note; the items of a user are in user_items (packages/server, 3.8).
USERS = """SELECT u.id, u.email, u.is_admin, u.enabled, count(i.id) FILTER (WHERE i.jop_type = 1)
FROM users u LEFT JOIN user_items ui ON ui.user_id = u.id LEFT JOIN items i ON i.id = ui.item_id
GROUP BY u.id, u.email, u.is_admin, u.enabled ORDER BY 5 DESC, 2;"""


def users(cf, db):
    rc, out, err = psql(cf, db, USERS)
    if rc != 0:
        log("   [!] the accounts could not be read: %s" % err.strip()[-200:])
        return []
    return [dict(zip(("id", "email", "admin", "enabled", "notes"), ln.split("|"))) for ln in out.splitlines() if ln.count("|") == 4]


NODE_HASH = ("let s='';process.stdin.on('data',d=>s+=d).on('end',()=>{const b=require('bcryptjs');const j=JSON.parse(s);"
             "console.log(JSON.stringify(j.check?b.compareSync('admin',j.check):b.hashSync(j.password,10)))})")


def bcrypt(cf, app, body):
    """Joplin's own bcryptjs, inside its container. The secret goes in on stdin."""
    rc, out, err = cf.sh(["docker", "exec", "-i", app["name"], "node", "-e", NODE_HASH], timeout=60, input=json.dumps(body).encode())
    try:
        return json.loads(out)
    except ValueError:
        log("   [!] the password tool in the container failed: %s" % err.strip()[-160:])
        return None


def set_password(cf, app, db, uid, password, email=""):
    h = bcrypt(cf, app, {"password": password})
    if not isinstance(h, str) or not h.startswith("$2") or not re.fullmatch(r"[\w-]+", uid):
        return False
    if email:
        rc, _, err = psql(cf, db, "UPDATE users SET email = :'e', email_confirmed = 1 WHERE id = :'u';\n", {"e": email.lower(), "u": uid})
        if rc != 0:
            log("   [X] the e-mail was not saved: %s" % err.strip()[-160:])
            return False
    # The sessions go too: whoever was signed in with the old password signs in again.
    rc, _, err = psql(cf, db, "UPDATE users SET password = :'h', must_set_password = 0, enabled = 1 WHERE id = :'u';\n"
                              "DELETE FROM sessions WHERE user_id = :'u';\n", {"h": h, "u": uid})
    if rc != 0:
        log("   [X] not saved: %s" % err.strip()[-200:])
    return rc == 0


def lock_default_password(cf, app, db):
    """A fresh Joplin has an administrator with the password "admin". It never stays that way."""
    rc, out, _ = psql(cf, db, "SELECT id, password FROM users;")
    for ln in out.splitlines() if rc == 0 else []:
        uid, _, h = ln.partition("|")
        if h.startswith("$2") and bcrypt(cf, app, {"check": h}) is True:
            ok = set_password(cf, app, db, uid, secrets.token_urlsafe(24))
            log("   one account still had the default password: %s" % ("replaced by a random one" if ok else "[X] NOT replaced"))


def install(cf):
    rc, out, _ = cf.sh(["docker", "compose", "version", "--short"], timeout=30)
    v = tuple(int(x) for x in re.findall(r"\d+", out)[:3])
    if v < (2, 24, 4):
        log("   [X] docker compose %s here, 2.24.4 is needed (it replaces the old port)" % (out.strip() or "?"))
        return 1
    st = ts_status(cf)
    if not in_network(st):
        log("   [X] the server is not in the network %s" % TAILNET)
        return 1
    url = base_url(st)
    app, db = stack(cf)
    if not app or not db:
        log("   [X] Joplin's containers were not found (server %s, database %s)" % (bool(app), bool(db)))
        return 1
    if cf.db_down(db):
        ok, detail = cf.revive(db)
        log("   its database was down: %s" % detail)
        if not ok:
            return 1
    same = False
    if os.path.exists(OVERRIDE):
        with open(OVERRIDE, encoding="utf-8") as fh:
            same = fh.read() == override_text(app["service"], url)
    if same and app["status"] == "running" and ping(cf, url):
        log("   already running %s at %s" % (IMAGE, url))
    else:
        why = replace(cf, app, db, url)
        if why:
            log("   [X] " + why)
            return 1
        log("   running %s" % IMAGE)
    why = share(cf)
    if why:
        log("   [X] " + why)
        return 1
    lock_default_password(cf, app, db)
    log("   open for your own devices only: %s" % url)
    log("JOPLIN_JSON " + json.dumps({"url": url, "users": users(cf, db), "expires": st["expires"]}))
    return 0


def notes(cf, db):
    """How many notes and attachments there are, or None when it cannot be said. Only a measured 0 lets the database go."""
    rc, out, _ = psql(cf, db, "SELECT count(*) FROM items WHERE jop_type IN (1, 4);")
    return int(out) if rc == 0 and out.strip().isdigit() else None


def start_empty(cf, app, db):
    """The operator, 25 Dec 2026: nothing was ever moved into it, do what you need. The backup above exists all the same."""
    user = cf._env(db, "POSTGRES_USER", "postgres")
    name = cf._env(db, "POSTGRES_DB", "") or user
    cf.sh(["docker", "stop", "-t", "30", app["name"]], timeout=90)
    if not re.fullmatch(r"\w+", name + user):
        return "NOTHING CHANGED, unexpected database name"
    for sql in ('DROP DATABASE "%s" WITH (FORCE)' % name, 'CREATE DATABASE "%s" OWNER "%s"' % (name, user)):
        rc, _, err = cf.sh(["docker", "exec", db["name"], "psql", "-U", user, "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", sql], timeout=300)
        if rc != 0:
            return "the empty database could not be made: %s" % err.strip()[-200:]
    log("   there was no note in it: it starts with an empty database")
    return ""


def replace(cf, app, db, url):
    """The new version in place of the old one. -> "" or why not. Nothing live changes before the data is proven safe."""
    if cf.disk_free_gb() < 6:
        return "only %.1f GB free: nothing changed" % cf.disk_free_gb()
    ok, proof = cf.backup_first(db)
    if not ok:
        return "NOTHING CHANGED, no proven backup: " + proof
    log("   " + proof)
    ok, why = cf.pull(IMAGE)
    if not ok:
        return "NOTHING CHANGED, %s could not be pulled: %s" % (IMAGE, why)
    n = notes(cf, db)
    if n == 0:
        why = start_empty(cf, app, db)
        if why:
            return why
    else:
        log("   notes in it: %s, so they are kept" % ("could not be counted" if n is None else n))
        lab, why = cf.rehearse(app, IMAGE)
        log("   on a copy of the data, in a closed network: %s, %s" % ({True: "works", False: "DOES NOT WORK", None: "no result"}[lab], why))
        if lab is False:
            return "NOTHING CHANGED on the live one"
    with open(OVERRIDE + ".new", "w", encoding="utf-8") as fh:
        fh.write(override_text(app["service"], url))
    os.replace(OVERRIDE + ".new", OVERRIDE)
    # critfix's patch (or its way back) was made for the old version. The database's part of it stays.
    ov = cf.read_ovr(app["project"])
    if app["service"] in ov.get("services", {}):
        cf._back(ov, app["service"])
        cf.write_ovr(app["project"], ov)
    app["files"] = [f for f in app["files"] if f != OVERRIDE] + [OVERRIDE]
    rc, out, err = cf.compose_up(app)
    if rc != 0:
        return "it did not start: %s. The notes are safe in the backup above." % (err or out).strip()[-300:]
    why = wait_for(cf, app["name"], url)
    return why and why + ". The notes are safe in the backup above."


# ------------------------------------------------------------------------------ every night

def key_days(expires, now=None):
    """Days until the server falls out of the network, or None when its key does not expire."""
    try:
        end = datetime.datetime.fromisoformat(re.sub(r"\.\d+", "", expires).replace("Z", "+00:00"))
    except ValueError:
        return None
    return None if end.year < 2000 else (end - (now or datetime.datetime.now(datetime.timezone.utc))).days


def off_box(m, path):
    cl, bucket, prefix = m.spaces_client() if m else (None, "dbbackup is not installed", None)
    if cl is None:
        return "no copy outside this server: %s" % bucket
    base = "%s/%s/joplin/" % (prefix, HOSTNAME)
    try:
        cl.upload_file(path, bucket, base + os.path.basename(path))
        log("   uploaded  %s%s" % (base, os.path.basename(path)))
        old = sorted(cl.list_objects_v2(Bucket=bucket, Prefix=base).get("Contents", []), key=lambda o: o["LastModified"])
        for o in old[:-KEEP_REMOTE]:
            cl.delete_object(Bucket=bucket, Key=o["Key"])
        return ""
    except Exception as e:
        return "the copy outside this server failed (%s)" % type(e).__name__


def nightly(cf):
    """Says something only when it matters: no backup, no copy elsewhere, no answer, or a key that runs out."""
    bad, m = [], dbbackup()
    app, db = stack(cf)
    if not db or cf.db_down(db):
        bad.append("its database is down, so there was NO backup")
    else:
        ok, proof = cf.backup_first(db)                 # dump, restore into a throwaway, count every table
        log("   " + proof)
        if not ok:
            bad.append("the backup is not proven: " + proof[:200])
        else:
            os.makedirs(BACKUPS, mode=0o700, exist_ok=True)
            src = proof.rsplit(", ", 1)[1]
            dst = os.path.join(BACKUPS, "joplin.%s.sql.gz" % time.strftime("%Y%m%d-%H%M%S"))
            rc, _, err = cf.sh(["sh", "-c", "umask 077; gzip -c '%s' > '%s' && gzip -t '%s'" % (src, dst, dst)], timeout=1800)
            why = off_box(m, dst) if rc == 0 else "it could not be packed: %s" % err.strip()[-120:]
            if why:
                bad.append(why)
            for f in sorted(f for f in os.listdir(BACKUPS) if f.endswith(".sql.gz"))[:-KEEP_LOCAL]:
                os.remove(os.path.join(BACKUPS, f))
    st = ts_status(cf)
    if not in_network(st):
        bad.append("the server is not in your Tailscale network")
    elif not ping(cf, base_url(st)):
        bad.append("it does not answer")
    days = key_days(st["expires"])
    if days is not None and days <= KEY_WARN_DAYS:
        bad.append("its Tailscale key runs out in %d days: Machines, %s, Disable key expiry" % (days, MACHINE))
    for b in bad:
        log("   [X] " + b)
    if bad and m:
        m.notify("Joplin (your notes): " + "; ".join(bad))
    if not bad:
        log("   OK  backup restored and counted, copy outside, server answers")
    return 1 if bad else 0


def main(argv):
    os.makedirs(ROOT, mode=0o700, exist_ok=True)
    cf = critfix()
    os.makedirs(cf.OVR_DIR, exist_ok=True)
    os.makedirs(cf.WORK, exist_ok=True)
    verb = argv[0] if argv else ""
    if verb == "password":
        d = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        app, db = stack(cf)
        ok = bool(app and db) and set_password(cf, app, db, d["id"], d["password"], d.get("email", ""))
        log("   account %s" % ("saved" if ok else "NOT saved"))
        return 0 if ok else 1
    verbs = {"connect": connect, "install": install, "nightly": nightly}
    if verb not in verbs:
        log("usage: agent.py connect | install | password | nightly")
        return 2
    return verbs[verb](cf)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
