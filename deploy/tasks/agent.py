#!/usr/bin/env python3
"""tasks agent - runs ON THE DROPLET. Installs Kaneo, backs its database up, PROVES the restore.

    python3 /opt/tasks/agent.py install    converge /opt/tasks/.env, start the stack, health
    python3 /opt/tasks/agent.py route      write the Caddy fragment through caddyguard
    python3 /opt/tasks/agent.py backup     pg_dump (custom format), read it back, upload off-box
    python3 /opt/tasks/agent.py verify-restore   restore the newest dump into a THROWAWAY
                                                 Postgres with no network, compare row counts
    python3 /opt/tasks/agent.py health     is it up, and can the shared proxy reach it
    python3 /opt/tasks/agent.py sync       roster (colt-web) -> Kaneo admin roles / lock-outs /
                                           workspace membership; Kaneo users + activity -> colt-web

A BUILDING BLOCK. tasks.py ships this file and calls it; ship.py calls tasks.py. Nobody runs it by
hand (CLAUDE.md principle 7). The nightly timer runs `backup` then `verify-restore`.

SECRETS. /opt/tasks/.env is generated HERE, chmod 600, and a value that exists is NEVER replaced:
Postgres keeps the password it was initialised with, and a new AUTH_SECRET would sign everybody
out. Nothing in this file prints a secret value.

SIGN-IN IS herkos.net's (17 Dec 2026, the operator: "exactly like herkos.net ... a code to their
email"). Kaneo's own login form, password sign-up and guests are off; it signs in only through the
OIDC provider colt-web serves at /api/gate/oidc (webapp/backend/app/taskgate.py), and Caddy puts
colt-web's gate in front of every request. The client secret is DERIVED inside colt-web and read
from the running container here, so it has exactly one home.

ONE HOME FOR OFF-BOX CREDENTIALS AND ALERTS. Spaces keys and the Telegram path are dbbackup's
(/opt/dbbackup/agent.py, installed by every ship). This agent imports them instead of keeping a
second copy of either; if dbbackup is absent it says "off-box NOT configured", never "OK".
"""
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
import time

ROOT = os.environ.get("TASKS_ROOT", "/opt/tasks")
ENV = os.path.join(ROOT, ".env")
COMPOSE = os.path.join(ROOT, "compose.yml")
FRAGMENT = os.path.join(ROOT, "tasks.caddy")
PROJECT = "tasks"
APP, DB = "tasks-kaneo", "tasks-postgres"
FRAGMENT_NAME = "tasks:kaneo"
PUBLIC_URL = os.environ.get("TASKS_URL", "https://tasks.herkos.net")
BACKUP_DIR = os.environ.get("TASKS_BACKUP_DIR", "/var/backups/tasks-db")
KEEP_LOCAL, KEEP_REMOTE = 14, 60
RESTORE_IMAGE = "postgres:16.16-alpine3.25"               # same major as compose.yml - asserted by test
MIN_FREE_MB = 700                                  # refuse a FIRST start below this
HOSTNAME = socket.gethostname()

# Generated once, never rewritten. NOTIFICATION_SECRET_ENCRYPTION_KEY is needed later to decrypt
# personal notification tokens, so it is created now rather than on the day somebody needs it.
GENERATED = ("POSTGRES_PASSWORD", "AUTH_SECRET", "NOTIFICATION_SECRET_ENCRYPTION_KEY")

# Converged on every run. The ONLY way in is herkos.net's sign-in: no guests, no local password
# registration, no login form, and Kaneo redirects straight to the provider (auto-login), which
# answers at once because the gate already verified the person. The token and userinfo calls go
# through the public name and the /api/gate/* route, which is not behind the gate - no private
# address for Kaneo to refuse, and the same path a browser uses.
FIXED = {
    "KANEO_CLIENT_URL": PUBLIC_URL,
    "POSTGRES_DB": "kaneo",
    "POSTGRES_USER": "kaneo",
    "DISABLE_GUEST_ACCESS": "true",
    "DISABLE_PASSWORD_REGISTRATION": "true",
    "DISABLE_LOGIN_FORM": "true",
    "CUSTOM_OAUTH_CLIENT_ID": "kaneo",
    "CUSTOM_OAUTH_AUTHORIZATION_URL": PUBLIC_URL + "/api/gate/oidc/authorize",
    "CUSTOM_OAUTH_TOKEN_URL": PUBLIC_URL + "/api/gate/oidc/token",
    "CUSTOM_OAUTH_USER_INFO_URL": PUBLIC_URL + "/api/gate/oidc/userinfo",
    "CUSTOM_OAUTH_SCOPES": "profile,email",
    "CUSTOM_AUTH_PKCE": "true",
    "CUSTOM_OAUTH_NAME": "herkos.net",
    "CUSTOM_OAUTH_AUTO_LOGIN": "true",
}
# Retired when sign-in moved from Google to herkos.net's own code (17 Dec 2026). Removed if present.
DROPPED = ("GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET")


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


