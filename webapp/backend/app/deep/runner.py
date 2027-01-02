"""runner.py - the queue of deep passes, one at a time, and what comes out of one.

State of a row: waiting -> running -> done | failed | stopped. A restart puts `running` back to
`waiting` (two tries). DEEP_PASS=0 keeps the whole thing off, and the first result then takes the
time it always took.
"""
import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path

from .. import footprint, outside, store
from . import graph, research

SITE = "https://herkos.net"
WALL_S = int(os.environ.get("DEEP_WALL_S") or 5400)
DAY = int(os.environ.get("DEEP_PER_DAY") or 25)
TRIES, AGAIN_S = 3, 600            # a reason that passes by itself: three tries, ten minutes apart
# The first result: 3 to 7 minutes. The sum of the phases is the promise, tests/test_deep.py adds it up.
QUICK = {"RECON_BUDGET_S": "180", "ENRICH_BUDGET_S": "110", "ENRICH_WALL_S": "120", "ENRICH_SHARD_TIMEOUT": "70",
         "FP_AUDIT_TIMEOUT": "30", "GEOPOL_HTML_TIMEOUT": "40", "CERTSPOTTER_PAGES": "8",
         "HISTORY_CAP": "12", "HISTORY_S": "25", "LOOKALIKE_CAP": "250", "LOOK_S": "20"}            # a small look at the past and at look-alike names in version 1 too: "not checked" on a page is no answer (2 Jan 2027)
LONG = {"RECON_BUDGET_S": "1500", "CERTSPOTTER_PAGES": "200", "CRTSH_WAIT_S": "120", "HISTORY_CAP": "80", "LOOKALIKE_CAP": "3000", "CT_NAME_CAP": "10000", "CT_RESOLVE_CAP": "5000",
        "NAMING_CAP": "600", "PIN_LOOKUP_CAP": "120", "NEIGHBOUR_MAX_BLOCKS": "64", "ENRICH_WALL_S": "900", "HERKOS_VERSION": "2"}
_state = {"beat": 0.0, "fault": "", "proc": None, "job": ""}
_stop = set()


def on():
    return os.environ.get("DEEP_PASS", "1") != "0"


def _con():
    c = store._conn()
    c.execute("CREATE TABLE IF NOT EXISTS deep (job_id TEXT PRIMARY KEY, email TEXT, company TEXT, lang TEXT, state TEXT, step TEXT, "
              "note TEXT, made REAL, began REAL, ended REAL, tries INTEGER DEFAULT 0, flags TEXT DEFAULT '[]', result TEXT DEFAULT '{}')")
    return c


def _run(sql, *a):
    with store._LOCK:
        c = _con()
        try:
            with c:
                return c.execute(sql, a).rowcount
        finally:
            c.close()


def get(job_id):
    c = _con()
    try:
        r = c.execute("SELECT * FROM deep WHERE job_id=?", (job_id,)).fetchone()
        ahead = c.execute("SELECT COUNT(*) FROM deep WHERE state='running' OR (state='waiting' AND made<?)",
                          (r["made"],)).fetchone()[0] if r and r["state"] == "waiting" else 0
    finally:
        c.close()
    if not r:
        return None
    d = dict(r)
    d["result"], d["flags"], d["ahead"] = json.loads(d["result"] or "{}"), json.loads(d["flags"] or "[]"), ahead
    return d


def add(job_id, email, company, lang, flags=()):
    """Put a finished first result into the queue. -> True when it stands there now."""
    if not on():
        return False
    c = _con()
    try:
        n = c.execute("SELECT COUNT(*) FROM deep WHERE made>?", (time.time() - 86400,)).fetchone()[0]
    finally:
        c.close()
    if n >= DAY:
        print(json.dumps({"evt": "deep_day_full", "job": job_id, "limit": DAY}), flush=True)
        return False
    _stop.discard(job_id)
    _run("INSERT OR REPLACE INTO deep(job_id, email, company, lang, state, step, note, made, began, ended, tries, flags, result) "
         "VALUES (?,?,?,?,'waiting','','',?,0,0,0,?,'{}')", job_id, email.lower(), company, lang, time.time(), json.dumps(list(flags)))
    return True


