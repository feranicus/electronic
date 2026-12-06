"""Is the security sidecar actually connected to every project, and is anything watching them?

WHY THIS EXISTS. The operator: "after implementing our security guardrails I do not get nothing on
to my telegram from jev.best from jobhuntwow from polara? who visited? why?" He was right, and the
answer was worse than a bug:

  * `perseus_client.py` was COPIED into jobhuntwow and jev.best and imported by NOTHING. Correct
    code, wired to no request path. This repository already records the rule -- a control that is
    correct and unreachable is not a control -- and I broke it while shipping the thing.
  * even wired, the client is ENFORCEMENT ONLY. It reads a blocklist and answers allow/deny. It has
    no telemetry and no alerting, so it was never going to say who visited jev.best.
  * every alert he does receive comes from `app/notify.py` + `alerts.py`, which live in colt-web and
    nowhere else. The other projects have no equivalent, so there was no path for a message to
    travel down. Nothing was broken; nothing was built.

So this module answers the question with EVIDENCE, per project, and distinguishes the three states
that look identical from a dashboard and mean completely different things:

    LIVE      the project is logging AND the sidecar is beating   -> protected and observed
    OBSERVED  the project is logging, no sidecar heartbeat        -> we can see it, it is unguarded
    SILENT    no logs at all in the window                        -> WE ARE BLIND, not "it is safe"

The third is the one that matters. A dashboard that renders "no attacks" for a project that is not
shipping a single line is the same defect as a backup that reports success while copying nothing.
"""
import json
import os
import time

# THE CONTRADICTION CHECK, AND IT MAY ONLY LABEL. It blocks nothing and can block nothing; see
# client_truth.py. Imported both ways because this module is loaded as `app.fleet` in the container
# and as a bare module by the tests. An import failure costs the visitors/clients SPLIT and nothing
# else: every row then renders `none`, which is exactly the honest answer when the thing that would
# have judged the lines is not here. A status page must never 500 over a lookup that makes it more
# accurate.
try:
    from . import client_truth as _client_truth
except ImportError:                      # standalone import (tests)
    try:
        import client_truth as _client_truth
    except ImportError:
        _client_truth = None

# THE ASSET LEDGER, imported here only for its FLOOR. This module reads the `av` integer that the
# two emitters already stamped on the record; it never calls note() and never touches the ledger's
# memory, so the count on a line from jobhuntwow is judged against the same number as a count on a
# line from colt-web. An import failure costs the CONFIRMED promotion and nothing else: those
# addresses fall back to whatever the fetch-metadata check said, which is where they already were.
try:
    from . import asset_trace as _asset_trace
except ImportError:                      # standalone import (tests)
    try:
        import asset_trace as _asset_trace
    except ImportError:
        _asset_trace = None

BEAT_DIR = os.environ.get("PERSEUS_BEATS", "/var/log/colt/perseus_beats")
EVENTS = os.environ.get("EVENTS_LOG", "/var/log/colt/events.log")
# EVERY LOG THIS CONTAINER CAN SEE. klima and s4biz write to their OWN volumes, so reading only the
# shared one reported them as unseeable -- a statement about where we looked, not about them.
# docker-compose.web.yml mounts those volumes read-only at these paths; a path that is not mounted
# is skipped, so the list is safe on a box where a project does not exist.
# EMPTY BY DEFAULT, AND THAT IS THE POINT. The first version mounted klima's and s4biz's event
# volumes into colt-web with `external: true` -- which made cybergod UNDEPLOYABLE anywhere those
# volumes are absent, and staging proved it by refusing the deploy. A status page is never worth
# coupling a deploy to a sibling project. Set EXTRA_EVENT_LOGS on a host where they ARE mounted.
EXTRA_EVENTS = [p for p in os.environ.get("EXTRA_EVENT_LOGS", "").split(":") if p]
BLOCKLIST = os.environ.get("PERSEUS_BLOCKLIST", "/var/log/colt/perseus_blocklist.json")

# The fleet, and the log `service` each one stamps. Committed rather than discovered: a project
# that stops reporting must show up as SILENT, and a list built from whatever happens to be in the
# log can never notice an absence -- it would simply stop mentioning it.
PROJECTS = [
    {"key": "colt-web", "name": "cybergod.ai", "service": "colt-web"},
    {"key": "jhw-web", "name": "jobhw.org", "service": "jhw-web"},
    # jev.best and klimaanlage-preise.de (polara-web) removed 6 Dec 2026 - retired 19 Nov
    # (estate.RETIRED); a dead row here reads as an outage on the one page meant to show the
    # estate's health.
    # own_log: this project writes to ITS OWN event volume, which colt-web does not mount. Absence
    # of its lines here is a statement about where this container can look, NOT about the project.
    {"key": "s4biz-web", "name": "s4biz.io", "service": "s4biz-web", "own_log": "s4biz_events"},
]

STALE_BEAT_S = 15 * 60      # the client beats every 60s; 15 min of silence is a dead sidecar
WINDOW_S = 24 * 3600


def _beats():
    """One heartbeat file per service, written by perseus_client. ABSENCE IS THE SIGNAL: it means
    that project is not running the client, which is exactly the state we were blind to."""
    out = {}
    try:
        for fn in os.listdir(BEAT_DIR):
            if not fn.endswith(".json") or fn.startswith("."):
                continue
            try:
                with open(os.path.join(BEAT_DIR, fn), encoding="utf-8") as fh:
                    d = json.load(fh)
                if isinstance(d, dict) and d.get("service"):
                    out[d["service"]] = d
            except Exception:
                continue                 # one unreadable beat must not hide the others
    except Exception:
        pass                             # no directory yet == no sidecar has ever run
    return out


def _loki_query_url():
    """LOKI_URL in colt-web's .env is the PUSH endpoint the deploy writes
    (http://videodead-loki-1:3100/loki/api/v1/push). The query API is the same host, other path."""
    u = os.environ.get("LOKI_URL", "")
    return (u.split("/loki/api/v1/")[0] + "/loki/api/v1/query_range") if "/loki/api/v1/" in u else ""


def _num(name, default, cast):
    """A config value must never be able to stop this MODULE FROM IMPORTING.

    `int(os.environ.get(...))` at module level looks harmless and is not: the route does
    `from . import fleet` inside the handler, so an empty or non-numeric env var raises ValueError
    on EVERY request and the page shows nothing but "Could not read the fleet status." -- with no
    hint that the cause is a typo in a .env file. Fall back to the default and SAY SO on stdout,
    which promtail ships to Loki, so the next person reads a cause instead of guessing at one.
    """
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return cast(raw)
    except Exception:
        print('{"evt":"fleet_config_bad","name":"%s","value":"%s","using":"%s"}'
              % (name, str(raw)[:40], default), flush=True)
        return default


LOKI_TIMEOUT_S = _num("PERSEUS_LOKI_TIMEOUT", 3.0, float)
# Raw lines pulled per own-log project per window. Bounded because a status page must not be a
# lever for making our own server work; if a project genuinely exceeds it the counts are reported
# as a FLOOR rather than silently understated (see _loki_events).
LOKI_EVENT_LIMIT = _num("PERSEUS_LOKI_LIMIT", 2000, int)
# Traffic counts do not need per-minute freshness, and every refresh is a real query against a
# shared Loki. Five minutes, refreshed off the request path.
LOKI_EVENT_TTL_S = _num("PERSEUS_LOKI_TTL", 300, int)
# DEFAULT OFF. THIS IS A RETREAT TO THE LAST STATE THAT DEMONSTRABLY WORKED.
#
# The traffic-from-Loki lookup is the ONLY thing the last two ships put on the request path, and
# the Admin page has been dead for both of them. It has never once been observed working. Three
# rules in CLAUDE.md say what to do here and I ignored all of them: measure before naming a cause,
# an optional lookup may never make a page worse, and a feature nobody can see is not a feature.
#
# With this OFF, status() takes exactly the path of the version the operator last saw working:
# klima and s4biz render `elsewhere` with `active` sidecars proven by their stdout heartbeat, which
# was already working in production. The counts go back to being honestly unavailable rather than
# dishonestly absent.
#
# It is turned back on -- per box, no redeploy -- once the fleet telemetry below shows what the
# endpoint is actually doing:  python set_secret.py PERSEUS_LOKI_EVENTS   (value: 1)
LOKI_EVENTS_ON = os.environ.get("PERSEUS_LOKI_EVENTS", "0") == "1"
_LOKI_CACHE = {"ts": 0.0, "beats": {}}
_LOKI_EVENTS = {"ts": 0.0, "rows": [], "ok": False, "partial": False, "busy": False}
# Tried in order; the FIRST that returns anything wins. See _loki_beats for why this is a list.
LOKI_BEAT_SELECTORS = [s for s in os.environ.get(
    "PERSEUS_LOKI_SELECTORS", '{container=~".+"}:{job=~".+"}:{service_name=~".+"}').split(":") if s]

