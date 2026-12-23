#!/usr/bin/env python3
"""crm agent - runs ON THE DROPLET. Installs the CRM (warpdrive), backs its data up, PROVES the
restore.

    python3 /opt/crm/agent.py install         load the pinned image, converge .env, start, health
    python3 /opt/crm/agent.py route           write the Caddy fragment through caddyguard
    python3 /opt/crm/agent.py backup          pg_dump + Garage files, read back, upload off-box
    python3 /opt/crm/agent.py verify-restore  restore the newest dump into a THROWAWAY Postgres
    python3 /opt/crm/agent.py health          is it up, and can the shared proxy reach it
    python3 /opt/crm/agent.py sync            Admin -> CRM roster into warpdrive (admins, lock-outs);
                                              warpdrive's users and activity back to colt-web

A BUILDING BLOCK. crm.py ships this file and calls it; ship.py calls crm.py. The nightly timer runs
`backup` then `verify-restore`. Shaped after deploy/tasks/agent.py on purpose: the same rules, the
same failure modes, the same reader.

THE IMAGE is built in CI (.github/workflows/crm-image.yml) from the commit pinned in
deploy/crm/VERSION and published as a release asset of the public repo. This agent downloads it with
no credential, checks the sha256 the workflow uploaded LAST (its presence means "complete"), and
`docker load`s it. Nothing is built on this box.

SIGN-IN IS herkos.net's (18 Dec 2026, the operator: "same user and pass as herkos.net, only for
@s4biz emails, the same SSO with the code sent to email, exactly like tasks"). Warpdrive's Google
sign-in is OFF; it signs in only through the OIDC provider colt-web serves at /api/crmgate/oidc
(webapp/backend/app/crmgate.py), and Caddy puts colt-web's gate in front of every request. The
client secret AND the first administrator are read from the running colt-web (crmgate's derived
secret, colt_auth.ADMIN_EMAILS), so neither has a second home here.

SECRETS: /opt/crm/.env is generated HERE, chmod 600, and a value that exists is NEVER replaced
(Postgres keeps its initdb password; a new TOKEN_ENCRYPTION_KEY would make stored tokens unreadable).
Nothing in this file prints a secret value.
"""
import base64
import datetime
import hashlib
import importlib.util
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = os.environ.get("CRM_ROOT", "/opt/crm")
ENV = os.path.join(ROOT, ".env")
COMPOSE = os.path.join(ROOT, "compose.yml")
VERSION = os.path.join(ROOT, "VERSION")
FRAGMENT = os.path.join(ROOT, "crm.caddy")
CACHE = os.path.join(ROOT, "image-cache")
PROJECT = "crm"
APP, DB, WS = "crm-app", "crm-postgres", "crm-ws"
FRAGMENT_NAME = "crm:warpdrive"
HOST = os.environ.get("CRM_HOST", "crm.herkos.net")
PUBLIC_URL = "https://" + HOST
RELEASES = os.environ.get("CRM_RELEASES",
                          "https://github.com/feranicus/electronic/releases/download")
BACKUP_DIR = os.environ.get("CRM_BACKUP_DIR", "/var/backups/crm-db")
KEEP_LOCAL, KEEP_REMOTE = 14, 60
RESTORE_IMAGE = "postgres:16.16-alpine3.25"               # same major as compose.yml - asserted by test
PUBLIC_IMAGES = ("postgres:16.16-alpine3.25", "dxflrs/garage:v2.5.0", "amazon/aws-cli:2.39.3")
MIN_FREE_MB = 1200                                 # refuse a FIRST start below this
HOSTNAME = socket.gethostname()
OIDC_GROUP = "herkos-crm"                          # must equal crmgate.GROUP - asserted by test


def _b64_32():
    return base64.b64encode(os.urandom(32)).decode()


# Generated once, never rewritten. Formats are what warpdrive and Garage validate: base64 of 32
# bytes for the two keys, a Garage-native key ID ("GK" + 24 hex), hex for the rest.
GENERATED = {
    "POSTGRES_PASSWORD": lambda: secrets.token_hex(24),
    "WS_TICKET_SECRET": lambda: secrets.token_hex(32),
    "TOKEN_ENCRYPTION_KEY": _b64_32,
    "OAUTH_SIGNING_KEY": _b64_32,
    "S3_ACCESS_KEY": lambda: "GK" + secrets.token_hex(12),
    "S3_SECRET_KEY": lambda: secrets.token_hex(32),
    "GARAGE_RPC_SECRET": lambda: secrets.token_hex(32),
}

# Gmail: the Workspace every personal and team mailbox must belong to. warpdrive refuses any
# other domain at connect time; the CRM itself is @s4biz.io only (crmboard.DOMAIN).
GMAIL_DOMAIN = "s4biz.io"
# The name the Google OAuth client is stored under in colt-web's env (python set_secret.py
# CRM_GOOGLE_OAUTH, value "<client id>:<client secret>"). ONE secret so it is ONE command.
GOOGLE_SECRET_NAME = "CRM_GOOGLE_OAUTH"