def converge(current, client_secret=None, proxy_cidr=None):
    """(new_env, changed_keys). Pure, so the test can drive it.

    The rules: generated secrets are created only when missing and never replaced; FIXED keys are
    forced; the OIDC client secret is whatever colt-web derives (kept when colt-web could not be
    asked, so a failed read never signs the team out); retired keys are removed."""
    env = dict(current)
    for k in GENERATED:
        if not env.get(k):
            env[k] = secrets.token_hex(32)
    for k, v in FIXED.items():
        env[k] = v
    for k in DROPPED:
        env.pop(k, None)
    if client_secret:
        env["CUSTOM_OAUTH_CLIENT_SECRET"] = client_secret
    if proxy_cidr:
        env["TRUSTED_PROXIES"] = proxy_cidr
    changed = sorted(k for k in set(env) | set(current) if env.get(k) != current.get(k))
    return env, changed


def write_env(env, path=None):
    path = path or ENV
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# managed by tasks.py / deploy/tasks/agent.py - values generated on this box\n")
        for k in sorted(env):
            fh.write("%s=%s\n" % (k, env[k]))
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------------------------
# files on a card. Until 2 Jan 2027 Kaneo answered 503 to every upload: no file store was configured.
# The CRM already runs one (Garage, S3-compatible) behind s3.crm.herkos.net, so the board gets its OWN bucket and its OWN key
# there. Neither key opens the other bucket, and the nightly backup of the CRM holds the files of both.
# ---------------------------------------------------------------------------------------------
STORE, BUCKET = "crm-garage", "kaneo"
S3_URL = os.environ.get("TASKS_S3_URL", "https://s3.crm.herkos.net")       # the browser uploads to it, Kaneo signs for it
AWS_IMAGE = "amazon/aws-cli:2.39.3"                                        # the one deploy/crm/compose.yml uses
MAX_FILE = 50 * 1024 * 1024
CORS = {"CORSRules": [{"AllowedOrigins": [PUBLIC_URL], "AllowedMethods": ["GET", "HEAD", "PUT"], "AllowedHeaders": ["*"], "ExposeHeaders": ["ETag"], "MaxAgeSeconds": 3600}]}


def read_key(text):
    """PURE. What `garage key create` prints -> (id, secret), or ('', '')."""
    i, s = re.search(r"\b(GK[0-9a-f]{20,64})\b", text or ""), re.search(r"(?im)^\s*secret key:\s*([0-9a-f]{64})\s*$", text or "")
    return (i.group(1), s.group(1)) if i and s else ("", "")


def aws(env, *args, endpoint=None, network=None, data=None):
    """One call of the S3 client. The key travels in the environment of docker, never in its arguments."""
    e = dict(os.environ, AWS_ACCESS_KEY_ID=env["S3_ACCESS_KEY_ID"], AWS_SECRET_ACCESS_KEY=env["S3_SECRET_ACCESS_KEY"], AWS_DEFAULT_REGION=env["S3_REGION"])
    cmd = ["docker", "run", "--rm", "-i", "--network", network or "container:" + STORE, "-e", "AWS_ACCESS_KEY_ID", "-e", "AWS_SECRET_ACCESS_KEY", "-e", "AWS_DEFAULT_REGION",
           AWS_IMAGE, "--endpoint-url", endpoint or "http://127.0.0.1:3900"] + list(args)
    return sh(cmd, timeout=90, env=e, stdin=data)


