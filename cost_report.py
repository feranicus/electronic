#!/usr/bin/env python3
"""
cost_report.py -- TRUE lifetime cost report from the persistent ledger (not Loki).

The ledger (SQLite) lives on the droplet's persistent `colt_events` volume at
/var/log/colt/cost_ledger.sqlite, shared by the Telegram bots and colt-web. This script reads it
READ-ONLY over SSH (`docker exec`) -- and as of 2026-12-06 that sentence is finally true.

  python cost_report.py              # read-only: the report, the mechanisms, the reconciliation
  python cost_report.py --json       # machine-readable
  python cost_report.py --local /path/ledger.sqlite   # read a local copy instead
  python cost_report.py --duplicates           # DRY RUN: what re-inserted rows are in the books
  python cost_report.py --duplicates --apply   # ...and remove them
  python cost_report.py --backfill             # one-off: seed from events.log (writes)

UNTIL 6 DEC 2026 IT WROTE ON EVERY RUN. The default was `--backfill --snapshot`, and backfill was
not idempotent: an `assess_done` event with no usable timestamp got `time.time()`, so it could
never match the dedupe key (ts, company) and was re-inserted on every invocation, dated TODAY.
Running the report twice in 34 minutes took the ledger from 639 to 664 assessments and produced
"2026-12-06: 50 runs, $0.1898" on a day the operator ran nothing - his Telegram log showed the
last real assessment was 2 December. The report manufactured history and then reported it as
evidence, during an investigation into unexplained spend.

So: backfill is a one-off seeding job, by explicit flag. `--duplicates` finds and (with --apply)
removes the rows that were re-inserted. Lifetime cost is overstated until that is run.
"""
import os, sys, json, subprocess, datetime, urllib.request, urllib.error

# ---------------------------------------------------------------------------------------------
# THE DIGITALOCEAN SIDE (added 2026-09-01)
#
# WHY: DO auto-recharged the prepaid balance by $5 three times inside two days while this very
# script reported a lifetime spend under a dollar. Both numbers were honestly produced and the
# report was simply blind, because cost_ledger.record() is called from ONE caller
# (run_assessment.py) and nine others were spending money invisibly.
#
# But even a perfect ledger of OUR calls cannot answer the first question, which is whether the
# money went on inference at all. A droplet, a second staging droplet, Spaces and bandwidth are on
# the same invoice. So the authoritative number has to come from DO's own billing API, broken down
# BY PRODUCT, and then be reconciled against what we can account for. The gap between the two is
# the finding; printing either number on its own is what caused two days of guessing.
#
# READ-ONLY. Every endpoint here is a GET. This script cannot change anything in the account.
DO_API = "https://api.digitalocean.com/v2"


# Where the token came from, so the DigitalOcean section can SAY so instead of printing a bare
# SKIPPED. One mutable cell rather than threading it through four render functions.
_TOKEN_SOURCE = [""]
# Whether the RUNNING colt-web carries the token. spend_watch lives in that process, so this is
# the difference between "the alarm is armed" and "the alarm has never been able to fire".
_CONTAINER_TOKEN = [""]
# Whether this run may touch the droplet at all. --local reads a ledger FILE and makes zero ssh
# calls; an estate-wide read would turn that into a hang on a machine with no key (class 19).
_LOCAL_ONLY = [False]


def _do_token(allow_remote=True):
    """DO_API_TOKEN: this machine first, then THE DROPLET, where it actually lives.

    THE BUG THIS FIXES (2026-12-06). The token has been present in the droplet's env files for
    months. This function only ever looked on the operator's PC, found nothing, and printed
    `SKIPPED - no DO_API_TOKEN` with instructions to mint one that already existed. So the
    DigitalOcean half of the report and the whole reconciliation never ran, and the operator was
    told the one irreducible human input was outstanding when it was not. A credential that is
    DEPLOYED is not a credential that is MISSING; the script was looking in the wrong place and
    reporting its own blindness as the user's to-do (class 1, and class 26 - it never said WHERE
    it looked).

    Searched in order, and the caller is told which one answered:
      1. this process's environment
      2. a local gitignored env file (the laptop path, kept for offline use)
      3. the DROPLET's own env files, over the ssh this script already opens elsewhere

    The remote list is DERIVED from `deploy.BOTS_SECRETS` + `deploy.REMOTE` (the same files compose
    feeds colt-web through `env_file:`), never retyped here — class 32, and the reason
    cassandra-bot/.env was once invisible to set_secret.py.

    -> (token, source). Returns ("", why) rather than raising; the ledger half stands alone.
    """
    t = os.environ.get("DO_API_TOKEN", "").strip()
    if t:
        return t, "this shell's environment"
    for name, p in _local_env_candidates():
        if not os.path.exists(p):
            continue
        try:
            for line in open(p, encoding="utf-8", errors="replace"):
                if line.strip().startswith("DO_API_TOKEN="):
                    v = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v, "local file %s" % name
        except Exception:
            pass
    if not allow_remote:
        return "", "not on this machine (remote lookup disabled)"
    return _do_token_from_droplet()


def _local_env_candidates():
    """[(label, path)] for the gitignored files on THIS machine that may hold the token.

    A function rather than an inline loop so a test can control it. These tests passed in a Linux
    sandbox where no `assess-bot/.env` exists and failed on the operator's Windows box where one
    does - the local branch short-circuited and the remote stub was never reached, so the suite was
    measuring a different code path on each machine (class 19, and class 12: the fixture no longer
    reproduced the condition under test).
    """
    here = os.path.dirname(os.path.abspath(__file__))
    return [(n, os.path.join(here, n))
            for n in ("golive.secrets.env", ".do.env", "assess-bot/.env")]


def _remote_env_files():
    """The droplet paths that may hold the token — DERIVED from deploy.py, never retyped."""
    try:
        import deploy as _dp
        root = getattr(_dp, "REMOTE", "/opt/colt-stack").rstrip("/")
        rels = list(getattr(_dp, "BOTS_SECRETS", []) or [])
    except Exception:
        return []
    rels = rels + [".env"]           # compose feeds colt-web this one too (docker-compose.web.yml)
    seen, out = set(), []
    for r in rels:
        p = "%s/%s" % (root, str(r).lstrip("/"))
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def _do_token_from_droplet():
    """Read DO_API_TOKEN off the droplet in ONE ssh session.  -> (token, source)

    Never prints the value: this repo is PUBLIC and this output gets pasted into chats. The
    caller prints a sha256 prefix at most.
    """
    paths = _remote_env_files()
    if not paths:
        return "", "could not derive the droplet's env files from deploy.py"
    try:
        from recover import ssh_script
    except Exception as e:
        return "", "recover.py not importable (%s)" % repr(e)[:60]
    # First match wins, and the FILE is echoed so the operator knows which home answered.
    # ONE SESSION, TWO QUESTIONS (class 43: never add an ssh to a step that already opens one).
    # The second question is why `spend_watch`'s unattributed-spend alarm has never fired: it runs
    # INSIDE colt-web, and a container's environment is baked at CREATION. A token added to
    # assess-bot/.env after the container was last recreated is on the droplet and NOT in the
    # process that needs it. Presence only — the value is never echoed, this repo is public.
    script = "\n".join(
        ['for f in %s; do' % " ".join('"%s"' % p for p in paths),
         '  [ -r "$f" ] || continue',
         '  v="$(grep -m1 -E "^[[:space:]]*(export[[:space:]]+)?DO_API_TOKEN=" "$f" 2>/dev/null '
         '| head -1 | sed -E "s/^[^=]*=//; s/^[\\"\x27]//; s/[\\"\x27]$//")"',
         '  if [ -n "$v" ]; then echo "SRC=$f"; echo "TOK=$v"; break; fi',
         'done',
         # WIDEN IF THE DERIVED HOMES MISS. Measured 6 Dec: the token was in none of the three
         # files compose feeds colt-web, yet the operator was certain it was deployed "in all the
         # needed .env files and other places on the DO". Both can be true - it may live in a
         # stack this repo does not own. So when the precise answer is "no", sweep the env files
         # under /opt and NAME the file. Bounded (depth 3, our own box) and the value is never
         # echoed: only the path, so the operator can decide whether that home should feed
         # colt-web at all.
         'if [ -z "$v" ]; then',
         '  for f in $(find /opt -maxdepth 3 -name "*.env" -o -maxdepth 3 -name ".env" '
         '2>/dev/null | head -40); do',
         '    grep -qE "^[[:space:]]*(export[[:space:]]+)?DO_API_TOKEN=" "$f" 2>/dev/null '
         '&& echo "ELSEWHERE=$f"',
         '  done',
         'fi',
         'if docker inspect colt-web >/dev/null 2>&1; then',
         '  if docker inspect -f "{{range .Config.Env}}{{println .}}{{end}}" colt-web 2>/dev/null '
         '| grep -q "^DO_API_TOKEN="; then echo "CTR=yes"; else echo "CTR=no"; fi',
         '  echo "CTRSTART=$(docker inspect -f "{{.State.StartedAt}}" colt-web 2>/dev/null)"',
         'else echo "CTR=absent"; fi'])
    try:
        out, _err, rc = ssh_script(script, timeout=60)
    except Exception as e:
        return "", "ssh to the droplet failed (%s)" % repr(e)[:60]
    if rc != 0:
        return "", "ssh returned %s while reading the droplet's env files" % rc
    tok, src, ctr, started, elsewhere = "", "", "", "", []
    for line in (out or "").splitlines():
        if line.startswith("TOK="):
            tok = line[4:].strip()
        elif line.startswith("SRC="):
            src = line[4:].strip()
        elif line.startswith("ELSEWHERE="):
            p = line[10:].strip()
            if p and p not in elsewhere:
                elsewhere.append(p)
        elif line.startswith("CTR="):
            ctr = line[4:].strip()
        elif line.startswith("CTRSTART="):
            started = line[9:].strip()[:19]
    if ctr == "no":
        _CONTAINER_TOKEN[0] = (
            "colt-web does NOT carry DO_API_TOKEN in its environment (container started %s). "
            "A container's env is baked at CREATION, so spend_watch - which runs inside it - "
            "cannot read the account balance and its unattributed-spend alarm (>$1.00/day) has "
            "never been able to fire. RECREATE colt-web to pick it up." % (started or "?"))
    elif ctr == "yes":
        _CONTAINER_TOKEN[0] = "colt-web carries DO_API_TOKEN (started %s)" % (started or "?")
    elif ctr == "absent":
        _CONTAINER_TOKEN[0] = "colt-web is not running on this host"
    if not tok:
        why = "not in any of %s on the droplet" % ", ".join(paths)
        if elsewhere:
            # FOUND, BUT NOT WHERE colt-web READS. That is a different problem from "absent" and
            # has a different repair: move or copy it into a home compose actually feeds, rather
            # than minting a new one.
            why += ("; BUT DO_API_TOKEN *is* present in %s - that file is not one compose feeds "
                    "colt-web, so neither this report nor spend_watch can use it from there"
                    % ", ".join(elsewhere))
        return "", why
    return tok, "the droplet: %s" % src