# --------------------------------------------------------------------------------- THE SOC HALF
# EVERYTHING ABOVE ANSWERS "CAN WE SEE THIS PROJECT". NONE OF IT ANSWERS "IS ANYTHING STOPPED".
# The operator was told, correctly, that this page is observation and almost nothing on it is
# enforcement. The evidence was on the page the whole time and nobody read it as a finding: every
# row said `enforcing cycle 0`. hub.cycle() sets rs["cycle"] to 1 on its FIRST success, so cycle 0
# on all five rows means no cycle has ever completed -> publish() never wrote a blocklist ->
# perseus_client.check() iterates an EMPTY pattern list on all five sites. `live` was true and
# irrelevant. So the same three facts get asked of the security posture:
#
#   IS ANYTHING ENFORCED   the sidecar's own beat carries the ruleset cycle it LOADED; the
#                          published file carries how many rules that cycle contains.
#   HAS THE BRAIN RUN      `evt=perseus_publish`, printed by perseus/hub.py.
#   WOULD AN ATTACK REACH  can colt-web read this project's lines at all -- watch() and this page
#   THE OPERATOR           read the SAME rows, so the question is already answered, in the wrong
#                          vocabulary. Said in words here.
#
# `evt=perseus_publish` is printed to STDOUT and nowhere else -- the hub does not write the shared
# events log -- so Loki is the only place it can be read from, and THE LINE CARRIES NO TIMESTAMP OF
# ITS OWN. This lookup therefore reports a COUNT over a window and never "the latest line":
# _loki_fetch merges several streams and only the first is guaranteed newest-first, so reading
# rows[0] as "the most recent publish" would be an ordering assumption dressed up as a measurement.
# WHEN the last successful publish happened is answered by the blocklist file's own mtime, which
# _cycle() already reads -- one reader of that file, not two.
#
# DEFAULT OFF, inheriting the traffic lookup's setting, for the reason written on LOKI_EVENTS_ON
# above: a Loki query on this request path has taken the page down twice, and a feature nobody has
# watched working is off. It gets its OWN name so it can be turned on alone, per box, no redeploy:
#     python set_secret.py PERSEUS_LOKI_PUBLISH   (value: 1)
LOKI_PUBLISH_ON = os.environ.get(
    "PERSEUS_LOKI_PUBLISH", os.environ.get("PERSEUS_LOKI_EVENTS", "0")) == "1"
PUBLISH_LOOKBACK_S = _num("PERSEUS_PUBLISH_LOOKBACK", 7 * 24 * 3600, int)
PUBLISH_TTL_S = _num("PERSEUS_PUBLISH_TTL", 600, int)
# `lookup` is an ENUM KEY and is never translated -- the label is chosen at render time, because
# translating a key makes rows silently vanish. The counts are None until a query has actually
# COMPLETED: "we have not asked yet", "we asked and Loki did not answer" and "Loki answered, there
# were none" are three different facts and this module exists to keep them apart.
_PUBLISH = {"ts": 0.0, "busy": False,
            "val": {"lookup": "pending", "runs": None, "ok": None, "failed": None,
                    "cycle": None, "err": None}}


def _loki_beats():
    """The heartbeat of a project whose beat FILE this container cannot reach.

    klima and s4biz write their heartbeat beside their OWN event log, on a volume colt-web does not
    mount and must not -- that `external:` coupling is exactly what the staging gate refused, and a
    status page is never worth making cybergod's deploy depend on a sibling project. But
    `perseus_client._beat()` also PRINTS the beat to stdout, and this box's promtail ships every
    container's stdout to the SAME Loki. So the beat is OBSERVABLE even where the file is not, which
    is the same accident that made the jobhuntwow abuse reconstructable, used deliberately.

    THE UNPROVEN PART, STATED RATHER THAN HIDDEN: the label scheme of that promtail is not verified
    from here, and this repository has already paid a week for querying a label that was never
    deployed. So several candidate selectors are tried and the first that returns anything wins; the
    line filter does the real work because "perseus_beat" is a rare string. If NONE answers, this
    returns {} and the caller degrades to exactly the previous behaviour -- it can make the page
    more accurate, never less.
    """
    now = time.time()
    if now - _LOKI_CACHE["ts"] < 60:
        return _LOKI_CACHE["beats"]
    _LOKI_CACHE["ts"] = now                       # stamp first: a dead Loki must not be retried per request
    rows, _answered = _loki_fetch('|= "perseus_beat"', now - STALE_BEAT_S, 200)
    found = {}
    for d in rows:
        if d.get("evt") == "perseus_beat" and d.get("service"):
            prev = found.get(d["service"]) or {}
            if int(d.get("ts") or 0) >= int(prev.get("ts") or 0):
                found[d["service"]] = d
    _LOKI_CACHE["beats"] = found
    return found


def _loki_fetch(line_filter, start_ts, limit):
    """Parsed JSON lines from the shared Loki, newest first.

    Returns (rows, ANSWERED). **`answered` is not `len(rows)`.** "Loki says this project sent
    nothing" and "Loki never answered" are different facts, and rendering the second as a zero is
    the exact defect this module exists to prevent -- it is the logship failure, on a dashboard.

    ONE query implementation, used by the heartbeat lookup AND the traffic lookup, so the badge and
    the numbers beside it can never disagree about which Loki they asked or how.
    """
    base = _loki_query_url()
    if not base:
        return [], False
    import urllib.parse
    import urllib.request
    now = time.time()
    answered = False
    for sel in LOKI_BEAT_SELECTORS:
        # Bound BEFORE the try, because `if rows:` below is read outside it. It happens to be
        # unreachable on the failing path today (every except continues), but a name whose binding
        # depends on which branch of a try ran is one edit away from a NameError -- and a NameError
        # here is another 500 on the page this function is not allowed to break.
        rows = []
        try:
            url = "%s?%s" % (base, urllib.parse.urlencode({
                "query": "%s %s" % (sel, line_filter),
                "start": "%d000000000" % int(start_ts),
                "end": "%d000000000" % int(now),
                "limit": limit, "direction": "backward"}))
            with urllib.request.urlopen(url, timeout=LOKI_TIMEOUT_S) as r:
                doc = json.loads(r.read().decode("utf-8", "replace"))
            answered = True
            # THE PARSING STAYS INSIDE THE try. It used to sit after it, so an unexpected envelope
            # (`doc` not a dict) raised AttributeError straight out of this function, past every
            # caller, into a 500 -- and the whole Fleet page rendered "Could not read the fleet
            # status". An optional lookup must not be able to take the page down.
            for stream in (doc.get("data") or {}).get("result") or []:
                for _ts, line in stream.get("values") or []:
                    # The container's stdout line may carry a prefix; the JSON starts at the brace.
                    try:
                        d = json.loads(line[line.index("{"):])
                    except Exception:
                        continue
                    if isinstance(d, dict):
                        rows.append(d)
        except Exception:
            continue                      # this selector (or this Loki) did not answer; try the next
        if rows:
            return rows, True             # this selector works; stop probing the others
    return [], answered


def _loki_events(block=False):
    """The TRAFFIC of a project whose event volume this container does not mount.

    THE ZERO THAT PROMPTED THIS. klima and s4biz showed `0 requests · 0 attack-shaped · 0 visitors
    · 0 alerts` while both were plainly serving traffic, because every count on this page came from
    a FILE on the shared volume and their lines are on their own. Worse than the cosmetics: the
    SAME read feeds `watch()`, so those two projects could not page the operator about a scanner.
    That is not a smaller version of cybergod's security; it is none of it.

    Both promtails already push to the SAME Loki as everything else on this box, so their `evt=http`
    lines have been there the whole time. Reading them costs no volume mount, and therefore none of
    the `external:` deploy coupling that staging refused.

    Returns (rows, ok, partial). PARTIAL matters: the fetch is bounded, so a project that really
    exceeds the limit would otherwise be reported with a confident, wrong, too-small number -- the
    caller says "at least N" instead.

    THE PAGE MUST NEVER WAIT FOR THIS, and the first version made it wait. Two projects x three
    candidate selectors x a 3s timeout is up to 18 SECONDS of blocking on a cold cache, on a query
    far heavier than the heartbeat's (24 hours instead of 15 minutes, 5000 lines instead of 200).
    The admin page stopped loading at all. The comment on the beat cache four functions up already
    said it -- "a status page that hangs is its own outage" -- and this ignored it.

    So the request path only ever READS the cache; a daemon thread refreshes it. A cold cache
    renders `elsewhere` for one page load and the numbers appear on the next. The alerting loop
    passes block=True, because it runs in the background and has the time the page does not.
    """
    own = [p["service"] for p in PROJECTS if p.get("own_log")]
    now = time.time()
    if not own or not LOKI_EVENTS_ON:
        return [], False, False
    if now - _LOKI_EVENTS["ts"] < LOKI_EVENT_TTL_S:
        return _LOKI_EVENTS["rows"], _LOKI_EVENTS["ok"], _LOKI_EVENTS["partial"]
    if not block:
        _loki_events_async(own)
        return _LOKI_EVENTS["rows"], _LOKI_EVENTS["ok"], _LOKI_EVENTS["partial"]
    _loki_events_now(own)
    return _LOKI_EVENTS["rows"], _LOKI_EVENTS["ok"], _LOKI_EVENTS["partial"]