def stop(job_id):
    _stop.add(job_id)
    p = _state["proc"]
    if _state["job"] == job_id and p is not None:
        try:
            p.kill()
        except OSError:
            pass
    return bool(_run("UPDATE deep SET state='stopped', ended=? WHERE job_id=? AND state IN ('waiting','running')", time.time(), job_id))


def after_restart():
    _run("UPDATE deep SET state='failed', note='the server restarted twice' WHERE state='running' AND tries>=2")
    return _run("UPDATE deep SET state='waiting' WHERE state='running'")


def _say(job_id, step="", note=""):
    _run("UPDATE deep SET step=?, note=? WHERE job_id=? AND state='running'", step, note[:200], job_id)


def _load(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(p, v):
    t = Path(str(p) + ".tmp")
    t.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(t, p)


class NoResult(RuntimeError):
    """The engine made no report, and says why. again = the reason passes by itself, so the queue tries once more."""
    def __init__(self, why, again=False):
        super().__init__(why)
        self.again = again


def tail(jobdir, n=40):
    """The last lines of the long run, for the page. The lines for machines stay out."""
    try:
        with open(Path(jobdir) / "deep" / "run.log", "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 40000))
            ls = fh.read().decode("utf-8", "replace").splitlines()[1:]
    except OSError:
        return []
    return [x[:300] for x in ls if x.strip() and not x.lstrip().startswith('{"evt"')][-n:]


def engine_run(row, out, flags, env, say):
    """The engine once more, with time. Lower priority than a first result that somebody waits for."""
    from ..settings import ENGINE
    import seedparse
    p = seedparse.parse(row["company"])
    cmd = [os.environ.get("ENGINE_PYTHON") or "python3", "-u", ENGINE, "--seed", p["seed"] or row["company"], "--outdir", str(out),
           "--lang", row["lang"]] + seedparse.engine_args(p) + list(flags)
    if shutil.which("nice"):
        cmd = ["nice", "-n", "10"] + cmd
    done, why, t0 = False, "", time.time()
    with open(out / "run.log", "a", encoding="utf-8") as log:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, encoding="utf-8", errors="replace")
        _state["proc"] = proc
        wall = threading.Timer(WALL_S, proc.kill)
        wall.start()
        try:
            for line in proc.stdout:
                log.write(line)
                log.flush()                              # the page reads this file while it grows
                if line.startswith(("NOT ASSESSED:", "[FATAL]")):
                    why = line.split(":", 1)[-1].strip()[:300] if line[0] == "N" else line[7:].strip()[:300]
                done = done or "ASSESSMENT COMPLETE" in line
                if line.startswith("PROGRESS:"):
                    say(line[9:].strip()[:160])
            proc.wait()
        finally:
            wall.cancel()
            _state["proc"] = None
    if not done:
        raise NoResult(why or "the long run ended after %d min without a result" % ((time.time() - t0) // 60), again="Shodan" in why)


SHARE_S = 14 * 86400


def same_research(jobdir, domain, country, lang, now=None):
    """The newest answers of this person's other runs about the same company and country, not older than two weeks.

    1 January 2027: one bank, one day, two languages. The Portuguese run found a firewall in Angola and the bank's numbers, the English one found neither, because
    a web search does not bring the same pages twice. Two reports that disagree are worse than one. Cases carry a sentence in the language of the
    report, so they are shared only within one language; the public shelf (threats.remember) helps the other. An empty answer is not shared: it is asked again."""
    out, found, now = {}, [], now or time.time()
    for p in Path(jobdir).parent.glob("*/deep/state.json"):
        try:
            if p.parent.parent != Path(jobdir) and now - p.stat().st_mtime < SHARE_S:
                found.append((p.stat().st_mtime, _load(p)))
        except OSError:
            continue
    for _t, old in sorted(found, key=lambda x: -x[0]):
        if not domain or old.get("domain") != domain or (old.get("country") or "") != (country or ""):
            continue
        for k, v in (old.get("web") or {}).items():
            data = v.get("data") if isinstance(v, dict) else None
            if k not in out and isinstance(data, dict) and any(data.values()) and v.get("seen") and (k != "cases" or old.get("lang") == lang):
                out[k] = v
    return out


def steps_of(row, jobdir, ask=None, holder_of=None, yes=None, engine=None, country_news=None):
    """The six steps with their hands. Everything that reaches the network can be replaced in a test."""
    from ..campaign import door
    door.engine()
    import places
    import scope_deny
    import shodan_recon as R
    out = jobdir / "deep"
    out.mkdir(exist_ok=True)
    say = lambda k, n="": _say(row["job_id"], k, n)                                       # noqa: E731
    denied = getattr(scope_deny, "is_denied", None) or R._DENY

    def read(s):
        fj = _load(jobdir / "findings.json")
        t, i = fj.get("target") or {}, fj.get("identity") or {}
        doms = [d for d in i.get("domains") or [] if "." in str(d)]
        s.update(company=t.get("company") or row["company"], domain=R._apex(doms[0]) if doms else "",
                 country=i.get("seed_country") or "", web=s.get("web") or {}, sector=_load(jobdir / "geopol.json").get("sector") or "")
        ref = _load(jobdir / "refine_request.json")
        old = _load(jobdir.parent / str(ref.get("parent") or "-") / "deep" / "state.json") if ref else {}
        if old.get("web") and old.get("domain") == s["domain"]:
            s["web"] = old["web"]                        # the same company was looked up for the run before this one
        elif not s["web"]:
            s["web"] = same_research(jobdir, s["domain"], s["country"], row["lang"])
        s["lang"] = row["lang"]
        first = _load(jobdir / "outside.json")           # version 1 has asked the web already (outside.py): the cases are not paid for twice
        if first.get("domain") == s["domain"] and (first.get("country") or "") == (s["country"] or "") and first.get("lang") == row["lang"]:
            a = (first.get("answers") or {}).get("cases") or {}
            if a.get("seen") and "cases" not in s["web"]:
                s["web"]["cases"] = a
        # names of others that stand beside their servers: the web is asked about exactly these
        s["beside"] = [str(c.get("domain")) for c in (t.get("owned") or {}).get("domain_candidates") or [] if isinstance(c, dict)][:12]
        s["hint"] = str((ref.get("answers") or {}).get("notes") or "")[:300]

    def web(s):
        todo = [(k, q) for k, q in research.questions(s["company"], s["domain"], s["country"], s["hint"], s.get("beside") or ())
                + research.threat_questions(s["company"], s["domain"], places.name(s["country"]), s.get("sector"), row["lang"]) if k not in s["web"]]
        if not todo or not s["domain"]:
            s["asked"] = True
            return
        k, q = todo[0]
        say("web", {"who": "legal name and country", "taken": "companies they took over", "own": "own sites and networks", "cases": "attacks around them", "money": "their published numbers"}[k])
        door.use(research.ORG)
        a = (ask or door.ask)({"kind": "site", "prompt": q, "uses": 3, "item": "deep"})
        s["web"][k] = {"data": a.get("data") or {}, "seen": a.get("seen") or [], "why": str(a.get("why") or "")[:160]}
        s["asked"] = len(todo) == 1

    def prove(s):
        say("prove")
        s["proof"] = research.prove(s["web"], s["company"], s["domain"], holder_of or R._ripe_holder, denied) if s["domain"] else \
            {"flags": [], "ask": [], "country": "", "facts": [], "thrown": 0}
        print(json.dumps({"evt": "deep_proof", "job": row["job_id"], "facts": len(s["proof"]["facts"]), "ask": len(s["proof"]["ask"]),
                          "thrown": s["proof"]["thrown"], "why": [v["why"] for v in s["web"].values() if v.get("why")][:3]}), flush=True)

    def threat(s):
        """What the web said about attacks around this company and about its size, proven sentence by sentence, for the engine."""
        import leakwatch
        import threats
        names = [s["company"], research.label(s["domain"])]
        ctx = research.threat_context(s["web"], s["company"], s["domain"], s.get("sector") or "", time.strftime("%Y-%m-%d", time.gmtime()),
                                      lambda n: leakwatch.match(n, names, [s["domain"]]) is not None or (len(names[1]) >= 6 and names[1] in research._squash(n)))
        threats.remember(ctx["cases"], s["country"], s.get("sector") or "")
        try:                                             # the company's own numbers: from version 1 when it found them, otherwise asked once more, with more time
            one = _load(jobdir / "threat_context.json")
            if not any(k in (((one.get("books") or {}).get("unit") or {}).get("year") or {}) for k in outside.MONEY) and footprint.on():
                had = {k: a for k, a in (_load(jobdir / "outside.json").get("answers") or {}).items() if k not in ("unit", "quarter") and a.get("seen")}
                one, _a = outside.gather(s["company"], s["domain"], s["country"], places.name(s["country"]) or "", s.get("sector") or "", row["lang"], lambda t: print("[company] " + t, flush=True), had=had)
            if one.get("books"):
                ctx["books"] = one["books"]
                ctx["money"] = one.get("money") or ctx["money"]
        except Exception as e:
            print(json.dumps({"evt": "deep_books", "job": row["job_id"], "err": type(e).__name__}), flush=True)
        _write(out / "threat_context.json", ctx)
        print(json.dumps({"evt": "deep_threat", "job": row["job_id"], "cases": len(ctx["cases"]), "numbers": len(ctx["money"]), "thrown": ctx["thrown"]}), flush=True)

    def judge(s):
        import jev
        say("judge")
        s["proof"]["ask"] = research.judge(s["proof"]["ask"], s["company"], yes or jev.yes)
        s["proof"]["flags"] += research.two_proofs(s["proof"]["ask"], s.get("beside") or ())

    def scan(s):
        say("scan", "")
        flags = list(row["flags"]) + [x for x in s["proof"]["flags"]]
        if s["proof"]["country"] and "--country" not in flags and not s["country"]:
            flags += ["--country", s["proof"]["country"]]
        from .. import brand
        env = {**os.environ, **LONG, "COLT_USER": row["email"], **brand.env_for(row["email"])}
        try:
            threat(s)
            try:                                         # the newspapers of the country: slow (one question in six seconds), an addition too
                import countrynews
                ctx = _load(out / "threat_context.json")
                ctx["country"] = (country_news or countrynews.nearby)(s["country"])
                _write(out / "threat_context.json", ctx)
            except Exception as e:
                print(json.dumps({"evt": "country_news", "job": row["job_id"], "err": type(e).__name__}), flush=True)
            env["THREAT_CONTEXT"] = str(out / "threat_context.json")
        except Exception as e:                           # an addition: the long run never waits for it
            print(json.dumps({"evt": "deep_threat", "job": row["job_id"], "err": type(e).__name__}), flush=True)
        (engine or engine_run)(row, out, flags, env, lambda n: say("scan", n))
        try:
            footprint.write(out, row["company"], _load(out / "findings.json"), _load(jobdir / "mailrep.json"), _load(out / "threat_context.json"), deep=True)
        except Exception as e:
            print(json.dumps({"evt": "deep_footprint", "job": row["job_id"], "err": type(e).__name__}), flush=True)

    def deliver(s):
        say("deliver")
        old, new = _load(jobdir / "findings.json"), _load(out / "findings.json")
        diff = research.compare(old, new)
        cl = _load(out / "clarify.json") or {"questions": [], "summary": {}}
        known = {str(x) for x in ((new.get("target") or {}).get("owned") or {}).get("domains") or []}
        web_ask = [a for a in s["proof"]["ask"] if a["domain"] not in known]
        q = next((x for x in cl["questions"] if x["id"] == "predecessor_domains"), None)
        if web_ask:
            if q is None:
                q = {"id": "predecessor_domains", "kind": "domains_multi", "title": "Do these companies and sites belong to %s?" % s["company"],
                     "body": "Tick those that do and I will search them too.", "options": [], "maps_to": "acquired_domains"}
                cl["questions"].insert(0, q)
            q["options"] = list(dict.fromkeys([a["domain"] for a in web_ask] + q["options"]))[:24]
            q["sources"] = [{"domain": a["domain"], "name": a["name"], "kind": a["kind"], "url": a["source"], "quote": a["quote"]} for a in web_ask]
        _write(jobdir / "clarify.json", cl)
        _write(jobdir / "findings_v2.json", new)
        try:
            import run_log
            run_log.write((out / "run.log").read_text(encoding="utf-8", errors="replace"), row["company"], row["lang"], str(out))
        except Exception as e:                           # a missing log never costs the reports
            print(json.dumps({"evt": "run_log_error", "err": type(e).__name__}), flush=True)
        for p in sorted(out.iterdir()):
            if p.suffix in (".pptx", ".html") or p.name.endswith(("_Quantum_CBOM.json", "_Quantum_Findings.csv", "_Herkos_Findings.json", "_Herkos_Findings.csv")) or "_Run_Log_" in p.name:
                shutil.copyfile(p, jobdir / ("v2_" + p.name))
        s["result"] = dict(diff, facts=[{k: f[k] for k in ("kind", "name", "domain", "year", "source")} for f in s["proof"]["facts"]][:20],
                           summary={k: (new.get("summary") or {}).get(k) for k in ("critical", "high", "medium", "low")},
                           truncated=bool((new.get("summary") or {}).get("partial_estate")))
    return {"read": read, "web": web, "prove": prove, "judge": judge, "scan": scan, "deliver": deliver}


LETTER = {
    "en": ("Herkos: version 2 for %s is ready", "Hello,\n\nthe deep research for %(co)s is finished.\n\n%(what)s\n\nOpen it here (sign in first):\n%(url)s\n\nThe documents stay on the platform, because they describe open doors.\n%(ask)s\nHerkos"),
    "de": ("Herkos: Version 2 für %s ist fertig", "Hallo,\n\ndie tiefe Recherche zu %(co)s ist fertig.\n\n%(what)s\n\nHier öffnen (vorher anmelden):\n%(url)s\n\nDie Dokumente bleiben auf der Plattform, weil sie offene Türen beschreiben.\n%(ask)s\nHerkos"),
    "pt": ("Herkos: a versão 2 para %s está pronta", "Olá,\n\na pesquisa aprofundada sobre %(co)s terminou.\n\n%(what)s\n\nAbrir aqui (iniciar sessão primeiro):\n%(url)s\n\nOs documentos ficam na plataforma, porque descrevem portas abertas.\n%(ask)s\nHerkos"),
    "ru": ("Herkos: версия 2 для %s готова", "Здравствуйте!\n\nГлубокое исследование по %(co)s завершено.\n\n%(what)s\n\nОткрыть здесь (сначала войдите):\n%(url)s\n\nДокументы остаются на платформе, потому что они описывают открытые двери.\n%(ask)s\nHerkos")}
WORDS = {"en": ("%d new findings, servers seen: %d before, %d now.", "It has questions for you: a yes makes the next version better.\n"),
         "de": ("%d neue Befunde, Server gesehen: vorher %d, jetzt %d.", "Es gibt Fragen an Sie: Ein Ja macht die nächste Version besser.\n"),
         "pt": ("%d novas constatações, servidores vistos: antes %d, agora %d.", "Há perguntas para si: um sim melhora a próxima versão.\n"),
         "ru": ("Новых находок: %d, серверов было видно %d, теперь %d.", "Есть вопросы к вам: ответ «да» улучшит следующую версию.\n")}


def letter(row, r, questions):
    """The mail to the person who started the run. No finding, no address and no file in it."""
    lg = row["lang"] if row["lang"] in LETTER else "en"
    subj, body = LETTER[lg]
    what, more = WORDS[lg]
    return subj % row["company"], body % {"co": row["company"], "what": what % (len(r["new"]), r["servers"][0], r["servers"][1]),
                                          "url": "%s/app?job=%s" % (SITE, row["job_id"]), "ask": more if questions else ""}


SORRY = {
    "en": ("Herkos: version 2 for %s was not made", "Hello,\n\nthe deep research for %(co)s stopped without a result. Version 1 is not affected.\n\nReason: %(why)s\n\nStart it again here with one click:\n%(url)s\n\nHerkos"),
    "de": ("Herkos: Version 2 für %s ist nicht entstanden", "Hallo,\n\ndie tiefe Recherche zu %(co)s hat ohne Ergebnis aufgehört. Version 1 ist nicht betroffen.\n\nGrund: %(why)s\n\nHier mit einem Klick neu starten:\n%(url)s\n\nHerkos"),
    "pt": ("Herkos: a versão 2 para %s não foi criada", "Olá,\n\na pesquisa aprofundada sobre %(co)s parou sem resultado. A versão 1 não é afetada.\n\nMotivo: %(why)s\n\nReiniciar aqui com um clique:\n%(url)s\n\nHerkos"),
    "ru": ("Herkos: версия 2 для %s не создана", "Здравствуйте!\n\nГлубокое исследование по %(co)s остановилось без результата. Версия 1 не затронута.\n\nПричина: %(why)s\n\nЗапустить снова одним нажатием:\n%(url)s\n\nHerkos")}


def sorry(row, why):
    subj, body = SORRY[row["lang"] if row["lang"] in SORRY else "en"]
    return subj % row["company"], body % {"co": row["company"], "why": why, "url": "%s/app?job=%s" % (SITE, row["job_id"])}


def _mail(row, send, subj, body):
    try:
        if send is None:
            from .. import notify
            send = lambda a, b: notify.email(a, b, to=[row["email"]])                     # noqa: E731
        if not send(subj, body):
            print(json.dumps({"evt": "deep_mail", "job": row["job_id"], "result": "not sent"}), flush=True)
    except Exception as e:
        print(json.dumps({"evt": "deep_mail", "job": row["job_id"], "err": type(e).__name__}), flush=True)


def states(email):
    """{job_id: state} for the history page."""
    c = _con()
    try:
        return {r["job_id"]: r["state"] for r in c.execute("SELECT job_id, state FROM deep WHERE email=?", (email.lower(),)).fetchall()}
    finally:
        c.close()


def work(row, jobdir, collect, send=None, **hands):
    """One deep pass from beginning to end. `collect(job_id, jobdir)` = the list of decks for the page."""
    job = row["job_id"]
    st = jobdir / "deep" / "state.json"
    s = _load(st) or {"did": [], "step": ""}
    _state["job"] = job
    try:
        graph.run(steps_of(row, jobdir, **hands), s, lambda v: _write(st, v), lambda v: not v.get("asked"),
                  lambda: job in _stop, lambda t: print(json.dumps({"evt": "deep_note", "note": t}), flush=True))
    except Exception as e:
        if job in _stop:
            return "stopped"
        why = str(e)[:300] if isinstance(e, RuntimeError) else "%s: %s" % (type(e).__name__, str(e)[:140])
        if getattr(e, "again", False) and row["tries"] < TRIES:
            _run("UPDATE deep SET state='waiting', step='', note=?, began=? WHERE job_id=? AND state='running'", why, time.time(), job)
            print(json.dumps({"evt": "deep_again", "job": job, "try": row["tries"], "err": why}), flush=True)
            return "again"
        _run("UPDATE deep SET state='failed', note=?, ended=? WHERE job_id=? AND state='running'", why, time.time(), job)
        print(json.dumps({"evt": "deep_failed", "job": job, "step": s.get("step"), "err": why}), flush=True)
        _mail(row, send, *sorry(row, why))              # nobody has to find out by himself that nothing comes
        return "failed"
    finally:
        _state["job"] = ""
    if not _run("UPDATE deep SET state='done', step='', note='', ended=?, result=? WHERE job_id=? AND state='running'",
                time.time(), json.dumps(s["result"], ensure_ascii=False), job):
        return "stopped"
    old = store.get_job(job) or {}
    summary = dict(old.get("summary") or {}, version=2, **{k: v for k, v in s["result"]["summary"].items() if v is not None})
    store.finish_job(job, collect(job, jobdir), summary, status="done")
    print(json.dumps({"evt": "deep_done", "job": job, "user": row["email"], "company": row["company"], "new": len(s["result"]["new"]),
                      "minutes": round((time.time() - row["began"]) / 60, 1)}), flush=True)
    _mail(row, send, *letter(row, s["result"], _load(jobdir / "clarify.json").get("questions")))
    return "done"


def tick(dir_of, collect, **hands):
    """The next one in the queue, or nothing. A person who waits for a first result goes first."""
    _state["beat"] = time.time()
    c = _con()
    try:
        r = c.execute("SELECT job_id FROM deep WHERE state='waiting' AND (note='' OR began<?) ORDER BY made LIMIT 1", (time.time() - AGAIN_S,)).fetchone()
    finally:
        c.close()
    if not r or not _run("UPDATE deep SET state='running', began=?, tries=tries+1 WHERE job_id=? AND state='waiting'", time.time(), r["job_id"]):
        return ""
    row = get(r["job_id"])
    from .. import leaks
    why = leaks.stop_reason(row["company"])          # marked after the first result: the second look does not start
    if why:
        _run("UPDATE deep SET state='failed', note=?, ended=? WHERE job_id=?", why[:180], time.time(), row["job_id"])
        return "failed"
    return work(row, Path(dir_of(row["email"], row["job_id"])), collect, **hands)


def start(dir_of, collect):
    if not on():
        print('{"evt":"deep_worker","state":"off by DEEP_PASS=0"}', flush=True)
        return None
    after_restart()

    def loop():
        while True:
            try:
                did = tick(dir_of, collect)
            except Exception as e:
                did = ""
                _state["fault"] = "%s: %s" % (type(e).__name__, str(e)[:160])
                print(json.dumps({"evt": "deep_fault", "err": _state["fault"]}), flush=True)
            time.sleep(1 if did else 10)
    def lists():                                   # the public lists are ready before somebody starts a report
        from ..campaign import door
        door.path()
        while True:
            try:
                import leakwatch
                leakwatch.renew()
                import groupfacts
                groupfacts.renew()                     # once a week: how attacker groups work, whom they went for
                import clouds
                clouds.renew()                         # once a day: which addresses belong to which cloud, and where
            except Exception as e:
                print(json.dumps({"evt": "leak_list", "err": type(e).__name__}), flush=True)
            time.sleep(6 * 3600)
    def cloud():                                   # once a day for each company, one company a minute: where do its cloud names lead?
        from .. import cloudwatch
        while True:
            time.sleep(60)
            try:
                cloudwatch.tick(dir_of)
            except Exception as e:
                print(json.dumps({"evt": "cloud_watch", "err": "%s: %s" % (type(e).__name__, str(e)[:120])}), flush=True)
    def letters():                                 # one weekly letter at most in ten minutes, in its own thread: a person who waits never waits for it
        from .. import extras
        while True:
            time.sleep(600)
            try:
                extras.tick(dir_of)
            except Exception as e:
                print(json.dumps({"evt": "weekly", "err": "%s: %s" % (type(e).__name__, str(e)[:120])}), flush=True)
    threading.Thread(target=letters, name="weekly", daemon=True).start()
    threading.Thread(target=cloud, name="cloudwatch", daemon=True).start()
    threading.Thread(target=lists, name="leaklists", daemon=True).start()
    t = threading.Thread(target=loop, name="deep", daemon=True)
    t.start()
    print('{"evt":"deep_worker","state":"on"}', flush=True)
    return t