def _do_get(path, token):
    req = urllib.request.Request(DO_API + path,
                                 headers={"Authorization": "Bearer " + token,
                                          "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def do_billing(token):
    """Balance, month-to-date usage, and the CURRENT invoice broken down by product.

    `product_charges.items` is the decisive field and the reason this exists: it is what separates
    "Serverless Inference" from "Droplets" and "Spaces". Everything else in this investigation is
    inference from our own logs; this is the vendor's own statement of what we are being charged
    for, which is the only number that can settle it.
    """
    out = {"ok": False}
    try:
        bal = _do_get("/customers/my/balance", token)
        out["balance"] = {"account_balance": bal.get("account_balance"),
                          "month_to_date_balance": bal.get("month_to_date_balance"),
                          "month_to_date_usage": bal.get("month_to_date_usage"),
                          "generated_at": bal.get("generated_at")}
    except Exception as e:
        out["balance_error"] = _http_reason(e)
    try:
        inv = _do_get("/customers/my/invoices?per_page=6", token)
        prev = inv.get("invoice_preview") or {}
        out["current_period"] = {"amount": prev.get("amount"),
                                 "period": prev.get("invoice_period"),
                                 "uuid": prev.get("invoice_uuid")}
        out["by_product"] = _invoice_products(prev.get("invoice_uuid"), token)
        out["ai_items"] = _invoice_ai_items(prev.get("invoice_uuid"), token)
        # The PREVIOUS closed invoice is the baseline that makes "a spike" measurable. A single
        # month's number tells you nothing about whether it is unusual.
        past = [i for i in (inv.get("invoices") or [])][:3]
        out["previous_invoices"] = [
            {"period": i.get("invoice_period"), "amount": i.get("amount"),
             "by_product": _invoice_products(i.get("invoice_uuid"), token),
             "ai_items": _invoice_ai_items(i.get("invoice_uuid"), token)} for i in past]
    except Exception as e:
        out["invoice_error"] = _http_reason(e)
    try:
        h = _do_get("/customers/my/billing_history?per_page=25", token)
        out["history"] = [{"date": x.get("date"), "type": x.get("type"),
                           "amount": x.get("amount"), "description": x.get("description")}
                          for x in (h.get("billing_history") or [])][:25]
    except Exception as e:
        out["history_error"] = _http_reason(e)
    out["ok"] = "balance" in out or "current_period" in out
    return out


def do_agents(token):
    """Agents running on DO's OWN Agent Platform, plus the model access keys on the account.

    WHY THIS IS HERE AND NOT IN THE CODE SCAN: an agent created in the DO console runs on DO's
    infrastructure. It appears in no repository, on no droplet, and in no container -- so grepping
    source for a model name can never find it, however thorough the grep. The console sidebar in
    the operator's screenshot lists "Agent Platform", so this is a live possibility and not a
    hypothetical, and it is exactly the sort of caller that produces a step-change on one day
    against a flat baseline.

    Best-effort: these endpoints are newer than the billing API and may not be enabled on every
    account. A failure is REPORTED, never silently swallowed as "no agents" - the difference
    between "there are none" and "I could not look" is the whole point.
    """
    out = {}
    for label, path in (("agents", "/gen-ai/agents"),
                        ("model_keys", "/gen-ai/models/api_keys")):
        try:
            d = _do_get(path, token)
            out[label] = d
        except Exception as e:
            out[label + "_error"] = _http_reason(e)
    return out


def _http_reason(e):
    if isinstance(e, urllib.error.HTTPError):
        if e.code == 401:
            return "401 unauthorised - the DO_API_TOKEN is wrong, expired, or lacks read scope"
        if e.code == 403:
            return "403 forbidden - the token has no billing read permission"
        return "HTTP %d" % e.code
    return str(e)[:120]


def _invoice_ai_items(uuid, token):
    """[(product, description, amount)] for the AI lines of one invoice, VERBATIM.

    The product summary says "AI" and one number. The line items are where DigitalOcean splits that
    number by model and by key - the only source that can say WHICH credential spent it, which is
    the whole question when four projects and an unknown fifth share an account. The description
    is printed as DO wrote it: its format is theirs, and parsing a guess at it would turn their
    evidence into ours. [] when it cannot be read, never a guess.
    """
    if not uuid:
        return []
    try:
        d = _do_get("/customers/my/invoices/%s?per_page=200" % uuid, token)
        out = []
        for it in d.get("invoice_items") or []:
            prod = str(it.get("product") or "")
            if not _is_ai(prod) and not _is_ai(it.get("description")):
                continue
            try:
                amt = float(it.get("amount") or 0)
            except (TypeError, ValueError):
                amt = 0.0
            out.append((prod, str(it.get("description") or it.get("group_description") or ""), amt))
        return sorted(out, key=lambda r: -r[2])
    except Exception:
        return []


def _invoice_products(uuid, token):
    """[(product, amount)] for one invoice. [] when it cannot be read, never a guess."""
    if not uuid:
        return []
    try:
        s = _do_get("/customers/my/invoices/%s/summary" % uuid, token)
        items = ((s.get("product_charges") or {}).get("items") or [])
        rows = [(str(i.get("name") or "?"), float(i.get("amount") or 0)) for i in items]
        return sorted(rows, key=lambda r: -r[1])
    except Exception:
        return []


HOST = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER = os.environ.get("DROPLET_USER", "root")
KEY  = os.environ.get("SSH_KEY", "")
SSH  = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
        "-o", "ConnectTimeout=10", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"] + (["-i", KEY] if KEY and os.path.exists(KEY) else [])
CT   = os.environ.get("COLT_CONTAINER", "colt-web")
SCRIPT = "/opt/shodan-skill/scripts/cost_ledger.py"


_DUP = [None]        # the --duplicates object from the last _remote() call, or None


def json_objects(out):
    """Every top-level JSON object in `out`, in order. ONE HOME for reading cost_ledger output.

    cost_ledger.py's __main__ prints a SEQUENCE of objects: the --snapshot result, then
    --backfill, then --duplicates, and ALWAYS its ordinary report last. So `json.loads(whole
    thing)` dies on "Extra data" and `out[out.index('{'):]` is only ever right by luck. Decode
    them one at a time and let the caller pick the one it asked for.
    """
    i = (out or "").find("{")
    if i < 0:
        return []
    dec, text, objs = json.JSONDecoder(), out[i:], []
    while True:
        text = text.lstrip()
        if not text.startswith("{"):
            break
        try:
            obj, end = dec.raw_decode(text)
        except ValueError:
            break
        objs.append(obj)
        text = text[end:]
    return objs


def duplicate_rows_from(out):
    """(rows, groups, cost_overstated) from a `--duplicates` run. Raises if it cannot be read.

    WHY THIS IS A FUNCTION, AND WHY IT RAISES. On 6 Dec 2026 ship.py printed `[ok] cost ledger:
    no re-inserted rows` over a ledger holding 689 of them. Its check runs BEFORE the deploy, so
    it questions the container running the PREVIOUS image - and an image from before --duplicates
    existed ignores the unknown flag and prints only its ordinary report, which has no
    `rows_to_delete` key anywhere in it. `.get('rows_to_delete') or 0` scored that as zero.

    The container answered a different question and the answer was read as an all-clear: defect
    class 1, a check that cannot see its subject reporting innocence about it, and class 3,
    because nothing in the ledger could have made that line say otherwise.

    So the test is for the KEY, not the value - present means the remote understood the question,
    whatever the number is. Absent raises, rather than returning a sentinel, because a caller who
    forgets to check a sentinel prints the same false clean again.
    """
    objs = json_objects(out)
    if not objs:
        raise ValueError("no JSON in the answer: %r" % (out or "").strip()[:160])
    for j in objs:
        if isinstance(j, dict) and "rows_to_delete" in j:
            return (int(j.get("rows_to_delete") or 0), int(j.get("groups") or 0),
                    float(j.get("cost_usd_overstated") or 0.0))
    keys = sorted(k for j in objs if isinstance(j, dict) for k in j)
    raise ValueError(
        "the running %s image predates --duplicates: it answered with %s instead. It will "
        "understand after the next deploy." % (CT, ", ".join(keys[:6]) or "no object keys"))


# ---------------------------------------------------------------------------------------------
# EVERY PROJECT ON THE INVOICE  (rebuilt 6 Dec 2026)
#
# THE QUESTION: "count all our projects that are using the DO serverless" - and the answer was
# always going to be wrong if it came from a list. The first version of this section held a dict
# of three containers and the env var each reads, and within the hour it was measured to be
# missing a project: a list is wrong the moment a project is added, retired or forgotten, and a
# RETIRED project whose container still holds the key is exactly the case a list cannot see.
#
# So the inventory is DERIVED FROM THE DROPLET, never from repos and never from a list (class 35):
#   1. WHO HOLDS THE KEY  - `docker inspect` on every container, running or stopped. A key in a
#      container's env is the capability to spend, whatever its code says. Fingerprinted ON THE
#      DROPLET; the secret never crosses the wire (the repo is public).
#   2. WHO CAN BE REACHED - published ports. A retired site with no proxy route is still a public
#      endpoint if it publishes on 0.0.0.0, and a scanner does not need a hostname.
#   3. WHO SPENT IT       - every evt=llm_call (jobhuntwow) and evt=chat (Cassandra, others) line
#      in every events.log any container MOUNTS. The paths come from the mounts, because compose
#      prefixes volume names and an assumed path is how a check reads an empty file and reports
#      innocence (classes 1, 39).
#
# What this CANNOT do, said up front: a caller that neither logs nor meters leaves no trace here.
# It shows up in section 1 as a key holder with no matching spender, and that row is the gap.
WINDOW_DAYS = 30
# Assumed output length for an UPPER BOUND on a call whose event carries no token count. 1200 is
# the max_tokens both assistants send (assistant.py, cassandra_bot.py). Used only to label a
# ceiling, never added to a measured total.
_UPPER_OUT_TOKENS = 1200


def inference_key_vars():
    """The env var names that hold the inference key. ONE HOME: set_secret.TWINS."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import set_secret as _ss
        names = sorted(getattr(_ss, "TWINS", ()) or ())
        if names:
            return names
    except Exception:
        pass
    return ["DO_INFERENCE_KEY", "OPENAI_API_KEY"]


def _prices():
    """model -> (input $/M, output $/M). ONE HOME: model_watch.PRICES. {} if unavailable."""
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        "hermes-skills", "shodan-assessment", "scripts"))
        import model_watch as _mw
        return dict(getattr(_mw, "PRICES", {}) or {})
    except Exception:
        return {}


_INVENTORY_PY = r'''
import json, subprocess, hashlib, time, os
NAMES = __NAMES__
SINCE = time.time() - __DAYS__ * 86400
out = {"containers": [], "logs": {}, "since": SINCE, "errors": []}

def run(argv, t):
    try:
        return subprocess.run(argv, capture_output=True, text=True, timeout=t).stdout
    except Exception as e:
        out["errors"].append("%s: %s" % (" ".join(argv[:2]), e))
        return ""

ids = run(["docker", "ps", "-aq"], 30).split()
try:
    insp = json.loads(run(["docker", "inspect"] + ids, 90) or "[]") if ids else []
except ValueError as e:
    insp = []
    out["errors"].append("docker inspect did not return JSON: %s" % e)

logfiles = set()
for c in insp:
    cfg = c.get("Config") or {}
    st = c.get("State") or {}
    env = {}
    for e in cfg.get("Env") or []:
        if "=" in e:
            k, v = e.split("=", 1)
            env[k] = v
    keys = {n: hashlib.sha256(env[n].encode()).hexdigest()[:12] for n in NAMES if env.get(n)}
    ports = []
    for p, binds in ((c.get("NetworkSettings") or {}).get("Ports") or {}).items():
        for b in binds or []:
            ports.append([b.get("HostIp") or "", b.get("HostPort") or "", p])
    for m in c.get("Mounts") or []:
        src = m.get("Source") or ""
        cand = os.path.join(src, "events.log") if os.path.isdir(src) else src
        if cand.endswith("events.log") and os.path.isfile(cand):
            logfiles.add(os.path.realpath(cand))
    out["containers"].append({
        "name": (c.get("Name") or "").lstrip("/"),
        "state": st.get("Status") or "?",
        "started": st.get("StartedAt") or "",
        "project": (cfg.get("Labels") or {}).get("com.docker.compose.project", ""),
        "keys": keys, "ports": ports})

agg = {}
for f in sorted(logfiles):
    seen = matched = 0
    try:
        with open(f, "rb") as fh:
            for raw in fh:
                seen += 1
                if b"llm_call" not in raw and b'"chat"' not in raw:
                    continue
                try:
                    e = json.loads(raw)
                except ValueError:
                    continue
                ev = e.get("evt")
                if ev not in ("llm_call", "chat"):
                    continue
                try:
                    ts = float(e.get("ts") or 0)
                except (TypeError, ValueError):
                    continue
                if ts < SINCE:
                    continue
                matched += 1
                who = str(e.get("service") or "?")
                if e.get("bot"):
                    who += "/" + str(e["bot"])
                key = "%s|%s|%s" % (who, ev, e.get("model") or "-")
                a = agg.setdefault(key, {"calls": 0, "ok": 0, "usd": 0.0, "usd_rows": 0,
                                         "tin": 0, "tout": 0, "tok": 0, "first": ts, "last": ts,
                                         "days": [], "day_usd": {}, "day_calls": {}})
                a["calls"] += 1
                okv = e.get("ok")
                if okv is True or e.get("result") == "ok" or str(e.get("status")) in ("ok", "stop", "200"):
                    a["ok"] += 1
                d = time.strftime("%Y-%m-%d", time.gmtime(ts))
                a["day_calls"][d] = a["day_calls"].get(d, 0) + 1
                # THREE KINDS OF CALL, NEVER BLENDED (19 Dec 2026). A cost the CALLER priced is
                # measured. A call whose caller had no rate for the model (priced=false) - every
                # jobhw.org call on deepseek-v4.1-flash-1017, its chain head - still carries the
                # API's own token counts, which are measured; only the PRICE is ours. A call with
                # no usage block at all (a stream) is the only true blind spot. Counting the second
                # kind as the third turned ~$20 of jobhw.org tokens into "unpriced calls" and the
                # bill read UNEXPLAINED. And a call with tokens_known=false is NOT a $0 call.
                try:
                    _ti = int(e.get("tokens_in") or 0); _to = int(e.get("tokens_out") or 0)
                except (TypeError, ValueError):
                    _ti = _to = 0
                _tokened = e.get("tokens_known") is not False and (_ti or _to)
                _measured = False
                if (e.get("cost_usd") is not None and e.get("priced", True)
                        and e.get("tokens_known") is not False):
                    try:
                        c = float(e["cost_usd"])
                        a["usd"] += c; a["usd_rows"] += 1
                        a["day_usd"][d] = a["day_usd"].get(d, 0.0) + c
                        _measured = True
                    except (TypeError, ValueError):
                        pass
                if not _measured:
                    if _tokened:
                        a.setdefault("day_tin", {}); a.setdefault("day_tout", {})
                        a["day_tin"][d] = a["day_tin"].get(d, 0) + _ti
                        a["day_tout"][d] = a["day_tout"].get(d, 0) + _to
                    else:
                        a.setdefault("day_blind", {})
                        a["day_blind"][d] = a["day_blind"].get(d, 0) + 1
                for src, dst in (("tokens_in", "tin"), ("tokens_out", "tout"), ("tokens", "tok")):
                    try:
                        a[dst] += int(e.get(src) or 0)
                    except (TypeError, ValueError):
                        pass
                a["first"] = min(a["first"], ts)
                a["last"] = max(a["last"], ts)
                if d not in a["days"]:
                    a["days"].append(d)
    except OSError as e:
        out["errors"].append("%s: %s" % (f, e))
    out["logs"][f] = {"lines": seen, "matched": matched,
                      "bytes": os.path.getsize(f) if os.path.exists(f) else 0}
out["spend"] = agg
print("INVENTORY_JSON " + json.dumps(out))
'''


def _inventory_script(names=None, days=WINDOW_DAYS):
    """The droplet-side program. Built with .replace(), never %-formatting: it carries its own
    %-strings and a stray `%` here is a crash nobody sees until the remote end (class 44)."""
    return (_INVENTORY_PY.replace("__NAMES__", json.dumps(list(names or inference_key_vars())))
                         .replace("__DAYS__", str(int(days))))


def parse_inventory(out):
    """The JSON the droplet printed, or {"error": why}. The marker makes a half-run detectable:
    ssh's own error text is never mistaken for an answer (class 1)."""
    for line in (out or "").splitlines():
        if line.startswith("INVENTORY_JSON "):
            try:
                return json.loads(line[len("INVENTORY_JSON "):])
            except ValueError as e:
                return {"error": "inventory JSON did not parse: %s" % e}
    tail = (out or "").strip().splitlines()[-1:] or ["no output at all"]
    return {"error": "the droplet never printed the inventory marker - last line: %s" % tail[0][:160]}


def estate_inventory(days=WINDOW_DAYS):
    """ONE ssh session (class 43). Read-only. Never raises."""
    try:
        r = subprocess.run(SSH + ["%s@%s" % (USER, HOST), "python3 -"],
                           input=_inventory_script(days=days), capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
        return parse_inventory((r.stdout or "") + "\n" + (r.stderr or ""))
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, e)}


def reachable_without_proxy(ports):
    """True when a published port listens on a public address. 127.0.0.1 is the proxy's door."""
    for host_ip, _port, _inner in ports or []:
        if host_ip in ("", "0.0.0.0", "::"):
            return True
    return False


def price_row(model, row, prices=None):
    """(usd, how). MEASURED when the events carried cost; ESTIMATED from token counts and
    model_watch.PRICES; CEILING when only the call count is known. None when nothing is."""
    if row.get("usd_rows"):
        return float(row.get("usd") or 0.0), "measured"
    prices = _prices() if prices is None else prices
    p = prices.get(model)
    if p and (row.get("tin") or row.get("tout")):
        return (row["tin"] * p[0] + row["tout"] * p[1]) / 1e6, "estimated"
    if p and row.get("tok"):
        return row["tok"] * max(p) / 1e6, "ceiling (total tokens at the dearer rate)"
    if p and row.get("calls"):
        return row["calls"] * _UPPER_OUT_TOKENS * p[1] / 1e6, (
            "ceiling (%d out-tokens per call, input unknown)" % _UPPER_OUT_TOKENS)
    return None, "unpriced - %s is not in model_watch.PRICES" % model


def render_estate_inventory(inv):
    """Printed with the mechanism table: same question, every project."""
    print("\n" + "=" * 72)
    print("  EVERY PROJECT ON THE INVOICE  (derived from the droplet, %dd)" % WINDOW_DAYS)
    print("=" * 72)
    if inv.get("error"):
        print("  UNKNOWN, not zero - %s" % inv["error"])
        return
    for e in inv.get("errors") or []:
        print("  [!] %s" % e)

    holders = [c for c in inv.get("containers") or [] if c.get("keys")]
    fps = sorted({fp for c in holders for fp in c["keys"].values()})
    print("\n  1. WHO HOLDS AN INFERENCE KEY  (%d of %d containers; %d distinct key(s): %s)"
          % (len(holders), len(inv.get("containers") or []), len(fps), ", ".join(fps) or "-"))
    print("     %-20s %-14s %-9s %-14s %s" % ("container", "project", "state", "key sha256",
                                              "published"))
    exposed = []
    for c in sorted(holders, key=lambda x: (x.get("state") != "running", x.get("name"))):
        pub = ", ".join("%s:%s->%s" % tuple(p) for p in c.get("ports") or []) or "-"
        risky = c.get("state") == "running" and reachable_without_proxy(c.get("ports"))
        if risky:
            exposed.append(c["name"])
        print("     %-20s %-14s %-9s %-14s %s%s"
              % (c["name"][:20], (c.get("project") or "-")[:14], c.get("state"),
                 ",".join(sorted(set(c["keys"].values()))), pub,
                 "   <- reachable WITHOUT the proxy" if risky else ""))
    if len(fps) == 1 and len(holders) > 1:
        print("     ONE key across %d containers: DigitalOcean bills per key, so its invoice can"
              % len(holders))
        print("     never separate these projects. Only the evidence below can.")

    logs = inv.get("logs") or {}
    print("\n  2. EVENT LOGS READ  (%d, found through the containers' own mounts)" % len(logs))
    if not logs:
        print("     NONE - nothing below can be measured; every spender is UNKNOWN, not zero.")
    for f, m in sorted(logs.items()):
        print("     %-52s %6.0f MB  %9d lines  %6d model events"
              % (f[-52:], (m.get("bytes") or 0) / 1e6, m.get("lines") or 0, m.get("matched") or 0))

    spend = inv.get("spend") or {}
    print("\n  3. WHO SPENT IT  (evt=llm_call / evt=chat, last %d days)" % WINDOW_DAYS)
    if not spend:
        print("     no model events in any log read.")
    prices = _prices()
    rows, measured, estimated = [], 0.0, 0.0
    for key, r in spend.items():
        who, ev, model = (key.split("|") + ["", "", ""])[:3]
        usd, how = price_row(model, r, prices)
        rows.append((who, ev, model, r, usd, how))
        if usd is not None:
            if how == "measured":
                measured += usd
            else:
                estimated += usd
    print("     %-26s %-8s %-26s %6s %6s %5s %10s  %s"
          % ("service", "evt", "model", "calls", "ok", "days", "USD", "how"))
    for who, ev, model, r, usd, how in sorted(rows, key=lambda x: -(x[4] or 0)):
        print("     %-26s %-8s %-26s %6d %6d %5d %10s  %s"
              % (who[:26], ev, model[:26], r.get("calls") or 0, r.get("ok") or 0,
                 len(r.get("days") or []), ("%.4f" % usd) if usd is not None else "?", how))
    print("     " + "-" * 66)
    print("     measured from events  $%.4f   |   estimated/ceilings  $%.4f" % (measured, estimated))
    print("     (cybergod's own meter is the table above this one; it does not write these events)")

    if exposed:
        print("\n  [!] %s hold(s) the key, run, and publish a port on a public address." % ", ".join(exposed))
        print("      No hostname is needed to reach them. Check what they serve before anything else.")
    silent = [c["name"] for c in holders if c.get("state") == "running"
              and not any(c["name"].split("-")[0] in k for k in spend)]
    if silent:
        print("\n  [i] running key holders with NO model events in the window: %s" % ", ".join(silent))
        print("      Either idle, or calling without logging. This report cannot tell those apart.")


def _remote(args):
    cmd = SSH + ["%s@%s" % (USER, HOST), "docker exec %s python3 %s %s" % (CT, SCRIPT, args)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode:
        sys.exit("[X] remote read failed:\n%s" % (r.stderr.strip()[:500] or r.stdout.strip()[:500]))
    out = r.stdout
    objs = json_objects(out)
    # KEEP THE OTHER OBJECTS. This used to rfind('{\n  "ledger"') and return that alone, so
    # `--duplicates` sent the flag, the droplet did the work, and the answer was discarded on the
    # way home: the operator saw the ordinary report and not one word about duplicates. Class 34 -
    # follow the value end to end, assert it at each hop.
    _DUP[0] = next((j for j in objs if isinstance(j, dict) and "rows_to_delete" in j), None)
    for j in reversed(objs):                       # the report object is printed LAST
        if isinstance(j, dict) and "ledger" in j:
            return j
    sys.exit("[X] could not parse ledger output:\n%s" % out[:500])


def _local(path):
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "hermes-skills", "shodan-assessment", "scripts"))
    os.environ["COST_LEDGER"] = path
    import cost_ledger as L
    return {"ledger": L.LEDGER, "totals": L.totals(), "per_day": L.per_day(30),
            "per_company": L.per_company(50)}


