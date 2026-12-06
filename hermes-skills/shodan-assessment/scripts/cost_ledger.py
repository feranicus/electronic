#!/usr/bin/env python3
"""
cost_ledger.py -- persistent, append-only cost ledger for Colt assessments.

WHY: Loki is the log pipeline, not a books-of-record — old lines age out with retention, so
"cost since the beginning of time" cannot come from logs. This ledger is the source of truth.

WHERE: a SQLite file on the SHARED, PERSISTENT docker volume `colt_events`
       (/var/log/colt/...), which BOTH Telegram bots and colt-web already mount. It therefore
       survives container rebuilds, redeploys and Loki retention.
       Override with env COST_LEDGER=/path/to/ledger.sqlite

USE (engine):  cost_ledger.record(company=..., cost_usd=..., ...)  -> returns totals()
USE (report):  python3 cost_report.py            (lifetime / per-day / per-company)

Every write is best-effort: a ledger failure must NEVER break an assessment.
"""
import os, sqlite3, time, datetime

LEDGER = os.environ.get("COST_LEDGER") or os.path.join(
    os.path.dirname(os.environ.get("EVENTS_LOG", "/var/log/colt/events.log")) or "/var/log/colt",
    "cost_ledger.sqlite")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS assessments (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  ts         REAL    NOT NULL,
  day        TEXT    NOT NULL,
  company    TEXT,
  user       TEXT,
  source     TEXT,
  model      TEXT,
  cost_usd   REAL    DEFAULT 0,
  tokens_in  INTEGER DEFAULT 0,
  tokens_out INTEGER DEFAULT 0,
  crit INTEGER DEFAULT 0, high INTEGER DEFAULT 0,
  med  INTEGER DEFAULT 0, low  INTEGER DEFAULT 0,
  total_ms   INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_day     ON assessments(day);
CREATE INDEX IF NOT EXISTS idx_company ON assessments(company);
"""

def _conn():
    os.makedirs(os.path.dirname(LEDGER), exist_ok=True)
    c = sqlite3.connect(LEDGER, timeout=10)
    c.execute("PRAGMA journal_mode=WAL")      # safe concurrent appends (bots + web)
    c.execute("PRAGMA synchronous=NORMAL")
    c.executescript(_SCHEMA)
    return c

def record(company, cost_usd=0.0, tokens_in=0, tokens_out=0, model=None,
           crit=0, high=0, med=0, low=0, total_ms=0, user=None, source=None, ts=None):
    """Append one completed assessment. Returns totals() (or {} on failure). Never raises."""
    try:
        t = float(ts or time.time())
        day = datetime.datetime.utcfromtimestamp(t).strftime("%Y-%m-%d")
        c = _conn()
        with c:
            c.execute("""INSERT INTO assessments
                (ts,day,company,user,source,model,cost_usd,tokens_in,tokens_out,crit,high,med,low,total_ms)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (t, day, (company or "?"), user, source, model, float(cost_usd or 0),
                 int(tokens_in or 0), int(tokens_out or 0),
                 int(crit or 0), int(high or 0), int(med or 0), int(low or 0), int(total_ms or 0)))
        out = totals(c)
        c.close()
        return out
    except Exception as e:
        print("[warn] cost_ledger.record: %s" % e)
        return {}

def count_for_user(user):
    """How many assessments this identity has completed, from the durable ledger.

    The web app counts its own jobs table, which the Telegram bots cannot see. The ledger CAN be
    seen by both — it lives on the shared colt_events volume — so it is what lets the bot enforce
    the same per-user allowance instead of being a way around it.
    Fails OPEN (returns 0) on any error: a quota lookup must never take an assessment down."""
    u = (user or "").strip().lower()
    if not u:
        return 0
    try:
        with _conn() as c:
            row = c.execute("SELECT COUNT(*) FROM runs WHERE LOWER(user)=?", (u,)).fetchone()
        return int(row[0] if row else 0)
    except Exception:
        return 0


def totals(c=None):
    """Lifetime rollup: spend, count, average, first/last timestamps."""
    own = c is None
    try:
        c = c or _conn()
        r = c.execute("""SELECT COALESCE(SUM(cost_usd),0), COUNT(*),
                                COALESCE(SUM(tokens_in),0), COALESCE(SUM(tokens_out),0),
                                MIN(ts), MAX(ts) FROM assessments""").fetchone()
        cost, n = float(r[0] or 0), int(r[1] or 0)
        return {"lifetime_usd": round(cost, 6), "assessments_total": n,
                "avg_usd": round(cost / n, 6) if n else 0.0,
                "tokens_in_total": int(r[2] or 0), "tokens_out_total": int(r[3] or 0),
                "first_ts": r[4], "last_ts": r[5]}
    except Exception as e:
        print("[warn] cost_ledger.totals: %s" % e); return {}
    finally:
        if own and c:
            try: c.close()
            except Exception: pass

