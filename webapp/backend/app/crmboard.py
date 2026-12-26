"""crmboard.py - who may use the CRM (warpdrive, crm.herkos.net), who administers it, and what they
do there. The data behind Admin -> CRM, the same shape as Admin -> Kaneo (taskboard.py).

TWO FILES IN colt-web's /data VOLUME (DATA_DIR/crm/):
  roster.json    the decision, written here by an administrator through /api/admin/crm
  snapshot.json  the measurement, written by the droplet agent (deploy/crm/agent.py `sync`, every
                 5 minutes) from warpdrive's own Postgres

The CRM is for @s4biz.io only (the operator, 18 Dec 2026), so unlike the Kaneo roster this one can
never ADD someone outside the domain: it can only name who is an administrator and who is locked
out. The roster is the truth for the people on it: the sync makes warpdrive's is_admin / is_active
agree with it, and a lock-out also revokes their open sessions.

Shared helpers (atomic write, the admin floor, the address rule, the seed team) are taskboard's, so
the two boards cannot drift apart on the rules they have in common.
"""
import json
import os
import sys
import time

from .settings import DATA_DIR
from .taskboard import (SEED, SNAPSHOT_STALE_S, _atomic_write, _floor, _normal, _read_json,
                        valid_email)

DIR = os.path.join(str(DATA_DIR), "crm")
ROSTER = os.path.join(DIR, "roster.json")
SNAPSHOT = os.path.join(DIR, "snapshot.json")
DOMAIN = "s4biz.io"
MAIL_STATE = "mail_alert.json"
MAIL_STALE_S = 2 * 3600        # warpdrive syncs every 90 seconds


def in_domain(email):
    e = (email or "").strip().lower()
    return e.count("@") == 1 and e.rsplit("@", 1)[1] == DOMAIN


def load_roster():
    """[entries], floor applied. Missing file = the seed team; an unreadable one RAISES."""
    if os.path.exists(ROSTER):
        raw = _read_json(ROSTER)
        rows = [_normal(r) for r in (raw.get("people") or [])
                if valid_email(r.get("email")) and in_domain(r.get("email"))]
    else:
        rows = [_normal(r) for r in SEED if in_domain(r["email"])]
    by = {r["email"]: r for r in rows}
    for e in _floor():
        if in_domain(e):
            r = by.setdefault(e, _normal({"email": e}))
            r["admin"], r["disabled"] = True, False
    return sorted(by.values(), key=lambda r: (not r["admin"], r["email"]))


def _save(rows):
    _atomic_write(ROSTER, json.dumps({"version": 1, "people": rows}, indent=1,
                                     sort_keys=True).encode("utf-8"))


def upsert(email, name="", admin=False, by=""):
    e = (email or "").strip().lower()
    if not valid_email(e) or not in_domain(e):
        raise ValueError("the CRM is for @%s addresses only: %r" % (DOMAIN, email))
    rows = {r["email"]: r for r in load_roster()}
    now = int(time.time())
    r = rows.get(e) or _normal({"email": e, "added_by": by, "added_ts": now})
    if name:
        r["name"] = str(name).strip()[:120]
    r["admin"] = bool(admin) or e in _floor()
    r["disabled"] = False
    r["updated_ts"] = now
    rows[e] = r
    _save(list(rows.values()))
    return r


def set_disabled(email, disabled, by=""):
    e = (email or "").strip().lower()
    if e in _floor() and disabled:
        raise ValueError("%s is on the committed administrator list and cannot be locked out" % e)
    rows = {r["email"]: r for r in load_roster()}
    if e not in rows:
        if not in_domain(e):
            raise KeyError(e)
        rows[e] = _normal({"email": e, "added_by": by, "added_ts": int(time.time())})
    rows[e]["disabled"] = bool(disabled)
    rows[e]["updated_ts"] = int(time.time())
    _save(list(rows.values()))
    return rows[e]


def is_disabled(email):
    """Read by the gate on every request; a broken roster file RAISES (and the gate refuses)."""
    e = (email or "").strip().lower()
    return any(r["email"] == e and r["disabled"] for r in load_roster())