def _ts(v):
    return datetime.datetime.utcfromtimestamp(float(v)).strftime("%Y-%m-%d %H:%M") if v else "-"


def render(d):
    t = d.get("totals") or {}
    n = t.get("assessments_total", 0)
    print("\n" + "=" * 64)
    print("  COLT ASSESSMENT COST LEDGER  (persistent — independent of Loki retention)")
    print("=" * 64)
    print("  ledger        : %s" % d.get("ledger"))
    print("  since         : %s  (first recorded assessment)" % _ts(t.get("first_ts")))
    print("  last run      : %s" % _ts(t.get("last_ts")))
    print("  " + "─" * 60)
    print("  LIFETIME COST : $%.4f   over %d assessment(s)" % (t.get("lifetime_usd", 0), n))
    print("  AVG / ASSESS  : $%.4f" % t.get("avg_usd", 0))
    print("  TOKENS        : %s in / %s out" % (f"{t.get('tokens_in_total',0):,}", f"{t.get('tokens_out_total',0):,}"))

    pd = d.get("per_day") or []
    if pd:
        print("\n  PER DAY")
        print("  %-12s %6s  %10s" % ("day", "runs", "cost USD"))
        for r in pd:
            print("  %-12s %6d  %10.4f" % (r["day"], r["runs"], r["cost_usd"] or 0))

    pc = d.get("per_company") or []
    if pc:
        print("\n  PER ASSESSMENT (by company)")
        print("  %-28s %6s %10s %10s   %s" % ("company", "runs", "cost USD", "avg USD", "last run"))
        for r in pc:
            print("  %-28s %6d %10.4f %10.4f   %s" % (
                (r["company"] or "?")[:28], r["runs"], r["cost_usd"] or 0, r["avg_usd"] or 0, _ts(r.get("last_ts"))))
    print("\n  Note: cost = AI inference (DeepSeek/QWEN) per assessment. Shodan plan and the droplet")
    print("        are flat subscriptions, not per-assessment, so they are not in this ledger.\n")


# ---------------------------------------------------------------------------------------------
# WHO IS CALLING THE MODELS WE NEVER CALL  (`python cost_report.py --trace`)
#
# On 2026-09-01 DO's Serverless Inference insights showed `deepseek-v4-pro-0813` and
# `glm-5.3-flash` consuming >96% of input and >98% of output tokens on the account. Neither model
# appears anywhere in this repository. The droplet hosts five containers from four projects and
# they share one DO account, so "not ours" was as far as reading our own code could get.
#
# THE MODEL NAME IS THE FINGERPRINT. A process that calls a model has that model's id somewhere:
# in its environment, in its code or config on disk, or in its logs. So this greps for the two ids
# across every container on both droplets, every mounted host path, and the local working copies.
#
# IT ALSO GROUPS CONTAINERS BY API-KEY FINGERPRINT, which is the question underneath the question:
# not "who called it" but "who CAN spend on this bill". The key value is never printed, only
# sha256[:8] and its length, so the grouping is visible and the secret is not.
#
# READ-ONLY. Every command below is an inspect, a grep or a log read.
TRACE_MODELS = [m.strip() for m in os.environ.get(
    "TRACE_MODELS", "deepseek-v4-pro,glm-5.3,glm-5,deepseek-v4").split(",") if m.strip()]

# Where a container keeps code. Grepping from / would walk /proc and every layer and take minutes.
TRACE_DIRS = "/app /opt /srv /code /usr/src /home /etc"


def _trace_script(pattern):
    return r"""
set +e
PAT='%s'
echo "#### CONTAINERS"
docker ps -a --format '{{.Names}}|{{.Image}}|{{.Status}}' 2>/dev/null
echo "#### KEYS"
for c in $(docker ps --format '{{.Names}}' 2>/dev/null); do
  docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" 2>/dev/null \
    | grep -E '^[A-Z_]*(API_KEY|INFERENCE_KEY|TOKEN)=' | while IFS= read -r kv; do
      n="${kv%%%%=*}"; v="${kv#*=}"
      [ -z "$v" ] && continue
      fp=$(printf '%%s' "$v" | sha256sum | cut -c1-8)
      echo "$c|$n|sha256:$fp|len=${#v}"
    done
done
echo "#### MODEL_ENV"
for c in $(docker ps --format '{{.Names}}' 2>/dev/null); do
  docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" 2>/dev/null \
    | grep -iE "$PAT|_MODEL=|MODELS=" | sed "s|^|$c\||"
done
echo "#### MODEL_FILES_IN_CONTAINERS"
for c in $(docker ps --format '{{.Names}}' 2>/dev/null); do
  docker exec "$c" sh -c "grep -rlI -E '$PAT' %s 2>/dev/null | head -6" 2>/dev/null \
    | sed "s|^|$c\||"
done
echo "#### MODEL_FILES_ON_HOST"
grep -rlI -E "$PAT" /opt /srv /root /etc 2>/dev/null | head -25
echo "#### MODEL_IN_LOGS_72H"
for c in $(docker ps --format '{{.Names}}' 2>/dev/null); do
  n=$(docker logs --since 72h "$c" 2>&1 | grep -icE "$PAT")
  [ "$n" != "0" ] && echo "$c|$n"
done
echo "#### INFERENCE_ENDPOINT_USERS"
for c in $(docker ps --format '{{.Names}}' 2>/dev/null); do
  h=$(docker exec "$c" sh -c "grep -rlI 'inference.do-ai' %s 2>/dev/null | head -3" 2>/dev/null)
  [ -n "$h" ] && echo "$c|$(echo $h | tr '\n' ' ')"
done
echo "#### STARTED"
# WHEN, not just what. The spike began on 08/31 against a flat baseline, so anything that started
# or restarted around then is a suspect and anything running untouched since 08/19 is much less
# likely to be it. A list of names cannot answer that; a list of start times can.
for c in $(docker ps -a --format '{{.Names}}' 2>/dev/null); do
  t=$(docker inspect -f '{{.State.StartedAt}}' "$c" 2>/dev/null)
  r=$(docker inspect -f '{{.RestartCount}}' "$c" 2>/dev/null)
  echo "$t|$c|restarts=$r"
done | sort -r
echo "#### OUTBOUND_NOW"
# Anything holding a connection to the inference endpoint RIGHT NOW. A live socket is proof of a
# caller in a way that a config file never is - which is the mistake that named the wrong project.
(ss -tnp 2>/dev/null || netstat -tnp 2>/dev/null) | grep -iE 'ESTAB' | head -20
echo "#### RECENT_LLM_LOGS"
for c in $(docker ps --format '{{.Names}}' 2>/dev/null); do
  docker logs --since 48h --timestamps "$c" 2>&1 \
    | grep -iE "$PAT|inference\.do-ai|chat/completions" | tail -4 | sed "s|^|$c\||"
done
""" % (pattern, TRACE_DIRS, TRACE_DIRS)


def trace_remote(host, label):
    try:
        from recover import ssh_script, sections
    except Exception as e:
        return {"error": "cannot import recover.py: %s" % e}
    # OVERRIDE THE MODULE ATTRIBUTE, NOT THE ENVIRONMENT.
    # recover.py does `HOST = os.environ.get("DROPLET_HOST", "64.225...")` at IMPORT time, so
    # setting the env var after importing it changes nothing. The first version did exactly that
    # and both calls went to production: the "STAGING" block in the 2026-09-01 output was a
    # verbatim duplicate of production, right down to an OUTBOUND_NOW listing 64.225.108.200.
    # Two identical blocks under different headings is worse than one, because it reads as
    # corroboration when it is the same measurement twice.
    import recover as _rc
    prev = _rc.HOST
    _rc.HOST = host
    try:
        # ssh_script returns (stdout, stderr, returncode) -- READ, not guessed. The first version
        # of this line assumed a bare string and "defended" with `isinstance(out, str)`, which is
        # not a defence: a tuple is truthy, so it sailed through to sections() and died on
        # 'tuple' object has no attribute 'splitlines'. Guessing a helper's contract and then
        # writing a guard around the guess is worse than reading six lines of the helper.
        out, err, rc = ssh_script(_trace_script("|".join(TRACE_MODELS)), timeout=300)
        if rc != 0 and not (out or "").strip():
            return {"error": "%s: ssh rc=%s %s" % (label, rc, (err or "").strip()[:140])}
        return sections(out or "")
    except Exception as e:
        return {"error": "%s: %s" % (label, str(e)[:160])}
    finally:
        _rc.HOST = prev


def trace_local(roots=None):
    """The operator suspected a LOCAL docker project. A machine he runs is as able to spend on
    that key as the droplet is, and it would leave no trace on either droplet at all."""
    import re
    hits = []
    pat = re.compile("|".join(re.escape(m) for m in TRACE_MODELS), re.I)
    skip = {"node_modules", ".git", "venv", ".venv", "__pycache__", "dist", "site-packages"}
    for root in (roots or [os.path.dirname(os.path.abspath(__file__))]):
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, files in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in skip]
            for f in files:
                if not f.endswith((".py", ".js", ".ts", ".json", ".yml", ".yaml", ".env",
                                   ".toml", ".sh", ".md", ".txt")) and "env" not in f.lower():
                    continue
                p = os.path.join(dirpath, f)
                try:
                    if os.path.getsize(p) > 2_000_000:
                        continue
                    with open(p, encoding="utf-8", errors="replace") as fh:
                        for i, line in enumerate(fh, 1):
                            if pat.search(line):
                                hits.append((p, i, line.strip()[:110]))
                                break
                except Exception:
                    pass
            if len(hits) > 200:
                return hits
    return hits


def render_trace(prod, stage, local, agents=None):
    print("\n" + "=" * 74)
    print("  WHO IS CALLING %s" % ", ".join(TRACE_MODELS))
    print("=" * 74)
    print("  The model id is the fingerprint: a process that calls a model carries its name in")
    print("  the environment, in code on disk, or in its logs. Read-only throughout.\n")

    for label, host, d in (("PRODUCTION", "64.225.108.200", prod),
                           ("STAGING", "165.245.244.174", stage)):
        print("  " + "-" * 70)
        print("  %s  %s" % (label, host))
        if not d or d.get("error"):
            print("    [!] %s" % ((d or {}).get("error") or "no data"))
            continue
        cs = [l for l in (d.get("CONTAINERS") or "").splitlines() if "|" in l]
        print("    containers: %s" % ", ".join(l.split("|")[0] for l in cs) or "none")

        # THE KEY GROUPING IS THE REAL ANSWER: not who called it, but who CAN spend on this bill.
        keys = {}
        for line in (d.get("KEYS") or "").splitlines():
            p = line.split("|")
            if len(p) >= 4:
                keys.setdefault(p[2], []).append("%s (%s)" % (p[0], p[1]))
        if keys:
            print("\n    API KEYS IN USE (value never printed, only its fingerprint)")
            for fp, who in sorted(keys.items(), key=lambda kv: -len(kv[1])):
                shared = "  <-- SHARED by %d containers" % len(who) if len(who) > 1 else ""
                print("      %s%s" % (fp, shared))
                for w in who:
                    print("          %s" % w)

        for sec, title in (("STARTED", "container start times (the spike began 08/31 - look here)"),
                           ("OUTBOUND_NOW", "live connections (a socket proves a caller, config does not)"),
                           ("RECENT_LLM_LOGS", "the last 48h of model traffic, with timestamps"),
                           ("MODEL_ENV", "the model id is in these containers' ENVIRONMENT"),
                           ("MODEL_FILES_IN_CONTAINERS", "...and in these files inside containers"),
                           ("MODEL_FILES_ON_HOST", "...and in these files on the host"),
                           ("MODEL_IN_LOGS_72H", "...and appears this many times in 72h of logs"),
                           ("INFERENCE_ENDPOINT_USERS", "containers that reference the endpoint")):
            body = [l for l in (d.get(sec) or "").splitlines() if l.strip()]
            if body:
                print("\n    %s" % title.upper())
                for l in body[:14]:
                    print("      %s" % l[:110])
            elif sec in ("OUTBOUND_NOW", "RECENT_LLM_LOGS"):
                # AN EMPTY DECISIVE SECTION IS A FINDING, NOT AN ABSENCE TO HIDE. Silently
                # omitting it makes "nothing is calling models here" indistinguishable from "the
                # check did not run", which is the logship defect in miniature.
                print("\n    %s" % title.upper())
                print("      NONE. That is evidence: no model traffic seen on this box.")

    print("\n  " + "-" * 70)
    print("  CONFIGURED TO USE THESE MODELS (source only - NOT proof anything ran)")
    print("  A file naming a model says the project COULD call it. It does not say a process did.")
    print("  On 2026-09-01 that distinction was got wrong here: jobhuntwow was named from its")
    print("  config, and the operator then showed that Docker Desktop was not even running.")
    if not local:
        print("    no reference to those models in the local working copies")
    else:
        for p, i, line in local[:20]:
            print("    %s:%d" % (p, i))
            print("        %s" % line)
    print()
    if agents is not None:
        print("  " + "-" * 70)
        print("  DIGITALOCEAN AGENT PLATFORM (runs on DO's side - invisible to any code scan)")
        for k in ("agents", "model_keys"):
            if agents.get(k + "_error"):
                print("    [!] %-11s could not be read: %s" % (k, agents[k + "_error"]))
                continue
            d = agents.get(k) or {}
            items = d.get(k) or d.get("agents") or d.get("api_key_infos") or []
            if not items:
                print("    %-11s none on this account" % k)
            else:
                print("    %-11s %d found" % (k, len(items)))
                for it in items[:10]:
                    print("      %s  created=%s" % (str(it.get("name") or it.get("uuid"))[:40],
                                                    str(it.get("created_at"))[:19]))
        print()

    print("  " + "=" * 68)
    print("  HOW TO ACTUALLY SETTLE THIS")
    print()
    print("  If the key table above shows ONE fingerprint across several containers, then DO's")
    print("  per-key usage page CANNOT separate them either - every project is the same key, so")
    print("  the vendor sees one caller. That is the real reason this is hard to attribute, and")
    print("  no amount of grepping will fix it.")
    print()
    print("    1. Issue a SEPARATE model access key per project (DO -> Serverless Inference ->")
    print("       Manage -> model access keys), put each in that project's env, and redeploy.")
    print("       Within hours the Insights page attributes spend by key, permanently.")
    print("    2. Until then, DO -> Agent Platform in the console: an agent there runs on DO's")
    print("       infrastructure and appears nowhere in this output except the section above.")
    print("    3. A key you cannot account for should be REVOKED, not investigated further.")
    print()
    print("  Everything this script gathers is weaker than the vendor's own per-key record.\n")


def meter_report():
    """Per-caller AI spend from the droplet's llm_meter. READ-ONLY, one ssh session.

    This is the half that names WHO. Until 2026-09-01 the answer to "which part of the system is
    spending the money" did not exist anywhere, because only assessments were counted.
    """
    cmd = SSH + ["%s@%s" % (USER, HOST),
                 "docker exec %s python3 /opt/shodan-skill/scripts/llm_meter.py 30" % CT]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=60)
    if r.returncode:
        return {"error": (r.stderr or r.stdout).strip()[:200] or "remote read failed"}
    try:
        return json.loads(r.stdout[r.stdout.index("{"):])
    except Exception:
        return {"error": "could not parse the meter output"}