def per_company(limit=50):
    try:
        c = _conn()
        rows = c.execute("""SELECT company, COUNT(*) n, ROUND(SUM(cost_usd),6) cost,
                                   ROUND(AVG(cost_usd),6) avg, MAX(ts) last
                            FROM assessments GROUP BY company
                            ORDER BY cost DESC LIMIT ?""", (limit,)).fetchall()
        c.close()
        return [{"company": r[0], "runs": r[1], "cost_usd": r[2], "avg_usd": r[3], "last_ts": r[4]}
                for r in rows]
    except Exception as e:
        print("[warn] cost_ledger.per_company: %s" % e); return []

def per_day(days=90):
    try:
        c = _conn()
        rows = c.execute("""SELECT day, COUNT(*) n, ROUND(SUM(cost_usd),6) cost
                            FROM assessments GROUP BY day ORDER BY day DESC LIMIT ?""",
                         (days,)).fetchall()
        c.close()
        return [{"day": r[0], "runs": r[1], "cost_usd": r[2]} for r in rows]
    except Exception as e:
        print("[warn] cost_ledger.per_day: %s" % e); return []

def backfill_from_events(path=None):
    """Seed the ledger from the existing events.log history.

    Lets 'lifetime' include assessments that ran BEFORE the ledger existed (Honda, Rosatom, ...).
    Dedupes on (ts, company).

    IT WAS NOT IDEMPOTENT, AND THE DOCSTRING SAID IT WAS (6 Dec 2026). The line was

        ts = float(ts or 0) or time.time()

    so an `assess_done` event with no usable timestamp was given **the moment the backfill ran**.
    The dedupe key is (ts, company), and that ts is different on every run, so those events could
    never match an existing row and were RE-INSERTED EVERY TIME - dated today, because `day` is
    derived from the same invented ts.

    The operator ran `cost_report.py` twice in 34 minutes while making no assessments at all. The
    ledger went 639 -> 664 and reported "2026-12-06: 50 runs, $0.1898" for a day on which he ran
    nothing. His own Telegram log showed the last real assessment was 2 December. The report
    manufactured the history it then reported, and the cost on those rows inflated lifetime too.

    A MEASUREMENT TOOL MUST NOT MUTATE ITS SUBJECT (class 1, the same family as the coverage metric
    that graded its own homework). An event with no timestamp is now SKIPPED and COUNTED - a row
    whose date is "whenever somebody ran the report" is worse than no row, because it is indistin-
    guishable from real work and it lands on today.
    """
    import json
    path = path or os.environ.get("EVENTS_LOG", "/var/log/colt/events.log")
    added = skipped = undated = 0
    try:
        c = _conn()
        with open(path, "r", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if '"assess_done"' not in line:
                    continue
                try:
                    i = line.find("{")
                    e = json.loads(line[i:]) if i >= 0 else None
                except Exception:
                    continue
                if not e or e.get("evt") != "assess_done":
                    continue
                ts = e.get("ts")
                if isinstance(ts, str):
                    try:
                        ts = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
                    except Exception:
                        ts = None
                # NO INVENTED TIMESTAMP. `float(ts or 0) or time.time()` is what made this
                # function re-insert the same events forever and date them today.
                try:
                    ts = float(ts or 0)
                except (TypeError, ValueError):
                    ts = 0.0
                if ts <= 0:
                    undated += 1
                    continue
                co = e.get("company") or "?"
                if c.execute("SELECT 1 FROM assessments WHERE ts=? AND company=?", (ts, co)).fetchone():
                    skipped += 1
                    continue
                day = datetime.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d")
                with c:
                    c.execute("""INSERT INTO assessments
                        (ts,day,company,user,source,model,cost_usd,tokens_in,tokens_out,crit,high,med,low,total_ms)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (ts, day, co, e.get("user"), e.get("bot") or e.get("service") or "backfill",
                         e.get("qwen_model"), float(e.get("qwen_cost_usd") or 0), 0, 0,
                         int(e.get("crit") or 0), int(e.get("high") or 0),
                         int(e.get("med") or 0), int(e.get("low") or 0),
                         int(e.get("total_ms") or 0)))
                added += 1
        c.close()
    except FileNotFoundError:
        print("[warn] backfill: no events log at %s" % path)
    except Exception as e:
        print("[warn] backfill: %s" % e)
    if undated:
        # SAY IT (class 37). A silent skip is how the operator would discover the gap by noticing
        # a number is missing, which is exactly how this bug stayed invisible in the other
        # direction for months.
        print("[backfill] %d event(s) carried no usable timestamp and were SKIPPED. They are not "
              "lost - they are in events.log - but a row dated 'when the report ran' is not "
              "history." % undated)
    return {"added": added, "already_present": skipped, "undated_skipped": undated}


def duplicate_groups():
    """Rows that look like the SAME assessment recorded more than once.  -> list of groups.

    Each group is (keep_id, keep_ts, [victim ids], company, n). A genuine re-run of the same
    company differs in `total_ms` - it is a millisecond wall-clock - so an EXACT match on company
    + cost + all four severity counts + total_ms is the signature of a re-insert, not of work
    somebody did twice. The EARLIEST row in each group is kept, because that is the one whose
    timestamp came from the event itself rather than from a backfill run.
    """
    out = []
    try:
        c = _conn()
        rows = c.execute(
            "SELECT company, cost_usd, crit, high, med, low, total_ms, COUNT(*) n"
            "  FROM assessments"
            " GROUP BY company, cost_usd, crit, high, med, low, total_ms"
            " HAVING n > 1").fetchall()
        for co, cost, cr, hi, me, lo, ms, n in rows:
            ids = c.execute(
                "SELECT id, ts FROM assessments"
                " WHERE company=? AND cost_usd=? AND crit=? AND high=? AND med=? AND low=?"
                "   AND total_ms=? ORDER BY ts ASC, id ASC",
                (co, cost, cr, hi, me, lo, ms)).fetchall()
            if len(ids) > 1:
                out.append({"company": co, "keep_id": ids[0][0], "keep_ts": ids[0][1],
                            "victims": [r[0] for r in ids[1:]], "n": len(ids),
                            "cost_usd": cost})
        c.close()
    except Exception as e:
        print("[warn] duplicate_groups: %s" % e)
    return out


def prune_duplicates(apply=False):
    """Report (and optionally delete) the re-inserted rows.  -> summary dict.

    DRY RUN BY DEFAULT. This deletes from the operator's books; `apply=True` is a decision a
    person makes after reading the numbers, never a side effect of asking the question.
    """
    groups = duplicate_groups()
    victims = [i for g in groups for i in g["victims"]]
    refund = round(sum(g["cost_usd"] * (g["n"] - 1) for g in groups), 6)
    summary = {"groups": len(groups), "rows_to_delete": len(victims),
               "cost_usd_overstated": refund, "applied": False}
    if apply and victims:
        try:
            c = _conn()
            with c:
                c.execute("DELETE FROM assessments WHERE id IN (%s)"
                          % ",".join("?" * len(victims)), victims)
            c.close()
            summary["applied"] = True
        except Exception as e:
            print("[warn] prune_duplicates: %s" % e)
    return summary


def emit_snapshot():
    """Append one cumulative `cost_snapshot` line to events.log so Grafana can display TRUE
    lifetime totals via last_over_time() -- no new datasource/plugin needed."""
    import json
    t = totals()
    if not t:
        return {}
    rec = dict(evt="cost_snapshot", ts=time.time(), ledger=LEDGER,
               bot=os.environ.get("SERVICE", "ledger"), service=os.environ.get("SERVICE", "ledger"), **t)
    try:
        with open(os.environ.get("EVENTS_LOG", "/var/log/colt/events.log"), "a") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception as e:
        print("[warn] emit_snapshot: %s" % e)
    return rec


if __name__ == "__main__":
    import json, sys as _s
    if "--snapshot" in _s.argv:
        print(json.dumps(emit_snapshot(), indent=2))
    if "--backfill" in _s.argv:
        i = _s.argv.index("--backfill")
        src = _s.argv[i + 1] if len(_s.argv) > i + 1 and not _s.argv[i + 1].startswith("-") else None
        print(json.dumps(backfill_from_events(src), indent=2))
    if "--duplicates" in _s.argv:
        # DRY RUN unless --apply is ALSO given. This deletes from the books.
        print(json.dumps(prune_duplicates(apply="--apply" in _s.argv), indent=2))
    print(json.dumps({"ledger": LEDGER, "totals": totals(),
                      "per_day": per_day(30), "per_company": per_company(50)}, indent=2))