# Converged on every run.
FIXED = {
    "BASE_URL": PUBLIC_URL,
    "NEXT_PUBLIC_WS_URL": "wss://%s/_ws" % HOST,
    "WS_PUBLIC_URL": "ws://crm-ws:8080",
    "S3_ENDPOINT": "https://s3.%s" % HOST,             # what the BROWSER uploads to
    "S3_SERVER_ENDPOINT": "http://crm-garage:3900",    # what the containers dial
    "S3_BUCKET": "warpdrive",
    "S3_REGION": "garage",
    "POSTGRES_USER": "warpdrive",
    "POSTGRES_DB": "warpdrive",
    # The ONLY way in: herkos.net's code, then OIDC. Google sign-in off, no first-login admin.
    "GOOGLE_SIGNIN_ENABLED": "false",
    "OIDC_ISSUER_URL": PUBLIC_URL + "/api/crmgate/oidc",
    "OIDC_CLIENT_ID": "warpdrive",
    "OIDC_ALLOWED_GROUPS": OIDC_GROUP,
    "ALLOW_FIRST_LOGIN_ADMIN": "false",
    # A small internal team: no AI-assistant client registration open to strangers, no phoning
    # home, no third-party avatar requests.
    "MCP_ENABLED": "false",
    "OAUTH_REGISTRATION": "disabled",
    "DISABLE_UPDATE_CHECK": "true",
    "DISABLE_TELEMETRY": "true",
    "AVATAR_GRAVATAR_ENABLED": "false",
    "BASE_CURRENCY": "EUR",
    "MAX_FILE_BYTES": "26214400",
}


def log(msg):
    print(msg, flush=True)


def sh(cmd, timeout=120, stdin=None, env=None):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, input=stdin, env=env)
        return p.returncode, (p.stdout or b"").decode("utf-8", "replace"), \
            (p.stderr or b"").decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "", "timed out after %ss" % timeout
    except OSError as e:
        return 127, "", str(e)


def pin(path=None):
    """{'TAG':..., 'COMMIT':...} from the VERSION file shipped beside this agent."""
    out = {}
    for ln in open(path or VERSION, encoding="utf-8"):
        ln = ln.strip()
        if ln and not ln.startswith("#") and "=" in ln:
            k, v = ln.split("=", 1)
            out[k.strip()] = v.strip()
    return out


# ---------------------------------------------------------------------------------------------
# .env - parse, converge, write atomically
# ---------------------------------------------------------------------------------------------
def read_env(path=None):
    path = path or ENV
    out = {}
    if os.path.exists(path):
        for ln in open(path, encoding="utf-8", errors="replace"):
            ln = ln.strip()
            if ln and not ln.startswith("#") and "=" in ln:
                k, v = ln.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def converge(current, client_secret=None, caddy_ip=None, tag=None, seed_admin=None, google=None):
    """(new_env, changed_keys). Pure, so the test can drive it. A value colt-web could not supply
    this time (secret, admin, Google client) is KEPT from the last run rather than blanked.

    `google` is (client_id, client_secret) for the Gmail integration. Warpdrive validates the three
    GOOGLE_* values as a set (any one set = all three required), so they are written together or
    not at all. GOOGLE_SIGNIN_ENABLED stays "false" from FIXED: setting a client id would otherwise
    switch Google sign-in ON by default and open a second door around the herkos.net code."""
    env = dict(current)
    for k, make in GENERATED.items():
        if not env.get(k):
            env[k] = make()
    env.update(FIXED)
    env["DATABASE_URL"] = "postgres://%s:%s@crm-postgres:5432/%s" % (
        env["POSTGRES_USER"], env["POSTGRES_PASSWORD"], env["POSTGRES_DB"])
    if client_secret:
        env["OIDC_CLIENT_SECRET"] = client_secret
    if caddy_ip:
        env["CADDY_IP"] = caddy_ip
    if tag:
        env["CRM_TAG"] = tag
    if seed_admin:
        env["SEED_ADMIN_EMAIL"] = seed_admin
    if google and google[0] and google[1]:
        env["GOOGLE_OAUTH_CLIENT_ID"], env["GOOGLE_OAUTH_CLIENT_SECRET"] = google[0], google[1]
        env["GOOGLE_WORKSPACE_DOMAIN"] = GMAIL_DOMAIN
    changed = sorted(k for k in set(env) | set(current) if env.get(k) != current.get(k))
    return env, changed


def write_env(env, path=None):
    path = path or ENV
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# managed by crm.py / deploy/crm/agent.py - values generated on this box\n")
        for k in sorted(env):
            fh.write("%s=%s\n" % (k, env[k]))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def ready_to_run(env):
    """Warpdrive refuses to start in production without a sign-in provider or a first admin."""
    return all(env.get(k) for k in ("OIDC_CLIENT_SECRET", "CADDY_IP", "SEED_ADMIN_EMAIL"))


def _colt(py):
    rc, out, _ = sh(["docker", "exec", "colt-web", "python3", "-c", py], timeout=60)
    return out.strip().splitlines()[-1].strip() if rc == 0 and out.strip() else ""


def colt_client_secret():
    v = _colt("from app import crmgate; print(crmgate.client_secret())")
    return v if len(v) == 64 and all(c in "0123456789abcdef" for c in v) else ""


def parse_google(value):
    """(client_id, client_secret) or None. The shape Google issues: an id ending in
    .apps.googleusercontent.com, then ':' and a secret with no whitespace."""
    v = (value or "").strip()
    if ":" not in v:
        return None
    cid, sec = v.split(":", 1)
    if not cid.endswith(".apps.googleusercontent.com") or not sec or any(c.isspace() for c in sec):
        return None
    return cid, sec


def colt_google():
    """The Gmail OAuth client from colt-web's env, or None (Gmail stays as it was, and says so)."""
    return parse_google(_colt("import os; print(os.environ.get(%r, ''))" % GOOGLE_SECRET_NAME))


