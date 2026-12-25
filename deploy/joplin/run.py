"""`python ship.py --joplin`, the operator's side: his private notes server on production, inside his Tailscale network.

A BUILDING BLOCK, never run by hand. Three ssh sessions: join the network (with the key jobhw.org uses; only when that is used
up his browser opens), install, and his account. Then this PC opens the server itself, because an answer on the server proves nothing about his
devices. docs/JOPLIN.md is his guide: devices, Evernote import, what to do when it does not answer."""
import base64
import getpass
import json
import os
import re
import subprocess
import sys
import threading
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
REMOTE = "/opt/joplin-herkos"
SERVICE = """[Unit]
Description=Joplin: backup, restore test, copy outside, health
After=docker.service tailscaled.service
[Service]
Type=oneshot
Nice=10
ExecStart=/usr/bin/python3 /opt/joplin-herkos/agent.py nightly
TimeoutStartSec=7200
"""
TIMER = """[Unit]
Description=Joplin every night
[Timer]
OnCalendar=*-*-* 02:50:00
Persistent=true
[Install]
WantedBy=timers.target
"""


def files():
    def read(*p):
        with open(os.path.join(*p), "rb") as fh:
            return fh.read().replace(b"\r\n", b"\n")
    return {REMOTE + "/agent.py": read(HERE, "agent.py"),
            REMOTE + "/critfix_agent.py": read(ROOT, "deploy", "critfix", "agent.py"),
            "/etc/systemd/system/joplin-nightly.service": SERVICE.encode(),
            "/etc/systemd/system/joplin-nightly.timer": TIMER.encode()}


def twin_key(path=os.path.join(ROOT, "jobhuntwow-app", "agent", ".env")):
    """The Tailscale key he already gave for jobhw.org's twin, or "". Never printed."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            m = re.search(r"(?m)^TS_AUTHKEY=[\"']?(tskey-auth-[\w-]+)", fh.read())
        return m.group(1) if m else ""
    except OSError:
        return ""


def script(verb, key=""):
    lines = ["set -u", "umask 077", "mkdir -p " + REMOTE]
    if key:                                    # on stdin like the rest of the script; the agent deletes the file
        lines.append("echo '%s' | base64 -d > %s/.tskey" % (base64.b64encode(key.encode()).decode(), REMOTE))
    if verb == "connect":
        for path, data in files().items():
            lines.append("echo '%s' | base64 -d > %s.new && mv %s.new %s" % (base64.b64encode(data).decode(), path, path, path))
        lines.append("chmod 644 /etc/systemd/system/joplin-nightly.*")
    # </dev/null: bash reads this very script from stdin, and a command that reads stdin would swallow the rest of it.
    lines.append("python3 %s/agent.py %s </dev/null; RC=$?" % (REMOTE, verb))
    if verb == "install":                      # armed only for something that runs
        lines.append("[ $RC -ne 0 ] || { systemctl daemon-reload && systemctl enable --now joplin-nightly.timer >/dev/null 2>&1 "
                     "|| echo '   [X] the nightly backup is NOT armed'; }")
    return "\n".join(lines + ["exit $RC"]) + "\n"


def stream(cmd, payload, on_line, timeout, popen=subprocess.Popen):
    """One ssh session, every line the moment it arrives. -> its exit code."""
    p = popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    timer = threading.Timer(timeout, p.kill)
    timer.start()
    try:
        p.stdin.write(payload)
        p.stdin.close()
        for raw in iter(p.stdout.readline, b""):
            on_line(raw.decode("utf-8", "replace").rstrip("\r\n"))
        return p.wait()
    finally:
        timer.cancel()


def answers(url, opener=urllib.request.urlopen):
    """From THIS PC, through the network. "" or why not."""
    try:
        with opener(url + "/api/ping", timeout=20) as r:
            return "" if json.loads(r.read().decode("utf-8")).get("status") == "ok" else "it answers something else"
    except Exception as e:
        return "%s: %s" % (type(e).__name__, str(e)[:120])


def git_mail():
    r = subprocess.run(["git", "config", "user.email"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (r.stdout or "").strip()


def account(users, ask=input, hidden=getpass.getpass, mail=git_mail):
    """A new server has one account that nobody can use yet: it becomes his. Otherwise a new password when he wants one."""
    if len(users) != 1 or not users[0]["email"].endswith("@localhost"):
        return new_password(users, ask, hidden)
    print("\n  Your account on your new Joplin server. You type the same two things in the Joplin app.")
    try:
        guess = mail()
        email = ask("  E-mail%s: " % (" [%s]" % guess if guess else "")).strip() or guess
        while not re.fullmatch(r"[^@\s|]+@[^@\s|]+\.[^@\s|]+", email):
            email = ask("  A complete e-mail address, please: ").strip()
        return {"id": users[0]["id"], "email": email, "password": choose(hidden)}
    except (EOFError, KeyboardInterrupt):
        print("\n  no account yet: python ship.py --joplin asks again")
        return None


def choose(hidden):
    while True:
        a = hidden("  Password (hidden, at least 12 characters): ")
        if len(a) < 12:
            print("  too short")
        elif a != hidden("  Once more: "):
            print("  the two are not the same")
        else:
            return a


def new_password(users, ask=input, hidden=getpass.getpass):
    """-> {"id", "password"} or None. Asked here, on his own console; it travels on ssh's stdin."""
    if not users:
        return None
    print("\n  Accounts on your Joplin server:")
    for i, u in enumerate(users, 1):
        print("    %d  %-32s %s notes%s" % (i, u["email"], u["notes"], "  (administrator)" if u["admin"] == "1" else ""))
    try:
        n = ask("  Set a new password for which account? Number, or Enter to keep all: ").strip()
        if not n.isdigit() or not 1 <= int(n) <= len(users):
            print("  passwords unchanged")
            return None
        return {"id": users[int(n) - 1]["id"], "password": choose(hidden)}
    except (EOFError, KeyboardInterrupt):
        print("\n  passwords unchanged")
        return None