def _loki_events_async(own):
    """Refresh in the background, at most one refresh in flight."""
    if _LOKI_EVENTS.get("busy"):
        return
    _LOKI_EVENTS["busy"] = True
    try:
        import threading
        threading.Thread(target=_loki_events_now, args=(own,), daemon=True).start()
    except Exception:
        _LOKI_EVENTS["busy"] = False      # could not spawn: the page still renders, just without it


def _loki_events_now(own):
    """The actual fetch. Wrapped whole: nothing in here may reach a caller as an exception."""
    now = time.time()
    _LOKI_EVENTS["ts"] = now              # stamp first, as above
    rows, ok, partial, seen_keys = [], False, False, set()
    try:
        for svc in own:
            # Filter on the bare service NAME, never on `"service": "x"`: json.dumps separator
            # spacing is not something to guess at inside a substring filter, and guessing wrong
            # fails silently and looks exactly like innocence. The line is parsed and the field
            # checked properly below.
            got, answered = _loki_fetch('|= "%s"' % svc, now - WINDOW_S, LOKI_EVENT_LIMIT)
            ok = ok or answered
            if len(got) >= LOKI_EVENT_LIMIT:
                partial = True
            # The heartbeat is on stdout too and carries the same service name, so it comes back
            # with this query. Drop it: _loki_beats already owns that question, it is not traffic,
            # and ~1440 beats a day would eat the line budget real requests need.
            # DEDUPE, because one request can produce TWO stdout lines: the project's own telemetry
            # AND the perseus sidecar's observe(). Counting both would double every number on the
            # page -- a confident wrong figure, worse than the zero it replaces. The key is the
            # request itself; `ts` is whole seconds, so two identical requests from one address in
            # the same second collapse into one. A known, bounded UNDERCOUNT in the noisiest
            # direction only, stated here rather than discovered later.
            for d in got:
                if d.get("service") != svc or d.get("evt") == "perseus_beat":
                    continue
                k = (d.get("evt"), d.get("ts"), d.get("ip"), d.get("method"), d.get("path"))
                if k in seen_keys:
                    continue
                seen_keys.add(k)
                rows.append(d)
        _LOKI_EVENTS["rows"], _LOKI_EVENTS["ok"], _LOKI_EVENTS["partial"] = rows, ok, partial
    except Exception:
        pass                              # a refresh that fails leaves the previous answer standing
    finally:
        _LOKI_EVENTS["busy"] = False
    return _LOKI_EVENTS["rows"], _LOKI_EVENTS["ok"], _LOKI_EVENTS["partial"]


def _all_beats():
    """File beats, plus Loki-observed beats ONLY for projects whose beat file we cannot reach.

    The file is authoritative where it exists: colt-web writes it and reads it, so it cannot lie
    about itself. Loki is consulted only to answer the question the file physically cannot."""
    out = _beats()
    if any(p.get("own_log") and p["service"] not in out for p in PROJECTS):
        for svc, d in _loki_beats().items():
            out.setdefault(svc, d)
    return out


def _tail_events(limit_bytes=4_000_000, block=False, loki_rows=None):
    """Every event this container can reach: the mounted logs FIRST, then Loki for the projects
    whose log is not among them.

    The Loki rows are merged HERE, in the one function both `status()` (the counts) and `since()`
    -> `watch()` (the alerting) already call, so the page and the pager cannot end up looking at
    different traffic. A file that IS mounted always wins: it needs no network and it is still
    readable when Loki is the thing that is down, which is exactly when this page gets opened.

    `block` is passed straight through: the HTTP request path must never wait on Loki, the
    background alerting loop must, because an alert computed from an empty cache is not a quiet
    project -- it is a scanner nobody was told about.

    `loki_rows` lets a caller that has ALREADY read the cache hand its snapshot in, so one response
    is built from ONE snapshot. status() needs that: it reads the cache for the counts and again for
    the badges, and a background refresh landing between the two reads would let a service be listed
    as readable while its numbers came from the older, emptier snapshot -- `live` with zeros, the
    exact confident-wrong-number this page exists to prevent."""
    rows = []
    for path in [EVENTS] + EXTRA_EVENTS:
        rows.extend(_tail_one(path, limit_bytes))
    seen = {r.get("service") for r in rows}
    if any(p.get("own_log") and p["service"] not in seen for p in PROJECTS):
        rows.extend(loki_rows if loki_rows is not None else _loki_events(block=block)[0])
    return rows


def _tail_one(EVENTS, limit_bytes=4_000_000):
    """Read the tail of the shared events log. Every project on this box writes there, so one read
    answers 'who is alive' for all of them without a Loki round trip -- and it still works when
    Loki is down, which is precisely when a status page is being looked at."""
    rows = []
    try:
        size = os.path.getsize(EVENTS)
        with open(EVENTS, "rb") as fh:
            if size > limit_bytes:
                fh.seek(size - limit_bytes)
                fh.readline()            # drop the partial first line
            cutoff = time.time() - WINDOW_S
            for raw in fh:
                try:
                    d = json.loads(raw.decode("utf-8", "replace"))
                except Exception:
                    continue
                if isinstance(d, dict) and (d.get("ts") or 0) >= cutoff:
                    rows.append(d)
    except Exception:
        pass
    return rows


def _cycle():
    """THE ONE READER OF THE PUBLISHED BLOCKLIST. Every enforcement claim on this page comes from
    here; a second reader would be a second answer to "how many rules are armed".

    `patterns: 0` ON THE FAILURE PATH WAS THE DEFECT. An unreadable file returned a confident zero,
    which renders as "no rules published" -- indistinguishable from "the file is not mounted in this
    container" and from "the JSON is corrupt". Those are three different states and only one of them
    is about perseus. Unreadable now returns None everywhere and NAMES the error, which is the same
    rule the project rows already obey.

    `enforcing` is the question the operator actually asked, answered here rather than re-derived by
    each caller: a blocklist is only enforcing if a cycle has completed AND that cycle armed at
    least one pattern. cycle 0, or cycle 4 with an empty pattern list, both block nothing.
    """
    out = {"cycle": None, "patterns": None, "age_s": None, "generated": None,
           "readable": False, "enforcing": False, "path": BLOCKLIST, "err": None}
    try:
        with open(BLOCKLIST, encoding="utf-8") as fh:
            d = json.load(fh)
        if not isinstance(d, dict):
            raise ValueError("the blocklist is not a JSON object")
        pats = d.get("patterns")
        out["cycle"] = d.get("cycle")
        # A `patterns` key that is not a LIST is not a count. len() on a dict would return a
        # plausible number for a document we did not understand, which is worse than saying so.
        out["patterns"] = len(pats) if isinstance(pats, list) else None
        out["generated"] = d.get("generated")
        out["readable"] = True
        try:
            out["age_s"] = int(time.time() - os.path.getmtime(BLOCKLIST))
        except Exception:
            out["age_s"] = None       # we read the content but not the mtime; do not invent one
        out["enforcing"] = bool((out["cycle"] or 0) >= 1 and (out["patterns"] or 0) > 0)
    except Exception as exc:
        out["err"] = repr(exc)[:160]
    return out


