"""perseus.advice -- Perseus advises, a person says yes.

Until 30 Dec 2026 a rule that passed the gate (24 hours of watching, 3 of 4 vendors, a hostile match, no legitimate one) started to block
by itself. A bank's security officer said what is missing: a new rule can hit a real customer, so tell me what you saw, what you want to
change and what it could break, and let me decide.

    1. the gate says a rule is READY            ruleset.can_promote(), unchanged. No yes can help a rule that is not ready
    2. a message with two buttons               what happened, what will change, what could go wrong, the way back. Written by CODE
    3. the tap                                  the bot writes it down, colt-web checks that it came from an administrator
    4. the next watch pass, at most 10 minutes  asks the gate AGAIN, then blocks, and says what it did

No answer = nothing changes, and it is asked again after a week. A rule that later refuses a real page still takes itself back, without
asking. PERSEUS_AUTO=1 brings the old way back: for an estate whose owner wants it.
"""
import json
import os
import re
import time

try:
    from perseus import ruleset as RS
except ImportError:                                # run as a script: the hub has put the folder on the path
    import ruleset as RS

DIR = os.environ.get("SHIELD_STATE_DIR", "/var/log/colt")
ASKED, ANSWERS = os.path.join(DIR, "perseus_advice.json"), os.path.join(DIR, "perseus_answers.json")
AGAIN_S, KEEP_S, MOST = 7 * 86400, 14 * 86400, 5


def auto():
    return os.environ.get("PERSEUS_AUTO", "0") == "1"


def _read(p):
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def may_block(rule):
    """A yes counts for the rule as it was asked. A rule that was taken back because it hurt somebody needs a new one."""
    y = rule.get("yes") or {}
    return auto() or (bool(y.get("by")) and float(y.get("ts") or 0) > float(rule.get("demoted") or 0))


def facts(rule, events, served):
    """What the traffic of the last days says about this rule. PURE."""
    rx, hit, where, paths, who, ok, n = re.compile(rule["pattern"]), 0, {}, [], set(), 0, 0
    served = {str(p)[:120] for p in served or []}
    for e in events or []:
        p = str(e.get("path") or "")
        try:
            st = int(e.get("status") or 0)
        except (TypeError, ValueError):
            st = 0
        if not p:
            continue
        n += 1
        if not rx.search(p):
            continue
        if 200 <= st < 400 or p[:120] in served:
            ok += 1
            continue
        hit += 1
        s = str(e.get("service") or "?")
        where[s] = where.get(s, 0) + 1
        who.add(str(e.get("ip") or ""))
        if p[:80] not in paths and len(paths) < 3:
            paths.append(p[:80])
    return {"requests": n, "hostile": hit, "clean": ok, "where": sorted(where.items(), key=lambda x: -x[1])[:5], "paths": paths, "sources": len(who - {""})}


def text(rule, f):
    """The advice. The paths in it were written by an attacker: the message goes out as plain text."""
    where = ", ".join("%s %d" % x for x in f["where"]) or "no site in the last days"
    return "\n".join([
        "PERSEUS ADVISES A NEW RULE", "",
        "WHAT HAPPENED", "%d requests from %d addresses looked for something we do not have." % (f["hostile"], f["sources"]), "Sites: " + where,
        "For example: " + ("  ".join(f["paths"]) or "-"), "Why it was proposed: " + str(rule.get("why") or "")[:160], "",
        "WHAT I ADVISE", "Refuse every request that matches  %s  on all connected sites. The answer is 404, the firewall is not touched." % rule["pattern"][:120], "",
        "WHAT COULD GO WRONG", "%d of %d requests of the last days that match were real pages. Watched since %s, %d models agree." % (
            f["clean"], f["requests"], time.strftime("%d %b", time.gmtime(float(rule.get("created") or 0))), len(rule.get("reviewers") or [])),
        "If it ever refuses a real page, it takes itself back.", "",
        "Without your yes nothing changes."])


def ask(rs, ready, events, served, send, now=None):
    """One message for each rule that is ready and was not asked in the last week. -> [ids asked now]"""
    now, asked, out = now or time.time(), _read(ASKED), []
    asked = {k: v for k, v in asked.items() if now - float(v.get("ts") or 0) < KEEP_S}
    for r in ready:
        if len(out) >= MOST or now - float((asked.get(r["id"]) or {}).get("ts") or 0) < AGAIN_S:
            continue
        f = facts(r, events, served)
        kb = {"inline_keyboard": [[{"text": "Yes, block it", "callback_data": "sh:rule-%s:yes" % r["id"]}, {"text": "No", "callback_data": "sh:rule-%s:no" % r["id"]}]]}
        if send(text(r, f), kb):                    # not delivered = not asked: the next cycle tries again
            asked[r["id"]] = {"ts": now, "pattern": r["pattern"]}
            out.append(r["id"])
    RS.atomic_write(ASKED, lambda fh: json.dump(asked, fh, indent=1))
    return out


def answers(rs, ids=None, now=None):
    """Carry out what a person said. -> [(pattern, what happened)]. The gate is asked again: a yes from yesterday does not excuse
    a real visitor who was hit since."""
    now, got, done = now or time.time(), _read(ANSWERS), []
    by_id = {r.get("id"): r for r in rs.get("rules") or []}
    for i, a in sorted((k, v) for k, v in got.items() if ids is None or k in ids):
        r = by_id.get(i)
        if not r or r.get("pattern") != a.get("pattern") or r.get("tier") != RS.TIER_DETECT:
            done.append((a.get("pattern") or i, "nothing to do: this rule is not waiting any more"))
        elif a.get("answer") == "no":
            RS.retire(rs, r, "a person said no: %s" % a.get("by"))
            done.append((r["pattern"], "put away, it will not be asked again"))
        else:
            r["yes"] = {"by": str(a.get("by") or "")[:80], "ts": float(a.get("ts") or now)}
            ok, why = RS.promote(rs, r, now) if may_block(r) else (False, "the yes is older than the last time this rule did harm")
            done.append((r["pattern"], "blocks now on all connected sites" if ok else "not blocked: %s" % why))
    return done


def clear(ids):
    """Only what was carried out: an answer that came in meanwhile stays."""
    left = {k: v for k, v in _read(ANSWERS).items() if k not in set(ids)}
    RS.atomic_write(ANSWERS, lambda fh: json.dump(left, fh))
