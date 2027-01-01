"""cloudwatch.py - once a day: do the cloud names of the companies in our reports still lead where they led yesterday?

Only questions to two public name resolvers. No server of the company and no cloud account is touched. The list comes from the newest report of a
company (findings.json -> cloud.watch), at most 90 days old. Three things are news: a name leads to a service that is gone, others can order that
service, a name moved to another cloud. "Nobody could say" is never news, and each thing is told once.

WHO GETS THE LETTER: the owner of the report when the weekly letter is switched on for it, otherwise our own sales address. Nobody gets mail he did not ask for.
"""
import json
import os
import sqlite3
import threading
import time

from .settings import DATA_DIR

DAY_S, OLD_S = 86400, 90 * 86400
_lock = threading.Lock()
L = {
    "en": ("Cloud check: %s", "Hello,\n\nwe look at the public cloud names of %s once a day. This is new:\n\n%s\n\nWe asked public name servers only. Nobody touched a server.\n", "leads to a service that is gone", "others can order this service: delete the record today", "moved to"),
    "de": ("Cloud-Prüfung: %s", "Guten Tag,\n\nwir sehen einmal am Tag auf die öffentlichen Cloud-Namen von %s. Das ist neu:\n\n%s\n\nWir haben nur öffentliche Namensserver gefragt. Niemand hat einen Server berührt.\n", "führt zu einem Dienst, den es nicht mehr gibt", "andere können diesen Dienst bestellen: Eintrag heute löschen", "umgezogen zu"),
    "pt": ("Verificação da cloud: %s", "Olá,\n\nvemos uma vez por dia os nomes públicos de cloud de %s. Isto é novo:\n\n%s\n\nPerguntámos apenas a servidores públicos de nomes. Ninguém tocou num servidor.\n", "leva a um serviço que já não existe", "outros podem encomendar este serviço: apaguem o registo hoje", "mudou para"),
    "ru": ("Проверка облака: %s", "Здравствуйте!\n\nРаз в день мы смотрим на публичные облачные имена %s. Вот что нового:\n\n%s\n\nМы спрашивали только публичные серверы имён. Ни один сервер никто не трогал.\n", "ведёт к сервису, которого больше нет", "этот сервис может заказать чужой: удалите запись сегодня", "переехало в"),
}


def _q(sql, *a):
    with _lock:
        c = sqlite3.connect(os.path.join(str(DATA_DIR), "extras.sqlite"), timeout=10)
        try:
            c.row_factory = sqlite3.Row
            c.execute("CREATE TABLE IF NOT EXISTS cloud(key TEXT PRIMARY KEY, job TEXT, at REAL, names TEXT, last TEXT NOT NULL DEFAULT '[]')")
            with c:
                return [dict(r) for r in c.execute(sql, a).fetchall()]
        finally:
            c.close()


def newest(now):
    """The newest finished report of each company of each person, {key: job}."""
    from . import leaks, store
    with store._LOCK, store._conn() as c:
        rows = [dict(r) for r in c.execute("SELECT job_id, email, company, lang, created FROM jobs WHERE status='done' AND created>? ORDER BY created", (int(now - OLD_S),)).fetchall()]
    return {r["email"].lower() + "|" + leaks._squash(r["company"]): r for r in rows}


def weekly_on(job):
    from . import extras
    return bool(extras._q("SELECT 1 x FROM weekly WHERE job=?", job))


def tick(dir_of, look=None, send=None, now=None):
    """One company at most for each call. -> '' nothing due | 'same' | 'told' | 'stopped' | 'no clouds'"""
    from . import extras, leaks
    now = now or time.time()
    extras._engine()
    import clouds
    have = {r["key"]: r for r in _q("SELECT * FROM cloud")}
    due = [(have[k]["at"] if k in have else 0, k, j) for k, j in newest(now).items() if k not in have or now - have[k]["at"] >= DAY_S]
    if not due:
        return ""
    _at, key, job = min(due, key=lambda d: (d[0], d[1]))
    row = have.get(key)
    if leaks.stop_reason(job["company"]):
        names, last, out = json.loads(row["names"]) if row else [], row["last"] if row else "[]", "stopped"
        if not row:
            return _later(key, now)
    else:
        if row and row["job"] == job["job_id"]:
            names = json.loads(row["names"])
        else:                                                   # a new report brings its own list, and that is the new yesterday
            names = [w for w in (extras.material(dir_of(job["email"], job["job_id"]))[0].get("cloud") or {}).get("watch") or [] if isinstance(w, dict) and w.get("name")][:clouds.MAX_NAMES]
        names, news = clouds.changes(names, look or clouds.ask)
        last, out = (json.dumps(news) if news else row["last"] if row else "[]"), "told" if news else "same" if names else "no clouds"
        if news:
            _tell(job, news, clouds.WHO, send)
    _q("INSERT OR REPLACE INTO cloud VALUES (?,?,?,?,?)", key, job["job_id"], now, json.dumps(names), last)
    print(json.dumps({"evt": "cloud_watch", "job": job["job_id"], "names": len(names), "state": out}), flush=True)
    return out


def _later(key, now):
    _q("INSERT OR REPLACE INTO cloud VALUES (?,'',?,'[]','[]')", key, now)
    return "stopped"


def _tell(job, news, who, send=None):
    mine = weekly_on(job["job_id"])
    w = L.get(job["lang"] if mine else "en") or L["en"]
    lines = []
    for n in news[:30]:
        if n["what"] == "moved":
            lines.append("- %s: %s -> %s %s (%s)" % (n["name"], who[n["from"]][0] if n["from"] in who else n["from"], w[4], who[n["provider"]][0], n["to"]))
        else:
            lines.append("- %s: %s (%s)%s" % (n["name"], w[2], n["to"], ". " + w[3] if n["free"] else ""))
    if send is None:
        from . import notify
        send = lambda to, s, b: notify.email(s, b, to=to)                                     # noqa: E731
    send([job["email"]] if mine else None, w[0] % job["company"], w[1] % (job["company"], "\n".join(lines)))