def write_snapshot(data_bytes):
    doc = json.loads(data_bytes.decode("utf-8"))
    if not isinstance(doc, dict) or "users" not in doc:
        raise ValueError("not a CRM snapshot")
    doc["received_ts"] = int(time.time())
    _atomic_write(SNAPSHOT, json.dumps(doc).encode("utf-8"))
    try:
        watch_mail(doc)
    except Exception as exc:            # an alert must never cost the Admin tab its data
        print(json.dumps({"evt": "crm_mail_watch_error", "err": repr(exc)[:160]}),
              file=sys.stderr, flush=True)
    return len(doc.get("users") or [])


def stale_mailboxes(doc, now=None):
    """{address: last good sync} for every mailbox that should be syncing and is not. 'error' counts:
    warpdrive sets it while it rebuilds, which is where a sync can hang for days."""
    now = now or time.time()
    out = {}
    for u in doc.get("users") or []:
        if u.get("mailbox") in (None, "", "disconnected") or u.get("is_active") is False:
            continue
        ts = int(u.get("mailbox_sync_ts") or 0)
        if now - ts > MAIL_STALE_S:
            out[str(u.get("email") or "").lower()] = ts
    return out


def watch_mail(doc, send=None, now=None):
    """One message when a mailbox stops syncing, one when it is back. 23-26 Dec 2026 the CRM read no
    mail for days and only the log knew. The state is written BEFORE sending: never twice."""
    if send is None:
        from .notify import both as send
    path = os.path.join(DIR, MAIL_STATE)
    before = _read_json(path) if os.path.exists(path) else {}
    stale = stale_mailboxes(doc, now)
    known = {str(u.get("email") or "").lower(): u for u in doc.get("users") or []}
    new = sorted(set(stale) - set(before))
    back = sorted(e for e in set(before) - set(stale)
                  if (known.get(e) or {}).get("mailbox") not in (None, "", "disconnected"))
    if set(stale) == set(before):
        return new, back
    _atomic_write(path, json.dumps({e: before.get(e, stale[e]) for e in stale}).encode("utf-8"))

    def when(ts):
        return time.strftime("%d %b %H:%M UTC", time.gmtime(ts)) if ts else "never"
    if new:
        send("CRM: mail sync has stopped", "\n".join(
            "%s: last good sync %s" % (e, when(stale[e])) for e in new)
            + "\nNew mail does not reach crm.herkos.net until this is fixed.")
    if back:
        send("CRM: mail sync is working again", "\n".join(
            "%s: synced %s" % (e, when(int(known[e].get("mailbox_sync_ts") or 0))) for e in back))
    return new, back


def read_snapshot():
    if not os.path.exists(SNAPSHOT):
        return None, ("no snapshot yet - the droplet agent writes one every 5 minutes once the "
                      "CRM is installed (python ship.py)")
    try:
        doc = _read_json(SNAPSHOT)
    except Exception as exc:
        return None, "the snapshot could not be read: %s" % exc
    age = int(time.time()) - int(doc.get("received_ts") or 0)
    if age > SNAPSHOT_STALE_S:
        return doc, ("the snapshot is %d minutes old: the sync timer on the droplet has stopped "
                     "(crm-sync.timer)" % (age // 60))
    return doc, ""


def view():
    """Everything Admin -> CRM renders, from ONE read of each file (class 56)."""
    roster = load_roster()
    snap, why = read_snapshot()
    users = {str(u.get("email") or "").lower(): u for u in ((snap or {}).get("users") or [])}
    people = []
    for r in roster:
        u = users.pop(r["email"], None)
        people.append(dict(r, crm=u, state=("disabled" if r["disabled"]
                                            else "active" if u else "invited")))
    # Signed in through the domain rule with no roster line: listed, never hidden.
    for e, u in sorted(users.items()):
        people.append({"email": e, "name": u.get("name") or "", "admin": bool(u.get("is_admin")),
                       "disabled": False, "crm": u, "state": "domain", "added_by": "",
                       "added_ts": None, "updated_ts": None})
    return {"people": people,
            "activity": (snap or {}).get("activity") or [],
            "totals": (snap or {}).get("totals") or {},
            "generated_ts": (snap or {}).get("generated_ts"),
            "received_ts": (snap or {}).get("received_ts"),
            "warning": why,
            "floor": sorted(_floor())}