def storage(env):
    """-> (env with the file store, words). Nothing here stops the board: without a store it works as before, without files."""
    g = ["docker", "exec", STORE, "/garage"]
    if not running(STORE):
        return env, "OFF, the file store of the CRM (%s) is not running" % STORE
    env = dict(env)
    if sh(g + ["bucket", "info", BUCKET])[0] != 0:
        rc, out, err = sh(g + ["bucket", "create", BUCKET])
        if rc != 0:
            return env, "OFF, the bucket was not made: %s" % (err or out).strip()[-160:]
    kid = env.get("S3_ACCESS_KEY_ID", "")
    if not (kid and env.get("S3_SECRET_ACCESS_KEY") and sh(g + ["key", "info", kid])[0] == 0):
        rc, out, err = sh(g + ["key", "create", "kaneo"])
        kid, sec = read_key(out)
        if rc != 0 or not kid:
            return env, "OFF, the key was not made (rc %d)" % rc               # never the output: it holds the secret
        env.update(S3_ACCESS_KEY_ID=kid, S3_SECRET_ACCESS_KEY=sec)
    rc, out, err = sh(g + ["bucket", "allow", "--read", "--write", "--owner", BUCKET, "--key", kid])
    if rc != 0:
        return env, "OFF, the key may not use the bucket: %s" % (err or out).strip()[-160:]
    env.update(S3_ENDPOINT=S3_URL, S3_BUCKET=BUCKET, S3_REGION="garage", S3_FORCE_PATH_STYLE="true", S3_MAX_IMAGE_UPLOAD_BYTES=str(MAX_FILE))
    rc, out, err = aws(env, "s3api", "put-bucket-cors", "--bucket", BUCKET, "--cors-configuration", json.dumps(CORS))
    return env, "ON, bucket %s, up to %d MB each" % (BUCKET, MAX_FILE // 2 ** 20) if rc == 0 else "PART, the browser rule (CORS) was not set: %s" % (err or out).strip()[-160:]


def prove_storage(env, opener=None):
    """The way of a real upload: may the browser ask (preflight), does a file arrive through the public address, does it come back the same."""
    if not env.get("S3_ENDPOINT"):
        return False, "no file store"
    import urllib.request
    name, body = "proof/%d.txt" % int(time.time()), b"herkos file proof"
    req = urllib.request.Request("%s/%s/%s" % (S3_URL, BUCKET, name), method="OPTIONS", headers={"Origin": PUBLIC_URL, "Access-Control-Request-Method": "PUT", "Access-Control-Request-Headers": "content-type"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=20) as r:
            allowed = r.headers.get("Access-Control-Allow-Origin") in (PUBLIC_URL, "*")
    except Exception as e:
        return False, "the browser may not ask: %s" % str(e)[:120]
    if not allowed:
        return False, "the file store does not name %s as allowed" % PUBLIC_URL
    rc, out, err = aws(env, "s3", "cp", "-", "s3://%s/%s" % (BUCKET, name), endpoint=S3_URL, network="bridge", data=body)
    back = aws(env, "s3", "cp", "s3://%s/%s" % (BUCKET, name), "-", endpoint=S3_URL, network="bridge") if rc == 0 else (1, "", err or out)
    aws(env, "s3", "rm", "s3://%s/%s" % (BUCKET, name), endpoint=S3_URL, network="bridge")
    return (back[0] == 0 and back[1].encode() == body), "a file went up, came back the same and was taken away" if back[0] == 0 and back[1].encode() == body else "a file did not come back: %s" % back[2].strip()[-160:]


def sso_configured(env):
    return bool(env.get("CUSTOM_OAUTH_CLIENT_SECRET"))


def colt_client_secret():
    """The OIDC client secret colt-web derives from its own SESSION_SECRET. '' when colt-web cannot
    answer (not running, or an image without taskgate). Never printed."""
    rc, out, _ = sh(["docker", "exec", "colt-web", "python3", "-c",
                     "from app import taskgate; print(taskgate.client_secret())"], timeout=60)
    v = out.strip().splitlines()[-1].strip() if rc == 0 and out.strip() else ""
    return v if len(v) == 64 and all(c in "0123456789abcdef" for c in v) else ""


def gate_answers(c):
    """Does colt-web's gate answer for tasks.herkos.net, as seen from the shared proxy? An anonymous
    check must be REFUSED (302 to the sign-in page). A 404 means colt-web runs an image without the
    gate, and publishing the board then would publish it UNGATED."""
    rc, out, err = sh(["docker", "exec", c, "wget", "-S", "-O", "/dev/null", "-T", "8",
                       "--header=Host: tasks.herkos.net",
                       "http://colt-web:8000/api/gate/check"], timeout=30)
    txt = out + err
    return " 302 " in txt or "302 Found" in txt

# ---------------------------------------------------------------------------------------------
# the shared proxy
# ---------------------------------------------------------------------------------------------
def caddy_container():
    rc, out, _ = sh(["docker", "ps", "--format", "{{.Names}}"])
    names = [n for n in out.split() if "caddy" in n.lower() and "staging" not in n.lower()]
    return names[0] if names else ""


def caddy_ip(c):
    """The proxy's address on videodead_appnet, as a /32: the ONE hop Kaneo may believe
    X-Forwarded-For from. Not the whole subnet - every container on appnet could then spoof it."""
    if not c:
        return ""
    rc, out, _ = sh(["docker", "inspect", "-f",
                     '{{with index .NetworkSettings.Networks "videodead_appnet"}}{{.IPAddress}}{{end}}',
                     c])
    ip = out.strip()
    return (ip + "/32") if rc == 0 and ip else ""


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


def pull_images():
    """Pull every image the compose file names ANONYMOUSLY.

    2026-12-17: the first install died on `denied` for ghcr.io/usekaneo/kaneo:2.49.0, a PUBLIC
    package (an anonymous token is granted and the tag exists, measured the same day). docker sends
    whatever ~/.docker/config.json holds for ghcr.io, and the droplet holds a login for our own
    private colt-web images; a stale credential is refused where none would be served (CLAUDE.md,
    "A STALE CREDENTIAL IS WORSE THAN NONE"). `docker logout ghcr.io` would fix this pull and break
    the colt-web deploy that relies on that login, so each pull gets its OWN empty DOCKER_CONFIG.
    `docker pull` is the core CLI, so an empty config dir cannot hide a compose plugin from it.
    """
    rc, out, err = compose("config", "--images", timeout=60)
    # critfix/* images are built ON this box and exist in no registry: never pulled.
    named = {ln.strip() for ln in out.splitlines() if ln.strip()}
    images = sorted(i for i in named if not i.startswith("critfix/"))
    # `named`, not `images`: once critfix had patched BOTH services there was nothing left to pull, and
    # the install failed on it twice (22 Dec 2026, 09:36 and 23:49), taking the backup down with it.
    if rc != 0 or not named:
        log("[X] could not read the image list from compose.yml: %s" % (err or out).strip()[-300:])
        return 1
    import tempfile
    with tempfile.TemporaryDirectory(prefix="tasks-anon-docker-") as cfg:
        with open(os.path.join(cfg, "config.json"), "w", encoding="utf-8") as fh:
            fh.write("{}")
        env = dict(os.environ, DOCKER_CONFIG=cfg)
        for image in images:
            rc, out, err = sh(["docker", "pull", "--quiet", image], timeout=900, env=env)
            if rc != 0:
                log("[X] anonymous pull of %s failed: %s" % (image, (err or out).strip()[-300:]))
                return 1
            log("   pulled %s (anonymous)" % image)
    return 0


def image_changing():
    """True when the running Kaneo container's image is not the one compose would start now."""
    rc, out, _ = compose("config", "--images", timeout=60)
    want = {ln.strip() for ln in out.splitlines() if "kaneo" in ln}
    rc2, have, _ = sh(["docker", "inspect", "-f", "{{.Config.Image}}", APP])
    return rc == 0 and rc2 == 0 and bool(want) and have.strip() not in want


def cmd_install():
    os.makedirs(ROOT, exist_ok=True)
    os.chmod(ROOT, 0o700)
    first = not running(APP)
    free = mem_available_mb()
    log("   memory available: %s MB (Kaneo limit 768 MB, Postgres 512 MB)" % free)
    if first and 0 <= free < MIN_FREE_MB:
        log("[X] refusing a FIRST start with %d MB available (< %d). Starting it would squeeze "
            "every site on the shared droplet." % (free, MIN_FREE_MB))
        return 1

    current = read_env()
    secret = colt_client_secret()
    if not secret:
        log("   [!] colt-web did not return the OIDC client secret - kept the previous one")
    env, changed = converge(current, secret, caddy_ip(caddy_container()))
    env, files = storage(env)
    changed = sorted(k for k in set(env) | set(current) if env.get(k) != current.get(k))
    log("   files on a card: %s" % files)
    if changed or not os.path.exists(ENV):
        write_env(env)
        # Names only, never values.
        log("   .env converged, keys changed: %s" % (", ".join(changed) or "(new file)"))
    else:
        log("   .env unchanged")
    log("   sign-in: %s" % ("herkos.net code via colt-web" if sso_configured(env)
                             else "NOT configured (no client secret from colt-web)"))

    if pull_images() != 0:
        return 1
    # AN IMAGE CHANGE IS A SCHEMA CHANGE. Kaneo migrates its database forward when a new release
    # starts and never back, so the way back from a bad upgrade is a dump taken BEFORE it. When the
    # running image differs from the one compose is about to start, the backup runs first and a
    # failed backup stops the upgrade (22 Dec 2026, 2.49.0 -> 2.53.0 for CRITICAL nginx/cross-spawn).
    if not first and image_changing():
        log("   Kaneo image changes on this install - backing up the database first")
        if cmd_backup() != 0:
            log("[X] pre-upgrade backup failed - the upgrade is NOT applied")
            return 1
    # --pull never: the images were just pulled anonymously; compose must not retry them with
    # the stale credential and fail the same way.
    args = ["up", "-d", "--pull", "never"]
    # A container's environment is baked at creation: a restart keeps the OLD values.
    if changed and not first:
        args.append("--force-recreate")
    rc, out, err = compose(*args, timeout=900)
    if rc != 0:
        log("[X] docker compose up failed: %s" % (err or out).strip()[-600:])
        return 1
    log("   compose up -d%s: ok" % (" --force-recreate" if "--force-recreate" in args else ""))
    rc = cmd_health(wait=240)
    good, words = prove_storage(env)
    log("   files on a card, proof: %s, %s" % ("OK" if good else "[!] NOT PROVEN", words))      # a fault here never takes the board down
    return rc


def cmd_health(wait=0):
    deadline = time.time() + wait
    st = health_status(APP)
    while st != "healthy" and time.time() < deadline:
        time.sleep(5)
        st = health_status(APP)
    log("   %s health: %s   %s health: %s" % (APP, st, DB, health_status(DB)))
    if st != "healthy":
        rc, out, err = sh(["docker", "logs", "--tail", "40", APP])
        log("   last log lines of %s:" % APP)
        for ln in (out + err).strip().splitlines()[-20:]:
            log("     " + ln[:200])
        return 1
    c = caddy_container()
    if not c:
        log("[X] no shared caddy container found")
        return 1
    rc, out, _ = sh(["docker", "exec", c, "wget", "-qO-", "-T", "8",
                     "http://%s:5173/api/health" % APP], timeout=30)
    if rc != 0:
        log("[X] the shared proxy (%s) cannot reach %s:5173 - is %s on videodead_appnet?"
            % (c, APP, APP))
        return 1
    log("   proxy %s -> %s:5173/api/health: reachable" % (c, APP))
    return 0


def cmd_route():
    """Write the Caddy fragment through the guard. FAIL CLOSED: only when Kaneo is configured for
    herkos.net sign-in AND colt-web's gate answers. Without the gate the board would be public, and
    Kaneo lets the first account to reach it complete instance setup."""
    env = read_env()
    if not sso_configured(env):
        log("[X] route NOT written: Kaneo has no OIDC client secret from colt-web")
        return 1
    c = caddy_container()
    if not c or not gate_answers(c):
        log("[X] route NOT written: colt-web's gate does not refuse an anonymous request for "
            "tasks.herkos.net (an image without taskgate?) - the board would be public")
        return 1
    if not os.path.exists(FRAGMENT):
        log("[X] %s missing" % FRAGMENT)
        return 1
    rc, out, err = sh(["python3", "/opt/caddyguard/agent.py", "write", FRAGMENT_NAME, FRAGMENT],
                      timeout=180)
    for ln in (out + err).strip().splitlines()[-6:]:
        log("   caddyguard: " + ln[:200])
    if rc != 0:
        log("[X] caddyguard refused or rolled back the tasks fragment (rc %d)" % rc)
        return 1
    log("   route: %s -> %s:5173 (fragment %s)" % (PUBLIC_URL, APP, FRAGMENT_NAME))
    tls_report(c)
    return 0


def tls_report(c):
    """WHY THE BROWSER SAYS ERR_SSL_PROTOCOL_ERROR, measured on the proxy (17 Dec 2026).

    A browser shows that error for a name Caddy holds NO certificate for, and there are two
    unrelated reasons with opposite repairs: the vhost is not in the RUNNING config (the route was
    never published), or it is and the ACME order failed - typically because the A record did not
    exist yet when the route first appeared, after which Caddy retries on its own back-off. Each
    hop is printed separately (CONFIG HAS THREE HOPS). Read-only; never fails the route."""
    host = PUBLIC_URL.split("//", 1)[1]
    try:
        _, cfg, _ = sh(["docker", "exec", c, "wget", "-qO-", "http://127.0.0.1:2019/config/"],
                       timeout=30)
        _, cert, _ = sh(["docker", "exec", c, "sh", "-c",
                         "ls -d /data/caddy/certificates/*/%s 2>/dev/null" % host], timeout=30)
        _, lo, le = sh(["docker", "logs", "--since", "6h", c], timeout=60)
        acme = [ln for ln in (lo + le).splitlines() if host in ln][-4:]
    except Exception as exc:                       # a diagnostic must not break the route
        log("   tls: could not be measured (%s)" % exc)
        return
    log("   tls: %s in the running proxy config: %s" % (host, "yes" if host in cfg else "NO"))
    log("   tls: certificate on disk: %s" % ("yes" if cert.strip() else
        "NO - Caddy has not obtained one yet; browsers get ERR_SSL_PROTOCOL_ERROR until it does"))
    for ln in acme:
        log("      caddy: " + ln[:240])


# ---------------------------------------------------------------------------------------------
# backup + restore proof
# ---------------------------------------------------------------------------------------------
def _dbbackup():
    """dbbackup's module, for its Spaces client and its Telegram alert. None if not installed."""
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


def table_counts(container, user="kaneo", db="kaneo"):
    """{table: rows} or None. One query, so the whole dict describes one moment."""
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
    """(ok, why). The dump is taken from a LIVE database, so one reading cannot be compared for
    equality; each restored table must hold a count between what it held before and after."""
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


def cmd_backup():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    os.chmod(BACKUP_DIR, 0o700)
    if not running(DB):
        log("[X] %s is not running - nothing was backed up" % DB)
        m = _dbbackup()
        if m:
            m.notify("Tasks backup did NOT run: its database %s is down on %s" % (DB, HOSTNAME))
        return 1
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = os.path.join(BACKUP_DIR, "kaneo.%s.dump" % stamp)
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
    sha = hashlib.sha256(open(path, "rb").read()).hexdigest()
    log("   %s  %d bytes  sha256 %s  (%d archive entries)"
        % (os.path.basename(path), os.path.getsize(path), sha[:12], len(out.splitlines())))

    m = _dbbackup()
    cl, bucket, prefix = m.spaces_client() if m else (None, "dbbackup agent not installed", None)
    rc_up = 0
    if cl is None:
        log("   [!] LOCAL ONLY: %s" % bucket)
    else:
        base = "%s/%s/tasks" % (prefix, HOSTNAME)
        for f in (path, path + ".json"):
            try:
                cl.upload_file(f, bucket, "%s/%s" % (base, os.path.basename(f)))
                log("   uploaded  s3://%s/%s/%s" % (bucket, base, os.path.basename(f)))
            except Exception as e:
                log("   [X] upload failed: %s" % e)
                rc_up = 1
        try:
            objs = cl.list_objects_v2(Bucket=bucket, Prefix=base + "/").get("Contents", [])
            dumps = sorted((o for o in objs if o["Key"].endswith(".dump")),
                           key=lambda o: o["LastModified"])
            for o in dumps[:-KEEP_REMOTE]:
                for k in (o["Key"], o["Key"] + ".json"):
                    cl.delete_object(Bucket=bucket, Key=k)
        except Exception as e:
            log("   [warn] remote prune skipped: %s" % e)
    local = sorted(f for f in os.listdir(BACKUP_DIR) if f.endswith(".dump"))
    for f in local[:-KEEP_LOCAL]:
        for g in (f, f + ".json"):
            try:
                os.remove(os.path.join(BACKUP_DIR, g))
            except OSError:
                pass
    if rc_up and m:
        m.notify("tasks (Kaneo) DB backup: off-box upload FAILED on %s" % HOSTNAME)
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
    name = "tasks-restore-%d" % int(time.time())
    pw = secrets.token_hex(16)
    # NO NETWORK: a restored database can hold integration credentials, and this copy exists only
    # to be counted. Never the live volume, never the live container.
    rc, out, err = sh(["docker", "run", "-d", "--rm", "--name", name, "--network", "none",
                       "-e", "POSTGRES_USER=kaneo", "-e", "POSTGRES_DB=kaneo",
                       "-e", "POSTGRES_PASSWORD=" + pw, RESTORE_IMAGE], timeout=300)
    if rc != 0:
        log("[X] could not start the throwaway restore database: %s" % (err or out)[-300:])
        return 1
    try:
        ready = False
        for _ in range(60):
            if sh(["docker", "exec", name, "pg_isready", "-U", "kaneo", "-d", "kaneo"])[0] == 0:
                ready = True
                break
            time.sleep(2)
        if not ready:
            log("[X] the throwaway database never became ready")
            return 1
        time.sleep(3)          # the entrypoint restarts postgres once after init
        with open(newest, "rb") as fh:
            rc, out, err = sh(["docker", "exec", "-i", name, "pg_restore", "-U", "kaneo",
                               "-d", "kaneo", "--no-owner", "--no-privileges", "--exit-on-error"],
                              stdin=fh.read(), timeout=900)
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
# sync - the roster colt-web holds -> Kaneo's roles; Kaneo's activity -> colt-web's Admin tab
# ---------------------------------------------------------------------------------------------
# Kaneo v2.49.0 schema (apps/api/src/database/schema.ts, read 17 Dec 2026): "user"(id, email,
# name, role = comma-separated with built-in "admin", is_anonymous, created_at), session(user_id,
# expires_at, updated_at), workspace(id, created_at, archived_at), workspace_member(id,
# workspace_id, user_id, role, joined_at), project(id, name, archived_at), task(id, project_id,
# assignee_id, title, number, status, created_at), activity(task_id, user_id, type, content,
# created_at). Timestamps are `timestamp without time zone` holding UTC, so every comparison is
# against (now() AT TIME ZONE 'utc') and epoch extraction is already UTC.
SQL_APPLY = r"""
\set ON_ERROR_STOP on
BEGIN;
CREATE TEMP TABLE r ON COMMIT DROP AS
  SELECT lower(x->>'email') AS email, coalesce((x->>'admin')::boolean, false) AS adm,
         coalesce((x->>'disabled')::boolean, false) AS dis
  FROM json_array_elements(:'roster'::json) AS x;
UPDATE "user" u SET role = CASE WHEN coalesce(u.role, '') = '' THEN 'admin'
                                ELSE u.role || ',admin' END
  FROM r WHERE lower(u.email) = r.email AND r.adm AND NOT r.dis
   AND NOT ('admin' = ANY(string_to_array(coalesce(u.role, ''), ',')));
UPDATE "user" u SET role = nullif(array_to_string(
         array_remove(string_to_array(coalesce(u.role, ''), ','), 'admin'), ','), '')
  FROM r WHERE lower(u.email) = r.email AND (NOT r.adm OR r.dis)
   AND 'admin' = ANY(string_to_array(coalesce(u.role, ''), ','));
DELETE FROM session s USING "user" u, r
  WHERE s.user_id = u.id AND lower(u.email) = r.email AND r.dis;
INSERT INTO workspace_member (id, workspace_id, user_id, role, joined_at)
  SELECT substr(md5(random()::text || clock_timestamp()::text || u.id), 1, 24), w.id, u.id,
         CASE WHEN r.adm THEN 'admin' ELSE 'member' END, (now() AT TIME ZONE 'utc')
  FROM r JOIN "user" u ON lower(u.email) = r.email
  CROSS JOIN (SELECT id FROM workspace WHERE archived_at IS NULL
              ORDER BY created_at LIMIT 1) w
  WHERE NOT r.dis AND NOT EXISTS (SELECT 1 FROM workspace_member m
                                  WHERE m.workspace_id = w.id AND m.user_id = u.id);
COMMIT;
"""

SQL_SNAPSHOT = r"""
SELECT json_build_object(
 'generated_ts', extract(epoch from now())::bigint,
 'users', coalesce((SELECT json_agg(x ORDER BY x.email) FROM (
   SELECT lower(u.email) AS email, u.name, u.role,
     extract(epoch from u.created_at)::bigint AS created_ts,
     (SELECT extract(epoch from max(s.updated_at))::bigint FROM session s
       WHERE s.user_id = u.id) AS last_seen_ts,
     (SELECT count(*) FROM session s WHERE s.user_id = u.id
       AND s.expires_at > (now() AT TIME ZONE 'utc')) AS sessions,
     (SELECT count(*) FROM task t WHERE t.assignee_id = u.id AND t.status <> 'done') AS open_tasks,
     (SELECT count(*) FROM task t WHERE t.assignee_id = u.id AND t.status = 'done') AS done_tasks,
     (SELECT count(*) FROM activity a WHERE a.user_id = u.id
       AND a.created_at > (now() AT TIME ZONE 'utc') - interval '7 days') AS actions_7d,
     (SELECT extract(epoch from max(a.created_at))::bigint FROM activity a
       WHERE a.user_id = u.id) AS last_action_ts
   FROM "user" u WHERE NOT coalesce(u.is_anonymous, false)) x), '[]'::json),
 'activity', coalesce((SELECT json_agg(y) FROM (
   SELECT extract(epoch from a.created_at)::bigint AS ts, lower(u.email) AS email, a.type,
     left(coalesce(a.content, ''), 160) AS content, t.title AS task, t.number, p.name AS project
   FROM activity a LEFT JOIN "user" u ON u.id = a.user_id JOIN task t ON t.id = a.task_id
   LEFT JOIN project p ON p.id = t.project_id
   ORDER BY a.created_at DESC LIMIT 60) y), '[]'::json),
 'totals', json_build_object(
   'workspaces', (SELECT count(*) FROM workspace WHERE archived_at IS NULL),
   'projects', (SELECT count(*) FROM project WHERE archived_at IS NULL),
   'tasks_by_status', (SELECT coalesce(json_object_agg(status, n), '{}'::json)
                       FROM (SELECT status, count(*) AS n FROM task GROUP BY status) z)))
"""

COLT = "colt-web"
PY_READ_ROSTER = ("import json; from app import taskboard; "
                  "print(json.dumps(taskboard.load_roster()))")
PY_WRITE_SNAPSHOT = ("import sys; from app import taskboard; "
                     "print(taskboard.write_snapshot(sys.stdin.buffer.read()))")


def roster_from_colt():
    """[entries] from colt-web's ONE home, or None. None is UNKNOWN: nothing is applied on it,
    because 'nobody is an admin' is a decision, never a default (class 1)."""
    rc, out, err = sh(["docker", "exec", COLT, "python3", "-c", PY_READ_ROSTER], timeout=60)
    if rc != 0:
        log("   [!] could not read the roster from %s: %s" % (COLT, (err or out).strip()[-200:]))
        return None
    try:
        rows = json.loads(out.strip().splitlines()[-1])
    except Exception as exc:
        log("   [!] the roster from %s is not JSON (%s)" % (COLT, exc))
        return None
    return [{"email": r["email"], "admin": bool(r.get("admin")),
             "disabled": bool(r.get("disabled"))} for r in rows if r.get("email")]


def psql(sql, variables=None, timeout=120):
    args = ["docker", "exec", "-i", DB, "psql", "-U", "kaneo", "-d", "kaneo", "-At",
            "-v", "ON_ERROR_STOP=1"]
    for k, v in (variables or {}).items():
        args += ["-v", "%s=%s" % (k, v)]
    return sh(args + ["-f", "-"], timeout=timeout, stdin=sql.encode("utf-8"))


def cmd_sync():
    """Apply the roster's admin flags / lock-outs to Kaneo, then hand colt-web a snapshot.

    The two halves fail independently and say so: a roster colt-web cannot produce skips the
    APPLY (never applies an empty one) and still refreshes the picture; a snapshot that cannot be
    taken leaves the previous one, which the page then reports as stale by its own clock."""
    if not running(DB):
        log("   sync: %s is not running - nothing to read" % DB)
        return 1
    rc_all = 0
    roster = roster_from_colt()
    if roster is None:
        rc_all = 1
    elif not roster:
        log("   sync: the roster is EMPTY - refusing to apply it (it would demote every admin)")
        rc_all = 1
    else:
        rc, out, err = psql(SQL_APPLY, {"roster": json.dumps(roster)})
        if rc != 0:
            log("[X] sync: applying the roster failed: %s" % (err or out).strip()[-300:])
            rc_all = 1
        else:
            log("   sync: roster applied (%d people, %d admin, %d disabled)"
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
    log("   sync: snapshot delivered to %s (%s Kaneo user(s))" % (COLT, wout.strip()[-12:]))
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
