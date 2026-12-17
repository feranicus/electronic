"""taskboard.py - who may use the Kaneo board (tasks.herkos.net), who administers it, and what
they are doing there. The data behind the Admin -> Kaneo tab.

TWO FILES, BOTH IN colt-web's /data VOLUME (DATA_DIR/tasks/):
  roster.json    written HERE, by an administrator, through /api/admin/tasks. The decision.
  snapshot.json  written by the droplet agent (deploy/tasks/agent.py `sync`, every 5 minutes),
                 read from Kaneo's own Postgres. The measurement.

The agent reaches both with `docker exec colt-web python3 -c "from app import taskboard ..."`, so
the path has ONE home (this module) and nobody has to guess where a compose volume landed on the
host (class 39). Kaneo's database is never opened from colt-web: the board's Postgres sits on an
`internal: true` network and stays there.

WHY A ROSTER AND NOT KANEO'S OWN USER TABLE. Kaneo creates its account the first time a person
signs in through the herkos.net code gate (OIDC). Pre-inserting rows into its `user` table would
race better-auth's account linking for an email that already exists, and a person locked out of
the board by our own pre-provisioning is worse than one who appears on first sign-in. So adding a
person here AUTHORISES them; their Kaneo account follows on first sign-in, and the next sync
applies the admin role and the workspace membership the roster says they should have.

FLOOR. Every address in colt_auth.ADMIN_EMAILS is a Kaneo administrator whatever the file says,
and cannot be disabled here - the same floor the Users tab has, for the same reason: a page that
can remove the last person able to undo it is a one-way door.
"""
import json
import os
import re
import tempfile
import time

from .settings import DATA_DIR

DIR = os.path.join(str(DATA_DIR), "tasks")
ROSTER = os.path.join(DIR, "roster.json")
SNAPSHOT = os.path.join(DIR, "snapshot.json")

# The team as the operator gave it on 17 Dec 2026 (Google Workspace user list). Committed, like
# ADMIN_EMAILS and USER_QUOTAS, because "who may use this and who decides" belongs where it can be
# audited. Used only until the first administrative edit writes roster.json.
SEED = (
    {"email": "feranicus@s4biz.io", "name": "Stars4business OU", "admin": True},
    {"email": "assad@s4biz.io", "name": "Assad Kondakji", "admin": False},
    {"email": "dima@s4biz.io", "name": "Dima Diall", "admin": False},
    {"email": "evgeny@s4biz.io", "name": "Evgeny Vainshtein", "admin": False},
    {"email": "nick@s4biz.io", "name": "Nick Brodetski", "admin": False},
    {"email": "valeryl@s4biz.io", "name": "Valery Levchenko", "admin": False},
)

_EMAIL = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9.-]+\.[a-z]{2,}$")
SNAPSHOT_STALE_S = 20 * 60          # four missed 5-minute syncs


def _floor():
    try:
        import colt_auth
        return {e.lower() for e in colt_auth.ADMIN_EMAILS}
    except Exception:
        return set()


def valid_email(e):
    return bool(_EMAIL.match((e or "").strip().lower()))


