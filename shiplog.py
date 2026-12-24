"""shiplog.py - every `python ship.py` keeps its whole console output, and sends it.

A BUILDING BLOCK. ship.py's __main__ guard calls tee(); nobody runs this file (principle 7).

WHAT THE OPERATOR GETS, on every run, whatever the outcome:
  release-logs/2026-12-20_100832_cb18ad8_OK.log   the full console, exactly as it scrolled past
  release-logs/latest.log                         the same bytes, a path that never changes
  the same file as an attachment to the ALERT_EMAIL mailbox and as a document on Telegram

HOW: ship.py re-runs itself as a CHILD with stdout+stderr on a pipe, and this parent copies every
byte to the console and to the file as it arrives. That is the only way to catch the output of
the 40-odd subprocesses ship.py starts (pytest, node gates, docker build over ssh, trivy), because
they write to the inherited handle, not through Python's print(). The child gets
PYTHONUNBUFFERED=1 so the console stays live instead of arriving in 8 KB lumps, and stdin is
inherited, so the rare [y/N] prompt still works.

DELIVERY goes through the droplet (`app.ship_log` inside colt-web) over ONE ssh session, using
ship.py's own SSH command (one home for the identity), because the Gmail and Telegram credentials
live there and never on this PC. If the droplet is unreachable, the file is still on disk and the
console says so.

NEVER IN CI: the gate container runs `ship.py --test` on a read-only checkout with no network
(SHIP_GATES_OFFLINE=1); there is nobody to mail and nowhere to write.

release-logs/ is in .gitignore. ship.py runs `git add -A` WHILE this file is being written, and the
repo is public, so that line is load-bearing (asserted by tests/test_shiplog.py).
"""
import datetime
import os
import platform
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(HERE, "release-logs")
CHILD_ENV = "SHIP_LOG_CHILD"
KEEP = 200

# Defence in depth. ship.py is written never to print a secret; if one ever slips through, it must
# not then be mailed. Patterns are vendor token SHAPES, not values.
_SECRETS = [
    (re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     b"[private key redacted]"),
    (re.compile(rb"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}"), b"[telegram token redacted]"),
    (re.compile(rb"\bdop_v1_[a-f0-9]{40,}"), b"[do token redacted]"),
    (re.compile(rb"\bgh[pousr]_[A-Za-z0-9]{30,}"), b"[github token redacted]"),
    (re.compile(rb"\bglsa_[A-Za-z0-9_]{20,}"), b"[grafana token redacted]"),
    (re.compile(rb"\bsk-[A-Za-z0-9_-]{20,}"), b"[api key redacted]"),
    (re.compile(rb"\bAIza[0-9A-Za-z_-]{30,}"), b"[google key redacted]"),
    (re.compile(rb"\bGOCSPX-[A-Za-z0-9_-]{20,}"), b"[oauth secret redacted]"),
]
_ANSI = re.compile(rb"\x1b\[[0-9;?]*[A-Za-z]")


def enabled(env=None):
    env = os.environ if env is None else env
    if env.get(CHILD_ENV) == "1":
        return False                       # we ARE the child
    if env.get("SHIP_LOG", "").strip() == "0":
        return False                       # explicit opt-out
    if env.get("SHIP_GATES_OFFLINE", "").strip() == "1" or env.get("GITHUB_ACTIONS") or env.get("CI"):
        return False                       # the CI gate: read-only, offline, nobody to tell
    return True


def scrub(data):
    data = _ANSI.sub(b"", data)
    for rx, rep in _SECRETS:
        data = rx.sub(rep, data)
    return data


def label(rc, interrupted=False):
    if interrupted or rc == 130:
        return "INTERRUPTED"
    return "OK" if rc == 0 else "FAILED"


def _commit():
    try:
        r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=HERE, capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=15)
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def _prune(keep=KEEP):
    try:
        logs = sorted(f for f in os.listdir(LOG_DIR) if re.match(r"\d{4}-\d\d-\d\d_\d{6}_.*\.log$", f))
        for f in logs[:-keep]:
            os.remove(os.path.join(LOG_DIR, f))
    except Exception:
        pass


