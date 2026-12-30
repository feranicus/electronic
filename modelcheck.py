#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""modelcheck.py — does the chain I am ABOUT TO SHIP exist on the inference API? Ask before deploying.

    python modelcheck.py            exit 0 if every model in enrich._FALLBACKS is in the catalog

A BUILDING BLOCK of ship.py, never a second command (operating principle 7).

WHY THIS EXISTS, AND WHY IT RUNS BEFORE THE DEPLOY AND NOT AFTER.
    ship.py already asserts the chain exists in the live catalog - in do_verify(), which is STEP 5.
    By then the image is built, scanned, pushed through the staging gate and running in production.
    A model id that does not exist is therefore discovered by production, and the operator's repair
    is a second full deploy.

    That matters now because the chain head is being replaced (deepseek-3.2 is deprecated), and
    this repository already has the scar for exactly this mistake: `deepseek-v4-flash` was taken
    from DigitalOcean's PRICING PAGE, put at the head of the chain, and 404'd on every assessment
    for days while the chain silently degraded to the next model. A MARKETING NAME IS NOT AN API
    ID, and the only authority on an API id is the API.

WHERE IT ASKS FROM. The catalog needs the inference key, which lives in colt-web's environment and
    nowhere on this PC - that is why model_probe.py printed "catalog unavailable - skipping" on
    every local run for weeks, which is a check that cannot see its subject. So the question is
    asked INSIDE the running container, over one ssh session (class 43), against the REPO's chain
    rather than the container's: the container is still running the OLD image, and its own chain is
    not the thing being verified.

WHAT IT DOES NOT DO. It does not pick a model. `deepseek-v4-flash` got into the chain because a
    name looked right; a resolver that chooses the "closest" catalog entry would be the same
    mistake with more machinery. It reports what is missing, prints the ids that DO exist for that
    vendor, and stops.