def _atomic_write(path, data_bytes):
    """temp + os.replace, extension preserved (class 40): an admin save and the agent's write can
    land together, and a torn JSON file would empty the page."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data_bytes)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _read_json(path):
    with open(path, "rb") as fh:
        return json.loads(fh.read().decode("utf-8"))


def _normal(entry):
    e = str(entry.get("email") or "").strip().lower()
    return {"email": e,
            "name": str(entry.get("name") or "").strip()[:120],
            "admin": bool(entry.get("admin")),
            "disabled": bool(entry.get("disabled")),
            "added_by": str(entry.get("added_by") or ""),
            "added_ts": entry.get("added_ts"),
            "updated_ts": entry.get("updated_ts")}


def load_roster():
    """[entries], floor applied. A missing file is the SEED; an unreadable one RAISES - a roster
    nobody can read must not silently become 'nobody' or 'the seed' (class 38)."""
    if os.path.exists(ROSTER):
        raw = _read_json(ROSTER)
        rows = [_normal(r) for r in (raw.get("people") or []) if valid_email(r.get("email"))]
    else:
        rows = [_normal(r) for r in SEED]
    by = {r["email"]: r for r in rows}
    for e in _floor():
        r = by.setdefault(e, _normal({"email": e}))
        r["admin"], r["disabled"] = True, False
    return sorted(by.values(), key=lambda r: (not r["admin"], r["email"]))


def _save(rows):
    _atomic_write(ROSTER, json.dumps({"version": 1, "people": rows}, indent=1,
                                     sort_keys=True).encode("utf-8"))


def upsert(email, name="", admin=False, by=""):
    """Add a person or change their name/admin flag. Returns the stored entry."""
    e = (email or "").strip().lower()
    if not valid_email(e):
        raise ValueError("not an email address: %r" % email)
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
        raise ValueError("%s is on the committed administrator list and cannot be disabled" % e)
    rows = {r["email"]: r for r in load_roster()}
    if e not in rows:
        raise KeyError(e)
    rows[e]["disabled"] = bool(disabled)
    rows[e]["updated_ts"] = int(time.time())
    _save(list(rows.values()))
    return rows[e]


def roster_state(email):
    """'member' | 'disabled' | None. Read by the gate on every request; a broken file REFUSES."""
    e = (email or "").strip().lower()
    for r in load_roster():
        if r["email"] == e:
            return "disabled" if r["disabled"] else "member"
    return None


def write_snapshot(data_bytes):
    """Called by the droplet agent. Validated before it replaces the last good one."""
    doc = json.loads(data_bytes.decode("utf-8"))
    if not isinstance(doc, dict) or "users" not in doc:
        raise ValueError("not a Kaneo snapshot")
    doc["received_ts"] = int(time.time())
    _atomic_write(SNAPSHOT, json.dumps(doc).encode("utf-8"))
    return len(doc.get("users") or [])


def read_snapshot():
    """(doc or None, why). A missing or stale snapshot is SAID, never rendered as an empty team."""
    if not os.path.exists(SNAPSHOT):
        return None, ("no snapshot yet - the droplet agent writes one every 5 minutes once the "
                      "board is installed (python ship.py)")
    try:
        doc = _read_json(SNAPSHOT)
    except Exception as exc:
        return None, "the snapshot could not be read: %s" % exc
    age = int(time.time()) - int(doc.get("received_ts") or 0)
    if age > SNAPSHOT_STALE_S:
        return doc, ("the snapshot is %d minutes old: the sync timer on the droplet has stopped "
                     "(tasks-sync.timer)" % (age // 60))
    return doc, ""


def view():
    """Everything the Admin -> Kaneo tab renders, merged from ONE read of each file (class 56)."""
    roster = load_roster()
    snap, why = read_snapshot()
    users = {str(u.get("email") or "").lower(): u for u in ((snap or {}).get("users") or [])}
    people = []
    for r in roster:
        u = users.pop(r["email"], None)
        people.append(dict(r, kaneo=u, state=("disabled" if r["disabled"]
                                              else "active" if u else "invited")))
    # Somebody with a Kaneo account and no roster line got in through the domain rule
    # (@s4biz.io). Listed, never hidden: a person the page cannot see is a person nobody reviews.
    for e, u in sorted(users.items()):
        people.append({"email": e, "name": u.get("name") or "", "admin": "admin" in
                       str(u.get("role") or "").split(","), "disabled": False, "kaneo": u,
                       "state": "domain", "added_by": "", "added_ts": None, "updated_ts": None})
    return {"people": people,
            "activity": (snap or {}).get("activity") or [],
            "totals": (snap or {}).get("totals") or {},
            "generated_ts": (snap or {}).get("generated_ts"),
            "received_ts": (snap or {}).get("received_ts"),
            "warning": why,
            "floor": sorted(_floor())}
