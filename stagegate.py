#!/usr/bin/env python3
"""
stagegate.py — validate a change on the STAGING droplet before production is touched.

BUILDING BLOCK, not a command. `python ship.py` calls it; the operator never runs it directly
(operating principle 7). `--only` exists for debugging.

    ship.py -> stagegate.run() -> GO/NO-GO -> prod deploy proceeds or is refused

WHY THIS EXISTS
---------------
2026-08-07: a deploy truncated the shared Caddyfile at 16:15. Caddy reads its config only at start,
so nothing failed for 12 hours — until patchwatch's kernel reboot at 04:22 made it re-read the file
and every domain on the host went down together. There was no environment in which that change
could have been rebooted first.

So the gate is not "did the deploy succeed". It is:
    deploy to staging -> health -> REBOOT IT -> health again -> AI digest -> only then production.
The reboot is the point. It is the one test that would have caught the actual outage, and it cannot
be run on the production box or in a container sharing the host kernel.

STAGING IS A REAL SECOND DROPLET (FRA1, 4 GB / 2 AMD vCPU / 80 GB, Ubuntu 24.04) — same size, same
image, same region as production. A twin that differs in region or size is not a twin: latency to
the inference endpoint, host hardware generation and kernel line are exactly the variables that
make "it worked in staging" untrue.

SYNTHETIC DATA ONLY. Staging never receives production personal data — no user emails, no job rows,
no telemetry copies. It builds its own state from the committed demo fixtures (RFC 5737 addresses).
That keeps the /privacy claim true without adding a second location to disclose, and means a
staging compromise leaks nothing about anyone.
"""
import base64
import hashlib
import io
import json
import re
import os
import subprocess
import sys
import tarfile
import time

from recover import SSH, USER, sections

HERE = os.path.dirname(os.path.abspath(__file__))
STAGING = os.environ.get("STAGING_HOST", "165.245.244.174")
PROD = os.environ.get("DROPLET_HOST", "64.225.108.200")


#: GitHub Actions renders a few directives specially. They are inert anywhere else, which is why
#: this lives in the script rather than in YAML: the gate keeps ONE home and the operator's console
#: output is unchanged (defect class 32).
IN_ACTIONS = os.environ.get("GITHUB_ACTIONS", "") == "true"


def ci_error(msg):
    """Put a failure in the run's Annotations panel, not only in line 19 of a collapsed log.

    The 2026-10-15 staging failure WAS annotated - as a generic "Process completed with exit code
    1", which names nothing. An alert that cannot say what broke is the same problem as a check
    that cannot say what it measured."""
    if IN_ACTIONS:
        print("::error title=Staging gate::%s" % str(msg).replace("\n", " ")[:400], flush=True)


def ci_summary(markdown):
    """Write to the run's Summary page, which survives log truncation and needs no scrolling.

    Appended, never overwritten: other steps write here too, and clobbering their section to show
    ours would be the same class of mistake as a second home for a value."""
    path = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(markdown.rstrip() + "\n\n")
    except OSError as e:                                     # noqa: BLE001 - never fatal
        print("  [!] could not write the CI summary (%s)" % type(e).__name__)


def summarise_for_ci(gate, digest, checks=None, reboot=None):
    """The gate's verdict as a table on the Summary page. Same numbers as the console, one source.

    WHY A TABLE AND NOT THE RAW LOG. The staging job prints several hundred lines on a good run -
    the docker build, 42 checks, the reboot, the panel - and GitHub collapses all of it. When it
    fails you get the tail, which is where the LEAST informative lines live. The summary shows the
    verdict, the failed checks first, and the reboot result, so the question "what happened" is
    answered before anyone opens a log.
    """
    rows = ["## Staging gate: **%s**" % gate, "", "`%s` (twin of `%s`)" % (STAGING, PROD), ""]
    checks = checks or []
    if checks:
        bad = [c for c in checks if not c.get("ok")]
        rows.append("%d of %d deterministic checks passed." % (len(checks) - len(bad), len(checks)))
        rows += ["", "| | check | detail |", "|---|---|---|"]
        # FAILURES FIRST. A reader scanning a table reads the top of it.
        for c in sorted(checks, key=lambda c: bool(c.get("ok"))):
            detail = str(c.get("detail", "")).replace("\n", " ").replace("|", "\\|")[:180]
            rows.append("| %s | `%s` | %s |" % ("❌" if not c.get("ok") else "✅",
                                                c.get("name", "?"), detail))
    else:
        rows.append("_No checks ran - the gate stopped before it could measure anything._")
    if reboot:
        rows += ["", "**Reboot test:** %s" % str(reboot).replace("\n", " ")[:300]]
    if digest:
        rows += ["", "<details><summary>Panel digest</summary>", "",
                 "```", str(digest)[:6000], "```", "</details>"]
    ci_summary("\n".join(rows))


def offered_identities(host, user=None, ssh_cmd=None, runner=None, timeout=25):
    """What ssh ACTUALLY PUT ON THE WIRE, read from ssh's own -v trace.

    The `offering` line in unreachable_report() says which key ssh was TOLD to use. That is the
    INVOCATION, and reading it instead of the key file is what finally named the four-run staging
    failure - but it is still our side of the story. `ssh -v` is ssh's own account of what it did,
    and it separates the two cases that are indistinguishable in `Permission denied (publickey)`:

        no "Offering public key" line  -> we presented NOTHING. The identity was never passed
                                          (the dropped `-i`), the file was unreadable, or the
                                          agent was empty. The host never got a chance to refuse.
        "Offering" then denied         -> we presented THAT key and the host refused it: its
                                          public half is not in that ACCOUNT's authorized_keys on
                                          THAT host. A different repair entirely.

    Everything printed is PUBLIC - a path, a key type, a fingerprint, and the server's own
    `Authentications that can continue` list. ssh -v never writes private key bytes to stderr,
    which matters because this repo is public and these logs are too.

    Costs ONE extra ssh session and runs on the failure path only, after the gate has already
    stopped (class 43: session count is the only lever on Windows, so this must never be wired
    into a healthy run). Fails OPEN - a probe that cannot run says so and concludes nothing
    (class 1), it never turns its own blindness into a verdict about the key.
    """
    base = list(SSH if ssh_cmd is None else ssh_cmd)
    if not base:
        return [], ["there is no ssh command to probe with - nothing concluded"]
    # recover.SSH carries `-o LogLevel=ERROR` so a healthy run stays quiet. That option would
    # silence the very trace this function exists to read, and -o beats -v, so drop it and ask
    # for DEBUG1 explicitly. MEASURED, not assumed: the test asserts the probe's LogLevel.
    cmd, i = [base[0], "-v"], 1
    while i < len(base):
        if base[i] == "-o" and i + 1 < len(base):
            if not base[i + 1].lower().startswith("loglevel"):
                cmd += ["-o", base[i + 1]]
            i += 2
            continue
        cmd.append(base[i])
        i += 1
    cmd += ["-o", "LogLevel=DEBUG1"]
    if not any(t.lower().startswith("batchmode") for t in cmd):
        cmd += ["-o", "BatchMode=yes"]   # never block on a prompt; a probe must not hang the gate
    cmd += ["%s@%s" % (user or USER, host), "true"]

    def _default(c):
        return subprocess.run(c, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout)

    try:
        r = (runner or _default)(cmd)
    except Exception as e:                                   # noqa: BLE001 - reported, not silent
        return [], ["could not run `ssh -v` (%s) - nothing concluded" % type(e).__name__]
    blob = "\n".join(filter(None, [getattr(r, "stderr", "") or "", getattr(r, "stdout", "") or ""]))
    if not blob.strip():
        return [], ["`ssh -v` produced no trace - nothing concluded"]
    offered, notes = [], []
    for ln in blob.splitlines():
        s = ln.strip()
        low = s.lower()
        if "offering public key" in low or "offering ssh-" in low:
            offered.append(s)
        elif ("authentications that can continue" in low
              or "no mutual signature algorithm" in low
              or "we did not send a packet, disable method" in low
              or ("identity file" in low and "type -1" in low)):
            notes.append(s)
    return offered, notes


def unreachable_report(host, err):
    """Say WHY the twin could not be reached, measured, instead of one truncated line.

    THE 2026-10-15 PIPELINE RUN. The staging job failed with exactly four lines, of which the only
    evidence was `staging unreachable: ***@165.245.244.174: Permission denied (publickey).` - and
    the operator's user name is a masked secret, so even the account was unreadable. From that you
    cannot tell whether the droplet was down, the port was shut, the key was missing, the key was
    the wrong one, or the key was fine and simply not authorized on THAT host. It was the last,
    and it took reading provision() to find out. Defect class 26: a diagnostic that does not name
    its subject sends the next investigation down the wrong road.

    Every line below is MEASURED here and now, and the two questions are deliberately separate:
    can we open a TCP connection at all (network), and did the identity we offered get accepted
    (authorisation). Only PUBLIC material is ever printed - a fingerprint, never a key.
    """
    out = ["  the staging twin could not be reached. What was measured, just now:"]
    text = (err or "").strip()

    # 1. NETWORK. A closed port and a rejected key look identical in a one-line summary and have
    #    nothing to do with each other.
    try:
        import socket
        s = socket.socket(); s.settimeout(5)
        rc = s.connect_ex((host, 22)); s.close()
        out.append("    tcp/22        %s" % ("OPEN - the droplet is up and sshd answered"
                                             if rc == 0 else
                                             "CLOSED/filtered (errno %d) - this is a network or "
                                             "droplet-state problem, not a key problem" % rc))
    except Exception as e:                                   # noqa: BLE001 - reported, not silent
        out.append("    tcp/22        could not test (%s) - nothing concluded"
                   % type(e).__name__)

    # 2. THE IDENTITY WE OFFERED - which is the one ssh was TOLD to use, not merely one lying on
    #    disk. The first version of this read $SSH_KEY and printed its fingerprint. That was the
    #    defect that hid the cause for four pipeline runs: recover.SSH built its command from
    #    DROPLET_KEY, which nothing sets, so `-i` was dropped and ssh offered NOTHING while this
    #    report cheerfully fingerprinted a perfectly good file. Ask the resolver (class 1: look at
    #    the invocation, not the artifact).
    try:
        from recover import KEY_FROM, ssh_identity
        _k, _why = ssh_identity()
        out.append("    offering      %s" % (
            "%s (from %s)" % (_k, _why) if _k else
            "NOTHING - no identity is named, so ssh picks for itself and under BatchMode that "
            "usually means no key at all. THIS is a 'Permission denied (publickey)' with an "
            "innocent-looking key file sitting right there."))
        _env_key = (os.environ.get("SSH_KEY") or "").strip()
        if _env_key and _k != _env_key:
            out.append("    MISMATCH      SSH_KEY=%s is set but ssh is being given %r (%s)"
                       % (_env_key, _k, _why))
    except Exception as e:                                   # noqa: BLE001 - reported, not silent
        out.append("    offering      could not ask recover.ssh_identity (%s)" % type(e).__name__)

    # 2a. WHAT SSH ITSELF PRESENTED. The line above is the invocation we built; this is ssh's own
    #     -v trace of what reached the wire - the only evidence that tells "we offered nothing"
    #     apart from "we offered this and it was refused". Those have different repairs and they
    #     print the identical single-line error.
    #
    #     ONLY on an authentication failure. A timeout or a closed port never reaches the auth
    #     stage, so probing there would cost a second ssh session (class 43) to report an absence
    #     that means nothing - and reporting "no key was offered" about a dead droplet is exactly
    #     the class-1 error this whole function exists to stop.
    if "permission denied" in text.lower():
        try:
            _offered, _notes = offered_identities(host)
            if _offered:
                for _ln in _offered[:4]:
                    out.append("    offered       %s" % _ln)
                out.append("    => a key WAS presented and the host still refused it, so this is "
                           "authorisation on THIS host and account, not the invocation.")
            else:
                out.append("    offered       NO public key reached the wire - ssh presented "
                           "nothing, so the host never refused a key: it was never shown one. "
                           "The fault is the invocation (`offering` above) or the key file "
                           "itself, not what the host permits.")
            for _ln in _notes[:4]:
                out.append("    ssh -v        %s" % _ln)
        except Exception as e:                               # noqa: BLE001 - reported, not silent
            out.append("    offered       could not read an ssh -v trace (%s) - nothing concluded"
                       % type(e).__name__)

    key = os.environ.get("SSH_KEY", "").strip()
    if not key:
        out.append("    identity      no SSH_KEY in the environment - ssh fell back to whatever "
                   "default identity exists here")
    elif not os.path.exists(key):
        out.append("    identity      SSH_KEY points at %s, which does not exist" % key)
    else:
        try:
            r = subprocess.run(["ssh-keygen", "-l", "-f", key], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=20)
            out.append("    identity      %s" % ((r.stdout or r.stderr or "").strip()
                                                 or "ssh-keygen said nothing"))
        except Exception as e:                               # noqa: BLE001
            out.append("    identity      could not read a fingerprint (%s)" % type(e).__name__)

    # 2b. WHICH ACCOUNT. The username is a SECRET, so Actions masks it to *** and the failure line
    #     reads `***@<host>` - which hides the one thing that distinguishes "the key is in the
    #     wrong user's authorized_keys" from "the key is wrong". The VALUE stays hidden; its
    #     PROVENANCE does not have to. ci_key authorizes into `USER@host` resolved the same way,
    #     so when one side is defaulted and the other is supplied, this line is the discrepancy.
    if os.environ.get("DROPLET_USER"):
        out.append("    account       DROPLET_USER was SUPPLIED by the environment (value hidden). "
                   "`--fix-ci-key` authorizes whatever DROPLET_USER resolves to ON THE MACHINE IT "
                   "RUNS ON - if that was unset there, the key went into root's authorized_keys "
                   "and this login is a different account.")
    else:
        out.append("    account       DROPLET_USER is not set here, so this login is root@ - "
                   "the same account `--fix-ci-key` authorizes by default.")

    # 3. WHAT SSH ITSELF SAID - in full. The old code sliced this to 200 characters.
    for ln in [l for l in text.splitlines() if l.strip()][-6:]:
        out.append("    ssh           %s" % ln.strip())

    # 4. THE READING. Only stated when the evidence supports it (defect class 1).
    if "permission denied" in text.lower():
        out.append("    => the host ANSWERED and REFUSED the key: its public half is not in that "
                   "droplet's authorized_keys.")
        out.append("       The key is per-HOST **and per-ACCOUNT**. Being authorized on production "
                   "says nothing about the twin, and being authorized for root@ says nothing "
                   "about any other user - check the `account` line above against the one "
                   "`--fix-ci-key` reported authorizing.")
        out.append("       Repair, from the operator's PC:  python ship.py --fix-ci-key")
    elif "timed out" in text.lower() or "no route" in text.lower() or "refused" in text.lower():
        out.append("    => the droplet did not answer. Nothing is concluded about the key.")
    else:
        out.append("    => ssh failed for a reason not in the known set above; the lines it "
                   "printed are shown in full so they can be read rather than guessed at.")
    return "\n".join(out)