# EVERY MECHANISM THAT SPENDS ON THE FOUR MODELS, and what makes it fire.
#
# The operator's point, 6 Dec 2026: "except for assessments we have release notes and all the
# perseus AI SOC is using also our AI models". He is right and the report led with the wrong
# number — an ASSESSMENT ledger headline ($3.41 lifetime) above a meter whose single biggest
# spender is perseus-incident, which is not an assessment at all.
#
# `what` is knowledge and cannot be derived from the meter, so it lives here — but this table is
# NEVER the list of mechanisms. The meter's own per-caller rows are, and anything it reports that
# is missing here is printed as UNKNOWN rather than dropped (class 1: silence is not absence).
# Keys match `enrich._caller()`: an explicit `LLM_CALLER` (see `enrich.as_caller`) or the script
# name for a process that runs one job.
# ---------------------------------------------------------------------------------------------
# THE SPENDERS THE METER CANNOT SEE
#
# MECHANISMS below explains the callers the meter DID report. That is a different set from "every
# place this estate spends money on the four models", and until 2026-12-06 the report printed a
# TOTAL over the first set and let it read as the second. `enrich._call` is the metered
# chokepoint, so anything that POSTs to the inference endpoint itself is invisible to
# `llm_meter`, invisible to `allow()` (so no budget stops it), and absent from the table -- and
# its absence looked like a zero, not like a gap.
#
# DERIVED, NEVER LISTED (class 35). A hand-written list of unmetered callers would be wrong the
# first time somebody adds a fifth one. This walks the tree, finds every file that reaches the DO
# inference endpoint, and sorts them by whether they go through the chokepoint.
_LLM_ENDPOINT = ("inference.do-ai.run", "OPENAI_BASE_URL", "DO_MODEL_ACCESS", "MODEL_ACCESS_KEY")
_OWN_HTTP = ("urllib.request", "requests.post", "HTTPSConnection", "http.client", "OpenAI(")
# jobhuntwow-app is a SEPARATE project with its own ship command, so its source is not scanned here
# - but it does NOT have its own key. MEASURED 6 Dec 2026: OPENAI_API_KEY and DO_INFERENCE_KEY are
# one credential (set_secret.TWINS, sha256 b4bb02748df6) across colt-web, colt-cassandra and
# jhw-web. This comment said "its own key" until then. Cross-project spend is counted from the
# droplet by estate_inventory(), not by scanning other repos. shodan-out is scratch; venv and
# node_modules are not ours.
_SCAN_SKIP = ("venv", ".venv", "node_modules", "jobhuntwow-app", "shodan-out", ".git",
              "__pycache__", "tests")