def _publish(block=False):
    """Has the BRAIN run? Counted from `evt=perseus_publish` over PUBLISH_LOOKBACK_S.

    THE PAGE MUST NEVER WAIT FOR THIS. Same discipline as _loki_events, for the same reason: the
    only two things this repository has ever put on this request path were Loki queries, and the
    Admin page was dead for both ships. The request path READS the cache; a daemon thread fills it.
    `block=True` exists for a caller that is not a page.

    A zero here is only ever reported once a query has ANSWERED. `lookup` says which of the four
    states we are in, so nothing downstream has to guess whether `runs: 0` means "the brain has not
    published" or "we never asked".
    """
    now = time.time()
    if not LOKI_PUBLISH_ON:
        return {"lookup": "off", "runs": None, "ok": None, "failed": None, "cycle": None,
                "err": None, "lookback_h": PUBLISH_LOOKBACK_S // 3600}
    if now - _PUBLISH["ts"] >= PUBLISH_TTL_S:
        if block:
            _publish_now()
        else:
            _publish_async()
    out = dict(_PUBLISH["val"])
    out["lookback_h"] = PUBLISH_LOOKBACK_S // 3600
    return out


def _publish_async():
    """Refresh in the background, at most one refresh in flight."""
    if _PUBLISH.get("busy"):
        return
    _PUBLISH["busy"] = True
    try:
        import threading
        threading.Thread(target=_publish_now, daemon=True).start()
    except Exception:
        _PUBLISH["busy"] = False      # could not spawn: the page still renders, just without it


def _publish_now():
    """The actual fetch. Wrapped whole: nothing in here may reach a caller as an exception."""
    now = time.time()
    _PUBLISH["ts"] = now              # stamp first: a dead Loki must not be retried per request
    try:
        rows, answered = _loki_fetch('|= "perseus_publish"', now - PUBLISH_LOOKBACK_S, 500)
        if not answered:
            # ASKED AND UNANSWERED IS NOT ZERO. Leave the counts unmeasured and say which happened.
            _PUBLISH["val"] = {"lookup": "no_answer", "runs": None, "ok": None, "failed": None,
                               "cycle": None, "err": None}
            return _PUBLISH["val"]
        runs = ok = failed = 0
        cycle, err = None, None
        for d in rows:
            if d.get("evt") != "perseus_publish":
                continue
            runs += 1
            if d.get("ok"):
                ok += 1
                c = d.get("cycle")
                if isinstance(c, int) and (cycle is None or c > cycle):
                    cycle = c
            else:
                failed += 1
                err = err or (str(d.get("err") or "")[:160] or None)
        _PUBLISH["val"] = {"lookup": "ok", "runs": runs, "ok": ok, "failed": failed,
                           "cycle": cycle, "err": err}
    except Exception:
        pass                          # a refresh that fails leaves the previous answer standing
    finally:
        _PUBLISH["busy"] = False
    return _PUBLISH["val"]


def _enforce_phrase(enforce, cycle, patterns):
    """The one sentence that says what a project is ACTUALLY enforcing. ONE HOME: every row's `why`
    composes this, so `live` can never again be printed beside `cycle 0` as if they agreed."""
    if enforce == "unknown":
        return "what it enforces is UNKNOWN: no heartbeat from it reaches this page"
    if enforce == "none":
        return ("the sidecar is running but has loaded NO ruleset (cycle 0), so it blocks NOTHING "
                "-- perseus has never published a blocklist it could read")
    if enforce == "armed":
        return ("the sidecar reports ruleset cycle %s, but how many rules that cycle contains is "
                "not readable from here" % cycle)
    if enforce == "empty":
        return ("the sidecar has ruleset cycle %s loaded and that cycle armed NO blocking rules, "
                "so it blocks nothing" % cycle)
    return "the sidecar is enforcing ruleset cycle %s (%s blocking rules)" % (cycle, patterns)


def since(ts, service=None, block=False):
    """Every event newer than `ts`, optionally for one service. The alerting loop calls this so the
    SAME rules colt-web applies to itself run over the other projects' lines."""
    out = []
    for r in _tail_events(block=block):
        if (r.get("ts") or 0) <= ts:
            continue
        if service and r.get("service") != service:
            continue
        out.append(r)
    return out


def watch(seen_ts, alert):
    """Apply cybergod's OWN detection to every OTHER project's traffic.

    THE POINT OF THE WHOLE DESIGN: the rules, the thresholds and the Telegram credentials stay in
    ONE place. jobhuntwow, jev.best and polara do not each get a copy of alerts.py and a bot token
    -- five copies of a rule set is five things that drift, and a token in five repositories is the
    'one value, several homes' defect this estate keeps paying for. They emit `evt=http`; this
    reads it and pages.

    Returns the newest timestamp it consumed, so the caller cannot re-alert on the same lines.

    block=True: this is a background loop, not a page. It waits for Loki. If it read the same cache
    the page reads, a cold or expired cache would make klima and s4biz look silent, and "no rows"
    would be indistinguishable from "no attack" -- the one inference this codebase forbids."""
    rows = [r for r in since(seen_ts, block=True) if r.get("evt") == "http"]
    if not rows:
        return seen_ts
    newest = max(r.get("ts") or 0 for r in rows)
    try:
        from . import shield
    except Exception:
        return newest                     # no classifier -> no claims. Absence of evidence.

    per = {}
    for r in rows:
        svc = r.get("service") or ""
        if svc == "colt-web":
            continue                      # cybergod already alerts on itself; two paths would double every message
        p = per.setdefault(svc, {"probes": {}, "visitors": set(), "n": 0})
        p["n"] += 1
        ip, path = r.get("ip") or "", (r.get("path") or "")
        try:
            hostile = shield.probe_shape(path)
        except Exception:
            hostile = False
        if hostile and ip:
            p["probes"].setdefault(ip, set()).add(path.split("?")[0])
        elif ip and not hostile:
            p["visitors"].add(ip)

    try:
        from . import shield_console as _sc
    except Exception:
        _sc = None                        # no console -> the legacy flat alert, never silence

    for svc, p in sorted(per.items()):
        name = next((x["name"] for x in PROJECTS if x["service"] == svc), svc)
        # VARIETY, NOT VOLUME. One address asking for many DIFFERENT things it cannot have is a
        # scan; the same address missing one stale link a hundred times is a person. That
        # distinction is what stopped two real visitors being blocked on 10 Aug.
        for ip, paths in sorted(p["probes"].items()):
            if len(paths) < 4:
                continue
            # THE MENU, THROUGH THE ONE CONSOLE. This used to be a flat string: the operator got
            # "SCANNER on jobhuntwow.com" and had nothing to press, because colt-web has no code in
            # that project's request path. It now has `perseus_holds.json`, which that project's
            # sidecar already polls, so the same alert carries the same buttons cybergod's does --
            # minus everything this design cannot honour for a sibling.
            #
            # announce_fleet OWNS the suppression (already held / dismissed / an unanswered menu
            # still on his phone) as well as the send, so the edge-trigger lives beside the state it
            # is triggered on instead of being re-derived here.
            if _sc is None:
                alert("SCANNER on %s\n%s asked for %d distinct probe paths\n  %s"
                      % (name, ip, len(paths), "\n  ".join(sorted(paths)[:6])))
            else:
                _sc.announce_fleet(name, svc, ip, sorted(paths), send=alert)
    return newest


def _emit(**k):
    """Fleet telemetry, through the SAME writer as access logging (telemetry.emit): stdout, which
    promtail ships to Loki, plus the shared events log.

    WHY THIS EXISTS. The operator: "we don't have visibility that that is what causing the issue".
    Correct, and it is the reason this took three ships. Every other request on this box is
    observed; the one page whose whole job is observing was itself unobserved, so when it broke
    there was nothing to read and I guessed instead of measuring. That is defect class 1 pointed
    straight at the observer.

    A second writer here would drift from the first, so this is a thin wrapper, not a copy. It can
    never raise: telemetry that breaks the request it observes is worse than no telemetry.
    """
    try:
        from . import telemetry
        telemetry.emit(**k)
    except Exception:
        try:
            print(json.dumps(dict(k, ts=time.time())), flush=True)
        except Exception:
            pass


def status():
    t0 = time.time()
    try:
        out = _status()
    except Exception as exc:
        # NAMED, then re-raised. The route catches it and renders the cause; this line is what makes
        # the failure searchable in Loki afterwards, with the same key the success path uses.
        _emit(evt="fleet_status", outcome="error", err=repr(exc)[:300],
              ms=int((time.time() - t0) * 1000))
        raise
    _emit(evt="fleet_status", outcome="ok",
          ms=int((time.time() - t0) * 1000),
          projects=len(out.get("projects") or []),
          # The four questions this page can be wrong about, recorded on EVERY call so a change in
          # them is visible as a change, not discovered by someone opening the page.
          states={s: sum(1 for p in out["projects"] if p["state"] == s)
                  for s in ("live", "observed", "silent", "elsewhere")},
          # THE OBSERVER MUST BE OBSERVED, and that now includes the SOC half. `enforcing` going
          # from 0 to 5 is the single most important state change on this estate; discovering it by
          # opening a page is how it stayed at 0 for weeks. Edge-triggered alerting can only watch
          # a number that is written down on every call.
          enforce={e: sum(1 for p in out["projects"] if p.get("enforce") == e)
                   for e in ("unknown", "none", "armed", "empty", "active")},
          alerting={a: sum(1 for p in out["projects"] if p.get("alerting") == a)
                    for a in ("self", "covered", "unknown", "blind")},
          # The two words the operator reads off the page, and the loops behind the first one, so a
          # move from 0 to 5 is observable in Loki instead of discovered by opening the tab.
          soc={s: sum(1 for p in out["projects"] if p.get("soc") == s)
               for s in ("unknown", "off", "partial", "active")},
          # THE OBSERVER MUST BE OBSERVED, and that now includes the thing the SOC word is built
          # from. `off` on cybergod went unread for a day because nothing wrote down WHY the local
          # term was false; these three fields make the next such inversion a change in Loki rather
          # than a discovery on a page.
          shield_measured=(out.get("local_shield") or {}).get("measured"),
          shield_armed=(out.get("local_shield") or {}).get("armed"),
          shield_detection=(out.get("local_shield") or {}).get("detection"),
          soc_next_open=sum(1 for p in out.get("projects") or [] if p.get("soc_next")),
          telegram_on=out.get("telegram_on"),
          brain_loops=(out.get("brain") or {}).get("loops_ok"),
          brain_known=(out.get("brain") or {}).get("loops_known"),
          published_cycle=(out.get("published") or {}).get("cycle"),
          published_patterns=(out.get("published") or {}).get("patterns"),
          published_readable=(out.get("published") or {}).get("readable"),
          publish_lookup=(out.get("publish_evt") or {}).get("lookup"),
          publish_runs=(out.get("publish_evt") or {}).get("runs"),
          loki_events_on=LOKI_EVENTS_ON, loki_ok=out.get("loki_ok"),
          loki_partial=out.get("loki_partial"),
          loki_rows=len(_LOKI_EVENTS.get("rows") or []),
          # None, not a number, when the cache has NEVER been filled. `now - 0.0` printed
          # 1,789,033,753 -- seconds since 1970 dressed up as a cache age. Nobody would act on
          # that, which is the charitable reading; the uncharitable one is that a plausible-looking
          # figure in the next investigation is worse than an honest blank. Same rule the page
          # itself enforces on the projects: never render a number for something not measured.
          loki_cache_age_s=(int(time.time() - _LOKI_EVENTS["ts"]) if _LOKI_EVENTS.get("ts") else None),
          beats_dir=BEAT_DIR, events_log=EVENTS)
    return out


WEEKLY_STATE = os.environ.get("PERSEUS_WEEKLY_STATE", "/var/log/colt/perseus_weekly.json")
WATCH_STATE = os.environ.get("PERSEUS_WATCH_STATE", "/var/log/colt/perseus_watch.json")


def _fresh(path, max_age_s):
    """(ran_at_least_once, age_s) for one of the brain's state files, or (None, None) when it
    cannot be read. None is NOT False: a file we cannot open says nothing about whether the job
    ran, and this page does not turn our own blindness into a verdict about the system."""
    try:
        d = json.load(open(path, encoding="utf-8"))
        age = int(time.time() - os.path.getmtime(path))
        ran = int((d or {}).get("runs") or 0) >= 1 or bool((d or {}).get("generated"))
        return (bool(ran) and age <= max_age_s), age
    except Exception:
        return None, None


def _brain():
    """ARE THE THREE AUTONOMOUS LOOPS ALIVE? One reader, three files, all on the shared volume.

    "AI SOC active" is a claim about DECISION MAKING, not about a process being up, so it is only
    ever true when all three of the loops that make decisions have actually produced their artifact
    recently:

        per incident   perseus-watch   every 10 min   four vendors on ONE live burst
        daily          perseus         04:40 UTC      mine, vet, promote, publish
        weekly         perseus-weekly  Sun 05:20 UTC  re-vet live rules, retire the dormant

    Any of them missing and the honest word is `partial`, never `active`. This is the same rule the
    installer now enforces at deploy time; the page must not be more generous than the gate.
    """
    pub = _cycle()
    daily = None
    if pub.get("readable") is True:
        daily = bool((pub.get("cycle") or 0) >= 1 and (pub.get("age_s") or 0) <= 48 * 3600)
    elif pub.get("readable") is False:
        daily = False
    weekly, w_age = _fresh(WEEKLY_STATE, 8 * 86400)
    watch, i_age = _fresh(WATCH_STATE, 3600)
    known = [x for x in (daily, weekly, watch) if x is not None]
    return {"daily": daily, "weekly": weekly, "watch": watch,
            "weekly_age_s": w_age, "watch_age_s": i_age,
            "loops_ok": sum(1 for x in known if x), "loops_known": len(known)}


def _loops(brain):
    """(unreadable, stale) loop descriptions, derived from the SAME dict the verdict came from.

    ONE HOME for "which loop, proven by which file". The word on the row (`partial`) and the action
    that would clear it are computed from one reading, so they can never end up describing different
    loops -- the two-halves-of-one-screen defect, one column over.

    The paths are read from the module globals at CALL time, not captured at import, because the
    test suite points this module at a temporary estate and a constant frozen at import would name a
    file that is not the one that was actually read.
    """
    spec = (("daily", "perseus.service 04:40 UTC", BLOCKLIST),
            ("weekly", "perseus-weekly Sun 05:20 UTC", WEEKLY_STATE),
            ("watch", "perseus-watch every 10 min", WATCH_STATE))
    return ([f for k, _t, f in spec if brain.get(k) is None],
            [t for k, t, _f in spec if brain.get(k) is False])


def _self_service():
    """WHICH PROJECT THIS CONTAINER IS -- read from the one home that already answers it.

    `telemetry.SERVICE` is stamped on every line this process writes and perseus_client reads the
    same `SERVICE` variable, so the name used here is the name the rows and the heartbeat carry. A
    second reading of the environment would be a second home for "who am I", and the newer one
    always loses. Empty when it cannot be established, which matches no project and therefore
    claims nothing.
    """
    try:
        from . import telemetry
        return str(telemetry.SERVICE or "")
    except Exception:
        return str(os.environ.get("SERVICE") or "")


def _asset_confirms(r):
    """-> True when this record PROVES a browser engine rendered the page. Never raises.

    ONE-WAY POSITIVE AND NOTHING ELSE. True means confirmed. False means NOT CONFIRMED, which is
    not a statement about the client at all: `av` absent (an older line, or a project whose
    asset_trace could not be imported), `av: 0` (a first navigation, a cached repeat visit, an
    inline page) and `av: 1` all return False and all three leave the address exactly where the
    other rungs put it. The caller must never read a False as evidence of a script, and the
    property is asserted across every path in tests/test_asset_trace.py.

    A full headless browser driven by Playwright fetches assets exactly as Chrome does and will be
    confirmed here. That is stated plainly rather than papered over: what this defeats is the cheap
    HTTP-client scraper population, not automation that pays for a real engine.
    """
    try:
        if _asset_trace is None:
            return False
        av = r.get("av")
        if av is None:                      # ABSENT is not zero. Nobody looked.
            return False
        return int(av) >= int(_asset_trace.MIN_ASSETS)
    except Exception:
        return False                        # fail open: no evidence, never a finding


def _visitor_columns(m):
    """-> the visitors/clients/unjudged columns for one project row. Never raises.

    ONE PLACE, because the four numbers and the enum that explains them have to be computed from
    ONE snapshot of ONE accumulator: deriving `visitor_split` anywhere other than beside the counts
    it describes is how a badge comes to explain numbers it never saw.

    A NUMBER THAT MEANS DIFFERENT THINGS PER ROW IS THE DEFECT THIS PAGE ALREADY HAD. jev, klima,
    jobhuntwow and s4biz are read through Loki and every line they wrote before this change carries
    no `bot`, no `hv` and no `sf`. Scoring those as human would be the same confident wrong figure
    one column over, so a row whose lines carry no evidence renders `none` and its split is NULL.
    The row says so; it does not guess.
    """
    if not m:
        return {"addresses_24h": 0, "visitors_24h": None, "clients_24h": None,
                "unjudged_24h": None, "confirmed_24h": None, "visitor_split": "none"}
    addr = m.get("addresses") or set()
    clients = m.get("clients") or set()
    # PRECEDENCE, AND IT ONLY RUNS ONE WAY. An address seen once as a self-identified bot or once
    # contradicting itself is a client for the window, even if its other lines looked like a
    # browser -- a scanner that also fetches the homepage with a clean header set must not buy
    # itself a place in the visitor count. The reverse is never done.
    browsers = (m.get("browsers") or set()) - clients
    unjudged = (m.get("unjudged") or set()) - clients - browsers
    # CONFIRMED is a SUBSET of browsers, computed from the same snapshot as the counts it explains,
    # and it is subtracted by the same precedence: an address that ever looked like a client is a
    # client even if it also fetched the whole bundle. It is reported so the admin page can say in
    # a tooltip WHICH half of the visitor count was proved by a browser engine fetching assets
    # rather than inferred from headers. No visible column changes and no new locale key: a
    # frontend change would trip the preview gate and this number does not need one yet.
    confirmed = ((m.get("confirmed") or set()) & browsers)
    if not addr:
        split = "none"
    elif unjudged and (browsers or clients):
        split = "partial"
    elif unjudged:
        split = "none"
    else:
        split = "measured"
    return {"addresses_24h": len(addr),
            "visitors_24h": None if split == "none" else len(browsers),
            "clients_24h": None if split == "none" else len(clients),
            "unjudged_24h": len(unjudged),
            "confirmed_24h": None if split == "none" else len(confirmed),
            "visitor_split": split}


def _shield_facts():
    """WHAT THE FULL SHIELD IS DOING, MEASURED IN THIS PROCESS -- never inferred from a name.

    THE DEFECT THIS FIXES (2026-09-10). perseus_client sets `LOCAL=False` when
    webapp/backend/app/shield.py is its sibling on disk -- which is true on colt-web and nowhere
    else -- and it is deliberate: two independent blockers on one request path return two verdicts
    about one address, and the client's has no operator console to release anybody from. So on
    cybergod the sidecar stands down BECAUSE the stronger shield is already there. The heartbeat
    carries `local: false`, this page read that as "present but not armed to act locally", and the
    best-defended site in the estate rendered `off`. Exactly backwards.

    `local: false` is a fact about the CLIENT'S COPY of the shield. It is not a fact about local
    enforcement. So when the beat says it, ASK THE SHIELD ITSELF rather than the service name:
    `shield.state()` reports whether it is enabled, whether it enforces, and -- the one that
    matters -- WHICH detection table it resolved. `detection == "unavailable"` means the shared
    table could not be imported from any of its three locations and this shield is scoring NOTHING,
    which is a control that is OFF wearing the badge of a control that found nothing. All three
    must hold before `armed` is true, so this check can FAIL, and a deploy that ships shield.py
    without app/perseus_client.py beside it still reports `off`.

    IT ANSWERS FOR THIS CONTAINER ONLY. shield.py is in-process; its state says nothing whatever
    about jobhuntwow or klima, and lending our own posture to a sibling project would be the
    hoster-identity defect on a dashboard. `measured` is False when the import fails or the return
    shape is not what this function assumes, and a caller that cannot measure falls back to the
    heartbeat instead of inventing a verdict.
    """
    out = {"svc": _self_service(), "measured": False, "armed": False,
           "enabled": None, "enforcing": None, "detection": None, "err": None}
    try:
        from . import shield
        st = shield.state()
        if not isinstance(st, dict):
            raise TypeError("shield.state() returned %s, not a mapping" % type(st).__name__)
        out["enabled"] = bool(st.get("enabled"))
        out["enforcing"] = bool(st.get("enforcing"))
        det = st.get("detection")
        out["detection"] = det
        out["armed"] = bool(out["enabled"] and out["enforcing"] and det and det != "unavailable")
        # LAST, so a read that fell over half way through is never reported as a measurement. A
        # partial answer wearing the `measured` flag is the same defect as a count taken mid-pipeline.
        out["measured"] = True
    except Exception as exc:
        # NAMED, NOT SWALLOWED. A shield we could not ask and a shield that is off look identical
        # from the row, and only one of them is a statement about the defence.
        out["err"] = repr(exc)[:160]
    return out


def _status():
    # ONE read of the traffic cache, taken FIRST and then handed to _tail_events, so the counts and
    # the badge that explains them describe the same snapshot. This read never blocks: the request
    # path gets whatever the background refresh last put there, and a cold cache renders `elsewhere`
    # for one page load rather than hanging the page for eighteen seconds.
    _lrows, _lok, _lpartial = _loki_events()
    beats, rows, now = _all_beats(), _tail_events(loki_rows=_lrows), time.time()
    pub = _cycle()
    # Read ONCE for the whole response, like the traffic cache above: the three loop files are the
    # same answer for every row, and re-reading them per project would let a mid-render write make
    # two rows disagree about the same fleet.
    try:
        brain = _brain()
    except Exception as exc:
        brain = {"daily": None, "weekly": None, "watch": None, "weekly_age_s": None,
                 "watch_age_s": None, "loops_ok": 0, "loops_known": 0, "err": repr(exc)[:160]}
    # ONE reading of the loops, and ONE measurement of the local shield, for the whole response --
    # same rule as the traffic cache above. Two reads inside one handler let a refresh land between
    # them and the two halves then describe different moments.
    unread_loops, stale_loops = _loops(brain)
    shieldf = _shield_facts()
    me = shieldf["svc"] or "this box"
    # AN OPTIONAL LOOKUP MAY NEVER 500 THE PAGE. This one is three dict operations and a daemon
    # thread, so it "cannot" raise -- which is exactly what was said about the last two things that
    # took this page down. It degrades to "no query has completed", which is precisely true when the
    # lookup itself is broken, and the cause travels in `err` instead of into a traceback.
    try:
        pubevt = _publish()
    except Exception as exc:
        pubevt = {"lookup": "pending", "runs": None, "ok": None, "failed": None, "cycle": None,
                  "err": repr(exc)[:160], "lookback_h": PUBLISH_LOOKBACK_S // 3600}
    loki_svcs = {r.get("service") for r in _lrows}
    floor = ""
    if _lpartial:
        floor = (" These counts are a FLOOR, not a total: the Loki fetch is capped at %d lines per "
                 "project and that cap was reached." % LOKI_EVENT_LIMIT)

    per = {}
    for r in rows:
        s = r.get("service") or ""
        if not s:
            continue
        # THIS PAGE'S OWN TELEMETRY IS NOT THIS PAGE'S TRAFFIC. _emit writes through the shared
        # writer, so its lines land in the same events log status() reads -- and the browser polls
        # every 30s, so colt-web would accrue ~2,880 self-inflicted "lines" a day and the observer
        # would be measuring itself. Exactly the heartbeat rule, one evt name over.
        if r.get("evt") in ("fleet_status", "perseus_beat"):
            continue
        p = per.setdefault(s, {"lines": 0, "http": 0, "attacks": 0, "alerts": 0,
                               "addresses": set(), "browsers": set(), "clients": set(),
                               "unjudged": set(), "confirmed": set(),
                               "last_ts": 0, "r429": 0, "rblock": 0})
        p["lines"] += 1
        p["last_ts"] = max(p["last_ts"], r.get("ts") or 0)
        evt = r.get("evt")
        if evt == "http":
            p["http"] += 1
            ip = r.get("ip")
            if ip:
                # ---- WHO ACTUALLY ARRIVED. THIS COLUMN USED TO BE `len(set(ip))`. --------------
                # It counted a curl one-liner as a visitor, with the `bot` field sitting unread in
                # the very same record. Three buckets now, and the third is the one that makes the
                # other two honest:
                #   browsers   the record says not-a-bot AND nothing contradicted that claim
                #   clients    the record says bot, OR the client contradicted its own user agent
                #   unjudged   the record does not carry the fields to decide -- a line written
                #              before this shipped, or a sibling project that has not redeployed.
                # Absence of evidence is never a finding, so `unjudged` is a COLUMN, not a default
                # into either of the others. An address that ever looked like a client is subtracted
                # from the browsers below: one address, one bucket, and the conservative direction
                # is the one that does not put a scanner in the visitor count.
                #
                # TIER 4 ADDS A FOURTH RUNG AND IT ONLY EVER POINTS ONE WAY. `av` is how many
                # distinct static assets that address pulled in the last two minutes, which is
                # the strongest server-side proof that a BROWSER ENGINE rendered the page. The
                # precedence below is exact and the order is the design:
                #   1. self-identified bot, or a contradiction recorded  -> client, wins over all
                #   2. av >= MIN_ASSETS                                  -> browser, CONFIRMED
                #   3. fetch metadata determinable, no contradiction     -> browser, inferred
                #   4. otherwise                                         -> unjudged
                # A LOW OR ZERO `av` MOVES NOTHING. It never takes an address out of browsers and
                # it never puts one into clients: a first navigation, a cached repeat visit and an
                # inline page all sit at zero, so zero is evidence of nothing at all. The value of
                # this rung is that it SHRINKS THE UNJUDGED BUCKET without touching clients.
                p["addresses"].add(ip)
                if "bot" not in r:
                    # Rung 1 cannot even be evaluated on a line that carries no claim, so rung 2
                    # is not applied either. Promoting on `av` alone here would let a record with
                    # no `bot` field buy a self-declared crawler a place in the visitor count
                    # through a side door.
                    p["unjudged"].add(ip)
                elif r.get("bot"):
                    p["clients"].add(ip)
                else:
                    v = None
                    if _client_truth and _client_truth.has_evidence(r):
                        try:
                            v = _client_truth.evaluate(r)
                        except Exception:
                            v = None        # fail open: an error here is a fact about US
                    if v is not None and v.reasons:
                        p["clients"].add(ip)
                    elif _asset_confirms(r):
                        p["browsers"].add(ip)
                        p["confirmed"].add(ip)
                    elif v is not None and v.determinable:
                        p["browsers"].add(ip)
                    else:
                        p["unjudged"].add(ip)
            # ENFORCEMENT THAT ACTUALLY HAPPENED, as opposed to enforcement that is configured.
            # 429 is the ONLY response perseus_client.Middleware produces when it denies, so a 429
            # in a project's own lines is the sidecar's work made visible. Counted separately from
            # shield_block below rather than summed here, because they are two different mechanisms
            # and only cybergod runs the second one.
            if r.get("status") == 429:
                p["r429"] += 1
            # A probe path is the honest per-project attack count and needs no classifier here:
            # shield.probe_shape is the one implementation, imported lazily so a fleet page can
            # never be taken down by an import error in the detector.
            try:
                from . import shield
                if shield.probe_shape(r.get("path") or ""):
                    p["attacks"] += 1
            except Exception:
                pass
        # TWO SPELLINGS FOR ONE FACT, AND THE FLEET PAGE ONLY KNEW ONE OF THEM.
        # cybergod's own shield.py emits `shield_block`; perseus_client.py - the sidecar copied
        # into jobhuntwow, s4biz, klima and jev - emits `perseus_shield_block`. This branch listed
        # only the first, so a block on any of the other four projects was counted as zero and the
        # alert column read 0 for a site that had refused somebody.
        # WHY WIDEN HERE RATHER THAN RENAME THE EVENT. Renaming in perseus/client.py is the more
        # correct fix - one fact should have one name - but that event vocabulary is already in
        # five projects' logs, in Loki's history, in test_perseus_shield.py and in shield_panel.py,
        # and changing it makes every line written before the rename unreadable to every consumer
        # written after it. A rename is a migration, not a one-line fix, and it does not belong in
        # a change whose subject is jobhuntwow's alerting. This is one line, it touches nothing
        # else, and it makes the page count what actually happened today.
        elif evt in ("security_alert", "shield_block", "perseus_shield_block"):
            p["alerts"] += 1
            if evt in ("shield_block", "perseus_shield_block"):
                p["rblock"] += 1

    out = []
    for proj in PROJECTS:
        svc = proj["service"]
        m = per.get(svc)
        b = beats.get(svc)
        beat_age = int(now - (b.get("ts") or 0)) if b else None
        sidecar = ("active" if b and beat_age is not None and beat_age < STALE_BEAT_S
                   else "stale" if b else "not installed")

        # ---- IS ANYTHING ACTUALLY ENFORCED HERE? -------------------------------------------------
        # `enforce` is an ENUM KEY. It is never translated; the label is chosen at render time.
        # The BEAT is authoritative about what this project LOADED (the client stamps the cycle it
        # is running); the published FILE is authoritative about how many rules that cycle armed.
        # They are only combined when they are talking about the SAME cycle -- a pattern count from
        # a different document is a number about something else, and a number about something else
        # is the defect this page exists to prevent.
        bcycle = (b or {}).get("cycle")
        if not b:
            enforce, epat = "unknown", None
        elif not bcycle:
            # cycle 0 or absent. The client's cache initialises to 0 and only moves when it has read
            # a published blocklist, so this is the sidecar telling us it has never loaded a ruleset.
            # It is running, it is beating, and it blocks nothing. THIS IS THE CURRENT FLEET STATE.
            enforce, epat = "none", None
        elif not pub.get("readable") or pub.get("cycle") != bcycle or pub.get("patterns") is None:
            enforce, epat = "armed", None
        elif pub["patterns"] > 0:
            enforce, epat = "active", pub["patterns"]
        else:
            enforce, epat = "empty", 0          # a MEASURED zero: same cycle, no patterns in it
        phrase = _enforce_phrase(enforce, bcycle, epat)

        # ---- WOULD AN ATTACK ON THIS PROJECT REACH THE OPERATOR? ---------------------------------
        # watch() pages from exactly the rows this page counts, so alerting coverage is not a new
        # measurement -- it is the live/silent/elsewhere distinction said in the vocabulary the
        # operator asked the question in. The one place it is NOT simply readable is an own-log
        # project when the traffic lookup is ON: this page reads a non-blocking cache and watch()
        # waits for the same query, so an empty cache here proves nothing about the alerting loop.
        # Reporting that as "blind" would be this page describing where WE looked. "unknown" is the
        # only honest answer, and the enum keeps it distinguishable from a real gap.
        if svc == "colt-web":
            alerting = "self"
        elif m:
            alerting = "covered"
        elif proj.get("own_log") and LOKI_EVENTS_ON:
            alerting = "unknown"
        else:
            alerting = "blind"

        if not m and proj.get("own_log"):
            # A FOURTH STATE, because collapsing it into SILENT would be the very error this module
            # exists to prevent: reporting where WE looked as a fact about THEM.
            state = "elsewhere"
            # ...AND THE SIDECAR BADGE HAD TO SAY THE SAME THING. It kept reading "not installed",
            # which is that identical error one column over: the beat for an own-log project is
            # written BESIDE ITS OWN EVENT LOG, on a volume this container does not mount, so the
            # directory read above can never see it no matter how healthy the sidecar is. Measured
            # 2026-09-09: klima and s4biz both carry perseus_client AND call add_middleware, and both
            # rendered as unguarded purely because of this line.
            if sidecar == "not installed":
                sidecar = "unverifiable"
            if sidecar == "active":
                # The beat came from the project's stdout via Loki, so the sidecar is proven. The
                # traffic is normally read from Loki too (see _loki_events) -- reaching this line
                # means that lookup returned nothing, which is a statement about LOKI, never about
                # the project. Say which, because "quiet" and "unreadable" are different facts.
                # THREE DIFFERENT FACTS, AND THE PAGE MUST NOT CONFLATE THEM. "We did not ask",
                # "we asked and Loki did not answer" and "Loki answered with nothing" are not the
                # same statement, and the first is now the normal case: the traffic lookup defaults
                # off until it has been seen working. Saying "did not answer" when we never asked
                # would be this page inventing evidence about a system it did not query.
                if not LOKI_EVENTS_ON:
                    lk = ("the traffic lookup is TURNED OFF on this box (PERSEUS_LOKI_EVENTS), so "
                          "we did not ask")
                elif _lok:
                    lk = "Loki was asked and returned no lines for it"
                else:
                    lk = "Loki was asked and did not answer"
                why = ("sidecar heartbeat confirmed via stdout, and %s. But its TRAFFIC could "
                       "not be read: its event volume (%s) is not mounted here and %s. The "
                       "zeros below are our blind spot, NOT a quiet project -- run "
                       "`python fleet.py`, which reads its own log over ssh."
                       % (phrase, proj["own_log"], lk))
            else:
                why = ("writes to its own event volume (%s), which this container does not mount -- "
                       "so neither its traffic NOR its sidecar heartbeat can reach this page. This "
                       "is our blind spot, not a missing control. Run `python fleet.py` from the "
                       "operator's machine, which reads every project's own log over ssh."
                       % proj["own_log"])
        elif not m:
            state = "silent"
            why = ("no log line in %dh. We are BLIND to this project, which is NOT the same as it "
                   "being quiet." % (WINDOW_S // 3600))
        elif proj.get("own_log") and svc in loki_svcs and sidecar == "active":
            # FULL PARITY, WITHOUT THE COUPLING. Its event volume is not mounted here and must not
            # be; its lines are read from the shared Loki that its own promtail already pushes to.
            # The same rows feed watch(), so this project can page the operator like any other.
            state = "live"
            # "logging AND enforcing cycle %s" is what this said, and it printed "enforcing cycle 0"
            # for weeks while the sidecars blocked nothing. The word `enforcing` was doing work the
            # measurement did not support. It now composes _enforce_phrase, which is allowed to say
            # the sidecar enforces NOTHING.
            why = ("logging, and %s. Its traffic is read from the shared Loki, not "
                   "from a volume mount -- mounting a sibling's volume is the `external:` coupling "
                   "that made this deploy fail on staging.%s" % (phrase, floor))
        elif sidecar == "active":
            state = "live"
            why = "logging, and %s" % phrase
        else:
            state = "observed"
            why = ("logging, but no sidecar heartbeat: this project is visible and UNGUARDED. "
                   "perseus_client is not wired into its request path.")
        # ---- AI SOC: ONE WORD, and it means DECISIONS ARE BEING MADE FOR THIS PROJECT ----------
        # The operator asked for one word per project with the same vocabulary as the sidecar badge,
        # and for `active` to mean the thing acts on its own behalf: per attack, per day, per week.
        # So it is a conjunction, and it is measured, never asserted:
        #   local   this project's own heartbeat says the shield is loaded AND armed here
        #   read    the brain can see this project's traffic, or it would have no incident to judge
        #   loops   all three autonomous loops have produced an artifact recently (see _brain)
        # Anything short of all three is `partial`. Anything we cannot see is `unknown`, never `off`.
        #
        # AND THE `local` TERM IS MEASURED, NOT READ OFF A FLAG WHOSE MEANING IS INVERTED HERE.
        # perseus_client sets LOCAL=False when shield.py is its sibling on disk, which happens on
        # colt-web ALONE and happens because the full shield is the stronger of the two. Reading
        # that beat field as "not armed to act locally" printed `off` for the site with the MOST
        # local defence. So when -- and only when -- the beat reports local FALSE, ask the shield in
        # this process what it actually is (_shield_facts), and only for the service this container
        # is. `local` ABSENT is still `unknown`: a beat that predates the local shield says nothing
        # either way, and an unmeasurable fact is never promoted to a verdict.
        loc = (b or {}).get("local")
        enf = (b or {}).get("enforcing")
        sf = shieldf if (shieldf["measured"] and svc and svc == shieldf["svc"]) else None
        by_shield = sf is not None and loc is not None and not loc
        local_armed = sf["armed"] if by_shield else bool(loc and enf)
        local_word = ("armed locally by shield.py (detection table: %s)" % sf["detection"]
                      if by_shield else "armed locally")
        # `soc_next` IS THE SINGLE NEXT ACTION THAT WOULD MOVE THIS ROW TO `active`, empty when it
        # already is. It is composed in the SAME branch as the verdict and out of the SAME
        # measurement, so a row can never name a remedy for a state it is not in. Nothing is
        # invented for a fact we could not measure: where the state is `unknown`, the action named
        # is the one that would make it MEASURABLE, which is the only honest next step there is.
        if sidecar in ("not installed", "unverifiable") or b is None:
            soc = "unknown"
            soc_why = ("no heartbeat reaches this page, so whether anything decides "
                       "for this project cannot be measured from here")
            soc_next = ("run `python fleet.py`: it reads %s's own beat over ssh" % svc
                        if sidecar == "unverifiable"
                        else "wire perseus_client.Middleware into %s and redeploy" % svc)
        elif loc is None:
            soc = "unknown"
            soc_why = ("this sidecar predates the local shield and does not report "
                       "whether it can act - redeploy the project to find out")
            soc_next = "redeploy %s so its heartbeat reports the local shield" % svc
        elif not local_armed:
            soc = "off"
            if by_shield:
                # THE MEASURED FACT, ON THE ROW. shield.py is what enforces here, so the row says
                # what shield.py reports about itself rather than what the sidecar reports about
                # the copy it deliberately stood down.
                soc_why = ("shield.py is what enforces here and it is NOT armed: enabled=%s "
                           "enforcing=%s detection=%s"
                           % (sf["enabled"], sf["enforcing"], sf["detection"]))
                # ONE thing, named, in the order a reader would fix them. Written out rather than
                # nested as a ternary chain: this is the line the operator acts on at 03:00.
                if not sf["enabled"]:
                    soc_next = "set SHIELD=on in %s's .env and redeploy" % svc
                elif not sf["enforcing"]:
                    soc_next = "set SHIELD_ENFORCE=on in %s's .env and redeploy" % svc
                else:
                    soc_next = ("redeploy %s: shield.py resolved no detection table (%s)"
                                % (svc, sf["detection"]))
            else:
                soc_why = "the sidecar reports it is present but not armed to act locally"
                soc_next = ("set %s=1 in %s's .env and redeploy"
                            % ("PERSEUS_LOCAL" if not loc else "PERSEUS_ENFORCE", svc))
        elif alerting == "blind":
            soc = "partial"
            # PER BLIND PROJECT, THE EXACT THING THAT WOULD CLEAR IT. There are two different gaps
            # behind one word and only one of them is closed by an env var: an own-log project is
            # blind because the traffic lookup is OFF pending verification, and any other project is
            # blind because it ships no line this container can read. Naming the env var for the
            # second would be a remedy for a state it is not in.
            if proj.get("own_log") and not LOKI_EVENTS_ON:
                soc_why = ("%s, but PERSEUS_LOKI_EVENTS is OFF on %s pending verification, so the "
                           "brain reads no line from this project and nothing here is judged or "
                           "reported" % (local_word, me))
                soc_next = "set PERSEUS_LOKI_EVENTS=1 on %s (off pending verification)" % me
            else:
                soc_why = ("%s, but no line from this project reaches the brain, so no incident "
                           "here is ever judged and no Telegram is ever sent" % local_word)
                soc_next = ("get %s shipping evt=http to a log %s reads (nothing in %dh)"
                            % (svc, me, WINDOW_S // 3600))
        elif brain["loops_known"] < 3:
            soc = "partial"
            soc_why = ("%s; %d of 3 brain loops could not be read"
                       % (local_word, 3 - brain["loops_known"]))
            # The FILE is the subject, so it is named -- but by basename: the directory is the same
            # shared mount for all three and repeating it three times is the paragraph the operator
            # asked to be rid of. The full path is one `ls` away and the row has to fit on a line.
            soc_next = ("make the unread loop state file(s) readable here: %s"
                        % ", ".join(os.path.basename(f) or f for f in unread_loops))
        elif brain["loops_ok"] < 3:
            soc = "partial"
            soc_why = (
                "%s, but only %d of 3 autonomous loops are current (per-incident %s, "
                "daily %s, weekly %s)" % (local_word, brain["loops_ok"],
                                          "ok" if brain["watch"] else "stale",
                                          "ok" if brain["daily"] else "stale",
                                          "ok" if brain["weekly"] else "stale"))
            soc_next = "start the stale perseus loop(s): %s" % ", ".join(stale_loops)
        else:
            soc = "active"
            soc_why = ("deciding on its own: per incident every 10 min, daily at "
                       "04:40, weekly on Sunday")
            soc_next = ""                      # nothing to do: the row is already `active`

        # ---- TELEGRAM: ONE WORD. Does an attack HERE reach the operator? ----------------------
        # colt-web owns notify.py and the bot token; nothing else may. So a project reaches Telegram
        # exactly when the brain can read its lines. `self` and `covered` are both yes.
        tg = {"self": "active", "covered": "active",
              "blind": "off", "unknown": "unknown"}.get(alerting, "unknown")

        out.append({
            "key": proj["key"], "name": proj["name"], "service": svc,
            "state": state, "why": why,
            "soc": soc, "soc_why": soc_why,
            # THE ONE NEXT ACTION, or "" when the row is already `active`. Never None: the empty
            # string is a MEASURED "nothing to do", and a null here would read as "we could not
            # work it out", which is a different fact and the one this module exists to keep apart.
            "soc_next": soc_next,
            # WHERE THE `local` TERM CAME FROM, so a reader can tell a measured verdict from an
            # inherited one without reading this file. `shield` means shield.py was asked in this
            # process; `beat` means the sidecar's own heartbeat answered.
            "soc_local_by": "shield" if by_shield else "beat",
            "telegram": tg,
            "sidecar": sidecar, "sidecar_age_s": beat_age,
            "sidecar_cycle": (b or {}).get("cycle"),
            "checks": (b or {}).get("checks"),
            "lines_24h": (m or {}).get("lines", 0),
            "requests_24h": (m or {}).get("http", 0),
            "attacks_24h": (m or {}).get("attacks", 0),
            "alerts_24h": (m or {}).get("alerts", 0),
            # ---- VISITORS / CLIENTS / UNJUDGED, and the flag that says whether the split is real -
            # `addresses_24h` is the OLD number under its correct name: distinct addresses, nothing
            # more. It is kept because it is the one figure that means the same thing on every row
            # whatever evidence a project ships, and losing it would make the two pages disagree.
            # The split is None -- never 0 -- for a project whose lines we could not read at all,
            # for exactly the reason `refused_24h` is: "we counted and found none" and "we could not
            # look" are the two facts this module exists to keep apart.
            # `visitor_split` is an ENUM KEY and is never translated:
            #   measured   every http line carried the evidence; the split describes all of them
            #   partial    some lines did, some did not; `unjudged_24h` is the remainder
            #   none       no line carried it -- an old log, or a project that has not redeployed
            **_visitor_columns(m),
            "last_seen": (m or {}).get("last_ts") or None,
            # ---- the SOC half -------------------------------------------------------------------
            "enforce": enforce,                 # enum: unknown | none | armed | empty | active
            "enforce_cycle": bcycle,            # what THIS project reports having loaded
            "enforce_patterns": epat,           # None unless the beat and the file name one cycle
            "enforce_why": phrase,
            "alerting": alerting,               # enum: self | covered | unknown | blind
            # REFUSALS THAT ACTUALLY HAPPENED. None -- never 0 -- for a project whose lines we could
            # not read, because "we counted its requests and none were refused" and "we could not
            # read a single line" are the two facts this whole module exists to keep apart, and a 0
            # in an enforcement column reads as "the defence is working and nothing tried".
            "refused_24h": (None if not m else m["r429"] + m["rblock"]),
            "refused_429_24h": (None if not m else m["r429"]),
            "refused_shield_24h": (None if not m else m["rblock"]),
        })

    return {
        "generated": int(now),
        "window_h": WINDOW_S // 3600,
        "published": pub,
        # The three autonomous loops, as the page's own summary. `soc_active` is the number the
        # operator actually asked for: how many of five decide for themselves.
        "brain": brain,
        # THE MEASUREMENT ITSELF, NOT ONLY ITS CONCLUSION. A row that says `active` because
        # shield.py was asked and a row that says `active` because a beat claimed it are two
        # different degrees of evidence, and the difference has to be readable without opening this
        # file. `measured: false` with `err` set is the honest state when the shield could not be
        # asked at all -- which is not the same as a shield that answered "off".
        "local_shield": shieldf,
        "soc_active": sum(1 for p in out if p["soc"] == "active"),
        "telegram_on": sum(1 for p in out if p["telegram"] == "active"),
        "events_log": EVENTS,
        "beats_dir": BEAT_DIR,
        "projects": out,
        "guarded": sum(1 for p in out if p["sidecar"] == "active"),
        "blind": sum(1 for p in out if p["state"] == "silent"),
        "elsewhere": sum(1 for p in out if p["state"] == "elsewhere"),
        # ---- the SOC half, for the fleet ----------------------------------------------------------
        # GUARDED AND ENFORCING ARE DIFFERENT NUMBERS, and printing only the first is what let
        # "5 guarded" sit above five rows that blocked nothing. `enforcing` counts the projects whose
        # own heartbeat names a cycle that the published blocklist says armed at least one rule.
        "enforcing": sum(1 for p in out if p["enforce"] == "active"),
        "enforce_unknown": sum(1 for p in out if p["enforce"] == "unknown"),
        "alerting_blind": sum(1 for p in out if p["alerting"] == "blind"),
        "publish_evt": pubevt,
        # A FACT ABOUT THE DATA SOURCE, NOT A COUNT. shield.decide() returns "TARPIT" and
        # telemetry.py sleeps on it, and NEITHER writes a line -- there is no `evt` for a tarpit
        # anywhere in this codebase. So how often a request was slowed down is NOT DETERMINABLE from
        # any log this page can read. The page says that in words rather than showing a 0; the flag
        # lives here so that when a tarpit event is added, one edit removes the disclaimer.
        "tarpit_recorded": False,
        # STATE THE LIMIT ON THE PAGE ITSELF. A number that came from a log nobody is writing is
        # not a measurement, and the reader cannot tell from the number alone.
        "loki_ok": _lok,
        "loki_partial": _lpartial,
        "caveat": ("Counts come from the shared events log, plus the shared Loki for the projects "
                   "whose event volume is not mounted here. A project we cannot read reads as "
                   "SILENT or ELSEWHERE, which means we cannot see it -- never that it is safe."),
    }