def ssh_script(script, host=STAGING, timeout=900, retries=2):
    """One session, LF bytes over stdin, explicit UTF-8 out, and BACK OFF when sshd says no.

    See recover.ssh_script for the two bugs this shape exists to avoid (argv length limit, Windows
    CRLF translation). The retry is the third lesson, learned the hard way:

    OpenSSH 9.8 turns on PerSourcePenalties BY DEFAULT, penalties ACCRUE with repetition, and
    MaxStartups compounds it. This gate used to open ~30 short-lived sessions per run (one per
    reboot poll), which is precisely the shape sshd is designed to refuse — and the NEXT run then
    hung on its very first connection, long after the polling had stopped.
    So: fewer sessions (see run()), spaced further apart, and an exponential back-off here instead
    of hammering a host that is already penalising us.
    """
    delay = 15
    for attempt in range(retries + 1):
        try:
            r = subprocess.run(SSH + ["%s@%s" % (USER, host), "bash -s"],
                               input=script.encode("utf-8"), capture_output=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            if attempt < retries:
                time.sleep(delay); delay *= 2
                continue
            return "", "TIMEOUT after %ds (sshd throttling? penalties decay on their own)" % timeout, 124
        dec = lambda b: (b or b"").decode("utf-8", "replace")   # noqa: E731
        out, err = dec(r.stdout), dec(r.stderr)
        # A refused/reset connection with no output is the throttle signature. Real command
        # failures still produce output and must NOT be retried.
        if r.returncode == 255 and not out and attempt < retries:
            time.sleep(delay); delay *= 2
            continue
        return out, err, r.returncode
    return "", "unreachable", 255


# --------------------------------------------------------------------------- provisioning
PROVISION = r"""
set +e
export DEBIAN_FRONTEND=noninteractive
echo "#### PROVISION"
if ! command -v docker >/dev/null 2>&1; then
  echo "installing docker..."
  apt-get update -qq && apt-get install -y -qq ca-certificates curl git jq >/dev/null 2>&1
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] \
https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -qq
  apt-get install -y -qq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin >/dev/null 2>&1
fi
echo "docker: $(docker --version 2>/dev/null || echo MISSING)"
mkdir -p /opt/colt-stack /opt/stagegate /data
echo "kernel: $(uname -r)"
echo "ram:    $(free -m | awk '/Mem:/{print $2"MB total, "$7"MB available"}')"
echo "disk:   $(df -h / | awk 'NR==2{print $4" free of "$2}')"
"""

# The deterministic gate. Each line prints `CHECK|<name>|<ok>|<detail>` so the PC side can parse it
# without guessing, and the SAME strings become the evidence the models review.
HEALTH = r"""
set +e
C=colt-web
# A BROWSER USER-AGENT IS REQUIRED, and this is not cosmetic: visitors.py serves BOTS a 404 on page
# routes, and `curl` announces itself as a bot. The first version probed with plain curl, got the
# 404 the gate is designed to return, and recorded it as a broken app. The check has to look like
# the client it claims to be testing.
UA='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0 Safari/537.36'
# ONE CHECK = ONE LINE, ALWAYS. The parser splits on newlines, so a stray newline inside a detail
# does not just look untidy — it truncates the record and the rest is silently lost. Squash any
# embedded newline/pipe here rather than trusting every call site to be careful.
#
# `tr` IS THE PROTOCOL PROTECTION. `cut` IS ONLY A RUNAWAY GUARD, AND IT WAS SET FAR TOO LOW.
# It was `cut -c1-200`, which silently amputated every long detail AT THE SOURCE:
#     "...without restarting the contain|er, and the live fil"     (exactly 200 chars)
#     "...the running config compa|red to the file - so"           (exactly 200 chars)
# I "fixed" this truncation on the PYTHON side by wrapping instead of slicing, told the operator it
# was fixed, and the very next run printed the same amputated sentences - because the printer was
# never where the cut happened. kimi-k2.6 flagged it for a THIRD time and was right every time.
# Same disease as the three config hops: I fixed the hop I could see, and the fix's own test could
# only see that hop too.
# The cap stays, because `agent.py ... 2>&1` on a crash can dump a whole traceback into $3 and one
# CHECK line should not become 50 KB. It is now far above any real detail (longest measured ~300).
chk() { printf 'CHECK|%s|%s|%s\n' "$1" "$2" "$(printf '%s' "$3" | tr '\n|' '  ' | cut -c1-1000)"; }
echo "#### HEALTH"

S=$(docker inspect -f '{{.State.Status}}' "$C" 2>/dev/null)
[ "$S" = "running" ] && chk container_running yes "$C is $S" || chk container_running no "$C is ${S:-absent}"

R=$(docker inspect -f '{{.RestartCount}}' "$C" 2>/dev/null || echo 99)
[ "${R:-99}" -le 1 ] && chk restart_count yes "restarts=$R" || chk restart_count no "restarts=$R (crash loop?)"

# The app answers AND enforces auth. Probing "/" alone would go green on a cached PWA shell.
H=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8090/api/me)
[ "$H" = "401" ] && chk api_auth yes "GET /api/me -> 401 (up + locked)" || chk api_auth no "GET /api/me -> $H (want 401)"

H=$(curl -s -A "$UA" -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8090/)
case "$H" in 200|301|302|308) chk app_served yes "GET / -> $H (browser UA)";; *) chk app_served no "GET / -> $H";; esac

# The bot gate must still BLOCK bots. Testing only the happy path would let a change that disabled
# the gate sail through, and the gate is what keeps scanners out of the index.
B=$(curl -s -A "curl/8.0" -o /dev/null -w '%{http_code}' --max-time 15 http://127.0.0.1:8090/)
[ "$B" = "404" ] && chk bot_gate yes "a bot UA still gets 404" || chk bot_gate no "bot UA got $B (want 404)"

# THE CHECK THAT WOULD HAVE CAUGHT THE OUTAGE: is the proxy config actually loadable, right now,
# in the image and environment the proxy really runs with? Staging runs its OWN caddy from the
# COMMITTED snippet, so a change to deploy/caddy/cybergod.caddy is validated on a real Caddy —
# and survives a real reboot — before production's shared proxy ever sees it.
if [ -f /opt/caddyguard/agent.py ] && docker ps --format '{{.Names}}' | grep -qi caddy; then
  CADDYFILE=/opt/staging-caddy/Caddyfile CADDY_PORT=8080 \
    python3 /opt/caddyguard/agent.py check >/tmp/cg.out 2>&1
  # NEVER truncate a failure detail to the last 2 lines: the line that names the cause is usually
  # not the last one. Show the whole diagnosis (minus the alerting noise) — that omission turned a
  # port mismatch into "FAIL ... structural: ok validate: ok", which reads as a contradiction.
  # THE DETAIL MUST CARRY THE MEASUREMENT, NOT A SENTENCE ABOUT IT. This used to be a fixed
  # literal, so it rendered byte-for-byte identically before and after the reboot -- and a reviewer
  # correctly called that out: a detail that reads the same whether or not anything was measured is
  # indistinguishable from templated output. config_drift never had the problem because it prints
  # the hash and the host/handler counts it actually compared. Same fix as the vhost_roster count
  # that was flagged as unexplained: print the evidence next to the claim.
  # CAPTURE $? FIRST. Any command in between resets it -- including the grep that builds the
  # detail string -- so reading it afterwards would test the PIPELINE's exit code and report a
  # failing watchdog as a pass. Nth instance in this repo of a check pointed at the wrong subject.
  CGRC=$?
  CGOUT=$(grep -v -i 'telegram' /tmp/cg.out | tr '\n' ' | ' | cut -c1-1200)
  [ "$CGRC" -eq 0 ] && chk proxy_config yes "agent.py check (the SAME code the 10-minute production watchdog runs; it validates, checks the mount, and runs the cmd_drift comparison - it does not reload). MEASURED: $CGOUT" \
                    || chk proxy_config no "caddyguard: $CGOUT"
  P=$(curl -s -A "$UA" -o /dev/null -w '%{http_code}' --max-time 15 -H 'Host: herkos.net' http://127.0.0.1:8080/api/me)
  [ "$P" = "401" ] && chk proxy_routes yes "proxy -> colt-web -> 401 (the production path)" \
                   || chk proxy_routes no "through the proxy /api/me -> $P (want 401)"
else
  chk proxy_config no "no caddy on staging — the shared-proxy config is NOT covered by this run"
fi

# The engine in the container must be THIS repo's code. A container that started is not code that shipped.
docker exec "$C" python3 -c "import hashlib,glob,os;print(sum(1 for _ in glob.glob('/opt/shodan-skill/scripts/*.py')))" >/tmp/eng 2>&1
[ $? -eq 0 ] && chk engine_present yes "engine scripts: $(cat /tmp/eng)" || chk engine_present no "$(cat /tmp/eng)"

# Exercise the ENGINE, not just the web server: build the demo artifacts from synthetic fixtures.
docker exec "$C" python3 /opt/shodan-skill/scripts/demo_build.py >/tmp/demo.out 2>&1
RC=$?
# "IT RAN" IS NOT "IT WORKED" — an auditor model was right about this. Check the ARTIFACTS:
# the deck files must exist with real size, and the HTML must not leak undefined/NaN/empty
# headings. Same doctrine as the deck-quality gate: read the artifact, not the exit code.
if [ $RC -ne 0 ]; then
  chk engine_runs no "$(tail -3 /tmp/demo.out | tr '\n' ' ')"
else
  N=$(docker exec "$C" sh -c 'ls -1 /data/demo/*.pptx 2>/dev/null | wc -l')
  # NAME THE SUBJECT. This used to be `ls *.html | head -1`, i.e. whichever file sorted first --
  # so the whole build was judged on an arbitrary artifact. The file that must carry 5 canvases is
  # the animated GEOPOL page; check THAT one. A check aimed next to its subject is the defect this
  # repository has paid for more times than any other.
  H=$(docker exec "$C" sh -c 'ls -1 /data/demo/*_GEOPOL_Animated.html 2>/dev/null | head -1')
  [ -z "$H" ] && H=$(docker exec "$C" sh -c 'ls -1 /data/demo/*.html 2>/dev/null | head -1')
  # `grep -c` prints "0" AND exits 1 when nothing matches, so `|| echo 0` produced TWO lines.
  # `[ "0\n0" -eq 0 ]` is a syntax error -> the whole condition failed -> a passing artifact was
  # reported as broken, and the embedded newline also split the CHECK| line so the detail was
  # truncated. head -1 makes the value single-valued whatever grep decides to do.
  BAD=$(docker exec "$C" sh -c "grep -c -E 'undefined|NaN|\\[object Object\\]|<h1></h1>' '$H' 2>/dev/null" | head -1)
  BAD=${BAD:-0}
  SZ=$(docker exec "$C" sh -c "stat -c %s '$H' 2>/dev/null || echo 0")
  CV=$(docker exec "$C" sh -c "grep -o '<canvas' '$H' 2>/dev/null | wc -l" | head -1); CV=${CV:-0}
  # A FRAGMENT IS NOT A WRONG ANSWER. demo_build now publishes atomically, but the check must
  # still be able to tell the two apart: a document without its closing tag is one somebody is
  # mid-way through writing, and reporting that as "the OUTPUT is wrong" sent four reviewers
  # hunting an engine bug that did not exist.
  FIN=$(docker exec "$C" sh -c "grep -c '</html>' '$H' 2>/dev/null" | head -1); FIN=${FIN:-0}
  if [ "${FIN:-0}" -eq 0 ] && [ "${SZ:-0}" -gt 0 ]; then
    sleep 8
    SZ=$(docker exec "$C" sh -c "stat -c %s '$H' 2>/dev/null || echo 0")
    CV=$(docker exec "$C" sh -c "grep -o '<canvas' '$H' 2>/dev/null | wc -l" | head -1); CV=${CV:-0}
    FIN=$(docker exec "$C" sh -c "grep -c '</html>' '$H' 2>/dev/null" | head -1); FIN=${FIN:-0}
  fi
  if [ "${FIN:-0}" -eq 0 ]; then
    chk engine_runs no "the artifact has no closing </html> after a re-read: it is INCOMPLETE (a writer is still running or died mid-write), which is a different fault from wrong output. html=${SZ}b"
  elif [ "${N:-0}" -ge 3 ] && [ "${SZ:-0}" -gt 20000 ] && [ "${BAD:-1}" -eq 0 ] && [ "${CV:-0}" -ge 5 ]; then
    chk engine_runs yes "${N} decks + ${CV} canvases, no undefined/NaN/blank-heading leaks (output CHECKED, not exit 0). html prose is model-authored so its SIZE varies by design and is not a signature"
  else
    chk engine_runs no "decks=${N} html=${SZ}b canvases=${CV} leaks=${BAD} — it ran but the OUTPUT is wrong"
  fi
fi

# ---- RAISED BY THE AUDIT PANEL, now checks rather than caveats -----------------------------
# kimi-k2.6: "engine_runs uses static fixtures... could be stale cached bytecode".
# Correct. Hash the engine files INSIDE the container and compare to what was just shipped.
# This is the same doctrine as the production engine_is_current() verify: a container that
# started is not the code that shipped.
#
# COMPARED TO THE COMMIT, NEVER TO A FOLDER ON THIS BOX (28 Dec 2026). It used to hash the sources in
# /opt/colt-stack. Since the twin PULLS the CI image nobody uploads those any more, so the first release
# that changed the engine was refused for being newer than the leftovers. engine.want comes from git.
WANT=/opt/stagegate/engine.want
WN=$(grep -c . "$WANT" 2>/dev/null); WN=${WN:-0}
if [ "$WN" -lt 20 ]; then
  chk engine_fresh no "no list of the commit's engine files to compare with ($WN lines in $WANT) - nothing was measured"
elif DIFF=$(docker exec -i "$C" sh -c 'cd /opt/shodan-skill && sha256sum -c --quiet -' < "$WANT" 2>/dev/null); then
  chk engine_fresh yes "all $WN engine files in the container are the ones of this commit"
else
  chk engine_fresh no "the container is NOT running this commit's engine: $(printf '%s' "$DIFF" | head -5 | tr '\n' ' ')($(printf '%s\n' "$DIFF" | grep -c .) of $WN; none named = the container could not be read)"
fi

# WHICH container, and which image? engine_fresh says the bytes differ; it cannot say WHY, and the
# two causes have opposite repairs: a stale build (rebuild) versus a DIFFERENT container answering
# to this name (something recreated it, and anything docker-cp'd into the old one is gone with it).
# Printed before AND after the reboot, so the pair makes the replacement self-evident instead of
# leaving the next person to infer it from a hash they have nothing to compare against (class 26).
CID=$(docker inspect -f '{{.Id}}' "$C" 2>/dev/null | cut -c1-12)
CIMG=$(docker inspect -f '{{.Image}}' "$C" 2>/dev/null | cut -c8-19)
CSTART=$(docker inspect -f '{{.State.StartedAt}}' "$C" 2>/dev/null)
# AND WHICH PORTS IT PUBLISHES. api_auth/app_served/bot_gate curl 127.0.0.1:8090 while
# proxy_routes goes over the docker network, so an unpublished port makes the first three report
# 000 - "the app is down" - at the same moment the proxy is happily getting 401s off it. Three
# FAILs and a PASS that cannot both be true, with nothing on screen to tell them apart. Printing
# the binding turns that into one readable fact.
CPORTS=$(docker inspect -f '{{json .NetworkSettings.Ports}}' "$C" 2>/dev/null | cut -c1-400)
chk container_identity yes "id=${CID:-none} image=${CIMG:-none} started=${CSTART:-?} ports=${CPORTS:-none} — compare with the post_reboot_ twin: a different id means the container was REPLACED, not restarted; an empty 8090 binding explains a 000 from the direct probes while the proxy still answers"

# kimi-k2.6: "no evidence caddy RE-READ its config after reboot vs recycling a cached one".
# Also correct, and it is the EXACT shape of the 2026-08-07 outage: a file that validates while
# the process serves something else entirely. Ask the running process what it is serving and
# compare it to the file on disk.
if docker ps --format '{{.Names}}' | grep -qi caddy; then
  CT=$(docker ps --format '{{.Names}}' | grep -i caddy | head -1)
  docker exec "$CT" caddy adapt --config /etc/caddy/Caddyfile 2>/dev/null \
    | tr -d ' \n' | md5sum | cut -c1-12 > /tmp/ondisk
  docker exec "$CT" wget -qO- http://localhost:2019/config/ 2>/dev/null \
    | tr -d ' \n' | md5sum | cut -c1-12 > /tmp/running
  D=$(cat /tmp/ondisk 2>/dev/null); R=$(cat /tmp/running 2>/dev/null)
  # EMPTY = md5 of the empty string, TRUNCATED TO THE SAME 12 CHARS the hashes use. The first
  # version compared 16 chars against a 12-char value, so this guard never fired and an
  # unanswerable query was reported as "the process is serving a DIFFERENT config" — a confident,
  # wrong diagnosis. Derive it, never retype it.
  EMPTY=$(printf '' | md5sum | cut -c1-12)

  # SECOND, INDEPENDENT PROOF — and the one that always works.
  # kimi-k2.6, 22 Nov 2026, and it was right about the CHECK rather than the system: this detail
  # used to read "WHAT it read is proven by mount_fresh + config_drift". Those checks run LATER in
  # the source, and checks run in source order, so at the moment this PASS is printed neither has
  # produced anything - the detail cited evidence that did not exist yet. Post-reboot it was
  # check 38 citing checks 41 and 46. That is class 8: a detail that overclaims teaches the
  # outage. The wording now says what this check MEASURED (order) and names where the content
  # question is answered, without calling it proof in hand.
  # tests/test_gate_claims.py fails the build if any detail cites a check that runs after it.
  # Caddy reads its Caddyfile ONLY AT START. That single fact is the whole 2026-08-07 RCA, and it
  # is also what makes this provable without any API: if the process started AFTER the file was
  # last written, it necessarily read the bytes that are on disk now. Comparing timestamps needs
  # no admin endpoint, no wget inside the container, and no cooperation from the process.
  # A check that depends on ONE mechanism fails whenever that mechanism is unavailable — which is
  # exactly what happened here — so this is the primary and the API is the corroboration.
  STARTED=$(date -d "$(docker inspect -f '{{.State.StartedAt}}' "$CT" 2>/dev/null)" +%s 2>/dev/null)
  WRITTEN=$(stat -c %Y /opt/staging-caddy/Caddyfile 2>/dev/null)
  if [ -n "$STARTED" ] && [ -n "$WRITTEN" ] && [ "$STARTED" -gt "$WRITTEN" ]; then
    AGE=$((STARTED - WRITTEN))
    if [ -n "$R" ] && [ "$R" != "$EMPTY" ] && [ "$D" = "$R" ]; then
      chk config_write_ordering yes "started ${AGE}s AFTER the file was written, and the admin API agrees ($D)"
    elif [ -n "$R" ] && [ "$R" != "$EMPTY" ]; then
      chk config_write_ordering no "started after the write, but admin says disk=$D running=$R — a RELOAD lost it"
    else
      chk config_write_ordering yes "started ${AGE}s after the write, so it necessarily read the bytes on disk at that moment. This check measures ORDER ONLY. The CONTENT question - is the container reading the current inode, and is the running config that file - is answered by mount_fresh and config_drift, which run LATER in this same gate; read their verdicts, do not take this one as their proof"
    fi
  elif [ -n "$STARTED" ] && [ -n "$WRITTEN" ] && [ "$STARTED" -eq "$WRITTEN" ]; then
    # Same-second tie. The deploy writes the file and then starts the container, so the order IS
    # correct — but one-second timestamp resolution cannot PROVE it. Say exactly that rather than
    # asserting a fault. (The `sleep 1` in deploy_to_staging should make this branch unreachable;
    # it stays because a tie must never be reported as staleness again.)
    chk config_write_ordering yes "written and started in the same second, so one-second timestamp resolution cannot prove the order either way; the deploy writes before it starts. CONTENT is not this check's question - mount_fresh and config_drift answer it LATER in this gate"
  elif [ -n "$STARTED" ] && [ -n "$WRITTEN" ]; then
    chk config_write_ordering no "the process started $((WRITTEN - STARTED))s BEFORE the config was written — it is serving something else"
  else
    chk config_write_ordering no "cannot determine container start vs file mtime (started=$STARTED written=$WRITTEN)"
  fi
fi

# gemma-4-31B-it: "not tested under load... concurrency bottlenecks".
# A modest burst: 40 concurrent requests. Not a load test — it is a concurrency SMOKE test, and
# it catches the failure that matters here (a proxy or worker pool that 5xx's under parallelism).
for i in $(seq 1 40); do
  curl -s -o /dev/null -w '%{http_code}\n' --max-time 20 http://127.0.0.1:8090/api/me &
done > /tmp/burst 2>/dev/null; wait
OK4=$(grep -c '^401$' /tmp/burst 2>/dev/null || echo 0)
BAD=$(grep -cv '^401$' /tmp/burst 2>/dev/null || echo 0)
[ "${OK4:-0}" -ge 38 ] && chk concurrency yes "40 parallel requests -> ${OK4}x401, ${BAD} other" \
  || chk concurrency no "40 parallel requests -> only ${OK4}x401, ${BAD} other (5xx under load?)"

# ---- KIMI'S "CONFIG DRIFT UNDETECTED", now a real check --------------------------------------
# Her point: caddy reads config only at start, so an edit AFTER startup is silently unapplied and
# nothing notices until the next restart. That is precisely the 2026-08-07 mechanism. With the
# admin API enabled we can now ask the RUNNING process what it serves and compare it to the file.
#
# THE FIRST VERSION OF THIS CHECK WAS BROKEN AND FAILED A HEALTHY BOX. It md5'd `caddy adapt`
# against `GET /config/`. Those are two SERIALISATIONS of one config — adapt emits the adapter's
# JSON, the admin API re-marshals from Go structs (reordered keys, filled-in defaults) — so byte
# equality was never achievable and the check could only ever say DRIFT. The proof was in its own
# output: the two hashes were IDENTICAL before and after a reboot. Caddy re-reads its config at
# start, so a genuinely stale process cannot survive a restart. A check whose result is unchanged
# by the event that would fix the fault is not measuring the fault.
# It now compares WHAT IS SERVED (hostnames + terminal handlers), via ONE implementation in the
# caddyguard agent that production uses too.
#
# MOUNT STALENESS - the hop that let a correct file sit in front of a dead site for hours.
# /etc/caddy/Caddyfile is a single-FILE bind mount, pinned to an inode. Replace the file instead
# of truncating it and the container reads the OLD inode forever: validate passes (it validates a
# fresh temp copy), reload succeeds (loading old bytes), and the semantic drift check passes
# (both its sides read from inside the container). This is the ONLY comparison that spans the
# mount, so staging must exercise it before production ever does.
if docker ps --format '{{.Names}}' | grep -qi caddy; then
  CT=$(docker ps --format '{{.Names}}' | grep -i caddy | head -1)
  CF=$(docker inspect "$CT" --format '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}')
  if [ -n "$CF" ]; then
    HS=$(sha256sum "$CF" | cut -c1-12)
    CS=$(docker exec "$CT" sha256sum /etc/caddy/Caddyfile 2>/dev/null | cut -c1-12)
    [ "$HS" = "$CS" ] \
      && chk mount_fresh yes "container reads the current file ($HS) - bind mount is not stale" \
      || chk mount_fresh no  "STALE MOUNT: host=$HS container=$CS - the proxy is serving a replaced inode"
  else
    chk mount_fresh yes "no single-file Caddyfile mount on this box - nothing to compare"
  fi
fi

if docker ps --format '{{.Names}}' | grep -qi caddy; then
  D=$(python3 /opt/caddyguard/agent.py drift 2>&1 | tr '\n|' '  ' | cut -c1-800)
  # THE ROSTER CHECK USED TO BE INERT ON STAGING, and both auditors on the panel said so
  # (kimi-k2.6 and gemma-4-31B-it, 8 Aug 2026). It was invoked with CADDY_EXPECT="", and
  # agent.py::cmd_roster returns SKIP when the expected list is empty — so on the ONE box whose
  # entire job is to validate the committed cybergod snippet before production sees it, the check
  # that asks "is the domain actually served?" could never do anything. A check that always skips
  # is not a check; that lesson is written in CLAUDE.md three times over.
  #
  # Staging serves exactly one vhost: the committed deploy/caddy/cybergod.caddy block on :8080,
  # which is why the probes above send `Host: herkos.net`. So that IS the expected roster here.
  # cybergod.ai was listed while it was DEPARTING; it was RETIRED on 17 Dec 2026 and its 308
  # block left the committed snippet, so expecting it now would report it MISSING on every run.
  RO=$(CADDY_EXPECT="herkos.net" python3 /opt/caddyguard/agent.py roster 2>&1 | tr '\n|' '  ' | cut -c1-800)
  # ADMIN API EXPOSURE. Raised by kimi-k2.6 and checked by nobody: every drift/roster check READS
  # the admin API and the deploy WRITES through it, so if it were ever bound off-loopback or the
  # port published, whoever reached it would own the shared proxy while every check stayed green.
  AD=$(python3 /opt/caddyguard/agent.py admin 2>&1 | tr '\n|' '  ' | cut -c1-800)
  case "$AD" in
    OK*)   chk admin_api_closed yes "${AD#OK }" ;;
    SKIP*) chk admin_api_closed no  "could not check the admin API: ${AD#SKIP }" ;;
    *)     chk admin_api_closed no  "$AD" ;;
  esac
  # THE REFUSAL PATH. kimi-k2.6, 2026-08-13: every config check here exercises the HAPPY path, so
  # nothing proves the validator can say no. An earlier attempt at this wrote a broken fragment
  # into the live blocks directory and took staging down; agent.py selftest instead feeds garbage
  # to validate(), which writes a temp dir and runs a THROWAWAY container, and then asserts the
  # live file's hash is unchanged. It also requires the LIVE config to still validate in the same
  # breath, because a validator that rejects everything passes "does it reject garbage" perfectly.
  ST=$(python3 /opt/caddyguard/agent.py selftest 2>&1 | tr '\n|' '  ' | cut -c1-800)
  case "$ST" in
    OK*)   chk refuses_bad_config yes "${ST#OK }" ;;
    SKIP*) chk refuses_bad_config no  "could not exercise the validator: ${ST#SKIP }" ;;
    *)     chk refuses_bad_config no  "$ST" ;;
  esac
  # THE OTHER HALF OF THE RELOAD DOCTRINE, AND IT WAS PROSE UNTIL NOW. mistral-3-14B, 22 Nov 2026:
  # guard_write_path_reloads proves a change written through apply() DOES propagate, then asserts
  # in its own detail that a bare file edit does NOT - the clause that actually matters, because it
  # is the 2026-08-07 mechanism, and the only one nobody measured. It stayed unmeasured for a good
  # reason (editing the live shared config to watch it fail is an outage with a pass/fail label),
  # so agent.py staleproof does the experiment on a THROWAWAY caddy instead: baseline, in-place
  # edit, assert NOT propagated, explicit admin load, assert propagated. The live file's hash is
  # compared before and after and printed, because a negative test that costs something is not
  # worth having.
  SP=$(python3 /opt/caddyguard/agent.py staleproof 2>&1 | tr '\n|' '  ' | cut -c1-800)
  case "$SP" in
    OK*)   chk bare_edit_does_not_propagate yes "${SP#OK }" ;;
    # A SKIP HERE IS A FAILURE TO OBSERVE, not a pass. We are inside `if docker ps | grep caddy`,
    # so docker and an image are both present; if the experiment could not run, the gate learned
    # nothing about the mechanism it exists to prove.
    SKIP*) chk bare_edit_does_not_propagate no "the experiment could not run: ${SP#SKIP }" ;;
    *)     chk bare_edit_does_not_propagate no "$SP" ;;
  esac
  case "$RO" in
    OK*) chk vhost_roster yes "${RO}" ;;
    # We are inside `if docker ps | grep caddy`, so a SKIP here cannot mean "no proxy". It means
    # the admin API was unreachable or the config would not parse: the check could not SEE its
    # subject, which is a failure to report, not a pass to wave through.
    SKIP*) chk vhost_roster no "the roster check could not run: ${RO#SKIP }" ;;
    *)   chk vhost_roster no  "$RO" ;;
  esac

  case "$D" in
    OK*)    chk config_drift yes "${D#OK }" ;;
    SKIP*)  chk config_drift yes "${D#SKIP } (nothing to compare - not a fault)" ;;
    # AN UNRECOGNISED VERDICT IS NOT A PASS. This branch used to read `chk config_drift yes
    # "drift check unavailable: $D"` and it is what let a 4-of-4 NO-GO panel be overruled by a
    # green gate on 2026-08-07: agent.py printed "STALE MOUNT ..." (itself a bug), that matched
    # none of the three known prefixes, and the catch-all scored the failure as SUCCESS.
    # A fallback that turns an unknown answer into a pass is strictly worse than no check.
    *)      chk config_drift no  "unrecognised drift verdict (treated as FAILURE): $D" ;;
  esac

# ---- DOES A CONFIG *CHANGE* ACTUALLY PROPAGATE? --------------------------------------------
# kimi-k2.6 (9 Aug 2026): "no check exercises the reload path; config_drift compares running
# against file, but nothing proves hop 2 updates when the file CHANGES."
#
# Half wrong: every deploy writes, applies and then runs config_drift, on both boxes. But the
# valuable half is right -- each run writes essentially the SAME config, so drift passing does
# not prove a DIFFERENT config would propagate. That is precisely the 6 Aug failure mode: the
# file changed and the running process kept serving the old bytes for twelve hours.
#
# So: add a real vhost through the guard's own validate-then-apply path, prove it becomes
# SERVED without a reboot, then remove it and prove it is gone. This is safe here in a way it
# would not be on production -- the fragment is VALID (unlike the negative test that took
# staging down in an earlier round), it goes through the same validation every project uses,
# and the revert runs unconditionally.
# The container name and the staging Caddyfile path are NOT assumed: they are read the same way
# the proxy_config check above reads them. Using a $CADDY variable that this script never defines
# is exactly the "assume a name instead of reading it" defect that has cost this session four
# separate rounds.
CADDY_C=$(docker ps --format '{{.Names}}' | grep -i caddy | head -1)
if [ -z "$CADDY_C" ] || [ ! -f /opt/caddyguard/agent.py ]; then
  chk guard_write_path_reloads yes "no caddy on this box - nothing to propagate (not a fault)"
else
  # NON-DESTRUCTIVE BY CONSTRUCTION. The previous version rebuilt the Caddyfile from
  # /opt/caddyguard/blocks/ via `assemble --apply` -- and STAGING IS NOT FRAGMENT-MANAGED: its
  # Caddyfile is composed directly by the provisioning step above, so blocks/ held nothing but the
  # probe. The reassembly was therefore EMPTY, it was written over the live config, Caddy kept
  # serving from memory, and the reboot detonated it: post_reboot_proxy_routes 000 and an empty
  # roster. I reproduced the 2026-08-07 outage with the check built to detect it.
  # Now: snapshot the exact bytes, APPEND the probe to the config that is actually live, apply it
  # through the guard's own validate -> write -> mount-check -> reload path, then restore the
  # snapshot byte-for-byte and VERIFY the restore. Nothing is ever rebuilt from an assumption
  # about where this box keeps its configuration.
  PROBE="cg-reload-probe.invalid"
  CF=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}' "$CADDY_C" 2>/dev/null)
  if [ -z "$CF" ] || [ ! -f "$CF" ]; then
    chk guard_write_path_reloads yes "SKIP the proxy does not bind-mount a Caddyfile - nothing to test"
  else
  cp -p "$CF" /tmp/cg_snapshot.caddy
  python3 - "$CF" "$PROBE" <<'PYEOF' >/tmp/cg_prop.log 2>&1
import os, sys
cf, probe = sys.argv[1], sys.argv[2]
os.environ["CADDYFILE"] = cf
sys.path.insert(0, "/opt/caddyguard")
import agent
original = agent.read(cf)
ok, msg = agent.apply(original.rstrip("\n") + "\n\nhttp://%s {\n\trespond \"reload-probe\" 200\n}\n" % probe,
                      "propagation probe")
print("APPLY %s %s" % (ok, msg))
PYEOF
  SERVED_AFTER=$(docker exec "$CADDY_C" wget -qO- http://127.0.0.1:2019/config/ 2>/dev/null | grep -c "$PROBE")
  # THE RESTORE IS UNCONDITIONAL and byte-exact: the snapshot is put back and re-applied, whatever
  # happened above. A test that can leave a proxy serving something the operator did not commit is
  # an outage with a pass/fail label.
  cp -p /tmp/cg_snapshot.caddy "$CF"
  python3 - "$CF" <<'PYEOF' >>/tmp/cg_prop.log 2>&1
import os, sys
os.environ["CADDYFILE"] = sys.argv[1]
sys.path.insert(0, "/opt/caddyguard")
import agent
ok, msg = agent.apply(agent.read(sys.argv[1]), "restore after propagation probe")
print("RESTORE %s %s" % (ok, msg))
PYEOF
  SERVED_GONE=$(docker exec "$CADDY_C" wget -qO- http://127.0.0.1:2019/config/ 2>/dev/null | grep -c "$PROBE")
  RESTORED=$(cmp -s /tmp/cg_snapshot.caddy "$CF" && echo yes || echo no)
  if [ "$RESTORED" != "yes" ]; then
    chk guard_write_path_reloads no "the probe ran but the config was NOT restored byte-for-byte - $CF differs from the snapshot"
  elif [ "${SERVED_AFTER:-0}" -ge 1 ] && [ "${SERVED_GONE:-1}" -eq 0 ]; then
    chk guard_write_path_reloads yes "a change written through the guard's OWN path (validate -> write -> mount-check -> EXPLICIT caddy reload, via agent.apply) reached the running config without restarting the container, and the live file was then restored and cmp-verified byte-for-byte. CONTEXT, NOT A RESULT (this clause is not tested here, deliberately: writing a bare edit to the live shared config to watch it fail is an outage with a pass/fail label) - a bare file edit does NOT propagate, because Caddy reads its config at start or on reload, which is why every write goes through apply()"
  elif [ "${SERVED_AFTER:-0}" -lt 1 ]; then
    chk guard_write_path_reloads no "a new vhost was written and applied but NEVER reached the running config - that is the 2026-08-07 latent-outage mechanism, reproduced live. $(tail -2 /tmp/cg_prop.log | tr '\n' ' ')"
  else
    chk guard_write_path_reloads no "the probe vhost was removed from disk but is STILL in the running config - a deletion does not propagate"
  fi
  fi
fi

fi

M=$(free -m | awk '/Mem:/{print $7}')
# EVERYTHING THAT RUNS BY A CLOCK, NOW, WITH A LOG AS BIG AS PRODUCTION'S (1 Jan 2027). The shield's review runs every 6 hours and
# loaded the whole log. This box had a small log and was looked at for minutes, so it was green for 5 months. Here the log is made
# 400 MB and the jobs run at once; what counts is how much memory they take.
BL=$(docker exec -i "$C" python3 - 2>&1 <<'BIGLOG' | tail -1
import json, os, resource, sys, tempfile, time
p = os.path.join(tempfile.gettempdir(), "biglog.log")
try:
    row = json.dumps({"evt": "http", "ts": time.time(), "ip": "198.51.100.7", "path": "/x", "status": 404, "ua": "gate " * 30}) + "\n"
    with open(p, "w") as fh:
        for _ in range(400 * 2**20 // (len(row) * 1000)):
            fh.write(row * 1000)
    os.environ["EVENTS_LOG"] = p
    from app import shield_panel
    was = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    ev = shield_panel._evidence()
    took = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - was) // 1024
    good = took < 100 and ev.get("http_events_scanned", 0) > 1000
    print("%s the shield review read %d lines of a %d MB log and took %d MB of memory (limit 100)" % ("OK" if good else "BAD", ev.get("http_events_scanned", 0), os.path.getsize(p) >> 20, took))
except Exception as e:
    print("BAD %s: %s" % (type(e).__name__, str(e)[:200]))
finally:
    if os.path.exists(p):
        os.remove(p)
BIGLOG
)
case "$BL" in OK*) chk big_log_memory yes "${BL#OK }" ;; *) chk big_log_memory no "${BL:-no answer}" ;; esac
LIM=$(docker inspect -f '{{.HostConfig.Memory}}' "$C" 2>/dev/null)
[ "${LIM:-0}" -gt 0 ] 2>/dev/null && chk memory_wall yes "$C may take $((LIM / 1048576)) MB at most" || chk memory_wall no "$C has no memory limit and can take the whole server"

[ "${M:-0}" -gt 300 ] && chk memory yes "${M}MB available" || chk memory no "only ${M}MB available"
D=$(df --output=pcent / | tail -1 | tr -dc '0-9')
[ "${D:-100}" -lt 90 ] && chk disk yes "${D}% used" || chk disk no "${D}% used"
echo "#### KERNEL"
uname -r
[ -f /var/run/reboot-required ] && echo "reboot-required: YES" || echo "reboot-required: no"

# TERMINAL SENTINEL. If this line is absent the script did not run to completion, and every
# check above it is PARTIAL EVIDENCE rather than a smaller pass. ssh_script hands back partial
# stdout when a connection drops with rc 255, which is exactly what happened on 2026-08-16
# while sshd was throttling: six post-reboot checks never arrived and the gate said 35/35.
echo "#### HEALTH_END"
"""

REBOOT = r"""
set +e
echo "#### REBOOT"
# boot_id is a fresh random value on EVERY boot. It is the only cheap proof that the machine
# actually went down and came back. "ssh answered again" proves nothing: the first run reported
# "back after 1s" because the box had not finished going down yet, and that was recorded as a
# successful reboot test. A test that can pass without the event happening is not a test.
echo "boot_id_before: $(cat /proc/sys/kernel/random/boot_id)"
echo "kernel_before:  $(uname -r)"
echo "uptime_before:  $(cut -d. -f1 /proc/uptime)s"
nohup sh -c 'sleep 2; systemctl reboot' >/dev/null 2>&1 &
echo "reboot issued"
"""

BOOTID = "echo '#### BOOTID'\ncat /proc/sys/kernel/random/boot_id\nuname -r\ncut -d. -f1 /proc/uptime\n"


# Words that mean "this went wrong". If they appear in the DETAIL of a check that reported a
# PASS, the check is contradicting itself and cannot be trusted in either direction.
_CONTRADICTION = re.compile(
    r"(?i)\b(stale|drift(?!\s+check\s+(?:ok|passed))|unrecognis|unrecogniz|unavailable|cannot|"
    r"could not|failed|failure|broken|replaced inode|old bytes|not in force|refus)")
# Phrases that legitimately contain a scary word while describing a HEALTHY outcome. Without
# these, "no silent drift" and "bind mount is not stale" would flag themselves.
_BENIGN = re.compile(r"(?i)(no silent drift|not stale|nothing to compare|no drift|"
                     r"zero undefined|not just exit 0|single-file mount not in use)")


def say_check(say, c, pad=18, width=90):
    """Print ONE check, WRAPPING the detail rather than truncating it.

    `say` is passed in because it is a LOCAL built in run() (quiet mode swaps it for a no-op), the
    same way deploy_to_staging(say) takes it. My first version assumed it was module scope and died
    with NameError the moment it ran - read the helper, do not guess its binding.

    ONE implementation, because there were two and only one of them was fixed. The pre-reboot loop
    was corrected to wrap on 2026-08-13 (kimi-k2.6 flagged the mid-word cuts and was right); the
    POST-reboot loop twelve lines below it kept `detail[:80]` and went on truncating every
    `post_reboot_*` line for three more releases, in the same function, under a comment explaining
    why truncating is wrong.

    Why it matters at all: the detail is where a check states WHAT it measured. Cutting it destroys
    exactly the evidence the check exists to provide, silently, on the PASSING path where nobody
    looks twice. It also feeds the review panel, so a reviewer reading half a sentence reasons from
    half the facts - which is how the same wrong call gets made three runs running.

    Fixing a formatting defect in one of two copies is the "one home for a value" rule wearing a
    different hat. There is now one copy.
    """
    d = str(c.get("detail") or "")
    say("  %-*s %s  %s" % (pad, c["name"], "OK " if c["ok"] else "FAIL", d[:width]))
    rest = d[width:]
    while rest:
        say("  %-*s      %s" % (pad, "", rest[:width]))
        rest = rest[width:]


def self_contradictory(c):
    """A check that says PASS while its detail describes a failure is a BROKEN CHECK.

    Returns "" or a human-readable fragment SHOWING THE MATCH IN CONTEXT. It used to return the
    bare regex match, so a false positive printed `detail says 'refus'` — five characters, out of
    any context, matched inside the word "refuses" in a detail that was describing correct
    behaviour. It took a model to work that out from first principles; the message should simply
    have said it. Print what matched AND what surrounds it, so the next false positive is a
    ten-second diagnosis instead of a deploy cycle.
    """
    if not c["ok"]:
        return ""
    d = c["detail"]
    if _BENIGN.search(d):
        return ""
    m = _CONTRADICTION.search(d)
    if not m:
        return ""
    a, b = max(0, m.start() - 28), min(len(d), m.end() + 28)
    return "%r in ...%s..." % (m.group(0), d[a:b].strip())


def _decide_from_verdict(verdict):
    """(gate, digest) — the FINAL promotion decision. Pure: no ssh, no droplet, fully testable.

    PANEL DISSENT AGAINST A GREEN GATE IS ITSELF EVIDENCE.
    The deterministic checks still DECIDE. Models must never veto a good release over a 429 or a
    bad mood, and an agreeable model must never wave through a dead container — both directions
    are asserted in the tests.

    THE THRESHOLD WAS UNANIMITY AND IT WAS TOO HIGH (operator decision, 2026-08-16). Twice now the
    panel has contradicted a green gate and been RIGHT about a real defect:
      · 2026-08-07 — all four named config_drift; the check was scoring a failure as a pass.
      · 2026-08-16 — gemma UNSURE + kimi NO-GO, kimi naming the missing post-reboot checks. SIX
        checks had silently failed to report and the gate printed "35/35 passed" (it had printed
        41/41 the run before). 2 of 4 is not unanimous, so nothing fired and it promoted.
    A single reviewer still cannot stop a release, which is what protects against one rate-limited
    or grumpy model. TWO OR MORE now halt and ask a human. UNSURE counts as dissent: a reviewer
    that cannot convince itself the evidence is complete is making the same point as a NO-GO.
    """
    gate = verdict.get("gate", "NO-GO")
    revs = verdict.get("reviews") or []

    def _v(r):
        return str(r.get("verdict", "")).lower().replace("_", "-").strip()

    dissent = [r for r in revs if _v(r) in ("no-go", "unsure")]
    hard = [r for r in revs if _v(r) == "no-go"]
    # >= 2 dissenters AND at least one outright NO-GO. Two UNSUREs alone are hesitation, not a
    # finding; requiring one hard NO-GO keeps the bar at "somebody actually objects".
    verdict["panel_dissent"] = len(dissent) >= 2 and len(hard) >= 1

    # A SUBSTANTIATED ABSTENTION IS NOT THE SAME AS A SHRUG, and the rule above cannot tell them
    # apart -- both are just "unsure". The 2026-09-06 run is the case in point: gemma returned
    # UNSURE whose only bullet was POSITIVE and carried zero risks, while kimi returned UNSURE with
    # three named risks, one of which was a REAL defect (the ARCH briefing still described
    # proxy_config as validity-only after that check had gained the drift comparison, so the
    # reviewer was reading a genuine contradiction in the document we handed it).
    #
    # Making UNSURE block would halt on gemma's noise every release, and this repository is
    # explicit that neither an agreeable nor a grumpy model may veto a green gate. So the fix is
    # VISIBILITY, not authority: an abstention that NAMES a risk is promoted to the top of the
    # summary and survives into the release notes, where the standing rule ("the panel's findings
    # get acted on, every run") can actually be applied to it. An abstention with nothing behind it
    # stays a footnote.
    verdict["concerns"] = [
        {"model": r.get("model", "?"), "verdict": _v(r), "risks": list(r.get("risks") or [])}
        for r in revs if (r.get("risks") or []) and _v(r) in ("no-go", "unsure")]
    verdict["unanimous_dissent"] = bool(revs) and len(hard) == len(revs) and len(revs) >= 3
    if gate == "GO" and verdict["panel_dissent"] and not os.environ.get("OVERRIDE_PANEL"):
        who = ", ".join("%s=%s" % (r.get("model", "?"), _v(r) or "?") for r in dissent)
        verdict["gate"] = gate = "NO-GO"
        verdict["digest"] = (
            "HALTED: every deterministic check passed, but %d of %d reviewers dissented (%s).\n"
            "A panel contradicting a green gate has twice meant a CHECK IS LYING rather than the "
            "system being fine - 2026-08-07 (config_drift scored a failure as a pass) and "
            "2026-08-16 (six post-reboot checks never reported and the gate counted 35/35).\n"
            "Read their reasons above, and check the CHECK COUNT against the previous run.\n"
            "To promote anyway: set OVERRIDE_PANEL=1 and re-run.\n\n"
            % (len(dissent), len(revs), who)) + verdict.get("digest", "")

    # A GO THAT SHIPS WITH NAMED RISKS SAYS SO AT THE TOP. Not a veto -- the deterministic checks
    # still decide -- but the standing rule is that the panel's correct findings get acted on, and
    # a finding buried in a wall of reviewer prose is a finding nobody acts on. On 2026-09-06 a
    # reviewer named a genuine stale-briefing defect from an UNSURE and it read as noise.
    if gate == "GO" and verdict.get("concerns"):
        head = ["", "PROMOTED WITH %d NAMED CONCERN(S) — the deterministic checks decided; these did"
                    " not block, and are not dismissed either:" % len(verdict["concerns"])]
        for c in verdict["concerns"]:
            for rk in c["risks"][:3]:
                head.append("   [%s %s] %s" % (c["model"], c["verdict"], str(rk)[:300]))
        head.append("   -> confirm or refute each against the CODE before the next release.")
        verdict["digest"] = "\n".join(head) + "\n" + verdict.get("digest", "")
    return gate, verdict.get("digest", "")


# SSHD IS NOT THE APPLICATION, AND THAT IS THE WHOLE BUG (22 Nov 2026).
#
# `wait_for_reboot()` waits for a NEW boot_id over ssh - the BOX. sshd is serving within seconds;
# colt-web is python + uvicorn + the engine coming up behind docker's restart policy, and it is not
# ready for a good while after that. The post-reboot health run started the moment ssh answered, so
# the first three probes hit a port nothing was listening on yet:
#
#     post_reboot_api_auth     FAIL  GET /api/me -> 000
#     post_reboot_app_served   FAIL  GET / -> 000
#     post_reboot_bot_gate     FAIL  bot UA got 000
#     post_reboot_proxy_routes OK    proxy -> colt-web -> 401
#     post_reboot_concurrency  OK    40 parallel requests -> 40x401
#
# Those last two are the proof: `concurrency` probes THE SAME 127.0.0.1:8090 and got forty 401s a
# few checks later. The app was not down, it was not up YET. `engine_fresh` has the same shape - a
# `docker exec` into a container that is still unpacking reads fewer files, and `md5sum` over a
# shorter input is simply a different 12-char hash, which renders as "the container is NOT running
# what we sent".
#
# This is a RACE (class 15), which is why it passed at 20:01 and failed at 21:15 with nothing
# relevant changed in between, and why it teaches the operator to re-run rather than read.
#
# A readiness wait that hides a genuinely dead app would be a worse bug than the race, so this one
# is BOUNDED, it REPORTS the seconds it waited, and running out of time is a FAIL carrying that
# number - never a silent continue.
READY_WAIT = r'''
_t0=$(date +%s); _ready=""
for _i in $(seq 1 90); do
  _c=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 http://127.0.0.1:8090/api/me 2>/dev/null)
  if [ "$_c" = "401" ]; then _ready=yes; break; fi
  sleep 2
done
_t=$(( $(date +%s) - _t0 ))
if [ -n "$_ready" ]; then
  chk app_ready yes "colt-web answered /api/me with 401 after ${_t}s — the health checks below ran against a STARTED app, not a starting one"
else
  chk app_ready no "colt-web never answered 401 on 127.0.0.1:8090 within ${_t}s — every probe below is about an app that did not come back, and that is a real failure, not a slow start"
fi
'''


ENGINE_DIR = "hermes-skills/shodan-assessment"


def engine_manifest():
    """`sha256  path` for every engine file of the COMMIT being released, in sha256sum's own format.

    From `git archive`, with line endings pinned to LF: that is what CI builds the image from and what a laptop
    packs, so a Windows working tree cannot change the answer. "" when git cannot say, and then
    engine_fresh FAILS rather than passing on nothing."""
    try:
        r = subprocess.run(["git", "-c", "core.autocrlf=false", "-c", "core.eol=lf", "archive",
                            "--format=tar", "HEAD", ENGINE_DIR], cwd=HERE, capture_output=True, timeout=180)
        if r.returncode != 0:
            return ""
        out = []
        with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
            for m in tar.getmembers():
                rel = m.name[len(ENGINE_DIR) + 1:]
                code = rel.startswith("scripts/") and (rel.endswith((".py", ".js")) or rel.startswith("scripts/i18n/"))
                if m.isfile() and (code or rel in ("package.json", "package-lock.json", "requirements.txt")):
                    out.append("%s  %s" % (hashlib.sha256(tar.extractfile(m).read()).hexdigest(), rel))
        return "\n".join(sorted(out)) + "\n"
    except (OSError, subprocess.SubprocessError, tarfile.TarError):
        return ""


def health_script(wait_for_app=False):
    """The health run, optionally preceded by the readiness wait. ONE HOME for assembling it.

    The wait is INJECTED after `chk()` is defined rather than prepended to the whole script: `chk`
    is the CHECK-line protocol and it has exactly one definition (class 32), so the wait has to run
    inside the script that owns it - and it stays ONE ssh session either way (class 43).
    """
    anchor = 'echo "#### HEALTH"'
    if not wait_for_app:
        return HEALTH
    if anchor not in HEALTH:
        raise AssertionError("the HEALTH preamble moved; the readiness wait has no anchor and "
                             "would run before chk() exists")
    return HEALTH.replace(anchor, anchor + READY_WAIT, 1)


def fallback_verdict(checks, panel_output=""):
    """The deterministic verdict used when the AI panel does not answer. ONE HOME.

    IT MUST CARRY THE FAILED CHECKS. govern.py reads `verdict["failed"]`; the first version of this
    dict had no such key, so a NO-GO with four failures printed "No failed checks. Nothing to
    remediate." two lines under the gate's own "(4 failed)". A governance step that contradicts the
    gate it reports on is worse than none - it is a check reporting its own blindness as a finding
    about the system (class 1).

    AND IT MUST SAY WHY THE PANEL WAS SILENT. "AI panel unavailable" covers a gateway outage, a
    missing key and a reviewer that is not in the container, which have nothing in common except
    the sentence. Only the last one is namable from here, so it is named and the rest stay honest.
    """
    failed = [c for c in checks if not c.get("ok")]
    why = "AI panel unavailable"
    if "PANEL_NO_REVIEWER" in (panel_output or ""):
        why = ("AI panel could not run: /opt/stagegate/quorum.py is not inside colt-web, so the "
               "container was REPLACED after the reviewer was copied into it - compare "
               "container_identity with its post_reboot_ twin")
    return {"gate": "GO" if (checks and not failed) else "NO-GO",
            "failed": failed,
            "digest": "%s — gate decided by %d deterministic checks (%d failed)."
                      % (why, len(checks), len(failed)),
            "answered": 0}


def parse_checks(text):
    out = []
    for ln in (text or "").splitlines():
        if ln.startswith("CHECK|"):
            p = ln.split("|", 3)
            if len(p) == 4:
                c = {"name": p[1], "ok": p[2].strip() == "yes", "detail": p[3].strip()}
                word = self_contradictory(c)
                if word:
                    # Demote it. The system may well be fine; the CHECK is not, and a check we
                    # cannot trust must not be counted as evidence that we may promote.
                    c["ok"] = False
                    c["detail"] = ("SELF-CONTRADICTORY CHECK (said PASS, detail says %r) -> "
                                   "treated as FAILURE: %s" % (word, c["detail"]))
                out.append(c)
    return out


def boot_id(host=STAGING, quiet=False):
    # retries=0 while polling a rebooting box: a refusal there is EXPECTED (that is the signal we
    # are waiting for), and retrying it would triple the handshake count for no information.
    out, _, rc = ssh_script(BOOTID, host=host, timeout=25, retries=0 if quiet else 1)
    lines = (sections(out).get("BOOTID") or "").splitlines()
    return (lines + ["", "", ""])[:3] if rc == 0 else None


def wait_for_reboot(host, was, timeout=420):
    """Wait for a DIFFERENT boot_id. Returns (seconds, new_boot_info) or (None, None).

    Deliberately not "wait until ssh answers": right after `systemctl reboot` is issued the box is
    still up and answers instantly, which is exactly how the first version reported a 1-second
    reboot and called it a pass. We wait for the identity of the running kernel instance to change.
    """
    # SLEEP FIRST, AND SLEEP LONG. A DO droplet takes ~25-40s to come back, so polling every 8s
    # bought nothing but ~30 extra ssh handshakes per run — enough to trip PerSourcePenalties and
    # make the NEXT run hang on its first connection. 30s spacing costs at most 30s of wall clock
    # and cuts the handshake count by ~4x.
    t0 = time.time()
    seen_down = False
    time.sleep(25)                    # it is definitely not back yet; do not even ask
    while time.time() - t0 < timeout:
        now = boot_id(host, quiet=True)
        if now is None:
            seen_down = True          # ssh refused: it really is going down
        elif was and now[0] and now[0] != was[0]:
            return int(time.time() - t0), now
        elif seen_down or time.time() - t0 > 60:
            pass                      # back up but same boot_id -> keep waiting (or it never went)
        time.sleep(30)
    return None, None


def notify(subject, body):
    """Email + Telegram, sent FROM the production droplet — that is where the Gmail credentials and
    the bot token already live, and SMTP is blocked outbound on this host so the Gmail API is the
    only working path (a documented constraint; do not 'fix' it to SMTP)."""
    payload = json.dumps({"subject": subject, "body": body})
    script = ("set +e\ncat >/tmp/sg.json <<'JSON'\n%s\nJSON\n"
              "docker exec -i colt-web python3 - <<'PY'\n"
              "import json,sys\n"
              "sys.path.insert(0,'/app')\n"
              "d=json.load(open('/tmp/sg.json'))\n"
              # notify.both() sends email AND Telegram and is already the one place that knows
              # how (Gmail API, because SMTP is blocked outbound on this host). Do not
              # re-implement either channel here.
              "try:\n"
              "    from app import notify as N\n"
              "    N.both(d['subject'], d['body']); print('sent: email + telegram')\n"
              "except Exception as e: print('notify failed:', e)\n"
              "PY\n" % payload)
    out, _, _ = ssh_script(script, host=PROD, timeout=120)
    return out.strip()


def deploy_to_staging(say):
    """Build and start the SAME colt-web image on staging, from the SAME sources, via the SAME
    script production uses (deploy_web_direct.py) — only DROPLET_HOST and --no-proxy differ.

    Using a different deploy path for staging would test a different thing than the one that ships.

    SECRETS: colt-web needs a working OPENAI_API_KEY (the quorum runs inside it) and the rest of
    the runtime env. Those live ONLY in the droplet's env file, never in git, so the file is copied
    production -> staging through this PC. It is the same operator and the same trust boundary; the
    alternative is a staging twin whose engine cannot run, which validates nothing.
    """
    say("copying the runtime env from production (secrets never enter git)...")
    out, _, _ = ssh_script("set +e\necho '#### ENV'\ncat /opt/colt-stack/assess-bot/.env 2>/dev/null "
                           "| base64 -w0\n", host=PROD, timeout=90)
    blob = (sections(out).get("ENV") or "").strip()

    # ONE SESSION for provision + env. Every extra handshake feeds PerSourcePenalties, and this
    # gate was opening four before the build had even started.
    setup = PROVISION
    if blob:
        setup += ("\nmkdir -p /opt/colt-stack/assess-bot\n"
                  "echo '%s' | base64 -d > /opt/colt-stack/assess-bot/.env\n"
                  # the twin runs the same image with the same bot: one red alarm is enough (sentinel.py)
                  "printf '\\nSENTINEL=0\\n' >> /opt/colt-stack/assess-bot/.env\n"
                  "chmod 600 /opt/colt-stack/assess-bot/.env\n"
                  "echo 'env file placed (chmod 600)'\n" % blob)
    else:
        setup += "\necho '[!] production env unreadable - engine checks will fail honestly'\n"
    out, err, rc = ssh_script(setup, timeout=600)
    if rc != 0 and not out:
        say(unreachable_report(STAGING, err))
        ci_error("staging twin %s unreachable - see the diagnosis in the log" % STAGING)
        return False
    say((sections(out).get("PROVISION") or "").replace("\n", "\n  "))

    # SAME SOURCES, or - when CI has already built them - THE SAME BYTES.
    #
    # From a laptop there is no artifact yet, so staging builds from the packed commit exactly as
    # before. In the pipeline, CI has already built and scanned the image, and WEB_TAG names it:
    # staging then PULLS that image. That is what makes staging a rehearsal rather than a
    # lookalike - the twin exercises, reboots and re-verifies the identical artifact production
    # will run, instead of a second build that merely came from the same source.
    _tag = os.environ.get("WEB_TAG", "").strip()
    _args = [sys.executable, os.path.join(HERE, "deploy_web_direct.py"), "--no-proxy"]
    if _tag:
        _args += ["--ghcr", _tag]
        say("staging will PULL the CI-built image %s (the exact artifact production gets)..." % _tag)
    else:
        say("building colt-web on staging (same sources, same Dockerfile, no proxy wiring)...")
    env = dict(os.environ, DROPLET_HOST=STAGING)
    r = subprocess.run(_args, env=env, cwd=HERE)
    if r.returncode != 0:
        say("  [!] staging build failed (exit %s)" % r.returncode)
        return False

    # A REAL CADDY ON STAGING, from the COMMITTED snippet.
    # Without this the twin could not test the one thing that actually took production down: a
    # Caddy config that parses today and is only re-read at the next restart. Staging now runs its
    # own proxy on :8080 with the same deploy/caddy/cybergod.caddy block, so a bad snippet fails
    # HERE — and fails again on the reboot check — instead of sitting latent on the shared proxy.
    say("installing caddyguard + a real caddy on staging (validates the committed snippet)...")
    agent = open(os.path.join(HERE, "deploy", "caddyguard", "agent.py"), encoding="utf-8").read()
    snippet = open(os.path.join(HERE, "deploy", "caddy", "cybergod.caddy"), encoding="utf-8").read()
    ssh_script(
        "set +e\nmkdir -p /opt/caddyguard/blocks /opt/caddyguard/backups /opt/staging-caddy\n"
        "cat >/opt/caddyguard/agent.py <<'PYEOF'\n%s\nPYEOF\n"
        "cat >/opt/staging-caddy/cybergod.caddy <<'CADEOF'\n%s\nCADEOF\n"
        # Minimal base: no TLS (staging has no domain), auto_https off, plain :8080. The SITE
        # BLOCK itself is the committed one, which is the part worth testing.
        # ADMIN API ON (localhost, inside the container). I originally wrote `admin off` here, which
        # made the config_write_ordering check unpassable BY CONSTRUCTION: it asks the running process what
        # config it is serving, and with the admin API disabled there is nobody to ask. A check that
        # cannot succeed is not a check — the same disease as the ruff gate that silently skipped.
        # Production already runs with the admin API enabled (deploy_web_direct POSTs to /load).
        "{\n  printf '{\\n\\tauto_https off\\n\\tadmin localhost:2019\\n}\\n\\n'\n"
        "  printf ':8080 {\\n\\treverse_proxy colt-web:8000\\n}\\n\\n'\n"
        "  cat /opt/staging-caddy/cybergod.caddy\n"
        "} > /opt/staging-caddy/Caddyfile\n"
        # ONE SECOND BETWEEN THE WRITE AND THE START. Filesystem mtimes and docker's StartedAt are
        # both whole seconds, so writing the config and starting the container inside the same
        # second makes their order UNPROVABLE — and the config_write_ordering check then reported
        # "started 0s BEFORE the config was written" on a system that was demonstrably fine.
        # Removing the ambiguity is the honest fix; widening the comparison to >= would only hide it.
        "sleep 1\n"
        "docker rm -f staging-caddy >/dev/null 2>&1\n"
        "docker run -d --name staging-caddy --restart unless-stopped "
        "  --network videodead_appnet -p 127.0.0.1:8080:8080 "
        "  -v /opt/staging-caddy/Caddyfile:/etc/caddy/Caddyfile:ro caddy:2-alpine >/dev/null 2>&1\n"
        "sleep 4\n"
        "echo '#### CADDY'\n"
        "docker ps --filter name=staging-caddy --format '{{.Names}} {{.Status}}'\n"
        "docker logs staging-caddy --tail 4 2>&1 | tail -4\n" % (agent, snippet), timeout=180)
    return True


# ----------------------------------------------------------- the system updates, tried here before production
# 30 Dec 2026, the operator: "first testing everything on the digital twin and only if it works then update it". Images
# went that way, Ubuntu's own updates did not: patchwatch installed them straight on production, and the twin still ran
# kernel -155 when production ran -163. Now the twin takes every pending update BEFORE the checks and the reboot, and a
# GO writes the exact versions it ran with to production. patchwatch installs those versions there and nothing else.
OS_UPDATE = r"""
set +e
export DEBIAN_FRONTEND=noninteractive LC_ALL=C
echo '#### OSUPDATE'
A="-y -q -o DPkg::Lock::Timeout=300 -o Dpkg::Options::=--force-confold -o Dpkg::Options::=--force-confdef"
mkdir -p /opt/stagegate
if ! apt-get $A -o APT::Update::Error-Mode=any update >/tmp/osup.log 2>&1; then
  echo "INDEX $(tail -1 /tmp/osup.log | cut -c1-1000)"
else
  apt-get -s $A full-upgrade 2>/dev/null | awk '/^Inst /{print $2}' > /tmp/osup.lst
  N=$(grep -c . /tmp/osup.lst)
  if [ "$N" -gt 0 ]; then
    touch /opt/stagegate/os_unproven
    apt-get $A full-upgrade >/tmp/osup.log 2>&1; echo "UPGRADED $N rc $?"
    head -30 /tmp/osup.lst | sed 's/^/PKG /'
  fi
fi
# THE KERNEL OF THE NEXT LTS (1 Jan 2027). All 401 CRITICAL and HIGH lines of the SBOM stand on one package, kernel 6.8 of 24.04. Ubuntu gives 24.04 the
# kernel 7.0 of 26.04 as "hwe". The twin takes it first. patchwatch lets production follow after two good days here.
. /etc/os-release
if [ "$VERSION_ID" = 24.04 ] && [ ! -f /opt/stagegate/keep_kernel ] && ! dpkg -l 'linux-image-*-hwe-24.04' 2>/dev/null | grep -q '^ii'; then
  KL=linux-image-virtual-hwe-24.04; apt-cache show $KL >/dev/null 2>&1 || KL=linux-image-generic-hwe-24.04
  if apt-get -s $A install $KL 2>/dev/null | grep -q '^Remv '; then echo "KERNELLINE refused: apt would remove packages"
  else
    touch /opt/stagegate/os_unproven
    apt-get $A install $KL >/tmp/oskern.log 2>&1; echo "KERNELLINE $KL rc $?"
  fi
fi
[ -f /run/reboot-required ] && touch /opt/stagegate/os_unproven
[ -f /opt/stagegate/os_unproven ] && echo UNPROVEN
echo '#### OSUPDATE_END'
"""
OS_PROOF = ("set +e\necho '#### PROOF'\necho \"kernel $(uname -r)\"\n"
            "dpkg-query -W -f '${db:Status-Abbrev}|${Package}|${Version}\\n' | awk -F'|' '$1 ~ /^ii/{print \"pkg \" $2 \" \" $3}'\n"
            "echo '#### PROOF_END'\n")
TWIN_PROOF = "/opt/patchwatch/twin.json"       # on production, read by patchwatch.py


def update_os(say):
    """Install the twin's pending Ubuntu updates. -> True when something here still has to be proven by a reboot."""
    out, err, rc = ssh_script(OS_UPDATE, timeout=2400, retries=0)      # never repeated: it installs
    if "#### OSUPDATE_END" not in out:
        say("[!] system updates on the test platform: no complete answer (ssh rc=%s) %s" % (rc, err.strip()[-120:]))
        return False
    for ln in out.splitlines():
        if ln.startswith("INDEX "):
            say("[!] system updates: Ubuntu's package list could not be read, nothing installed (%s)" % ln[6:])
        elif ln.startswith("UPGRADED "):
            say("system updates installed on the test platform first: %s package(s), apt rc %s" % (ln.split()[1], ln.split()[3]))
        elif ln.startswith("PKG "):
            say("   " + ln[4:])
        elif ln.startswith("KERNELLINE "):
            say("kernel of the next LTS, on the test platform first: %s" % ln[11:])
    return "UNPROVEN" in out.splitlines()


def prove_os(say):
    """After a GO with a reboot: tell production which versions the twin ran with. Never raises, never changes the verdict."""
    try:
        out, _, _ = ssh_script(OS_PROOF, timeout=90)
        kernel, pkgs = "", {}
        for ln in out.splitlines():
            w = ln.split()
            if len(w) == 2 and w[0] == "kernel":
                kernel = w[1]
            elif len(w) == 3 and w[0] == "pkg":
                pkgs[w[1]] = w[2]
        if "#### PROOF_END" not in out or not kernel or len(pkgs) < 50:
            say("[!] the test platform's package list is incomplete: production keeps the versions it may install")
            return False
        blob = base64.b64encode(json.dumps({"ts": int(time.time()), "kernel": kernel, "packages": pkgs}).encode()).decode()
        out, _, _ = ssh_script("set -e\nmkdir -p /opt/patchwatch\necho '%s' | base64 -d > %s.tmp\n"
                               "python3 -c \"import json;json.load(open('%s.tmp'))\"\nmv %s.tmp %s\necho PROOF_STORED\n"
                               % (blob, TWIN_PROOF, TWIN_PROOF, TWIN_PROOF, TWIN_PROOF), host=PROD, timeout=90)
        if "PROOF_STORED" not in out:
            say("[!] production did not take the list of tested versions: it installs nothing new until the next GO")
            return False
        ssh_script("rm -f /opt/stagegate/os_unproven\n", timeout=60)
        say("system updates proven here: kernel %s and %d packages may now be installed on production" % (kernel, len(pkgs)))
        return True
    except Exception as e:
        say("[!] the list of tested versions was not passed on (%s)" % type(e).__name__)
        return False


def os_only(say=None):
    """The daily run, without a release: updates on the twin, reboot, every check, proof. -> (state, words)
    state: nothing | proven | unknown (could not look) | broken (the twin does not work with these updates)."""
    import teamlock
    say = say or (lambda *a: print("  " + " ".join(str(x) for x in a), flush=True))
    owner, runner = "herkos.net/" + teamlock.who(), teamlock.runner_for(STAGING)
    ok, info = teamlock.wait_acquire(owner, runner, teamlock.TWIN_STALE_S, teamlock.TWIN_LOCK, 900, say=say)
    if not ok:
        return "unknown", "the test platform is used by %s, tried again tomorrow" % info.get("HOLDER", "?")
    try:
        if not update_os(say):
            return "nothing", "no new system update waits on the test platform"
        was = boot_id(STAGING)
        if not was:
            return "unknown", "the test platform did not answer before its restart"
        ssh_script(REBOOT, timeout=60)
        waited, now = wait_for_reboot(STAGING, was, timeout=420)
        if waited is None:
            return "broken", "the test platform did not come back after the updates. Production was not touched"
        out, _err, rc = ssh_script(health_script(wait_for_app=True), timeout=900)
        checks = parse_checks(out)
        if "#### HEALTH_END" not in out:
            return "unknown", "the checks after the restart were cut short (ssh rc=%s, %d received)" % (rc, len(checks))
        bad = [c["name"] for c in checks if not c["ok"]]
        if bad:
            return "broken", "after the updates these checks fail on the test platform: %s. Production was not touched" % ", ".join(bad[:8])
        if not prove_os(say):
            return "unknown", "tested, but production was not told"
        return "proven", "kernel %s, restart in %ds, %d checks passed" % (now[1], waited, len(checks))
    finally:
        for _ in range(3):
            if teamlock.release(owner, runner, lock=teamlock.TWIN_LOCK).get("RESULT") in ("released", "not-mine"):
                break
            time.sleep(5)


def run(reboot_test=True, quiet=False):
    """-> (gate, digest). gate is 'GO' or 'NO-GO'. Never raises. Holds the twin's lock, which jobhw.org takes too."""
    import teamlock
    say = (lambda *a: None) if quiet else (lambda *a: print("  " + " ".join(str(x) for x in a), flush=True))
    owner, runner = "herkos.net/" + teamlock.who(), teamlock.runner_for(STAGING)
    # On a PC the ship already holds production's lock, which goes stale after 45 minutes: a shorter wait there.
    ok, info = teamlock.wait_acquire(owner, runner, teamlock.TWIN_STALE_S, teamlock.TWIN_LOCK, 3600 if IN_ACTIONS else 1200, say=say)
    if not ok:
        return "NO-GO", ("The test platform is still used by %s. Nothing was deployed anywhere; run it again later." % info.get("HOLDER", "?"))
    if info.get("RESULT") == "unknown":
        say("the test platform's lock could not be read (%s) - going on without it" % info.get("ERROR", "?")[:80])
    try:
        return _run(reboot_test, quiet)
    finally:
        for _ in range(3):                                   # releasing twice does no harm
            if teamlock.release(owner, runner, lock=teamlock.TWIN_LOCK).get("RESULT") in ("released", "not-mine"):
                break
            time.sleep(5)


def _run(reboot_test=True, quiet=False):
    """-> (gate, digest). gate is 'GO' or 'NO-GO'. Never raises."""
    say = (lambda *a: None) if quiet else (lambda *a: print("  " + " ".join(str(x) for x in a)))

    say("staging: %s   (synthetic data only, never production personal data)" % STAGING)

    # ---- DEPLOY THE STACK TO STAGING -------------------------------------------------------
    # The first version of this gate provisioned Docker and then health-checked a colt-web that
    # had never been put there — 14 checks failed and it correctly refused to promote, for entirely
    # the wrong reason. A gate that fails because the gate is incomplete teaches you to ignore it.
    if reboot_test:                     # without the restart a new kernel proves nothing
        update_os(say)
    if not deploy_to_staging(say):
        return "NO-GO", ("Could not deploy the stack to staging (%s). Nothing was changed on "
                         "production." % STAGING)

    # Ship the quorum reviewer AND run the health checks in ONE session (it runs INSIDE the
    # container, where the inference key is). Two calls here used to be two handshakes.
    q = open(os.path.join(HERE, "deploy", "stagegate", "quorum.py"), encoding="utf-8").read()
    ship_q = ("mkdir -p /opt/stagegate\ncat >/opt/stagegate/quorum.py <<'PYEOF'\n%s\nPYEOF\n"
              "docker exec colt-web mkdir -p /opt/stagegate 2>/dev/null || true\n"
              "docker cp /opt/stagegate/quorum.py colt-web:/opt/stagegate/quorum.py "
              "2>/dev/null || true\n"
              "cat >/opt/stagegate/engine.want <<'WANTEOF'\n%sWANTEOF\n" % (q, engine_manifest()))
    out, _err, _rc = ssh_script(ship_q + HEALTH, timeout=600)
    checks = parse_checks(out)
    if "#### HEALTH_END" not in out:
        checks.append({"name": "health_run_complete", "ok": False,
                       "detail": "the health script did not reach its terminal sentinel (ssh "
                                 "rc=%s, %d check(s) received). Everything above is PARTIAL "
                                 "evidence - a cut-short run must never be counted as a smaller "
                                 "pass." % (_rc, len(checks))})
    kernel_before = (sections(out).get("KERNEL") or "").splitlines()[:1]
    for c in checks:
        say_check(say, c)

    reboot = {}
    if reboot_test:
        # THE TEST THAT MATTERS. Everything above proves the change works on a running box; only
        # this proves it survives the thing that actually took production down.
        say("rebooting staging — the one test the production box can never run...")
        was = boot_id(STAGING)
        ssh_script(REBOOT, timeout=60)
        waited, now = wait_for_reboot(STAGING, was, timeout=420)
        if waited is None:
            checks.append({"name": "reboot_recovery", "ok": False,
                           "detail": "staging never came back with a NEW boot_id within 420s "
                                     "(boot_id before=%s)" % (was[0][:8] if was else "?")})
            reboot = {"came_back": False, "boot_id_before": was}
        else:
            say("rebooted and back after %ds — boot_id %s -> %s (kernel %s)"
                % (waited, (was[0][:8] if was else "?"), now[0][:8], now[1]))
            checks.append({"name": "reboot_recovery", "ok": True,
                           "detail": "new boot_id after %ds, kernel %s, uptime %ss"
                                     % (waited, now[1], now[2])})
            out2, _err2, _rc2 = ssh_script(health_script(wait_for_app=True), timeout=900)
            post = parse_checks(out2)
            if "#### HEALTH_END" not in out2:
                post.append({"name": "health_run_complete", "ok": False,
                             "detail": "the POST-REBOOT health script did not reach its terminal "
                                       "sentinel (ssh rc=%s, %d check(s) received) - the run was "
                                       "cut short" % (_rc2, len(post))})
            reboot = {"came_back": True, "seconds": waited,
                      "boot_id_before": (was[0] if was else None), "boot_id_after": now[0],
                      "kernel_before": kernel_before, "kernel_after": now[1]}
            for c in post:
                c["name"] = "post_reboot_" + c["name"]
                say_check(say, c, pad=28)

            # ---- MISSING EVIDENCE IS NOT PASSING EVIDENCE ---------------------------------
            # 2026-08-16: this printed "GATE: GO (35/35 deterministic checks passed)" while SIX
            # post-reboot checks - refuses_bad_config, vhost_roster, config_drift,
            # guard_write_path_reloads, memory, disk - never arrived at all. The previous run had
            # counted 41. The gate reported 100% of what it HAPPENED TO RECEIVE and called that a
            # pass, so a shrinking denominator read as success.
            #
            # HOW THE EVIDENCE GOT LOST: ssh_script returns partial stdout when a connection drops
            # with rc 255 (it only retries when stdout is EMPTY), and this call site discarded the
            # return code entirely. sshd was demonstrably throttling at that moment - the very next
            # step logged "no answer (attempt 1/3) - sshd may be throttling". So the health script
            # was cut off mid-run and nothing noticed.
            #
            # Same disease as the mid-file sys.exit in test_recall.py, which printed "ALL CHECKS
            # PASSED" with 73 checks still to come. A gate must know what it EXPECTS, not merely
            # count what it got. kimi-k2.6 named this in the same run ("there is NO post-reboot
            # config_drift or vhost_roster check in the evidence") and was right.
            expected = {c["name"] for c in checks if not c["name"].startswith("post_reboot_")
                        and c["name"] != "reboot_recovery"}
            got = {c["name"][len("post_reboot_"):] for c in post}
            lost = sorted(expected - got)
            if lost:
                checks.append({"name": "post_reboot_evidence_complete", "ok": False,
                               "detail": "%d check(s) ran BEFORE the reboot and never reported "
                                         "after it: %s. The health run was cut short (ssh rc=%s), "
                                         "so this is missing evidence, not a smaller pass."
                                         % (len(lost), ", ".join(lost), _rc2)})
                say_check(say, checks[-1], pad=28)
            else:
                checks.append({"name": "post_reboot_evidence_complete", "ok": True,
                               "detail": "every one of the %d pre-reboot checks reported again "
                                         "after the reboot" % len(expected)})
            checks += post

    evidence = {"host": STAGING, "role": "staging twin of %s" % PROD,
                "checks": checks, "reboot": reboot, "ts": time.time()}
    # ONE HOME for what the run measured. main() renders the CI summary from THIS, so the table on
    # the Summary page and the console output cannot disagree about how many checks passed.
    globals()["_LAST_EVIDENCE"] = evidence

    say("asking 2 soldiers + 2 auditors for a written verdict...")   # fallback: fallback_verdict()
    ev = json.dumps(evidence)
    # RE-SHIP THE REVIEWER. `docker cp` writes into the container's WRITABLE LAYER, and the copy
    # above happens BEFORE the reboot test. Any path that replaces the container between the two -
    # a recreate, a different image coming up at boot - takes /opt/stagegate/quorum.py with it, and
    # the panel then reports itself "unavailable" while the real fault is that its own code is no
    # longer in there. MEASURED on the 22 Nov run: post_reboot_engine_fresh showed the container's
    # engine bytes had changed, i.e. it was not the container we copied into.
    # The copy is idempotent and costs nothing, so it belongs in the same session as the question.
    out3, _, _ = ssh_script(
        "set +e\n" + ship_q +
        "cat >/tmp/ev.json <<'JSON'\n%s\nJSON\n"
        "if ! docker exec colt-web test -f /opt/stagegate/quorum.py; then\n"
        "  echo 'PANEL_NO_REVIEWER: /opt/stagegate/quorum.py is not in the container'\n"
        "fi\n"
        "docker exec -i colt-web python3 /opt/stagegate/quorum.py < /tmp/ev.json\n" % ev,
        timeout=600)
    try:
        verdict = json.loads(out3[out3.index("{"):out3.rindex("}") + 1])
        globals()["_LAST_VERDICT"] = verdict     # govern.py reads the full panel output from here
    except Exception:
        # The gate must never depend on the panel answering. Fall back to the deterministic rule.
        verdict = fallback_verdict(checks, out3)
    gate, digest = _decide_from_verdict(verdict)
    if gate == "GO" and reboot.get("came_back"):
        prove_os(say)
    return gate, digest


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Validate a change on staging before production.")
    ap.add_argument("--no-reboot", action="store_true", help="skip the reboot test (faster, weaker)")
    a = ap.parse_args()
    gate, digest = run(reboot_test=not a.no_reboot)
    print("\n" + digest)
    print("\nGATE: %s" % gate)
    # The same verdict, rendered where a CI reader will actually find it. Inert off Actions.
    ev = last_evidence()
    summarise_for_ci(gate, digest, ev.get("checks"), ev.get("reboot"))
    if gate != "GO":
        ci_error("GATE: NO-GO on %s - production was not touched" % STAGING)
    print(notify("cybergod staging validation: %s" % gate, digest))
    return 0 if gate == "GO" else 1


#: MODULE ORDER IS EXECUTION ORDER, and `if __name__ == "__main__"` runs at the point it appears -
#: not at the end of the file. These four statements used to sit BELOW the guard, which was
#: harmless while only govern.py read last_verdict() (an importer runs the whole module first).
#: Then main() started calling last_evidence(), and `python stagegate.py` died on
#: `NameError: name 'last_evidence' is not defined` after the gate had already done its work.
#:
#: ship.py IMPORTS stagegate and calls run(), so main() is never exercised from this PC - CI runs
#: it as a script, and was the only thing that could see it. ruff F821 cannot: the name IS defined
#: at module level, merely later. Nothing but execution finds an ordering fault, which is the same
#: lesson as the previous commit, one turn later. Anything main() touches is defined ABOVE the
#: guard now, and a test asserts the guard is the last statement in the file.
_LAST_VERDICT = {}
_LAST_EVIDENCE = {}


def last_evidence():
    """What the most recent run() MEASURED - the checks and the reboot result. Read by main() to
    render the CI summary, so the table and the console cannot drift apart."""
    return _LAST_EVIDENCE


def last_verdict():
    """The full panel output from the most recent run() — read by govern.py so the governance
    loop shows the SAME diagnoses the digest did, rather than asking the models a second time."""
    return _LAST_VERDICT


if __name__ == "__main__":
    sys.exit(main())