def llm_call_sites(root=None):
    """Every file in THIS project that can reach the DO inference endpoint, classified.

    -> list of {"path", "metered", "own_http", "shipped"} sorted by path. `metered` means it goes
    through `enrich._call`, which is where llm_meter and the budget live. `shipped` means the file
    runs by itself on the droplet (a container image or a systemd unit references it), as opposed
    to an operator tool that only spends when somebody runs it -- the distinction between a daily
    cost and a cost you chose.
    """
    root = root or os.path.dirname(os.path.abspath(__file__))
    # What is shipped: derived from the files that do the shipping, not from a list here.
    shipped_text = ""
    for rel in ("docker-compose.yml", "deploy.py", "deploy/", ".github/workflows/"):
        p = os.path.join(root, rel)
        if os.path.isdir(p):
            for d, _dirs, fs in os.walk(p):
                for f in fs:
                    if f.endswith((".yml", ".yaml", ".py", ".service", ".timer")):
                        try:
                            shipped_text += open(os.path.join(d, f), encoding="utf-8",
                                                 errors="replace").read()
                        except OSError:
                            pass
        elif os.path.isfile(p):
            try:
                shipped_text += open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                pass

    out = []
    for d, dirs, fs in os.walk(root):
        dirs[:] = [x for x in dirs if x not in _SCAN_SKIP]
        for f in fs:
            if not f.endswith(".py"):
                continue
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root).replace("\\", "/")
            try:
                src = open(p, encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if not any(k in src for k in _LLM_ENDPOINT):
                continue
            if rel == "cost_report.py":
                continue                       # this file NAMES the endpoint; it never calls it
            metered = "_call(" in src and ("import enrich" in src or "enrich as" in src)
            own = any(k in src for k in _OWN_HTTP)
            # enrich.py IS the chokepoint: it defines _call, and llm_meter sits inside it. Its own
            # HTTP is the metered path, so scoring it "unmetered" would report the meter itself as
            # the gap -- and then the one file that CANNOT be the gap would head the list.
            if "def _call(" in src and "llm_meter" in src:
                metered, own = True, False
            if not (metered or own):
                continue                       # reads the config, spends nothing
            # A container's Dockerfile sits beside its code; a systemd unit names the script.
            folder = rel.split("/")[0]
            shipped = (os.path.basename(rel) in shipped_text or folder in shipped_text
                       or os.path.isfile(os.path.join(d, "Dockerfile")))
            out.append({"path": rel, "metered": bool(metered), "own_http": bool(own),
                        "shipped": bool(shipped)})
    return sorted(out, key=lambda r: r["path"])


def unmetered_spenders(root=None):
    """The subset of llm_call_sites() that never passes the meter. These are the gap."""
    return [r for r in llm_call_sites(root) if not r["metered"]]


MECHANISMS = {
    "perseus-incident":    ("AI SOC - live incident panel", "every 10 min (144/day)",
                            "12 incidents + $0.30/day"),
    "perseus-rule-review": ("AI SOC - weekly re-vet of live rules", "Sun 05:20", "within $3.00/day"),
    "run_assessment":      ("customer assessment - finding write-ups", "per run you start",
                            "ENRICH_BUDGET_S 380s"),
    "enrich":              ("assessment enrichment called directly", "per run", "same budget"),
    "author_geopol":       ("geopolitical report prose", "per run", "same budget"),
    "audit_fp":            ("false-positive auditor over a finished estate", "per run", "advisory"),
    "release_notes":       ("four models write the release notes", "every release", "-"),
    "release-notes":       ("four models write the release notes (in-app)", "every release", "-"),
    "shield-panel":        ("defence - four-vendor view of blocked traffic", "panel refresh", "-"),
    "attack-digest":       ("defence - digest of unknown paths seen", "digest loop", "-"),
    "dealreg-panel":       ("channel - duplicate deal registration check", "per submission",
                            "5 comparisons"),
    "assistant":           ("the in-app assistant answering a person", "per question", "-"),
    "modelcheck":          ("chain health probe before a ship", "every ship", "1 token each"),
    "model_watch":         ("model availability watch", "scheduled", "1 token each"),
    "compare_models":      ("manual bake-off", "only when you run it", "-"),
}

# A caller that names the PROCESS instead of the job. These are not mechanisms; they are the
# absence of a label, and they must be called out rather than listed as if they explained anything.
_PROCESS_NAMES = {"uvicorn", "python", "python3", "gunicorn", "unknown", "hub", "main", "-", ""}


def mechanisms(meter):
    """Join the meter's per-caller rows to what each mechanism IS.  -> list of rows + totals.

    Returns (rows, total_usd, unlabelled_usd). Every row the meter produced appears exactly once:
    known ones annotated, unknown ones marked, process-name buckets flagged as unattributed.
    """
    rows, total, unlabelled = [], 0.0, 0.0
    for c in (meter.get("per_caller") or []):
        name = str(c.get("caller") or "").strip()
        usd = float(c.get("usd") or 0.0)
        total += usd
        if name.lower() in _PROCESS_NAMES:
            what, when, cap, kind = ("NOT A MECHANISM - the process name", "-", "-", "unlabelled")
            unlabelled += usd
        elif name in MECHANISMS:
            what, when, cap = MECHANISMS[name]
            kind = "known"
        else:
            what, when, cap, kind = ("UNKNOWN - not in MECHANISMS", "?", "?", "unknown")
        rows.append({"caller": name, "calls": int(c.get("calls") or 0), "usd": usd,
                     "what": what, "when": when, "cap": cap, "kind": kind})
    return rows, total, unlabelled


def render_mechanisms(meter, days=30, estate=None):
    """The deep dive: every place the four models are used, what fires it, and what it costs."""
    print("\n" + "=" * 72)
    print("  WHERE THE FOUR MODELS ARE USED  (every mechanism, not just assessments)")
    print("=" * 72)
    if meter.get("error") or not meter.get("per_caller"):
        print("  no meter data - nothing can be attributed to a mechanism from here.")
        return
    rows, total, unlabelled = mechanisms(meter)
    print("  %-21s %6s %9s %8s %7s  %s" % ("mechanism", "calls", "USD/30d", "USD/day", "share",
                                           "what fires it"))
    for r in sorted(rows, key=lambda x: -x["usd"]):
        share = (100.0 * r["usd"] / total) if total else 0.0
        print("  %-21s %6d %9.4f %8.4f %6.1f%%  %s"
              % (r["caller"][:21], r["calls"], r["usd"], r["usd"] / max(1, days), share, r["when"]))
        print("  %-21s %34s  %s" % ("", "", r["what"]))
    print("  " + "-" * 68)
    print("  %-21s %6s %9.4f %8.4f" % ("TOTAL (all mechanisms)", "",
                                       total, total / max(1, days)))
    # THE HEADLINE THE REPORT USED TO BURY. The assessment ledger is one mechanism among many, and
    # leading with it understated the AI SOC, which is usually the biggest spender here.
    soc = sum(r["usd"] for r in rows if r["caller"].startswith("perseus"))
    ass = sum(r["usd"] for r in rows if r["caller"] in ("run_assessment", "enrich",
                                                        "author_geopol", "audit_fp"))
    if total:
        print("    AI SOC (perseus)      $%.4f  %4.1f%%" % (soc, 100.0 * soc / total))
        print("    customer assessments  $%.4f  %4.1f%%" % (ass, 100.0 * ass / total))
        print("    everything else       $%.4f  %4.1f%%"
              % (total - soc - ass, 100.0 * (total - soc - ass) / total))
    if unlabelled:
        print("\n  [!] $%.4f (%.0f%%) is filed under a PROCESS NAME, not a mechanism."
              % (unlabelled, 100.0 * unlabelled / total if total else 0))
        print("      Those calls happened inside the web container and did not set LLM_CALLER, so")
        print("      the panels, digests and the assistant are indistinguishable from each other.")
        print("      `enrich.as_caller(\"<name>\")` at the call site is what splits them.")
    unknown = [r["caller"] for r in rows if r["kind"] == "unknown"]
    if unknown:
        print("\n  [!] caller(s) the meter reports but MECHANISMS does not describe: %s"
              % ", ".join(unknown))
        print("      A spender nobody can name is the first thing to look at on a surprise bill.")
    render_unmetered()
    # SAME QUESTION, SECOND PROJECT. Not behind a flag: a report that answers "where did the
    # money go" over one project's books while another bills the same account is not incomplete,
    # it is wrong, and it reads as complete either way.
    # ONE SNAPSHOT (class 56): main() reads the droplet once and hands the same answer to this
    # table and to the verdict, so the two can never describe different moments.
    if estate is not None:
        render_estate_inventory(estate)


def render_unmetered():
    """The spenders the table above STRUCTURALLY cannot show. Printed with it, always.

    Everything above is a join onto what `llm_meter` recorded, and llm_meter lives inside
    `enrich._call`. A file that POSTs to the inference endpoint itself therefore contributes to
    the invoice and contributes NOTHING to that table -- and until 2026-12-06 the table's TOTAL
    line was the last thing printed, so a partial sum read as the whole bill. The operator was
    comparing it against a balance that drains faster and asking which of the two was lying.
    Neither was: they measure different sets.

    This is defect class 1 one level up. The check could not see part of its subject, and the part
    it could not see rendered as a zero instead of as a gap.
    """
    try:
        sites = llm_call_sites()
    except Exception as e:                     # a report that cannot scan must say so, not omit
        print("\n  [!] could not scan the tree for unmetered spenders: %s" % e)
        return
    gap = [r for r in sites if not r["metered"]]
    print("\n  " + "-" * 68)
    print("  SPENDERS THIS TABLE CANNOT SEE  (derived from the tree, %d of %d call sites)"
          % (len(gap), len(sites)))
    if not gap:
        print("    none - every call site reaches enrich._call, so the total above is the bill.")
        return
    print("    These POST to the inference endpoint directly, so they bypass llm_meter AND the")
    print("    budget check in allow(). Their cost is real and is NOT in the total above.")
    for r in sorted(gap, key=lambda x: (not x["shipped"], x["path"])):
        print("      %-56s %s" % (r["path"],
                                  "RUNS BY ITSELF - daily cost" if r["shipped"]
                                  else "operator-run - costs only when you run it"))
    n_shipped = sum(1 for r in gap if r["shipped"])
    if n_shipped:
        print("    %d of them run unattended. Until they are routed through enrich._call, the"
              % n_shipped)
        print("    honest reading of the total above is a FLOOR, never the bill.")


def render_spend(do, meter, ledger):
    """DO's own numbers, ours, and THE GAP BETWEEN THEM.

    Printing either side alone is what turned this into two days of guessing: the ledger said
    under a dollar, the bank said fifteen euros, and nothing put the two on the same page.
    """
    print("\n" + "=" * 72)
    print("  DIGITALOCEAN SPEND  (the vendor's own numbers, read-only)")
    print("=" * 72)
    if _TOKEN_SOURCE[0]:
        print("  token read from     : %s" % _TOKEN_SOURCE[0])
    if _CONTAINER_TOKEN[0]:
        # THE ALARM'S OWN HEALTH, on the one report that is about spend. A watchdog nobody has
        # seen working is off (class 53), and this one was off for months without saying so.
        print("  spend_watch arming  : %s" % _CONTAINER_TOKEN[0])
    if not do:
        # NAME WHERE IT LOOKED (class 26). This used to say "no DO_API_TOKEN - mint one", and the
        # token had been deployed on the droplet for months: the script searched only the
        # operator's PC, so it was reporting its own blindness as his outstanding task. It now
        # searches the droplet too, and when it still finds nothing it says exactly which homes
        # were read rather than prescribing a fix for a problem that may not exist.
        print("  SKIPPED - %s" % (_TOKEN_SOURCE[0] or "DO_API_TOKEN not found"))
        print("  Looked in: this shell's environment; local golive.secrets.env / .do.env /")
        print("             assess-bot/.env; then on the droplet: %s"
              % ", ".join(_remote_env_files() or ["(could not derive)"]))
        print("  If it is genuinely absent, mint a READ-scoped token at")
        print("  https://cloud.digitalocean.com/account/api/tokens and `python set_secret.py "
              "DO_API_TOKEN` writes it to every home.")
    else:
        b = do.get("balance") or {}
        if b:
            print("  account balance      : %s" % b.get("account_balance"))
            print("  month to date usage  : %s   (as at %s)"
                  % (b.get("month_to_date_usage"), b.get("generated_at")))
        for k in ("balance_error", "invoice_error", "history_error"):
            if do.get(k):
                print("  [!] %-18s %s" % (k.replace("_error", ""), do[k]))
        cur = do.get("current_period") or {}
        if cur.get("amount") is not None:
            print("\n  CURRENT PERIOD %s : %s" % (cur.get("period") or "", cur.get("amount")))
        rows = do.get("by_product") or []
        if rows:
            print("  %-46s %12s" % ("product", "USD"))
            for name, amt in rows:
                mark = "  <-- AI" if _is_ai(name) else ""
                print("  %-46s %12.2f%s" % (name[:46], amt, mark))
        items = do.get("ai_items") or []
        if items:
            print("\n  AI LINE ITEMS THIS PERIOD (DigitalOcean's own split - per key and per model)")
            for prod, desc, amt in items[:20]:
                print("    %10.4f  %-22s %s" % (amt, prod[:22], desc[:80]))
        for inv in (do.get("previous_invoices") or []):
            print("\n  PREVIOUS %s : %s" % (inv.get("period") or "", inv.get("amount")))
            for prod, desc, amt in (inv.get("ai_items") or [])[:12]:
                print("    AI %10.4f  %-20s %s" % (amt, prod[:20], desc[:76]))
            for name, amt in (inv.get("by_product") or [])[:8]:
                print("    %-44s %12.2f%s" % (name[:44], amt, "  <-- AI" if _is_ai(name) else ""))
        hist = do.get("history") or []
        if hist:
            print("\n  RECENT BILLING EVENTS (the $5 auto-recharges show up here)")
            for x in hist[:10]:
                print("    %-12s %-10s %10s  %s" % (str(x.get("date"))[:10], str(x.get("type"))[:10],
                                                    x.get("amount"), str(x.get("description"))[:44]))

    print("\n" + "=" * 72)
    print("  WHAT WE CAN ACCOUNT FOR  (our own meter, per caller)")
    print("=" * 72)
    if meter.get("error"):
        print("  [!] %s" % meter["error"])
    elif not meter.get("per_caller"):
        print("  no calls recorded yet. The meter starts counting from the deploy that added it,")
        print("  so it CANNOT explain spend that happened before then - only the DO invoice can.")
    else:
        print("  cap $%.2f/day   today $%.4f   meter healthy: %s"
              % (meter.get("cap_usd", 0), meter.get("today_usd") or 0, meter.get("healthy")))
        print("\n  BY CALLER (30d)")
        print("  %-24s %8s %12s" % ("caller", "calls", "USD"))
        for c in meter["per_caller"]:
            print("  %-24s %8d %12.4f" % (c["caller"][:24], c["calls"], c["usd"]))
        print("\n  BY MODEL (30d)")
        for m in meter.get("per_model", []):
            print("  %-24s %8d %12.4f" % (m["model"][:24], m["calls"], m["usd"]))
        pd = meter.get("per_day") or []
        if pd:
            print("\n  PER DAY")
            for r in pd[-14:]:
                print("  %-12s %6d calls  $%8.4f  (%s out)" % (r["day"], r["calls"], r["usd"],
                                                               f"{r['tout']:,}"))
        worst = meter.get("most_expensive_calls") or []
        if worst:
            print("\n  MOST EXPENSIVE SINGLE CALLS - a runaway prompt shows up here first")
            for w in worst[:5]:
                print("    $%.4f  %-20s %-20s %s out"
                      % (w["usd"], w["caller"][:20], w["model"][:20], f"{w['tout']:,}"))

    # THE RECONCILIATION moved to render_reconciliation(): it compared a calendar month with a
    # rolling 30 days, and one project's meter with a key four projects share (6 Dec 2026).
    print()


# =================================================================================================
# THE RECONCILIATION - "are we being overcharged, or is somebody else using our key?"
#
# One question, asked the only way that can answer it: DigitalOcean's AI charge for a period,
# against EVERYTHING we measured over the SAME period, from every source.
#
# Until 6 Dec 2026 this compared DO's CALENDAR-MONTH charge with our ROLLING-30-DAY meter (two
# different periods, so the gap described when we started looking - class 31), and it compared it
# with cybergod's meter alone while jobhuntwow and Cassandra bill the SAME key. Either
# fault on its own made "UNEXPLAINED" a meaningless number.
#
# FOUR VERDICTS, and only four:
#   MATCH        DO's charge is within tolerance of what we measured.
#   AHEAD        we measured MORE than DO billed, beyond tolerance: invoice lag or our list-rate
#                estimate of cached input. Said, never alarmed, never passed as MATCH.
#   EXPLAINABLE  the gap is larger, but no larger than the CEILING our own unpriced callers could
#                have spent (calls we logged without a token count). Our blind spot, not a thief:
#                the repair is to meter them.
#   UNEXPLAINED  DO charged more than everything we measured AND everything we could have spent
#                unmeasured. Either DO overcharged, or something we do not run holds the key.
#                This is the alarm. It names both candidates and the evidence for each.
#   UNKNOWN      one side could not be measured. NEVER rendered as a zero or a pass (class 1).
TOLERANCE_USD = 0.50       # absolute floor: DO rounds, and a day of lag is a few cents
TOLERANCE_FRAC = 0.20      # relative: inference billing posts with a delay of hours


def period_start(today=None):
    """First day of the current UTC month as YYYY-MM-DD - DigitalOcean's billing period."""
    t = today or datetime.datetime.now(datetime.timezone.utc).date()
    return "%04d-%02d-01" % (t.year, t.month)


def measured_in_period(meter, inv, since_day, prices=None):
    """Everything we measured from since_day on, by source. Pure, so the test needs no network.

    -> {"meter", "events", "estimated", "ceiling", "unpriced_calls", "by_service", "sources"}
    `meter`     cybergod's llm_meter (enrich._call), per_day rows.
    `events`    cost carried on evt=llm_call lines (jobhuntwow) - MEASURED by the caller itself.
    `estimated` the API's own token counts x model_watch.PRICES, for calls whose caller had no
                rate for the model (priced=false). Measured tokens, our price table.
    `ceiling` the most our UNPRICED callers could have spent: calls with no cost on the event,
              priced at max_tokens out at the model's output rate. A bound, never a measurement.
    """
    out = {"meter": 0.0, "events": 0.0, "estimated": 0.0,
           "ceiling": 0.0, "unpriced_calls": 0, "sources": []}
    if not (meter or {}).get("error"):
        out["meter"] = sum(float(r.get("usd") or 0) for r in (meter or {}).get("per_day") or []
                           if str(r.get("day") or "") >= since_day)
        out["sources"].append("cybergod llm_meter")
    prices = _prices() if prices is None else prices
    out["by_service"] = {}
    if out["meter"]:
        out["by_service"]["cybergod (llm_meter)"] = out["meter"]
    for key, r in ((inv or {}).get("spend") or {}).items():
        model = (key.split("|") + ["", "", ""])[2]
        svc = key.split("|")[0].split("/")[0]
        _ev = sum(float(v) for d, v in (r.get("day_usd") or {}).items() if d >= since_day)
        out["events"] += _ev
        _before = out["estimated"]
        if "day_blind" in r or "day_tin" in r:
            # The inventory split the calls (see the agent): tokened ones are ESTIMATED from the
            # API's token counts x model_watch.PRICES, blind ones raise the ceiling.
            tin = sum(int(v) for d, v in (r.get("day_tin") or {}).items() if d >= since_day)
            tout = sum(int(v) for d, v in (r.get("day_tout") or {}).items() if d >= since_day)
            if tin or tout:
                p = _rate(prices, model) or _dearest(prices)
                if p:
                    out["estimated"] += (tin * p[0] + tout * p[1]) / 1e6
            blind = sum(int(v) for d, v in (r.get("day_blind") or {}).items() if d >= since_day)
            if blind:
                out["unpriced_calls"] += blind
                usd, _how = price_row(model, {"calls": blind}, prices)
                out["ceiling"] += usd or 0.0
        elif not r.get("usd_rows"):
            calls = sum(int(v) for d, v in (r.get("day_calls") or {}).items() if d >= since_day)
            if calls:
                out["unpriced_calls"] += calls
                usd, _how = price_row(model, {"calls": calls}, prices)
                out["ceiling"] += usd or 0.0
        out["by_service"][svc] = (out["by_service"].get(svc, 0.0) + _ev
                                  + out["estimated"] - _before)
    if (inv or {}).get("spend") is not None and not (inv or {}).get("error"):
        out["sources"].append("events.log (%d log file(s))" % len((inv or {}).get("logs") or {}))
    return out


def _rate(prices, model):
    """Exact id first, then the longest price key the id starts with: a snapshot suffix
    (typesafe-jev-1.13.0, deepseek-v4.1-flash-1214) is the same product at the same rate."""
    if model in prices:
        return prices[model]
    keys = sorted((k for k in prices if str(model).startswith(k)), key=len, reverse=True)
    return prices[keys[0]] if keys else None


def _dearest(prices):
    """The dearest (in, out) rate we know: an unknown model is never priced cheap (CLAUDE.md)."""
    if not prices:
        return None
    return (max(p[0] for p in prices.values()), max(p[1] for p in prices.values()))


def reconcile(do_ai, measured):
    """(verdict, gap). Pure. The thresholds live above, in one place.

    `estimated` (API token counts x our price table) counts as accounted: the tokens are the
    API's own measurement, only the rate is ours, and the rate table is DO's published one."""
    if do_ai is None:
        return "UNKNOWN", None
    accounted = measured["meter"] + measured["events"] + measured.get("estimated", 0.0)
    gap = do_ai - accounted
    tol = max(TOLERANCE_USD, do_ai * TOLERANCE_FRAC)
    # AHEAD, NOT MATCH (19 Dec 2026). The first run after tokens were priced read MATCH with a gap
    # of -$10.46: we "measured" $40 against a $29.58 invoice. A check that cannot tell agreement
    # from a 35% overshoot is decoration (class 3). Measuring MORE than DO billed is not a theft
    # signal, so it does not alarm: the invoice preview lags by days, and DO bills cached input
    # at a fraction of the list rate our estimate uses. But it is said, not passed.
    if gap < -tol:
        return "AHEAD", gap
    if gap <= tol:
        return "MATCH", gap
    if gap <= measured["ceiling"] + TOLERANCE_USD:
        return "EXPLAINABLE", gap
    return "UNEXPLAINED", gap


def render_bill(do):
    """THE WHOLE BILL, per month, per product - the question behind "why do we keep topping up".

    Added 7 Dec 2026. The reconciliation compares only the AI line, and the operator's question was
    about the money leaving his card. The November invoice answered it: $76.08 of usage, of which
    AI was $2.34 (3%), paid from a SEPARATE prepaid "Agent and Inference Balance"; the card paid
    $73.74 for two droplets, patchwatch snapshots and Spaces. A report that shows only the 3% makes
    the other 97% invisible, which is how a day went on the wrong line. Returns the rows it printed
    so the caller (and the tests) can see what was measured; [] when DO could not be read.
    """
    print("\n" + "=" * 72)
    print("THE WHOLE DIGITALOCEAN BILL, BY PRODUCT (DigitalOcean's own numbers)")
    print("=" * 72)
    if not do:
        print("  UNKNOWN - no DO_API_TOKEN, so the bill could not be read")
        return []
    months = []
    cur = do.get("current_period") or {}
    if do.get("by_product"):
        months.append(("%s (so far)" % (cur.get("period") or "this month"), do["by_product"],
                       do.get("ai_items") or []))
    for inv in (do.get("previous_invoices") or []):
        if inv.get("by_product"):
            months.append((inv.get("period") or "?", inv["by_product"], inv.get("ai_items") or []))
    if not months:
        print("  UNKNOWN - %s" % (do.get("invoice_error") or "no product breakdown returned"))
        return []
    out = []
    for label, rows, ai_items in months:
        total = sum(a for _n, a in rows)
        ai = sum(a for n, a in rows if _is_ai(n))
        print("  %-22s total $%8.2f   AI $%6.2f (%.0f%%)"
              % (label, total, ai, (100.0 * ai / total) if total else 0.0))
        for name, amt in rows:
            print("      %-40s $%8.2f%s" % (name[:40], amt, "  <-- AI" if _is_ai(name) else ""))
        # WHICH KEY SPENT IT. The November invoice named three keys; only one is on our droplet.
        # A key that spends and is not ours is the question this section exists to answer.
        for prod, desc, amt in ai_items[:12]:
            print("        AI %8.4f  %-24s %s" % (amt, prod[:24], desc[:60]))
        out.append((label, total, ai))
    # THE INVOICE PREVIEW LAGS THE MONEY. On 6 Dec 2026 the preview said $0.44 of AI for the month
    # while DigitalOcean's own reload e-mails showed the AI balance falling $5.09 -> $3.10 between
    # 3 Dec 13:42 and 6 Dec 01:44 UTC - $1.99 in 60 hours. The reload e-mails are what left the
    # card; read them before calling any comparison against the preview a MATCH.
    print("  NOTE: the preview can lag the prepaid AI balance by days. The AI balance reloads")
    print("        (Gmail: 'We topped up your Inference & Agents balance') are the money that left.")
    hist = do.get("history") or []
    if hist:
        print("  payments and top-ups DigitalOcean recorded:")
        for x in hist[:10]:
            print("      %-10s %-10s %10s  %s" % (str(x.get("date"))[:10], str(x.get("type"))[:10],
                                                 x.get("amount"), str(x.get("description"))[:40]))
    return out


def render_reconciliation(do, meter, inv, today=None):
    """KISS: the verdict on the first line at column zero (class 6), the arithmetic under it."""
    since = period_start(today)
    do_ai = (sum(a for n, a in (do.get("by_product") or []) if _is_ai(n))
             if do and do.get("by_product") is not None and not do.get("invoice_error") else None)
    m = measured_in_period(meter, inv, since)
    verdict, gap = reconcile(do_ai, m)
    print("\n" + "=" * 72)
    print("VERDICT: %s" % verdict)
    print("=" * 72)
    print("  period                      : %s .. today (DigitalOcean's billing period)" % since)
    print("  DO AI, invoice PREVIEW     : %s" % ("$%.4f" % do_ai if do_ai is not None else
                                                 "UNKNOWN - %s" % ((do or {}).get("invoice_error")
                                                                   or "no DO_API_TOKEN")))
    print("  our meter (cybergod)        : $%.4f" % m["meter"])
    print("  our events (other projects) : $%.4f" % m["events"])
    print("  priced from token counts    : $%.4f   (calls whose caller had no rate for the model)"
          % m.get("estimated", 0.0))
    print("  unpriced calls we logged    : %d   (ceiling $%.4f)" % (m["unpriced_calls"], m["ceiling"]))
    if gap is not None:
        print("  gap (DO minus measured)     : $%.4f" % gap)
    # WHO SPENT IT. The operator's question is "which project", and the arithmetic above answers
    # only "how much". Largest first; a project with $0 measured is still listed if it logged calls.
    _bs = sorted((m.get("by_service") or {}).items(), key=lambda kv: -kv[1])
    if _bs:
        print("  by project (measured + priced from tokens, this period):")
        for svc, usd in _bs:
            print("    %-28s $%8.4f" % (svc[:28], usd))
    if verdict == "UNEXPLAINED":
        print("\n  DigitalOcean charged more than everything we measured AND everything our own")
        print("  unmetered callers could have spent. Two candidates, in the order to check:")
        print("    1. something we do not run holds the key - see WHO HOLDS AN INFERENCE KEY above,")
        print("       then any copy of the key OUTSIDE this droplet (old projects, other machines)")
        print("    2. DigitalOcean billed for usage that did not happen - the invoice line items")
        print("       above are the evidence for a support ticket")
    elif verdict == "EXPLAINABLE":
        print("\n  The gap fits inside what our own UNMETERED callers could have spent. Not a thief")
        print("  - a blind spot. Meter them and this becomes MATCH or UNEXPLAINED, never a guess.")
    elif verdict == "AHEAD":
        print("\n  We measured MORE than DigitalOcean has billed so far. Not a theft signal. Two")
        print("  causes, both expected: the invoice PREVIEW lags by days, and DO bills cached input")
        print("  tokens at a fraction of the list rate the token estimate uses. If it persists")
        print("  into the next month's FINAL invoice, the price table is wrong - fix model_watch.PRICES.")
    elif verdict == "UNKNOWN":
        print("\n  One side could not be measured. This is NOT a pass.")
    return verdict


def _is_ai(name):
    n = str(name or "").lower()
    return any(k in n for k in ("inference", "gen ai", "genai", "serverless ai", "model", "agent"))


# =================================================================================================
# LOKI CORRELATION -- "which project was calling the inference endpoint while the money moved?"
#
# WHY LOKI AND NOT ANOTHER PROBE. Everything else in this file is a SNAPSHOT: `--trace` lists the
# sockets open at the moment it runs and the containers started before it, which is why it produced
# "OUTBOUND_NOW: only tailscale and sshd" -- true, and worth nothing about a spike that happened
# last Sunday. Loki is the only thing on this estate that holds the PAST. The spike is over; a
# snapshot cannot be pointed at it, and a log can.
#
# WHAT IS ACTUALLY IN THERE, measured rather than assumed:
#   * {job="coltbots"}   -- /logs/events.log, shipped by colt-promtail. `evt=qwen` is emitted by
#                           enrich.py once per model call and carries model, tokens_in, tokens_out
#                           and cost_usd IN THE LINE (promtail promotes only evt/bot/company/status
#                           to labels, so the numbers have to be unwrapped with `| json`).
#   * {job="jobhuntwow"} -- /logs/jhw-web.log, on the SAME shared colt_events volume. It carries
#                           http, auth and security_alert events and NOT ONE model call:
#                           electronic.py:104 receives `_usage` from call_model and discards it.
#
# THAT SECOND POINT IS THE HONEST ANSWER TO "use the data we have". For cybergod the data is there
# and this query reads it. For jobhuntwow it is not there to read, so this prints the gap by name
# instead of rendering an empty series as if it were a quiet project -- the same distinction
# logship got wrong when it reported success for a week while shipping nothing.
#
# EVEN WITH THE GAP, THE CORRELATION IS DECISIVE BY EXCLUSION. If DigitalOcean bills 836k tokens in
# a window and coltbots' own log accounts for 30k against models that are all in our committed
# chain, then the remaining 806k did not come from this codebase -- and neither runaway id has ever
# appeared in a `evt=qwen` line, which is a positive statement about the past rather than a guess.
# =================================================================================================
# RAW LINES, SUBSTRING FILTERS, EVERY STREAM. Everything in LOKI_QUERIES assumes the line is JSON
# with fields called evt/path/ip at the top level. If a stream stores the line wrapped (docker's
# {"log": "...", "stream": "stdout"} shape, for instance) every metric row above it is zero and
# reads as innocence. These ask the question the operator actually asked -- "we know the model
# names and the dates" -- with `|=` substring filters that cannot be defeated by line shape, and
# they return the LINES so the shape is read, not assumed. (title, LogQL, limit)
LOKI_SAMPLES = [
    ("lines naming deepseek-v4-pro, ANY container", '{container=~".+"} |= "deepseek-v4-pro"', 40),
    ("lines naming glm-5.3, ANY container", '{container=~".+"} |= "glm-5.3"', 40),
    ("lines naming deepseek-v4-pro, the file stream", '{job="coltbots"} |= "deepseek-v4-pro"', 20),
    ("lines naming glm-5.3, the file stream", '{job="coltbots"} |= "glm-5.3"', 20),
    ("jhw-web stdout lines mentioning the proxy path",
     '{container=~".*jhw-web.*"} |= "/v1/chat/completions"', 40),
    ("jhw-web stdout: what a line LOOKS like (shape check)", '{container=~".*jhw-web.*"}', 5),
    # THE DOOR IT ACTUALLY CAME THROUGH (found 2026-09-06): /api/chat was PUBLIC, took any model
    # id, and streamed it on our key. Every hit is an evt=http line with ip + user + status.
    ("WHO called /api/chat (ip + user on every line)",
     '{container=~".*jhw-web.*"} |= "/api/chat" |= "\\"evt\\": \\"http\\""', 60),
]
# Per-hour substring counts, for lining up against DO's Insights graph by the clock.
LOKI_HOURLY = [
    ("/api/chat calls in jhw-web stdout, per hour (the public chat door)",
     'sum(count_over_time({container=~".*jhw-web.*"} |= "/api/chat" [1h]))'),
    ("proxy path in jhw-web stdout, per hour (substring, no JSON)",
     'sum(count_over_time({container=~".*jhw-web.*"} |= "/v1/chat/completions" [1h]))'),
    ("deepseek-v4-pro named anywhere, per hour",
     'sum by (container) (count_over_time({container=~".+"} |= "deepseek-v4-pro" [1h]))'),
    ("glm-5.3 named anywhere, per hour",
     'sum by (container) (count_over_time({container=~".+"} |= "glm-5.3" [1h]))'),
]

LOKI_QUERIES = [
    # (title, LogQL, what a number here MEANS)
    #
    # THE LABEL WAS WRONG FOR SIX DAYS. jhw-web writes to /var/log/colt/events.log -- the SAME file
    # as cybergod, on the same volume -- and its compose file says so ("already tailed by
    # colt-promtail"). So every jobhuntwow line has been in Loki the whole time under
    # job="coltbots", distinguished by the `service` field IN THE LINE (colt-promtail promotes only
    # evt/bot/company/status to labels). The first version of these queries asked for
    # job="jobhuntwow", a label that only a never-deployed promtail config would have set, got
    # zero, and concluded "NOT SHIPPING". The probe was honest; the conclusion was not. The
    # project was never blind. I was reading the wrong label.
    #
    # ONE STREAM, TWO SERVICES. Everything below selects by service, and the two visibility probes
    # now prove each SERVICE is present rather than each job.
    ("CAN WE SEE jobhuntwow AT ALL (any line, any type)",
     'sum(count_over_time({job="coltbots"} | json | service="jhw-web" [%(step)s]))',
     "IF THIS IS ZERO, every jobhuntwow row below is BLIND, not innocent"),
    ("CAN WE SEE cybergod AT ALL (any line, any type)",
     'sum(count_over_time({job="coltbots"} | json | service!="jhw-web" [%(step)s]))',
     "same, for the other project"),
    # THE THIRD STREAM, and the one that actually holds the evidence (2026-09-06, third run).
    # jhw-web runs as UID 10001 (Dockerfile.web: USER jhw) while events.log on the shared volume is
    # created by cybergod's containers as root, 0644. jhw's `open(EVENTS_LOG, "a")` therefore
    # raises PermissionError on EVERY write and telemetry.emit swallows it (`except: pass`), so the
    # file holds ZERO jhw lines and the two probes above are honestly blind. But emit() prints the
    # SAME line to stdout first, and videodead-promtail scrapes every container's docker stdout
    # into Loki with a `container` label -- the accident that once carried the assessment engine's
    # events under container=~".*assess-bot.*". Loki keeps 30 days, so the Sep 1 and Sep 3 proxy
    # hits survive there even though the container itself was recreated on Sep 6.
    ("CAN WE SEE jobhuntwow-stdout AT ALL (docker stdout via videodead-promtail)",
     'sum(count_over_time({container=~".*jhw-web.*"} [%(step)s]))',
     "the stream that survives the permission bug; zero here means the docker scrape is off"),
    ("WHO called the jobhuntwow LLM proxy (by source IP, from docker stdout)",
     'sum by (ip) (count_over_time({container=~".*jhw-web.*"} | json | evt="http"'
     ' | path=~"/v1/chat/completions.*" | method="POST" | status=~"2.."  [%(step)s]))',
     "same question as the row below, answered from the stream jhw could actually write to;"
     " BILLABLE SHAPE ONLY (POST answered 2xx) - see the row below for why"),
    # FIRST SUBSTANTIVE ROW, because it is the one that names a SOURCE. jhw-web's telemetry logs
    # every request with its client IP and skips only static assets, so the OpenAI-compatible proxy
    # at /v1/chat/completions -- the endpoint that forwarded ANY model slug to DigitalOcean on our
    # key -- has been queryable since day one. It needed the right label, not a deploy.
    # BILLABLE SHAPE ONLY, since 2026-12-06. This row used to count every request to the path, and
    # the verdict read "any row here" as "somebody spent". On 6 Dec that turned twelve GET probes
    # from two scanners into a named attacker while the real cause was elsewhere. A completion is a
    # POST with a body answered 2xx; a GET returns a route. The filter is applied in the QUERY so
    # a row here is billable BY CONSTRUCTION rather than by an assumption downstream. The raw
    # events.log section still reports TOTAL hits, so scanner noise stays visible - it just no
    # longer votes.
    ("WHO called the jobhuntwow LLM proxy (by source IP)",
     'sum by (ip) (count_over_time({job="coltbots"} | json | service="jhw-web" | evt="http"'
     ' | path=~"/v1/chat/completions.*" | method="POST" | status=~"2.."  [%(step)s]))',
     "each row is an address that SPENT on the shared key through the proxy (POST answered 2xx);"
     " match the hours against DigitalOcean's Insights and the spender has a source address"),
    ("jobhuntwow model calls, per model (NEW - emitted since 2026-09-06)",
     'sum by (model) (count_over_time({job="coltbots"} | json | service="jhw-web"'
     ' | evt="llm_call" [%(step)s]))',
     "jhw's own metered calls; before 6 Sep it emitted none, so this row is empty for the spike"),
    ("cybergod model calls, per model",
     'sum by (model) (count_over_time({job="coltbots"} | json | service!="jhw-web"'
     ' | evt="qwen" [%(step)s]))',
     "one entry per call enrich.py made; a model absent here was not called by this codebase"),
    ("cybergod output tokens, per model",
     'sum by (model) (sum_over_time({job="coltbots"} | json | service!="jhw-web" | evt="qwen"'
     ' | unwrap tokens_out [%(step)s]))',
     "compare against DO's Insights page: a large gap is spend that is not ours"),
    ("cybergod AI cost (USD)",
     'sum(sum_over_time({job="coltbots"} | json | service!="jhw-web" | evt="qwen"'
     ' | unwrap cost_usd [%(step)s]))',
     "our own metered cost over the window"),
    ("attack volume, cybergod (404s to non-bots)",
     'sum(count_over_time({job="coltbots"} | json | service!="jhw-web" | evt="http"'
     ' | status="404" [%(step)s]))',
     "OVERLAY. If AI spend tracks this, attack response is driving cost; if it does not, it is not"),
    ("attack volume, jobhuntwow (404s to non-bots)",
     'sum(count_over_time({job="coltbots"} | json | service="jhw-web" | evt="http"'
     ' | status="404" [%(step)s]))',
     "same overlay for the other project - it was under active scan on 1 and 3 Sep"),
]


#: HOW LONG THE REMOTE SIDE MAY SPEND, per section. [2026-10-20]
#
# `--whodunit --days 22` came back CANNOT DECIDE: `ssh failed (rc=124): TIMEOUT after 180s`. The
# probe was right to refuse, and the 180 was the defect. This script issues 23 Loki range queries
# plus four greps over the whole events.log, serially, and the only budget was one flat number on
# the OUTER ssh. Two consequences, both of which cost the operator a run:
#
#   * the budget did not scale with --days, while the work does. The default 10 days fitted; 22
#     did not, and nothing said which half was slow.
#   * ONE slow section killed every other section. The file greps do not depend on the window at
#     all, so a large events.log could eat the whole budget before Loki was ever asked.
#
# CLAUDE.md already carries the rule this breaks: never issue a request whose completion time
# exceeds its own timeout. Each section now carries its own `timeout`, so a slow one is CUT and
# SAYS SO while the rest still answer, and the outer budget is derived from the window below.
FILE_BUDGET_S = 45           # the greps over events.log; independent of --days
QUERY_BUDGET_S = 12          # one Loki range query
SAMPLE_BUDGET_S = 10         # one Loki log-sample query


def _loki_script(queries, start, end, step, hourly_step=3600):
    """One ssh session that asks Loki every question. Built as a bash script rather than a series of
    `ssh` calls because the Windows OpenSSH client has no ControlMaster multiplexing and sshd
    penalises rapid repeat connections -- the rule this repository already paid for twice."""
    # GROUND TRUTH FIRST, AND IT DOES NOT NEED LOKI. The raw events.log sits on the persistent
    # colt_events volume; every jhw-web request line (evt=http, with ip + path + ts) is appended
    # there by the app itself. Loki is an INDEX over that file. When the index answers "0 lines"
    # the file says which hop is broken: jhw-web not mounting the volume, not carrying EVENTS_LOG,
    # not writing, or writing while Loki fails to parse/promote. And it answers the attribution
    # question directly: grep the proxy path, read the source addresses. The 2026-09-06 run
    # printed BLIND twice from the index alone while the file was one grep away.
    body = ['echo "#### FILE"',
            "E=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination \"/var/log/colt\"}}"
            "{{.Source}}{{end}}{{end}}' jhw-web 2>/dev/null)",
            'echo "jhw_mount=${E:-NONE}"',
            "docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' jhw-web 2>/dev/null "
            "| grep -E '^(EVENTS_LOG|SERVICE)=' | sed 's/^/jhw_env=/'",
            'F="${E:-/var/lib/docker/volumes/colt-stack_colt_events/_data}/events.log"',
            'if [ -f "$F" ]; then',
            '  echo "file=$F size=$(stat -c %s "$F")"',
            # FOUR FULL-FILE GREPS, UNDER ONE CLOCK. events.log grows without bound between
            # rotations, and this section's cost has nothing to do with --days: on a large file
            # it can spend the entire budget before Loki is asked a single question. Cut it as a
            # unit and say so, rather than letting it starve the half that answers the question.
            '  if timeout %d sh -c \'' % FILE_BUDGET_S +
            'echo "jhw_lines=$(grep -c -F \'"\'"\'"service": "jhw-web"\'"\'"\' "$0")"; '
            'echo "jhw_first=$(grep -F \'"\'"\'"service": "jhw-web"\'"\'"\' "$0" | head -1 '
            '| cut -c1-240)"; '
            'echo "jhw_last=$(grep -F \'"\'"\'"service": "jhw-web"\'"\'"\' "$0" | tail -1 '
            '| cut -c1-240)"; '
            'grep -F "/v1/chat/completions" "$0" | grep -F \'"\'"\'"evt": "http"\'"\'"\' '
            '| tail -200 | cut -c1-600 | sed "s/^/proxy=/"\' "$F"; then :; else',
            '    echo "file_cut=the events.log scan exceeded %ds and was cut; '
            'the counts below are NOT measured"' % FILE_BUDGET_S,
            '  fi',
            'else',
            '  echo "file=MISSING $F"',
            'fi',
            "L=$(docker ps --format '{{.Names}}' | grep -iE 'loki' | head -1)",
            'echo "#### LOKI"; echo "${L:-NONE}"',
            '[ -z "$L" ] && exit 0',
            # EVERY QUERY CARRIES ITS OWN CLOCK. `timeout` exits 124 on expiry, and we echo a
            # marker the parser can see, so a cut query reads as CUT rather than as an empty
            # answer. An empty answer and a question nobody asked look identical otherwise, and
            # this file already printed "proxy calls: 0" for a query that never ran.
            "q(){ timeout %d docker exec \"$L\" wget -qO- "
            "--header='Content-Type: application/json' "
            "\"http://127.0.0.1:3100/loki/api/v1/query_range?query=$1&start=%s&end=%s&step=%s\" "
            "2>/dev/null; [ $? -eq 124 ] && echo '__CUT__'; }"
            % (QUERY_BUDGET_S, start, end, step)]
    for i, (title, q, _why) in enumerate(queries):
        # urlencode just enough: LogQL is full of characters wget would mangle in a query string.
        enc = (q % {"step": step + "s" if step.isdigit() else step})
        for a, b in (("%", "%25"), ("{", "%7B"), ("}", "%7D"), ('"', "%22"), (" ", "%20"),
                     ("|", "%7C"), ("(", "%28"), (")", "%29"), ("[", "%5B"), ("]", "%5D"),
                     ("=", "%3D"), ("+", "%2B"), ("&", "%26")):
            enc = enc.replace(a, b)
        body.append('echo; echo "#### Q%d"; q "%s"' % (i, enc))
    # log-line samples: query_range with a LOG selector returns streams; limit + newest-first
    body.append("s(){ timeout %d docker exec \"$L\" wget -qO- "
                "\"http://127.0.0.1:3100/loki/api/v1/query_range"
                "?query=$1&start=%s&end=%s&limit=$2&direction=backward\" 2>/dev/null; "
                "[ $? -eq 124 ] && echo '__CUT__'; }" % (SAMPLE_BUDGET_S, start, end))
    for i, (_t, q, lim) in enumerate(LOKI_SAMPLES):
        body.append('echo; echo "#### S%d"; s "%s" %d' % (i, _enc(q), lim))
    # THE HOURLY STEP IS DERIVED, NOT PINNED. At a fixed 3600 a 22-day window asks Loki for 528
    # points per query, four times over. The caller passes a step sized so the point count stays
    # bounded whatever --days is given, which is what stops a long window costing more than a
    # short one per query.
    body.append("h(){ timeout %d docker exec \"$L\" wget -qO- "
                "\"http://127.0.0.1:3100/loki/api/v1/query_range"
                "?query=$1&start=%s&end=%s&step=%d\" 2>/dev/null; "
                "[ $? -eq 124 ] && echo '__CUT__'; }"
                % (QUERY_BUDGET_S, start, end, hourly_step))
    for i, (_t, q) in enumerate(LOKI_HOURLY):
        body.append('echo; echo "#### H%d"; h "%s"' % (i, _enc(q)))
    return "\n".join(body) + "\n"


def _enc(q):
    for a, b in (("%", "%25"), ("\\", "%5C"), ("{", "%7B"), ("}", "%7D"), ('"', "%22"), (" ", "%20"),
                 ("|", "%7C"), ("(", "%28"), (")", "%29"), ("[", "%5B"), ("]", "%5D"),
                 ("=", "%3D"), ("+", "%2B"), ("&", "%26")):
        q = q.replace(a, b)
    return q


def file_evidence(text, start_ts=0):
    """Parse the '#### FILE' section: what the raw events.log on the droplet says about jhw-web.

    Returns mount/env facts, how many jhw-web lines the FILE holds (independent of Loki), the
    first and last of them (so 'no evidence for Sep 1' can be told apart from 'jhw joined the
    shared file on Sep 5'), and every proxy hit with ip + status + day, aggregated per source.
    """
    fe = {"mount": "", "env": [], "file": "", "jhw_lines": 0, "jhw_first_ts": None,
          "jhw_last_ts": None, "proxy": [], "per_ip": {}, "per_day": {}, "cut": ""}
    for ln in (text or "").splitlines():
        ln = ln.rstrip()
        if ln.startswith("file_cut="):
            # THE SECTION WAS CUT. Everything parsed below it is absent rather than zero, and the
            # renderer must say UNKNOWN. This file previously printed "proxy calls: 0" for a query
            # that never ran, which is defect class 7: a detail that renders identically whether
            # or not anything was measured is templated output, not a measurement.
            fe["cut"] = ln[len("file_cut="):].strip()
        elif ln.startswith("jhw_mount="):
            fe["mount"] = ln[len("jhw_mount="):].strip()
        elif ln.startswith("jhw_env="):
            fe["env"].append(ln[len("jhw_env="):].strip())
        elif ln.startswith("file="):
            fe["file"] = ln[len("file="):].strip()
        elif ln.startswith("jhw_lines="):
            try: fe["jhw_lines"] = int(ln.split("=", 1)[1])
            except Exception: pass
        elif ln.startswith("jhw_first=") or ln.startswith("jhw_last="):
            key = "jhw_first_ts" if ln.startswith("jhw_first=") else "jhw_last_ts"
            try:
                fe[key] = float(json.loads(ln.split("=", 1)[1]).get("ts"))
            except Exception:
                pass
        elif ln.startswith("proxy="):
            try:
                d = json.loads(ln[len("proxy="):])
            except Exception:
                continue
            ts = float(d.get("ts") or 0)
            if start_ts and ts and ts < start_ts:
                continue
            ip = str(d.get("ip") or "?")
            day = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%d") if ts else "?"
            # THE METHOD DECIDES WHETHER MONEY COULD HAVE MOVED, so it is kept. It was in the line
            # all along and discarded here, which is why the verdict below could not tell a scanner
            # walking paths from a client buying tokens: an inference call is a POST carrying a JSON
            # body, and a GET on the same path returns a route, not a completion. [2026-12-06]
            fe["proxy"].append({"ts": ts, "day": day, "ip": ip,
                                "status": str(d.get("status") or "?"),
                                "method": str(d.get("method") or "?").upper(),
                                "path": str(d.get("path") or "")[:60]})
            fe["per_ip"][ip] = fe["per_ip"].get(ip, 0) + 1
            fe["per_day"][day] = fe["per_day"].get(day, 0) + 1
    return fe


def loki_correlate(host, days=10, step_hours=None):
    """Ask Loki what each project was doing, hour by hour, across the window.

    THE BUDGET AND THE RESOLUTION ARE DERIVED FROM `days`, not pinned. [2026-10-20]

    `--whodunit --days 22` returned CANNOT DECIDE on `ssh failed (rc=124): TIMEOUT after 180s`.
    The refusal was correct; the constant was the bug. Work here scales with the window (23 range
    queries, and the hourly ones asked Loki for 528 points each at a fixed 3600s step) while the
    budget did not move, so the default 10 days fitted and 22 could not. Holding the point count
    roughly constant is what makes a long window cost about what a short one does per query.
    """
    import math
    step_hours = step_hours or max(6, int(math.ceil(days * 24.0 / 120)))
    hourly_step = max(3600, int(days * 86400 / 400))
    ssh_budget = min(600, 150 + 12 * days)
    try:
        from recover import ssh_script, sections
    except Exception as e:
        return {"error": "recover.py not importable: %s" % repr(e)[:100]}
    import recover as _rc
    prev = _rc.HOST
    _rc.HOST = host          # MODULE ATTRIBUTE. recover reads DROPLET_HOST at IMPORT time, so
    try:                     # setting the env var here does nothing -- already found once, when
        end = int(datetime.datetime.now(datetime.timezone.utc).timestamp())   # "staging" came back
        start = end - days * 86400                                            # a copy of production.
        step = str(step_hours * 3600)
        # ssh_script returns (stdout, stderr, returncode). READ, not guessed.
        out, err, rc = ssh_script(_loki_script(LOKI_QUERIES, start, end, step, hourly_step),
                                  timeout=ssh_budget)
    except Exception as e:
        return {"error": repr(e)[:160]}
    finally:
        _rc.HOST = prev
    if rc != 0 and not out:
        return {"error": "ssh failed (rc=%s) after %ds: %s. The window asked for %d day(s) at a "
                         "%dh step; a shorter --days costs proportionally less."
                         % (rc, ssh_budget, (err or "")[:160], days, step_hours)}
    sec = sections(out or "")
    fe = file_evidence(sec.get("FILE") or "", start)
    if (sec.get("LOKI") or "").strip() in ("", "NONE"):
        return {"error": "no Loki container is running on %s" % host, "file": fe}
    res = {"loki": (sec.get("LOKI") or "").strip(), "series": [], "file": fe,
           "samples": [], "hourly": []}
    for i, (title, _q, _lim) in enumerate(LOKI_SAMPLES):
        raw = (sec.get("S%d" % i) or "").strip()
        lines = []
        try:
            for st in json.loads(raw).get("data", {}).get("result", []):
                lab = st.get("stream") or {}
                who = lab.get("container") or lab.get("job") or "?"
                for ts, line in st.get("values") or []:
                    lines.append((int(ts) // 10**9, who, line))
        except Exception:
            res["samples"].append({"title": title, "error": raw[:160] or "no answer"}); continue
        lines.sort()
        res["samples"].append({"title": title, "lines": lines})
    for i, (title, _q) in enumerate(LOKI_HOURLY):
        raw = (sec.get("H%d" % i) or "").strip()
        rows = []
        try:
            for r in json.loads(raw).get("data", {}).get("result", []):
                who = (r.get("metric") or {}).get("container") or "(all)"
                pts = [(int(float(t)), float(v)) for t, v in (r.get("values") or []) if float(v) > 0]
                if pts:
                    rows.append({"who": who, "points": pts})
        except Exception:
            res["hourly"].append({"title": title, "error": raw[:160] or "no answer"}); continue
        res["hourly"].append({"title": title, "rows": rows})
    for i, (title, _q, why) in enumerate(LOKI_QUERIES):
        raw = (sec.get("Q%d" % i) or "").strip()
        try:
            d = json.loads(raw)
            rows = d.get("data", {}).get("result", [])
        except Exception:
            res["series"].append({"title": title, "why": why, "error": raw[:160] or "no answer"})
            continue
        got = []
        for r in rows:
            m = r.get("metric") or {}
            name = m.get("model") or m.get("ip") or "(total)"
            vals = [(int(float(t)), float(v)) for t, v in (r.get("values") or [])
                    if str(v) not in ("NaN",)]
            got.append({"name": name, "total": round(sum(v for _, v in vals), 4), "points": vals})
        res["series"].append({"title": title, "why": why,
                              "rows": sorted(got, key=lambda x: -x["total"])})
    return res


def render_correlate(c, days):
    print()
    print("=" * 78)
    print("LOKI CORRELATION - what each project was doing while the money moved")
    print("=" * 78)
    if c.get("error"):
        print("  [!] %s" % c["error"])
        print("      NOT 'nothing was happening'. The query did not run, so it says nothing about")
        print("      the window at all. Those are different answers and must not render the same.")
        return
    print("  loki: %s     window: last %d days" % (c.get("loki"), days))

    # VISIBILITY FIRST. Read the two "can we see this project at all" rows before anything else,
    # because they decide whether an empty row below means INNOCENT or BLIND. Getting that backwards
    # would mean either rotating a key for nothing or clearing a project that was never observed.
    blind = []
    for s in c.get("series", []):
        if s["title"].startswith("CAN WE SEE "):
            proj = s["title"].split("CAN WE SEE ", 1)[1].split(" AT ALL")[0]
            total = sum(r["total"] for r in (s.get("rows") or []))
            if not s.get("rows") or total <= 0:
                blind.append(proj)
    if blind:
        print()
        print("  " + "!" * 72)
        print("  NOT SHIPPING TO LOKI: %s" % ", ".join(blind))
        print("  Every row for those below is BLIND, not innocent. An empty result is the query")
        print("  failing to see its subject, NOT evidence that nothing happened. Fix the log")
        print("  shipper for that project first; do not conclude anything from its rows.")
        print("  " + "!" * 72)

    for s in c.get("series", []):
        print()
        print("  %s" % s["title"])
        print("    (%s)" % s["why"])
        if s.get("error"):
            print("      [!] query error: %s" % s["error"])
            continue
        rows = s.get("rows") or []
        if not rows:
            print("      NONE. That is evidence: Loki holds no matching line in this window.")
            continue
        for r in rows[:8]:
            spark = "".join(" .:-=+*#@"[min(8, int(8 * v / (max(1e-9, max(x for _, x in r["points"])))))]
                            for _, v in r["points"][-40:]) if r["points"] else ""
            print("      %-26s total %12.4f   %s" % (r["name"][:26], r["total"], spark))
    print()
    print("  HOW TO READ THIS")
    print("    * A model in DigitalOcean's Insights that appears in NO row above was not called by")
    print("      this codebase. That is a statement about the recorded past, not a guess.")
    print("    * If AI cost does NOT track the attack-volume row, attack response is not the")
    print("      spender. Measured from code: cybergod's attack-driven AI is SCHEDULE-bounded")
    print("      (shield panel 4 models/6h + digest 4 models/day, roughly 20 calls a day), and")
    print("      abuse_report.draft_complaint calls no model at all - it is string formatting.")
    print("    * jobhuntwow emits evt=llm_call only since 2026-09-06, so for the 1 and 3 Sep spike")
    print("      its MODEL rows are empty by construction. Its PROXY HITS row is not: the HTTP")
    print("      telemetry has logged /v1/chat/completions with the source IP since day one.")


def whodunit(host, days=10):
    """ONE COMMAND, ONE VERDICT: is the spender reachable through our proxy, or not?

    The operator has asked three times how to TEST this, and every answer so far has been "read
    these logs and cross-reference the console". That is not a test. This is: it gathers the three
    evidence sources, applies the decision rule, and prints the action.

    THE FORK, CORRECTED 2026-12-06. It used to be "any proxy hit -> the proxy is the path", and on
    6 Dec that fired on TWELVE GET requests from two scanners on a single day while the account was
    burning ~$1.70/day. A GET on /v1/chat/completions returns a route; a completion is a POST with
    a JSON body. The old verdict could not tell a doorknob rattle from a purchase, so it named an
    attacker who did not exist and recommended rotating a token that was never used. The old
    reasoning is kept here deliberately (class 17) because "hits on the proxy path" IS the right
    thing to look at - it was the THRESHOLD that was wrong, not the subject.

      * A BILLABLE hit (POST answered 2xx) -> the spender came through jobhuntwow's
        OpenAI-compatible proxy on our key. The IP names them. The allowlist has already closed
        that path, so the next attempt is a 403 that pages immediately.
      * HITS but NONE billable -> scanners. This path is a known-valuable URL and is walked
        constantly. That is noise. It is NOT evidence of spend, and rotating changes nothing.
      * HITS but no method recorded -> we cannot see the shape, so we have learned nothing.
        UNKNOWN, never innocence.
      * NO PROXY HITS, and jhw is demonstrably visible in Loki -> nothing came through the proxy,
        so the raw DO_INFERENCE_KEY is being used from somewhere we do not run. No code change can
        fix that. ROTATE THE KEY.
      * NO PROXY HITS and jhw NOT visible -> the query is BLIND. Decide nothing; fix the shipper.

    And in every branch: the account's OWN runs are the first thing to rule out, because our meter
    knows them per day and per company. `python cost_report.py` prints that ledger.
    """
    c = loki_correlate(host, days=days)
    fe = c.get("file") or {}
    out = {"loki": c.get("error") or c.get("loki"), "days": days, "file": fe,
           "visible": {}, "proxy_hits": 0, "proxy_sources": [], "measured": True,
           "billable_hits": 0, "method_known": False, "models_named": 0,
           "verdict": "", "action": "",
           "note": ""}
    # A CUT SECTION IS NOT A ZERO. If the events.log scan was cut, the proxy count below is an
    # absence of evidence, and the renderer must say so rather than print a number nobody measured.
    if fe.get("cut"):
        out["measured"] = False
        out["note"] = fe["cut"]
    if c.get("error") and not fe:
        out["measured"] = False
        out["verdict"] = "CANNOT DECIDE"
        out["action"] = ("the Loki query did not run (%s). That is not evidence about the window; "
                         "fix the query path and re-run." % c["error"])
        return out
    for s in c.get("series", []):
        t = s.get("title", "")
        rows = s.get("rows") or []
        total = sum(r["total"] for r in rows)
        if t.startswith("CAN WE SEE "):
            out["visible"][t.split("CAN WE SEE ", 1)[1].split(" AT ALL")[0]] = total
        elif t.startswith("WHO called"):
            # TWO streams can answer this (the shared file via service=, and docker stdout via
            # container=); the same hit is never in both, because jhw cannot write the file.
            # These queries filter to POST answered 2xx, so a row here is BILLABLE by construction
            # and the shape IS known — that is why both counters move together here and only here.
            out["proxy_hits"] += total
            out["billable_hits"] += total
            out["method_known"] = True
            merged = {x["ip"]: x["hits"] for x in out["proxy_sources"]}
            for r in rows:
                merged[r["name"]] = merged.get(r["name"], 0) + r["total"]
            out["proxy_sources"] = [{"ip": ip, "hits": n} for ip, n in
                                    sorted(merged.items(), key=lambda kv: -kv[1])[:10]]

    # THE FILE OUTRANKS THE INDEX. Loki is a view over events.log; if the two disagree the file is
    # the primary source and the disagreement is itself a finding (an indexing gap), not a reason
    # to declare the project unobserved. The 2026-09-06 runs said BLIND from the index alone.
    file_jhw = int(fe.get("jhw_lines") or 0)
    file_hits = len(fe.get("proxy") or [])
    if file_hits and file_hits > out["proxy_hits"]:
        out["proxy_hits"] = file_hits
        out["proxy_sources"] = [{"ip": ip, "hits": n} for ip, n in
                                sorted(fe["per_ip"].items(), key=lambda kv: -kv[1])[:10]]
        out["note"] = "proxy hits read from events.log directly (Loki indexed %d of them)" % \
                      int(sum(r["total"] for s in c.get("series", []) if s.get("title", "")
                              .startswith("WHO called") for r in (s.get("rows") or [])))
    # BILLABLE SHAPE. Only a POST answered 2xx can have returned a completion, and only the raw
    # events.log rows carry the method (the Loki aggregation returns ip+count, nothing else). So
    # `method_known` is tracked separately from the count: with no method data we have not learned
    # that the hits were harmless, we have learned nothing, and that must not render as innocence.
    _rows = fe.get("proxy") or []
    _with_method = [p for p in _rows if p.get("method") and p["method"] != "?"]
    _file_billable = sum(1 for p in _with_method
                         if p["method"] == "POST" and str(p.get("status", "")).startswith("2"))
    # MERGE, never clobber. The Loki rows above are billable by construction and the file rows are
    # judged here; both are real sources and the loop above already ran. Taking the MAX rather than
    # the sum mirrors "the file outranks the index" used for proxy_hits a few lines down: the same
    # hit can appear in either source, so adding them would invent spend that did not happen.
    out["method_known"] = out["method_known"] or bool(_with_method)
    out["billable_hits"] = max(out["billable_hits"], _file_billable)
    out["samples"] = c.get("samples") or []
    out["hourly"] = c.get("hourly") or []
    # Did ANY stream name a model id? The September abuse was found exactly this way: two ids that
    # appear in none of our config files. Zero named models is weak evidence on its own, but it is
    # the difference between "someone ran completions here" and "someone knocked on the door".
    out["models_named"] = sum(len(x.get("lines") or []) for x in out["samples"]
                              if "naming" in x.get("title", "").lower())
    # SUBSTRING EVIDENCE OUTRANKS PARSED EVIDENCE. If jhw stdout holds lines mentioning the proxy
    # path but the JSON-parsed WHO row found none, the lines are wrapped and the parsed row is
    # blind by shape, not by absence.
    raw_proxy = sum(len(x.get("lines") or []) for x in out["samples"]
                    if "proxy path" in x.get("title", ""))
    if raw_proxy and out["proxy_hits"] == 0:
        out["proxy_hits"] = raw_proxy
        out["note"] = (out["note"] + "; " if out["note"] else "") + \
            "%d proxy-path lines found by SUBSTRING in jhw stdout that the JSON-parsed row missed " \
            "(the line shape differs from the assumption); read the raw lines below" % raw_proxy
    jhw_seen = (out["visible"].get("jobhuntwow", 0) > 0 or file_jhw > 0
                or out["visible"].get("jobhuntwow-stdout", 0) > 0)
    if file_jhw > 0 and out["visible"].get("jobhuntwow", 0) == 0:
        out["note"] = (out["note"] + "; " if out["note"] else "") + \
            "events.log holds %d jhw-web lines that Loki does not return - an INDEXING gap, " \
            "not a silent project" % file_jhw
    if not jhw_seen:
        out["verdict"] = "BLIND - NOT INNOCENT"
        why = []
        if not fe:
            why.append("the FILE section did not come back from the droplet")
        elif fe.get("mount", "NONE") in ("", "NONE"):
            why.append("jhw-web does not mount the shared /var/log/colt volume")
        elif not any(e.startswith("EVENTS_LOG=") for e in fe.get("env", [])):
            why.append("jhw-web has no EVENTS_LOG in its environment")
        elif fe.get("file", "").startswith("MISSING"):
            why.append("events.log is absent on the volume (%s)" % fe["file"])
        else:
            why.append("jhw-web mounts the volume and carries EVENTS_LOG, yet has written 0 lines "
                       "with service=jhw-web to %s (it runs as UID 10001 and the file is root "
                       "0644, so every append is a swallowed PermissionError) AND the docker "
                       "stdout stream is empty too" % fe.get("file"))
        out["action"] = ("jobhuntwow has left NO evidence, in Loki OR in the raw events.log, so "
                         "'no proxy hits' means nothing. Decide NOTHING from it. Cause: %s. Fix "
                         "that (python ship.py in "
                         "jobhuntwow-app redeploys it from docker-compose.web.yml, which sets both) "
                         "and re-run this command." % "; ".join(why))
    elif out["billable_hits"] > 0:
        out["verdict"] = "THE PROXY IS THE PATH"
        out["action"] = ("%d of the %d proxy hit(s) are BILLABLE-SHAPED (a POST answered 2xx); the "
                         "addresses above spent on the shared key through jobhuntwow's proxy. The "
                         "model allowlist now refuses anything outside DEFAULT_MODELS and pages on "
                         "every refusal, so that path is closed and the next attempt names them "
                         "again. Decide whether each address should hold AGENT_PROXY_TOKEN at all; "
                         "rotate it to cut off the ones that should not."
                         % (out["billable_hits"], out["proxy_hits"]))
    elif out["proxy_hits"] > 0 and not out["method_known"]:
        # HITS WITHOUT SHAPE. We saw requests and cannot see whether any was a POST, so we have not
        # learned they were harmless. Say so instead of picking either neighbouring verdict.
        out["verdict"] = "HITS SEEN, SHAPE UNKNOWN - CANNOT DECIDE"
        out["action"] = ("%d hit(s) reached the proxy path but no line carried an HTTP method, so "
                         "whether any of them was a billable POST is UNMEASURED. Do not read this "
                         "as innocence and do not rotate on it. The methods live in events.log on "
                         "the droplet; if that file is unreadable, fix that first and re-run."
                         % out["proxy_hits"])
    elif out["proxy_hits"] > 0:
        # PROBED IS NOT BILLED. This branch exists because the one above used to be `proxy_hits > 0`
        # and fired on ANY hit: on 2026-12-06 it declared "THE PROXY IS THE PATH" over TWELVE GET
        # requests on a single day, none of which can produce a completion, while the operator was
        # being charged ~$1.70/day. It nearly sent him to rotate tokens and to write to the vendor
        # about an attacker that did not exist. A check that cannot tell a probe from a payment is
        # not a check (class 3), and a verdict that names the wrong subject sends the next
        # investigation down the wrong road (class 26).
        out["verdict"] = "PROBED, NOT BILLED - THE PROXY IS NOT THE PATH"
        out["action"] = ("%d hit(s) reached the proxy path and NONE is billable-shaped (no POST "
                         "answered 2xx)%s. Scanners walk this path constantly because it is a "
                         "known-valuable URL; that is noise, not spend. This window therefore "
                         "contains NO evidence that the proxy moved money, and rotating "
                         "AGENT_PROXY_TOKEN would change nothing. Read the per-day ledger "
                         "(`python cost_report.py`) to see what our OWN runs cost on those days "
                         "before looking for an outsider." % (
                             out["proxy_hits"],
                             "" if out["models_named"] else " and no line in any stream names a "
                             "model id"))
    else:
        out["verdict"] = "NOT THE PROXY - ROTATE THE KEY"
        out["action"] = ("jobhuntwow IS visible in Loki and shows ZERO calls to its proxy in this "
                         "window, so the spend did not come through anything we run. That leaves "
                         "the raw DO_INFERENCE_KEY being used from elsewhere - another holder of "
                         "the key, or a GenAI agent created in the DigitalOcean console (which "
                         "runs on their infrastructure and appears in no repository and on no "
                         "droplet). No code change can fix that: ROTATE the model key in the DO "
                         "console, and issue one key PER PROJECT so the next invoice is "
                         "attributable.")
    return out


def key_audit(token):
    """The model access keys on the account, and whether each is SCOPED.

    THE GUARDRAIL THAT COVERS CALLERS WE DO NOT CONTROL, from DigitalOcean's own documentation
    (docs.digitalocean.com/products/inference/how-to/manage-model-access-keys, verified 2026-09-06):
      * a key can be scoped to SPECIFIC MODELS at creation -- an unscoped model is then refused by
        DO's gateway itself, for ANYONE holding the key;
      * a key can be restricted to a VPC -- "only requests originating from that VPC network can
        authenticate", so a stolen key is useless from outside the droplet's network;
      * "Legacy keys: keys created before model and VPC scoping were available. Legacy keys grant
        access to ALL foundation models and have NO VPC restriction. You cannot edit their scope."
    Our shared key (sha256:9327f186, seven containers) predates scoping. It is almost certainly a
    legacy key, i.e. an open wallet at DO's level and not just at our proxy. Our proxy allowlist
    protects one path; a scoped key protects every path, including ones we have never seen.

    DEFENSIVE ON SHAPE: the endpoint is newer than the billing API and its response fields are not
    documented here, so this prints what it finds and reads any field whose name suggests scope,
    rather than asserting a structure it has not observed. A lookup that fails is REPORTED.
    """
    if not token:
        return {"error": "DO_API_TOKEN not set - cannot read the account's model access keys"}
    try:
        d = _do_get("/gen-ai/models/api_keys", token)
    except Exception as e:
        return {"error": "model keys lookup failed: %s" % _http_reason(e)}
    keys = d.get("api_keys") or d.get("keys") or d.get("data") or []
    if isinstance(keys, dict):
        keys = list(keys.values())
    out = {"count": len(keys), "keys": []}
    for k in keys if isinstance(keys, list) else []:
        if not isinstance(k, dict):
            continue
        scope_fields = {kk: vv for kk, vv in k.items()
                        if any(t in kk.lower() for t in ("model", "scope", "vpc", "router", "batch"))}
        out["keys"].append({"name": k.get("name") or k.get("api_key_name") or "?",
                            "created": k.get("created_at") or k.get("created") or "?",
                            "scope": scope_fields or "(no scope-shaped field returned)"})
    return out


def render_key_audit(k):
    print()
    print("  MODEL ACCESS KEYS ON THE ACCOUNT (the guardrail at DigitalOcean's level)")
    if k.get("error"):
        print("    [!] %s" % k["error"])
    else:
        print("    %d key(s)" % k.get("count", 0))
        for x in k.get("keys", []):
            print("    - %-28s created %s" % (str(x["name"])[:28], str(x["created"])[:19]))
            print("        scope: %s" % json.dumps(x["scope"], default=str)[:160])
    print()
    print("    DO's docs: a LEGACY key (created before scoping) reaches ALL models with NO VPC")
    print("    restriction and its scope cannot be edited - only replaced. Recommended end state:")
    print("      * ONE key PER PROJECT, scoped to exactly the models that project uses;")
    print("      * VPC-restricted to the droplet's network, so a leaked key is useless elsewhere;")
    print("      * the old shared key REGENERATED once every project holds its own.")
    print("    That makes deepseek-v4-pro impossible for anyone holding a project key, and makes")
    print("    the next invoice attributable per project. Neither is possible from code.")


def render_whodunit(w):
    print()
    print("=" * 78)
    print("WHO IS SPENDING ON THE SHARED DIGITALOCEAN KEY")
    print("=" * 78)
    print("  window: last %s days" % w.get("days"))
    for proj, n in sorted((w.get("visible") or {}).items()):
        print("  %-14s %s" % (proj, ("%d log lines in Loki" % n) if n else
                              "0 log lines in Loki"))
    fe = w.get("file") or {}
    if fe:
        def _d(ts):
            return (datetime.datetime.fromtimestamp(ts, datetime.timezone.utc)
                    .strftime("%Y-%m-%d %H:%M UTC")) if ts else "-"
        print()
        print("  RAW events.log ON THE DROPLET (the primary source; Loki is an index over it)")
        print("    file          : %s" % (fe.get("file") or "?"))
        print("    jhw-web mount : %s" % (fe.get("mount") or "NONE"))
        print("    jhw-web env   : %s" % (", ".join(fe.get("env") or []) or "(no EVENTS_LOG / SERVICE)"))
        print("    jhw-web lines : %d   first %s   last %s" % (
            int(fe.get("jhw_lines") or 0), _d(fe.get("jhw_first_ts")), _d(fe.get("jhw_last_ts"))))
        if fe.get("per_day"):
            print("    proxy hits per day (evt=http on /v1/chat/completions):")
            for day, n in sorted(fe["per_day"].items()):
                print("      %s  %d" % (day, n))
    if w.get("note"):
        print("  note: %s" % w["note"])
    def _dt(ts):
        return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%m-%d %H:%M")
    print()
    print("  THE MODEL NAMES, SEARCHED AS SUBSTRINGS IN EVERY STREAM LOKI HOLDS")
    for x in w.get("samples") or []:
        if x.get("error"):
            print("    %-52s query failed: %s" % (x["title"][:52], x["error"][:80])); continue
        ls = x.get("lines") or []
        print("    %-52s %d line(s)" % (x["title"][:52], len(ls)))
        for ts, who, line in ls[-8:]:
            print("      %s  %-22s %s" % (_dt(ts), who[:22], line.replace("\n", " ")[:150]))
    print()
    print("  PER HOUR (UTC) - line these up against DO Insights by the clock")
    for x in w.get("hourly") or []:
        if x.get("error"):
            print("    %-52s query failed" % x["title"][:52]); continue
        rows = x.get("rows") or []
        print("    %s" % x["title"])
        if not rows:
            print("      (no hour with a hit)")
        for r in rows:
            pts = ["%s=%d" % (_dt(t), v) for t, v in r["points"]]
            print("      %-22s %s" % (r["who"][:22], " ".join(pts)[:200]))
    print()
    if w.get("measured", True):
        print("  calls to the jobhuntwow LLM proxy: %d" % w.get("proxy_hits", 0))
    else:
        print("  calls to the jobhuntwow LLM proxy: UNKNOWN - the scan that counts them was cut,")
        print("      so this is an absence of evidence and not a zero.")
    for s in w.get("proxy_sources") or []:
        print("      %-40s %d" % (s["ip"], s["hits"]))
    if fe.get("proxy"):
        print("    last proxy hits (UTC, ip, status, path):")
        for p in fe["proxy"][-12:]:
            print("      %s  %-18s %-5s %-4s %s" % (_d(p["ts"]), p["ip"],
                                                    p.get("method", "?"), p["status"], p["path"]))
    print()
    print("  VERDICT: %s" % w.get("verdict"))
    print()
    for line in _wrap(w.get("action") or "", 74):
        print("    " + line)
    print()


def _wrap(text, width):
    words, line, out = str(text).split(), "", []
    for wd in words:
        if len(line) + len(wd) + 1 > width:
            out.append(line); line = wd
        else:
            line = (line + " " + wd).strip()
    if line:
        out.append(line)
    return out


def reconcile_main():
    """`--reconcile`: the verdict only, as an EXIT CODE a schedule can alarm on.

        0  MATCH or EXPLAINABLE (the second still prints its warning)
        3  UNEXPLAINED  - DO charged more than everything we measured or could have spent
        2  UNKNOWN      - one side could not be measured; never silently a pass

    Three reads, each its own session: DO's billing API (from this machine), the cybergod meter
    and the estate inventory (one ssh each). Read-only throughout.
    """
    tok, src = _do_token()
    _TOKEN_SOURCE[0] = src
    do = do_billing(tok) if tok else None
    meter = meter_report()
    inv = estate_inventory()
    if inv.get("error"):
        print("[!] estate inventory: %s" % inv["error"])
    render_bill(do)
    verdict = render_reconciliation(do, meter, inv)
    return {"MATCH": 0, "EXPLAINABLE": 0, "AHEAD": 0, "UNEXPLAINED": 3}.get(verdict, 2)


def main():
    if "--reconcile" in sys.argv:
        sys.exit(reconcile_main())
    if "--whodunit" in sys.argv:
        days = 10
        if "--days" in sys.argv:
            i = sys.argv.index("--days")
            if len(sys.argv) > i + 1:
                try:
                    days = max(1, min(60, int(sys.argv[i + 1])))
                except ValueError:
                    pass
        w = whodunit(os.environ.get("DROPLET_HOST", "64.225.108.200"), days=days)
        _tok, _tok_src = _do_token()
        print("  DO_API_TOKEN: %s" % (("found in " + _tok_src) if _tok
                                      else ("NOT FOUND - " + _tok_src)))
        w["keys"] = key_audit(_tok)
        if "--json" in sys.argv:
            print(json.dumps(w, indent=2, default=str))
        else:
            render_whodunit(w)
            render_key_audit(w["keys"])
        return

    if "--correlate" in sys.argv:
        days = 10
        if "--days" in sys.argv:
            i = sys.argv.index("--days")
            if len(sys.argv) > i + 1:
                try:
                    days = max(1, min(60, int(sys.argv[i + 1])))
                except ValueError:
                    pass
        host = os.environ.get("DROPLET_HOST", "64.225.108.200")
        c = loki_correlate(host, days=days)
        if "--json" in sys.argv:
            print(json.dumps(c, indent=2, default=str))
        else:
            render_correlate(c, days)
        return

    if "--trace" in sys.argv:
        here = os.path.dirname(os.path.abspath(__file__))
        roots = [here] + [p for p in (os.environ.get("TRACE_ROOTS", "").split(os.pathsep)) if p]
        # The sibling projects live beside this one on the operator's machine and are the most
        # likely local suspects, so they are scanned without being asked for.
        for sib in ("jobhuntwow-app", os.path.join(os.path.dirname(here), "Vendor SDWAN OSINT")):
            p = sib if os.path.isabs(sib) else os.path.join(here, sib)
            if os.path.isdir(p) and p not in roots:
                roots.append(p)
        tok, tok_src = _do_token()
        print("  DO_API_TOKEN: %s" % (("found in " + tok_src) if tok
                                      else ("NOT FOUND - " + tok_src)))
        render_trace(trace_remote(os.environ.get("DROPLET_HOST", "64.225.108.200"), "production"),
                     trace_remote(os.environ.get("STAGING_HOST", "165.245.244.174"), "staging"),
                     trace_local(roots),
                     do_agents(tok) if tok else None)
        return

    local = None
    if "--local" in sys.argv:
        i = sys.argv.index("--local")
        local = sys.argv[i + 1] if len(sys.argv) > i + 1 else "/var/log/colt/cost_ledger.sqlite"
        _LOCAL_ONLY[0] = True
    if local:
        d = _local(local)
    else:
        # READ-ONLY BY DEFAULT, SINCE 2026-12-06. This used to run `--backfill --snapshot` on
        # every invocation while the docstring two lines up promised it "changes nothing on the
        # droplet". Backfill was not idempotent (cost_ledger.backfill_from_events: an event with
        # no timestamp was given time.time(), so it could never dedupe and was re-inserted dated
        # TODAY). The operator ran this report twice in 34 minutes, made no assessments, and the
        # ledger went 639 -> 664 with "50 runs today" - numbers this script had manufactured and
        # then reported back to him as evidence.
        #
        # An instrument you reach for BECAUSE the numbers look wrong must not change the numbers.
        # Backfill is a one-off seeding job and is now an explicit choice.
        args = "--backfill" if "--backfill" in sys.argv else ""
        if "--snapshot" in sys.argv:
            args = (args + " --snapshot").strip()
        if "--duplicates" in sys.argv:
            args = (args + " --duplicates").strip()
            if "--apply" in sys.argv:
                args = (args + " --apply").strip()
        d = _remote(args)
        if "--duplicates" in sys.argv:
            # ASKED, SO IT MUST BE ANSWERED. A container whose image predates the flag ignores it
            # silently; saying nothing here would read as "there are none".
            if _DUP[0] is None:
                sys.exit("[X] %s ran, but its image does not know --duplicates (no "
                         "rows_to_delete in the answer). UNKNOWN, not clean - deploy first."
                         % CT)
            _d = _DUP[0]
            print("")
            print("RE-INSERTED LEDGER ROWS%s" % ("  (REMOVED)" if _d.get("applied") else
                                                 "  (dry run)"))
            print("  groups ............. %s" % _d.get("groups"))
            print("  rows %s ....... %s" % ("removed" if _d.get("applied") else "to delete",
                                            _d.get("rows_to_delete")))
            print("  lifetime cost overstated by $%.4f" % float(_d.get("cost_usd_overstated") or 0))
            if not _d.get("applied") and _d.get("rows_to_delete"):
                print("  These were manufactured by the old self-writing report, not by work "
                      "anybody did.")
                print("  Remove them: python cost_report.py --duplicates --apply")
    # The spend investigation runs by DEFAULT, because the question it answers ("where did the
    # money go") is the one somebody actually has when they open this script. --ledger-only skips
    # it for the narrow per-assessment view this file originally had.
    spend = None
    if "--ledger-only" not in sys.argv and not local:
        tok, tok_src = _do_token()
        _TOKEN_SOURCE[0] = tok_src
        spend = {"do": do_billing(tok) if tok else None, "meter": meter_report(),
                 "estate": estate_inventory()}
    if "--json" in sys.argv:
        print(json.dumps({"ledger": d, "spend": spend}, indent=2, default=str))
    else:
        render(d)
        if spend is not None:
            # MECHANISMS FIRST. The assessment ledger above is ONE spender; this is all of them,
            # and on this estate the AI SOC usually outspends assessments. Printing it before the
            # per-caller dump means the first thing read is the complete picture.
            render_mechanisms(spend["meter"], estate=spend.get("estate"))
            render_spend(spend["do"], spend["meter"], d)
            # THE VERDICT IS THE LAST THING PRINTED, because it is the one line that answers the
            # question somebody opened this report to ask.
            render_reconciliation(spend["do"], spend["meter"], spend.get("estate") or {})


if __name__ == "__main__":
    main()