def go(ssh_cmd=None, target=None, call=stream, opener=webbrowser.open, probe=answers, ask=account, lock=None, key=twin_key):
    """-> 0 working from this PC, 1 not."""
    print("\n" + "-" * 74 + "\n  JOPLIN - your private notes server, for your own devices only\n" + "-" * 74)
    if ssh_cmd is None:
        sys.path.insert(0, ROOT)
        import cvewatch
        ssh_cmd, target = cvewatch.default_ssh()
    if lock is None:
        import teamlock
        lock = teamlock.held("joplin")
    if not lock.__enter__():
        return 1
    found = {}

    def line(ln):
        m = re.fullmatch(r"LOGIN_URL (https://login\.tailscale\.com/\S+)", ln.strip())
        if m:
            print("\n  >>> The key of jobhw.org cannot be used a second time, so Tailscale asks you once. Your browser opens now. Sign in to Tailscale with your s4biz.io account and click Connect.")
            print("  >>> If it does not open: %s\n" % m.group(1), flush=True)
            opener(m.group(1))
        elif ln.startswith("JOPLIN_JSON "):
            found.update(json.loads(ln[len("JOPLIN_JSON "):]))
        else:
            print("  " + ln, flush=True)
    try:
        for verb, limit in (("connect", 900), ("install", 7200)):
            rc = call(list(ssh_cmd) + [target, "bash -s"], script(verb, key() if verb == "connect" else "").encode("utf-8"), line, limit)
            if rc != 0:
                print("  [X] Joplin: the step '%s' failed (rc %s). The line above names it." % (verb, rc))
                return 1
        pw = ask(found.get("users") or [])
        if pw:
            rc = call(list(ssh_cmd) + [target, "python3 %s/agent.py password" % REMOTE], json.dumps(pw).encode("utf-8"), line, 180)
            if rc != 0:
                return 1
    finally:
        lock.__exit__(None, None, None)
    why = probe(found.get("url", ""))
    if why:
        print("  [X] the server runs, but this PC cannot open %s (%s)." % (found.get("url"), why))
        print("      Is Tailscale on this PC running and signed in to s4biz.io?")
        return 1
    print("\n  OK  Joplin works from this PC: %s" % found["url"])
    if found.get("expires") and not found["expires"].startswith("0001"):
        print("  [!] once, in the Tailscale admin: Machines, herkos-server, ..., Disable key expiry. Otherwise it leaves the")
        print("      network on %s. https://console.tailscale.com/admin/machines" % found["expires"][:10])
    print("  Devices and the Evernote import: docs/JOPLIN.md")
    return 0