def colt_admin():
    """The first CRM administrator: herkos.net's own committed administrator (colt_auth)."""
    # app.auth puts colt_auth's directory on sys.path, exactly as the running app does.
    v = _colt("from app import auth; import colt_auth; "
              "print(sorted(colt_auth.ADMIN_EMAILS)[0])").lower()
    return v if v.endswith("@s4biz.io") and v.count("@") == 1 else ""


def caddy_container():
    rc, out, _ = sh(["docker", "ps", "--format", "{{.Names}}"])
    names = [n for n in out.split() if "caddy" in n.lower() and "staging" not in n.lower()]
    return names[0] if names else ""


def caddy_ip(c):
    """The shared proxy's address on videodead_appnet. The CRM's own sign-in calls go there."""
    if not c:
        return ""
    rc, out, _ = sh(["docker", "inspect", "-f",
                     '{{with index .NetworkSettings.Networks "videodead_appnet"}}{{.IPAddress}}{{end}}',
                     c])
    return out.strip() if rc == 0 else ""


def gate_answers(c):
    """Does colt-web's gate REFUSE an anonymous request for crm.herkos.net, as the proxy sees it?
    A 404 means colt-web runs an image without crmgate: publishing then would publish it UNGATED."""
    rc, out, err = sh(["docker", "exec", c, "wget", "-S", "-O", "/dev/null", "-T", "8",
                       "--header=Host: %s" % HOST,
                       "http://colt-web:8000/api/crmgate/check"], timeout=30)
    txt = out + err
    return " 302 " in txt or "302 Found" in txt


def mem_available_mb():
    try:
        for ln in open("/proc/meminfo"):
            if ln.startswith("MemAvailable:"):
                return int(ln.split()[1]) // 1024
    except OSError:
        pass
    return -1


def running(name):
    rc, out, _ = sh(["docker", "inspect", "-f", "{{.State.Running}}", name])
    return rc == 0 and out.strip() == "true"


def health_status(name):
    rc, out, _ = sh(["docker", "inspect", "-f", "{{.State.Health.Status}}", name])
    return out.strip() if rc == 0 else "absent"


# critfix (deploy/critfix/agent.py) patches a CRITICAL this pinned image still carries through an
# override file; including it here is what keeps every install from reverting that patch.
CRITFIX_OVERRIDE = "/opt/critfix/overrides/%s.yml" % PROJECT


def critfix_override():
    """-> ["-f", file] while the override still patches the images THIS compose file names, else [].
    An override pins an image, so after a version bump here it would quietly keep the old release
    running. critfix records what it patched (label critfix.base); when that is no longer what is
    pinned, the new pin starts and critfix measures it afresh."""
    if not os.path.exists(CRITFIX_OVERRIDE):
        return []
    try:
        with open(CRITFIX_OVERRIDE, encoding="utf-8") as fh:
            services = json.load(fh).get("services") or {}
        with open(COMPOSE, encoding="utf-8") as fh:
            pinned = fh.read()
        with open(ENV, encoding="utf-8") as fh:
            tag = re.search(r"^CRM_TAG=(\S+)", fh.read(), re.M)
        pinned = pinned.replace("${CRM_TAG}", tag.group(1) if tag else "")
    except (OSError, ValueError) as e:
        log("   [!] critfix override not readable (%s) - starting the pinned images" % e)
        return []
    for name, svc in services.items():
        base = (svc.get("labels") or {}).get("critfix.base", "")
        if base and not re.search(r"image:\s*%s(\s|$)" % re.escape(base), pinned):
            log("   critfix override for %s was made for %s, no longer pinned here - not applied" % (name, base))
            return []
    return ["-f", CRITFIX_OVERRIDE]


def compose(*args, timeout=600):
    ovr = critfix_override()
    return sh(["docker", "compose", "-p", PROJECT, "-f", COMPOSE] + ovr + ["--env-file", ENV] + list(args),
              timeout=timeout)


# ---------------------------------------------------------------------------------------------
# the image: a release asset, checked, then loaded
# ---------------------------------------------------------------------------------------------
def image_ref(tag):
    return "crm-warpdrive:%s" % tag


def asset_urls(tag):
    base = "%s/crm-warpdrive-%s/warpdrive-%s.tar.gz" % (RELEASES, tag, tag)
    return base, base + ".sha256"