def _write_atomic(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def deliver(path, rc, seconds, commit, ssh_cmd, target, timeout=180):
    """ONE ssh session: the file on stdin, app.ship_log on the droplet mails it and sends it."""
    name = os.path.basename(path)
    remote = ("docker exec -i colt-web python3 -m app.ship_log --name %s --rc %d --seconds %d --commit %s"
              % (name, int(rc), int(seconds), commit or "unknown"))
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        r = subprocess.run(list(ssh_cmd) + [target, remote], input=data, capture_output=True,
                           timeout=timeout)
        out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
        return r.returncode == 0 and "telegram=" in out, out
    except subprocess.TimeoutExpired:
        return False, "timed out after %ss" % timeout
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)


# What a PUBLIC log may say: the verdict, with addresses masked. Everything else names the inside of our servers.
_PUBLIC = re.compile(rb"^\s*(LIVE: |\[X\] |the previous version runs again|DONE in |FINISHED WITH WARNINGS|pages: every service)")
_ADDRESS = re.compile(rb"\b\d{1,3}(?:\.\d{1,3}){3}\b|[\w.+-]+@[\w.-]+")


def public_lines(data):
    """The verdict lines of a run, safe for a log everybody can read."""
    res = [_ADDRESS.sub(b"***", ln.rstrip())[:200] for ln in scrub(data).splitlines() if _PUBLIC.match(ln)]
    broken = sum(1 for ln in data.splitlines() if b"[!!] NOT WORKING:" in ln)
    if broken:
        res.append(b"  %d thing(s) are not working - which ones is in the owner's mail" % broken)
    repair = sum(1 for ln in data.splitlines() if b"[!] TO REPAIR, nothing is down:" in ln)
    if repair:                             # GitHub shows it on the run, shipflow.follow() on the PC
        res.append(b"::warning title=aftercare::Everything is up. %d thing(s) to repair, named in the owner's mail" % repair)
    return res


def tee(argv, script, ssh_cmd, target, quiet=False):
    """Run `script argv` as a child, copy its output to console + file, then send the file. `quiet`: on a GitHub
    runner, whose log is public: the console gets public_lines() only, the owner gets all of it.
    Returns the child's exit code, so ship.py's exit code is unchanged."""
    os.makedirs(LOG_DIR, exist_ok=True)
    t0 = time.time()
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    running = os.path.join(LOG_DIR, "%s_running.log" % stamp)
    env = dict(os.environ)
    env.update({CHILD_ENV: "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8:replace"})
    try:
        sys.stdout.flush()
    except Exception:
        pass
    out = getattr(sys.stdout, "buffer", None)
    interrupted = False
    header = ("# python ship.py %s\n# started %s on %s\n\n"
              % (" ".join(argv), datetime.datetime.now().isoformat(timespec="seconds"),
                 platform.node())).encode("utf-8")
    with open(running, "wb") as fh:
        fh.write(header)
        p = subprocess.Popen([sys.executable, script] + list(argv), cwd=HERE, env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        fd = p.stdout.fileno()
        while True:
            try:
                chunk = os.read(fd, 65536)
            except KeyboardInterrupt:
                # Ctrl+C reached the child too (same console). Keep draining: its last words are
                # the part of the log most worth having.
                interrupted = True
                continue
            if not chunk:
                break
            if out is not None and not quiet:
                try:
                    out.write(chunk)
                    out.flush()
                except Exception:
                    pass
            fh.write(chunk)
            fh.flush()
        while True:
            try:
                rc = p.wait()
                break
            except KeyboardInterrupt:
                interrupted = True
    seconds = int(time.time() - t0)
    commit = _commit()
    final = os.path.join(LOG_DIR, "%s_%s_%s.log" % (stamp, commit or "nocommit", label(rc, interrupted)))
    with open(running, "rb") as fh:
        data = scrub(fh.read())
    data += ("\n# exit %d after %ds\n" % (rc, seconds)).encode("utf-8")
    _write_atomic(final, data)
    _write_atomic(os.path.join(LOG_DIR, "latest.log"), data)
    try:
        os.remove(running)
    except OSError:
        pass
    _prune()

    if quiet:
        for ln in public_lines(data):
            print(ln.decode("utf-8", "replace"), flush=True)
    print("\n  ship log: %s  (%d KB)" % (os.path.basename(final) if quiet else final, len(data) // 1024), flush=True)
    ok, said = deliver(final, rc, seconds, commit, ssh_cmd, target)
    for ln in (said or "").splitlines()[-3:] if not quiet else [("sent" if ok else "NOT sent") + " to the owner"]:
        print("    " + ln, flush=True)
    if not ok:
        print("  [!] ship log NOT mailed/sent (above is why). It is saved at the path above.", flush=True)
    return rc