"""
import base64
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HOST = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER = os.environ.get("DROPLET_USER", "root")
SSH = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
       "-o", "ConnectTimeout=15", "-o", "BatchMode=yes",
       "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]

ENRICH = os.path.join(HERE, "hermes-skills", "shodan-assessment", "scripts", "enrich.py")


def repo_chain():
    """The chain as THIS CHECKOUT defines it. Read from the source rather than imported, because
    importing enrich.py pulls a dependency tree this script does not need and the operator's Python
    may not hold."""
    try:
        with open(ENRICH, encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("_FALLBACKS = ["):
                    body = line.split("[", 1)[1].rsplit("]", 1)[0]
                    return [m.strip().strip("\"'") for m in body.split(",") if m.strip()]
    except OSError as e:
        raise SystemExit("[X] cannot read the chain from %s: %s" % (ENRICH, e))
    raise SystemExit("[X] no _FALLBACKS line in %s - the chain moved, and this check is blind"
                     % ENRICH)


def judge():
    """(model, address) of the judge, from the one file that owns them."""
    with open(os.path.join(os.path.dirname(ENRICH), "jev.py"), encoding="utf-8") as fh:
        src = fh.read()
    return tuple(re.search(r'^%s = os\.environ\.get\("JEV_%s", "([^"]+)"\)' % (k, k), src, re.M).group(1) for k in ("MODEL", "URL"))


# The remote half. It prints a verdict line per model and nothing else that a parser could confuse
# with one. `%s` is the chain, comma-joined, in argv.
REMOTE = r'''
import hashlib, json, os, sys, urllib.error, urllib.request
want = [m for m in sys.argv[1].split(",") if m]
key = os.environ.get("OPENAI_API_KEY") or os.environ.get("DO_INFERENCE_KEY") or ""
base = os.environ.get("OPENAI_BASE_URL", "https://inference.do-ai.run/v1").rstrip("/")
if not key:
    print("UNKNOWN no inference key inside this container"); raise SystemExit(3)

# WHICH KEY IS THIS? The fingerprint is a sha256 PREFIX - never key material, and this repo is
# public. It answers "did the new key actually land" in the same breath as the model question,
# which is the thing nobody could tell from a 403 alone.
print("KEY     fingerprint %s, %d chars"
      % (hashlib.sha256(key.encode()).hexdigest()[:12], len(key)))

try:
    req = urllib.request.Request(base + "/models", headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=25) as r:
        ids = sorted({str(m.get("id")) for m in (json.load(r).get("data") or []) if m.get("id")})
except Exception as e:
    print("UNKNOWN catalog unreachable: %s: %s" % (type(e).__name__, e)); raise SystemExit(3)
print("CATALOG %d model(s) visible on %s" % (len(ids), base))

def call(mid):
    """The cheapest real request that still proves ENTITLEMENT. One token out."""
    body = json.dumps({"model": mid, "max_tokens": 1,
                       "messages": [{"role": "user", "content": "hi"}]}).encode()
    req = urllib.request.Request(base + "/chat/completions", data=body,
                                 headers={"Authorization": "Bearer " + key,
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        try:
            detail = e.read().decode("utf-8", "replace")[:160].replace("\n", " ")
        except Exception:
            detail = ""
        return e.code, detail
    except Exception as e:
        return 0, "%s: %s" % (type(e).__name__, e)

bad = []
for i, m in enumerate(want):
    visible = m in ids
    code, detail = call(m)
    # ENTITLEMENT IS NOT VISIBILITY, and the two have OPPOSITE repairs. 404 means the id is wrong
    # and belongs in enrich.py; 403 means the id is right and the KEY has to be granted the model
    # in the DigitalOcean console. Reporting either as "missing" sends the operator to the wrong
    # place, which is exactly what a catalog-only check did.
    if code in (200, 201):
        print("OK      %-26s usable" % m)
    elif code == 403:
        # SAY WHAT WAS MEASURED, NOT WHAT IS ASSUMED. This line used to read "in the catalog but
        # this KEY is not entitled to it" unconditionally - a detail that rendered identically
        # whether or not the catalogue had been consulted (class 7), while `visible` sat computed
        # and unused two lines above. It cost an evening: the operator was sent to the
        # DigitalOcean console to grant a model to a key that already had five, when the catalogue
        # answer was sitting in the same function.
        # DO NOT OVERCLAIM FROM /models. MEASURED on this account: the catalogue returns 78
        # models while the key's console entry grants 5, so /models is the GATEWAY's list, not
        # this key's. "It is in the catalogue" therefore proves the id EXISTS and proves nothing
        # about entitlement - and saying otherwise is what sent the operator to grant a model he
        # had already granted.
        if visible:
            print("FORBIDDEN %-24s the gateway serves this id, so it is not a typo - but /models "
                  "is the gateway's list, not this key's, so this does NOT prove entitlement. %s"
                  % (m, detail))
        else:
            print("FORBIDDEN %-24s and the gateway does not serve this id at all - a WRONG ID "
                  "answered 403 rather than 404. %s" % (m, detail))
        bad.append((m, i, "id"))
    elif code == 404 or not visible:
        print("MISSING %-26s not served under this id. %s" % (m, detail))
        bad.append((m, i, "id"))
    elif code == 400:
        # A 400 means the model EXISTS and the key may use it - the request SHAPE was refused,
        # which is kimi's documented behaviour. Not a chain fault.
        print("OK      %-26s usable (400 to a bare probe: it wants its own payload)" % m)
    else:
        print("UNKNOWN %-26s HTTP %s %s" % (m, code, detail))
        bad.append((m, i, "unknown"))

# THE SIBLINGS ARE NOT SNAPSHOTS, THEY ARE SEPARATE MODELS, and only a call can tell you which
# one this key may use. MEASURED: the gateway serves BOTH `deepseek-v4.1-flash` and
# `deepseek-v4.1-flash-1214`; the console granted the 1017 one; the chain called the other and got
# 403 for two days while every diagnosis argued about credentials.
#
# THIS DOES NOT PICK A MODEL. `deepseek-v4-flash` got into the chain because a name looked right,
# and a resolver that silently chose the "closest" entry would be that mistake with more
# machinery. It CALLS each sibling and REPORTS which ones answer. A person still edits the chain.
for m, i, why in bad:
    stem = m.split("-")[0].lower()
    near = [x for x in ids if x.lower().startswith(stem) and x != m]
    if not near:
        print("NEAR    %s -> the gateway serves nothing else from that vendor" % m)
        continue
    print("NEAR    %s -> the gateway also serves: %s" % (m, ", ".join(near)))
    usable = []
    for alt in near:
        acode, _ = call(alt)
        mark = "USABLE  " if acode in (200, 201, 400) else "HTTP %-3s" % acode
        print("        %s %s" % (mark, alt))
        if acode in (200, 201, 400):
            usable.append(alt)
    if usable:
        print("        -> THIS KEY CAN CALL: %s" % ", ".join(usable))
        print("        -> if one of those is the model you granted, put it in "
              "enrich.py::_FALLBACKS - the id you asked for is a DIFFERENT model.")
    else:
        print("        -> this key cannot call ANY of them, so the grant is the problem, not the "
              "id (DigitalOcean console -> the model access key -> model list).")

# THE JUDGE of the reports (jev.py) speaks another language than the chain, so it is asked apart, with its
# own key. It never changes the exit code: without it the reports are read by the other models.
jm, ju = (sys.argv[2:4] + ["", ""])[:2]
jk = os.environ.get("JEV_API_KEY", "").strip()
if jm and ju and not jk:
    print("JEV OFF no JEV_API_KEY in this container. Reports are read by the other models only.")
elif jm and ju:
    try:
        req = urllib.request.Request(ju, data=json.dumps({"model": jm, "state": {"text": "Paris is a city"}, "questions": {
            "q": {"type": "noul", "instructions": "The text names a city"}}}).encode(),
            headers={"Authorization": "Bearer " + jk, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            print("JEV OK  %s answered %.2f" % (jm, float(json.load(r)["answers"]["q"]["noul"])))
    except urllib.error.HTTPError as e:
        print("JEV NO  %s: HTTP %s. %s" % (jm, e.code, e.read().decode("utf-8", "replace")[:160].replace("\n", " ")))
        print("        -> this key has no access to Jev. Reports still go out, read by the other models only.")
    except Exception as e:
        print("JEV ?   %s not asked: %s" % (jm, type(e).__name__))

# THE HEAD IS DIFFERENT FROM THE REST. The chain is built to degrade, so an unusable model at
# position 2+ is a warning. An unusable HEAD costs every single call a wasted round-trip before
# it fails over - measured on the Verint run: two shards burned 261ms and 144ms on 403s.
head_bad = [b for b in bad if b[1] == 0]
raise SystemExit(1 if head_bad else (2 if bad else 0))
'''


def main():
    chain = repo_chain()
    print("  === modelcheck: does the chain in THIS checkout exist on the inference API? ===")
    print("  chain : %s" % " -> ".join(chain))
    b64 = base64.b64encode(REMOTE.encode("utf-8")).decode("ascii")
    # THE SCRIPT MUST REACH THE CONTAINER, not just the host. `docker exec <ct> <path>` resolves
    # the path INSIDE the container (class 55), where a host temp file does not exist - so the
    # script is piped to `python3 -` on stdin and the chain travels in argv. One ssh session.
    cmd = ("S=$(mktemp) && printf %%s '%s' | base64 -d > \"$S\" && "
           "docker exec -i colt-web python3 - '%s' '%s' '%s' < \"$S\"; rc=$?; rm -f \"$S\"; exit $rc"
           % (b64, ",".join(chain), *judge()))
    try:
        r = subprocess.run(SSH + ["%s@%s" % (USER, HOST), cmd], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    except Exception as e:
        print("  [!] could not ask the catalog (%s) - NOT a pass, and not a finding about the "
              "chain either." % type(e).__name__)
        return 3
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    for line in out.splitlines():
        print("  " + line.rstrip())
    if r.returncode == 0 and re.search(r"^OK\s", out, re.M):
        print("  every model in the chain is USABLE with the key this container holds")
        return 0
    if r.returncode == 2:
        # A degraded chain still works. Say so plainly rather than blocking a release over a
        # model the chain is designed to fail past.
        print("  [!] a model BEHIND the head is unusable. The chain degrades to the rest, so this")
        print("      does not block the release - but it is one fewer vendor than you think.")
        return 0
    if r.returncode == 1:
        print("  [X] the chain HEAD is unusable, so EVERY call pays a wasted round-trip before it")
        print("      fails over. FORBIDDEN means the id is right and the key is not granted that")
        print("      model (DigitalOcean console -> the model access key -> model list). MISSING")
        print("      means the id is wrong and belongs in enrich.py::_FALLBACKS.")
        return 1
    # AN UNKNOWN IS NOT A PASS, and it is not a failure about the chain either. Say which.
    print("  [!] the catalog could not be read (rc=%s), so the chain is UNVERIFIED." % r.returncode)
    return 3


if __name__ == "__main__":
    sys.exit(main())