def _fetch(url, dest=None, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "herkos-crm-agent"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if dest is None:
            return r.read()
        h = hashlib.sha256()
        with open(dest, "wb") as fh:
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                fh.write(chunk)
                h.update(chunk)
        return h.hexdigest()


def ensure_image(tag):
    """0 = the pinned image is present; 3 = CI has not published it yet; 1 = a real failure."""
    ref = image_ref(tag)
    if sh(["docker", "image", "inspect", ref])[0] == 0:
        log("   image %s present" % ref)
        return 0
    url, sha_url = asset_urls(tag)
    try:
        want = _fetch(sha_url).decode().strip().split()[0]
    except Exception as e:
        log("   image %s not published yet (%s) - .github/workflows/crm-image.yml builds it "
            "after the push; the next ship installs it" % (ref, str(e)[:80]))
        return 3
    os.makedirs(CACHE, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=CACHE, suffix=".tar.gz")
    os.close(fd)
    try:
        got = _fetch(url, tmp, timeout=900)
        if got != want:
            log("[X] %s: sha256 %s does not match the published %s - NOT loaded"
                % (os.path.basename(url), got[:12], want[:12]))
            return 1
        rc, out, err = sh(["sh", "-c", "gunzip -c '%s' | docker load" % tmp], timeout=900)
        if rc != 0 or sh(["docker", "image", "inspect", ref])[0] != 0:
            log("[X] docker load failed: %s" % (err or out).strip()[-300:])
            return 1
        log("   image %s loaded (sha256 %s verified)" % (ref, want[:12]))
        return 0
    except Exception as e:
        log("[X] image download failed: %s" % str(e)[:200])
        return 1
    finally:
        try:
            os.remove(tmp)
        except OSError:
            pass


def pull_public_images():
    """Anonymously, with an empty DOCKER_CONFIG: the droplet's stale ghcr.io login must never be
    sent (it answered `denied` for a public image on the Kaneo install)."""
    with tempfile.TemporaryDirectory(prefix="crm-anon-docker-") as cfg:
        with open(os.path.join(cfg, "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        env = dict(os.environ, DOCKER_CONFIG=cfg)
        for image in PUBLIC_IMAGES:
            if sh(["docker", "image", "inspect", image])[0] == 0:
                continue
            rc, out, err = sh(["docker", "pull", "--quiet", image], timeout=900, env=env)
            if rc != 0:
                log("[X] anonymous pull of %s failed: %s" % (image, (err or out).strip()[-300:]))
                return 1
            log("   pulled %s (anonymous)" % image)
    return 0


# ---------------------------------------------------------------------------------------------
# install / route / health
# ---------------------------------------------------------------------------------------------
def gmail_line(env, google):
    """One line saying whether Gmail is on, and from what - never the secret (this repo is public)."""
    cid = env.get("GOOGLE_OAUTH_CLIENT_ID", "")
    if cid and env.get("GOOGLE_OAUTH_CLIENT_SECRET"):
        src = "from %s" % GOOGLE_SECRET_NAME if google else "kept from the last run (%s not readable now)" % GOOGLE_SECRET_NAME
        return ("gmail: ON for @%s mailboxes, client %s... (%s). Each person connects once at "
                "Settings -> Email sync" % (env.get("GOOGLE_WORKSPACE_DOMAIN", ""), cid[:8], src))
    return ("gmail: OFF - no Google OAuth client yet. One console job, then one secret "
            "(%s = \"<client id>:<client secret>\"); see docs/CRM_WARPDRIVE.md, Email"
            % GOOGLE_SECRET_NAME)


def cmd_install():
    os.makedirs(ROOT, exist_ok=True)
    os.chmod(ROOT, 0o700)
    tag = pin().get("TAG", "")
    if not tag:
        log("[X] %s has no TAG" % VERSION)
        return 1
    first = not running(APP)
    free = mem_available_mb()
    log("   memory available: %s MB (the CRM's caps add up to about 2.5 GB; typical use is far "
        "lower)" % free)
    if first and 0 <= free < MIN_FREE_MB:
        log("[X] refusing a FIRST start with %d MB available (< %d). Starting it would squeeze "
            "every site on the shared droplet." % (free, MIN_FREE_MB))
        return 1
    rc = ensure_image(tag)
    if rc:
        return rc
    current = read_env()
    secret, admin = colt_client_secret(), colt_admin()
    if not secret or not admin:
        log("   [!] colt-web did not answer for %s - kept the previous value"
            % " and ".join(n for n, v in (("the OIDC client secret", secret),
                                          ("the first administrator", admin)) if not v))
    google = colt_google()
    env, changed = converge(current, secret, caddy_ip(caddy_container()), tag, admin, google)
    log("   " + gmail_line(env, google))
    if changed or not os.path.exists(ENV):
        write_env(env)
        log("   .env converged, keys changed: %s" % (", ".join(changed) or "(new file)"))
    else:
        log("   .env unchanged")
    if not ready_to_run(env):
        log("[X] the CRM has no OIDC client secret, proxy address or first administrator yet - "
            "not starting it (warpdrive refuses to run in production without them)")
        return 1
    if pull_public_images():
        return 1
    args = ["up", "-d", "--pull", "never", "--remove-orphans"]
    if changed and not first:
        args.append("--force-recreate")             # an env is baked into a container at creation
    rc, out, err = compose(*args, timeout=900)
    if rc != 0:
        log("[X] docker compose up failed: %s" % (err or out).strip()[-600:])
        return 1
    log("   compose up -d%s: ok" % (" --force-recreate" if "--force-recreate" in args else ""))
    return cmd_health(wait=300)


def cmd_health(wait=0):
    deadline = time.time() + wait
    st = health_status(APP)
    while st != "healthy" and time.time() < deadline:
        time.sleep(5)
        st = health_status(APP)
    log("   %s health: %s   %s running: %s   %s running: %s"
        % (APP, st, WS, running(WS), DB, running(DB)))
    if st != "healthy":
        for name in ("crm-migrate", APP):
            rc, out, err = sh(["docker", "logs", "--tail", "30", name])
            log("   last log lines of %s:" % name)
            for ln in (out + err).strip().splitlines()[-15:]:
                log("     " + ln[:200])
        return 1
    c = caddy_container()
    if not c:
        log("[X] no shared caddy container found")
        return 1
    rc, out, _ = sh(["docker", "exec", c, "wget", "-qO-", "-T", "8",
                     "http://%s:3000/api/health" % APP], timeout=30)
    if rc != 0:
        log("[X] the shared proxy (%s) cannot reach %s:3000 - is it on videodead_appnet?" % (c, APP))
        return 1
    log("   proxy %s -> %s:3000/api/health: reachable" % (c, APP))
    # 23 Dec 2026: this route answered for a day while every page of the CRM was an error.
    rc, ip, _ = sh(["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", APP])
    rc, code, _ = sh(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "20",
                      "http://%s:3000/" % (ip.split() or ["none"])[0]], timeout=30)
    code = code.strip()
    if not code.isdigit() or not 200 <= int(code) < 500:
        log("[X] the CRM's front page answers %s" % (code or "nothing"))
        return 1
    log("   the CRM's front page answers %s" % code)
    return 0


def cmd_route():
    """Write the Caddy fragment through the guard. FAIL CLOSED: only when the CRM is configured for
    herkos.net sign-in AND colt-web's gate refuses an anonymous request for crm.herkos.net."""
    env = read_env()
    if not ready_to_run(env):
        log("[X] route NOT written: the CRM has no OIDC client secret from colt-web")
        return 1
    c = caddy_container()
    if not c or not gate_answers(c):
        log("[X] route NOT written: colt-web's gate does not refuse an anonymous request for "
            "%s (an image without crmgate?) - the CRM would be public" % HOST)
        return 1
    if not os.path.exists(FRAGMENT):
        log("[X] %s missing" % FRAGMENT)
        return 1
    rc, out, err = sh(["python3", "/opt/caddyguard/agent.py", "write", FRAGMENT_NAME, FRAGMENT],
                      timeout=180)
    for ln in (out + err).strip().splitlines()[-6:]:
        log("   caddyguard: " + ln[:200])
    if rc != 0:
        log("[X] caddyguard refused or rolled back the crm fragment (rc %d)" % rc)
        return 1
    log("   route: %s and s3.%s -> crm-app / crm-ws / crm-garage (fragment %s)"
        % (PUBLIC_URL, HOST, FRAGMENT_NAME))
    tls_report(c)
    return 0


def tls_report(c):
    """Which hop is missing when a browser says ERR_SSL_PROTOCOL_ERROR (see deploy/tasks/agent.py)."""
    try:
        _, cfg, _ = sh(["docker", "exec", c, "wget", "-qO-", "http://127.0.0.1:2019/config/"],
                       timeout=30)
        for host in (HOST, "s3." + HOST):
            _, cert, _ = sh(["docker", "exec", c, "sh", "-c",
                             "ls -d /data/caddy/certificates/*/%s 2>/dev/null" % host], timeout=30)
            log("   tls: %-22s in running config: %-3s certificate: %s"
                % (host, "yes" if host in cfg else "NO",
                   "yes" if cert.strip() else "NO (not issued yet - needs the A record)"))
    except Exception as exc:
        log("   tls: could not be measured (%s)" % exc)


# ---------------------------------------------------------------------------------------------
# backup + restore proof
# ---------------------------------------------------------------------------------------------
def _dbbackup():
    p = "/opt/dbbackup/agent.py"
    if not os.path.exists(p):
        return None
    try:
        sys.path.insert(0, "/opt/cybergod")
        spec = importlib.util.spec_from_file_location("dbbackup_agent", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    except Exception as e:
        log("   [warn] could not load %s: %s" % (p, e))
        return None


SQL_COUNTS = ("SELECT table_name, (xpath('/row/c/text()', query_to_xml("
              "format('SELECT count(*) AS c FROM public.%I', table_name), false, true, '')))[1]"
              "::text::bigint FROM information_schema.tables WHERE table_schema='public' "
              "AND table_type='BASE TABLE' ORDER BY 1")


def table_counts(container, user="warpdrive", db="warpdrive"):
    rc, out, err = sh(["docker", "exec", container, "psql", "-U", user, "-d", db, "-At",
                       "-F", "|", "-c", SQL_COUNTS], timeout=120)
    if rc != 0:
        log("      counts failed on %s: %s" % (container, (err or out).strip()[-200:]))
        return None
    got = {}
    for ln in out.strip().splitlines():
        if "|" in ln:
            t, n = ln.split("|", 1)
            got[t] = int(n or 0)
    return got


def counts_within(restored, before, after):
    if restored is None:
        return False, "the restored database could not be counted"
    if set(restored) != set(before):
        return False, ("table set differs: missing %s, extra %s"
                       % (sorted(set(before) - set(restored)), sorted(set(restored) - set(before))))
    for t, n in sorted(restored.items()):
        lo = min(before.get(t, 0), after.get(t, 0))
        hi = max(before.get(t, 0), after.get(t, 0))
        if not lo <= n <= hi:
            return False, "table %s restored %d rows, outside [%d..%d]" % (t, n, lo, hi)
    return True, "%d tables, %d rows" % (len(restored), sum(restored.values()))


def _volume(dest):
    """The real volume name behind a mount, asked of docker (compose prefixes it)."""
    rc, out, _ = sh(["docker", "inspect", "-f",
                     '{{range .Mounts}}{{if eq .Destination "%s"}}{{.Name}}{{end}}{{end}}' % dest,
                     "crm-garage"])
    return out.strip() if rc == 0 else ""


def cmd_backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.chmod(BACKUP_DIR, 0o700)
    if not running(DB):
        log("[X] %s is not running - nothing was backed up" % DB)
        m = _dbbackup()
        if m:                       # the nightly timer has no reader: a silent miss is how 12 hours pass
            m.notify("CRM backup did NOT run: its database %s is down on %s" % (DB, HOSTNAME))
        return 1
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = os.path.join(BACKUP_DIR, "warpdrive.%s.dump" % stamp)
    before = table_counts(DB)
    with open(path, "wb") as fh:
        p = subprocess.run(["docker", "exec", DB, "sh", "-c",
                            'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom'],
                           stdout=fh, stderr=subprocess.PIPE, timeout=900)
    after = table_counts(DB)
    if p.returncode != 0 or os.path.getsize(path) == 0:
        log("[X] pg_dump failed (rc %d): %s" % (p.returncode, (p.stderr or b"")[-300:]))
        os.remove(path)
        return 1
    with open(path, "rb") as fh:
        rc, out, err = sh(["docker", "exec", "-i", DB, "pg_restore", "--list"], stdin=fh.read())
    if rc != 0 or not out.strip():
        log("[X] the dump does not read back (pg_restore --list rc %d) - deleted" % rc)
        os.remove(path)
        return 1
    with open(path + ".json", "w", encoding="utf-8") as fh:
        json.dump({"before": before or {}, "after": after or {}}, fh)
    log("   %s  %d bytes  (%d archive entries)"
        % (os.path.basename(path), os.path.getsize(path), len(out.splitlines())))
    files = [path, path + ".json"]

    # The uploaded files (attachments, avatars, imports) live in Garage's two volumes.
    meta, data = _volume("/var/lib/garage/meta"), _volume("/var/lib/garage/data")
    if meta and data:
        tarball = os.path.join(BACKUP_DIR, "garage.%s.tar.gz" % stamp)
        rc, out, err = sh(["docker", "run", "--rm", "--network", "none",
                           "-v", "%s:/m:ro" % meta, "-v", "%s:/d:ro" % data,
                           "-v", "%s:/out" % BACKUP_DIR, RESTORE_IMAGE,
                           "tar", "-czf", "/out/" + os.path.basename(tarball), "-C", "/", "m", "d"],
                          timeout=900)
        if rc == 0 and os.path.exists(tarball):
            log("   %s  %d bytes" % (os.path.basename(tarball), os.path.getsize(tarball)))
            files.append(tarball)
        else:
            log("   [!] Garage file backup failed: %s" % (err or out).strip()[-200:])
    else:
        log("   [!] Garage volumes not found - file backup skipped")

    m = _dbbackup()
    cl, bucket, prefix = m.spaces_client() if m else (None, "dbbackup agent not installed", None)
    rc_up = 0
    if cl is None:
        log("   [!] LOCAL ONLY: %s" % bucket)
    else:
        base = "%s/%s/crm" % (prefix, HOSTNAME)
        for f in files:
            try:
                cl.upload_file(f, bucket, "%s/%s" % (base, os.path.basename(f)))
                log("   uploaded  s3://%s/%s/%s" % (bucket, base, os.path.basename(f)))
            except Exception as e:
                log("   [X] upload failed: %s" % e)
                rc_up = 1
        try:
            objs = cl.list_objects_v2(Bucket=bucket, Prefix=base + "/").get("Contents", [])
            for kind in (".dump", ".tar.gz"):
                olds = sorted((o for o in objs if o["Key"].endswith(kind)),
                              key=lambda o: o["LastModified"])[:-KEEP_REMOTE]
                for o in olds:
                    for k in [o["Key"]] + ([o["Key"] + ".json"] if kind == ".dump" else []):
                        cl.delete_object(Bucket=bucket, Key=k)
        except Exception as e:
            log("   [warn] remote prune skipped: %s" % e)
    for kind in (".dump", ".tar.gz"):
        local = sorted(f for f in os.listdir(BACKUP_DIR) if f.endswith(kind))
        for f in local[:-KEEP_LOCAL]:
            for g in (f, f + ".json"):
                try:
                    os.remove(os.path.join(BACKUP_DIR, g))
                except OSError:
                    pass
    if rc_up and m:
        m.notify("CRM (warpdrive) backup: off-box upload FAILED on %s" % HOSTNAME)
    return rc_up


def cmd_verify_restore():
    dumps = sorted(f for f in os.listdir(BACKUP_DIR) if f.endswith(".dump")) \
        if os.path.isdir(BACKUP_DIR) else []
    if not dumps:
        log("[X] no dump to restore")
        return 1
    newest = os.path.join(BACKUP_DIR, dumps[-1])
    meta = {}
    if os.path.exists(newest + ".json"):
        meta = json.load(open(newest + ".json", encoding="utf-8"))
    name = "crm-restore-%d" % int(time.time())
    pw = secrets.token_hex(16)
    # NO NETWORK: a restored CRM holds customer data; this copy exists only to be counted.
    rc, out, err = sh(["docker", "run", "-d", "--rm", "--name", name, "--network", "none",
                       "-e", "POSTGRES_USER=warpdrive", "-e", "POSTGRES_DB=warpdrive",
                       "-e", "POSTGRES_PASSWORD=" + pw, RESTORE_IMAGE], timeout=300)
    if rc != 0:
        log("[X] could not start the throwaway restore database: %s" % (err or out)[-300:])
        return 1
    try:
        ready = False
        for _ in range(60):
            if sh(["docker", "exec", name, "pg_isready", "-U", "warpdrive", "-d", "warpdrive"])[0] == 0:
                ready = True
                break
            time.sleep(2)
        if not ready:
            log("[X] the throwaway database never became ready")
            return 1
        time.sleep(3)
        with open(newest, "rb") as fh:
            rc, out, err = sh(["docker", "exec", "-i", name, "pg_restore", "-U", "warpdrive",
                               "-d", "warpdrive", "--no-owner", "--no-privileges",
                               "--exit-on-error"], stdin=fh.read(), timeout=900)
        if rc != 0:
            log("[X] RESTORE FAILED from %s: %s" % (dumps[-1], (err or out).strip()[-400:]))
            return 1
        restored = table_counts(name)
        ok, why = counts_within(restored, meta.get("before") or {}, meta.get("after") or {})
        log("   %s restored from %s -> %s" % ("OK " if ok else "[X]", dumps[-1], why))
        return 0 if ok else 1
    finally:
        sh(["docker", "rm", "-f", name], timeout=60)


# ---------------------------------------------------------------------------------------------
# sync - Admin -> CRM's roster (colt-web) -> warpdrive's users; warpdrive's activity -> colt-web
# ---------------------------------------------------------------------------------------------
# warpdrive schema at the pinned release (src/db/schema/*.ts, read 18 Dec 2026): users(id, email
# citext, name, is_admin, permission_set_id, is_active, created_at, updated_at), permission_sets
# (name 'Admin' / 'Regular' from features/auth/seed.ts), sessions(user_id, created_at, expires_at,
# revoked_at), deals(owner_id, title, status open|won|lost, value, deleted_at, archived_at),
# activities(owner_id, assignee_id, done, deleted_at), change_logs(entity_type, entity_id, field,
# actor_id, created_at), persons / organizations(name, deleted_at). Timestamps are timestamptz.
# A disabled user is refused by warpdrive itself (features/auth/session.ts reads is_active), and
# their open sessions are revoked here, so a lock-out does not wait for a cookie to expire.
SQL_APPLY = r"""
\set ON_ERROR_STOP on
BEGIN;
CREATE TEMP TABLE r ON COMMIT DROP AS
  SELECT lower(x->>'email') AS email, coalesce((x->>'admin')::boolean, false) AS adm,
         coalesce((x->>'disabled')::boolean, false) AS dis
  FROM json_array_elements(:'roster'::json) AS x;
UPDATE users u SET is_admin = true, updated_at = now(),
       permission_set_id = coalesce((SELECT id FROM permission_sets WHERE name = 'Admin'
                                     AND is_default = false LIMIT 1), u.permission_set_id)
  FROM r WHERE lower(u.email::text) = r.email AND r.adm AND NOT r.dis AND NOT u.is_admin;
UPDATE users u SET is_admin = false, updated_at = now(),
       permission_set_id = coalesce((SELECT id FROM permission_sets WHERE name = 'Regular'
                                     AND is_default = true LIMIT 1), u.permission_set_id)
  FROM r WHERE lower(u.email::text) = r.email AND NOT r.adm AND u.is_admin;
UPDATE users u SET is_active = NOT r.dis, updated_at = now()
  FROM r WHERE lower(u.email::text) = r.email AND u.is_active = r.dis;
UPDATE sessions s SET revoked_at = now() FROM users u, r
  WHERE s.user_id = u.id AND lower(u.email::text) = r.email AND r.dis AND s.revoked_at IS NULL;
COMMIT;
"""

SQL_SNAPSHOT = r"""
SELECT json_build_object(
 'generated_ts', extract(epoch from now())::bigint,
 'users', coalesce((SELECT json_agg(x ORDER BY x.email) FROM (
   SELECT lower(u.email::text) AS email, u.name, u.is_admin, u.is_active,
     extract(epoch from u.created_at)::bigint AS created_ts,
     (SELECT extract(epoch from max(s.created_at))::bigint FROM sessions s
       WHERE s.user_id = u.id) AS last_signin_ts,
     (SELECT count(*) FROM sessions s WHERE s.user_id = u.id AND s.revoked_at IS NULL
       AND s.expires_at > now()) AS sessions,
     (SELECT count(*) FROM deals d WHERE d.owner_id = u.id AND d.status = 'open'
       AND d.deleted_at IS NULL AND d.archived_at IS NULL) AS open_deals,
     (SELECT count(*) FROM deals d WHERE d.owner_id = u.id AND d.status = 'won'
       AND d.deleted_at IS NULL) AS won_deals,
     (SELECT coalesce(sum(d.value), 0)::text FROM deals d WHERE d.owner_id = u.id
       AND d.status = 'open' AND d.deleted_at IS NULL AND d.archived_at IS NULL) AS open_value,
     (SELECT count(*) FROM activities a WHERE coalesce(a.assignee_id, a.owner_id) = u.id
       AND NOT a.done AND a.deleted_at IS NULL) AS open_activities,
     (SELECT count(*) FROM change_logs c WHERE c.actor_id = u.id
       AND c.created_at > now() - interval '7 days') AS changes_7d,
     (SELECT extract(epoch from max(c.created_at))::bigint FROM change_logs c
       WHERE c.actor_id = u.id) AS last_action_ts,
     (SELECT ea.status::text FROM email_accounts ea WHERE ea.user_id = u.id
       AND ea.kind = 'personal') AS mailbox,
     (SELECT extract(epoch from ea.last_sync_at)::bigint FROM email_accounts ea
       WHERE ea.user_id = u.id AND ea.kind = 'personal') AS mailbox_sync_ts
   FROM users u) x), '[]'::json),
 'activity', coalesce((SELECT json_agg(y) FROM (
   SELECT extract(epoch from c.created_at)::bigint AS ts, lower(u.email::text) AS email,
     c.entity_type, c.field,
     CASE WHEN c.entity_type = 'deal' THEN (SELECT d.title FROM deals d WHERE d.id = c.entity_id)
          WHEN c.entity_type = 'person' THEN (SELECT p.name FROM persons p WHERE p.id = c.entity_id)
          WHEN c.entity_type IN ('organization', 'org')
               THEN (SELECT o.name FROM organizations o WHERE o.id = c.entity_id)
     END AS subject
   FROM change_logs c LEFT JOIN users u ON u.id = c.actor_id
   ORDER BY c.created_at DESC LIMIT 60) y), '[]'::json),
 'totals', json_build_object(
   'deals_open', (SELECT count(*) FROM deals WHERE status = 'open' AND deleted_at IS NULL
                  AND archived_at IS NULL),
   'deals_won', (SELECT count(*) FROM deals WHERE status = 'won' AND deleted_at IS NULL),
   'deals_lost', (SELECT count(*) FROM deals WHERE status = 'lost' AND deleted_at IS NULL),
   'open_value', (SELECT coalesce(sum(value), 0)::text FROM deals WHERE status = 'open'
                  AND deleted_at IS NULL AND archived_at IS NULL),
   'persons', (SELECT count(*) FROM persons WHERE deleted_at IS NULL),
   'organizations', (SELECT count(*) FROM organizations WHERE deleted_at IS NULL),
   'mailboxes', (SELECT count(*) FROM email_accounts WHERE status::text = 'connected'),
   'team_mailboxes', (SELECT count(*) FROM email_accounts WHERE kind = 'team'
                      AND status::text = 'connected'),
   'threads', (SELECT count(*) FROM email_threads WHERE trashed_at IS NULL),
   'threads_on_deals', (SELECT count(*) FROM email_threads WHERE deal_id IS NOT NULL
                        AND trashed_at IS NULL)))
"""

COLT = "colt-web"
PY_READ_ROSTER = ("import json; from app import crmboard; "
                  "print(json.dumps(crmboard.load_roster()))")
PY_WRITE_SNAPSHOT = ("import sys; from app import crmboard; "
                     "print(crmboard.write_snapshot(sys.stdin.buffer.read()))")


def roster_from_colt():
    """[entries] from colt-web's ONE home, or None (UNKNOWN: nothing is applied on it)."""
    rc, out, err = sh(["docker", "exec", COLT, "python3", "-c", PY_READ_ROSTER], timeout=60)
    if rc != 0:
        log("   [!] could not read the CRM roster from %s: %s" % (COLT, (err or out).strip()[-200:]))
        return None
    try:
        rows = json.loads(out.strip().splitlines()[-1])
    except Exception as exc:
        log("   [!] the CRM roster from %s is not JSON (%s)" % (COLT, exc))
        return None
    return [{"email": r["email"], "admin": bool(r.get("admin")),
             "disabled": bool(r.get("disabled"))} for r in rows if r.get("email")]


def psql(sql, variables=None, timeout=120):
    args = ["docker", "exec", "-i", DB, "psql", "-U", "warpdrive", "-d", "warpdrive", "-At",
            "-v", "ON_ERROR_STOP=1"]
    for k, v in (variables or {}).items():
        args += ["-v", "%s=%s" % (k, v)]
    return sh(args + ["-f", "-"], timeout=timeout, stdin=sql.encode("utf-8"))


def cmd_sync():
    """Apply the roster's admin flags and lock-outs to warpdrive, then hand colt-web a snapshot.
    The halves fail independently and say so; an empty or unreadable roster is never applied."""
    if not running(DB):
        log("   sync: %s is not running - nothing to read" % DB)
        return 1
    rc_all = 0
    roster = roster_from_colt()
    if roster is None:
        rc_all = 1
    elif not roster:
        log("   sync: the CRM roster is EMPTY - refusing to apply it (it would demote every admin)")
        rc_all = 1
    else:
        rc, out, err = psql(SQL_APPLY, {"roster": json.dumps(roster)})
        if rc != 0:
            log("[X] sync: applying the CRM roster failed: %s" % (err or out).strip()[-300:])
            rc_all = 1
        else:
            log("   sync: roster applied (%d people, %d admin, %d locked out)"
                % (len(roster), sum(r["admin"] for r in roster),
                   sum(r["disabled"] for r in roster)))
    rc, out, err = psql(SQL_SNAPSHOT)
    if rc != 0 or not out.strip():
        log("[X] sync: the snapshot query failed: %s" % (err or out).strip()[-300:])
        return 1
    rc, wout, werr = sh(["docker", "exec", "-i", COLT, "python3", "-c", PY_WRITE_SNAPSHOT],
                        timeout=60, stdin=out.strip().encode("utf-8"))
    if rc != 0:
        log("[X] sync: %s refused the snapshot: %s" % (COLT, (werr or wout).strip()[-300:]))
        return 1
    log("   sync: snapshot delivered to %s (%s CRM user(s))" % (COLT, wout.strip()[-12:]))
    return rc_all


def main(argv):
    cmd = argv[0] if argv else "health"
    fn = {"install": cmd_install, "route": cmd_route, "backup": cmd_backup,
          "verify-restore": cmd_verify_restore, "health": cmd_health,
          "sync": cmd_sync}.get(cmd)
    if not fn:
        print(__doc__)
        return 2
    return fn()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
