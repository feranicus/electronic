"""door.py - the one way out to a model or to the web search, with the purse in front.

Two limits, both asked BEFORE a call: the platform's daily AI budget (llm_meter, shared with the
assessments) and the campaign's own smaller one, so that a busy campaign can never eat the money a
customer's report needs. The web search is DigitalOcean's own tool on the key we have; the models
are the ones of enrich.MODELS. Nothing new is bought here.
"""
import asyncio
import json
import os
import re
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_org = threading.local()


def path():
    """The engine's folder on the path, without loading a model chain."""
    for p in ("/opt/shodan-skill/scripts",
              os.path.join(HERE, "..", "..", "..", "..", "hermes-skills", "shodan-assessment", "scripts")):
        p = os.path.abspath(p)
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)


def engine():
    """The assessment engine's module that owns the model chain, the key and the prices."""
    path()
    import enrich
    return enrich


def use(org):
    """Whose purse the next calls of this thread are paid from."""
    _org.v = org


def _who():
    return getattr(_org, "v", "") or "s4biz.io"


def no_money(estimate=0.0):
    """'' or why no paid call may be made now."""
    from . import store
    st, (n, usd) = store.settings(_who()), store.spent(_who())
    if usd + float(estimate or 0) > float(st["day_usd"]):
        return "today's money for the campaign is used ($%.2f of $%.2f)" % (usd, st["day_usd"])
    if n >= int(st["day_searches"]):
        return "today's %d searches are used" % st["day_searches"]
    engine()
    import llm_meter
    ok, why = llm_meter.allow(float(estimate or 0))
    return "" if ok else why


def paid(caller, model, tin, tout, ms=0, status="ok", extra=0.0):
    from . import store
    en = engine()
    import llm_meter
    usd = en.cost_of(model, tin, tout) + float(extra or 0)
    llm_meter.record(caller, model, tin, tout, usd, ms, status, _who())
    from .jobhw import people_search as PS
    store.spend(_who(), int(round(float(extra or 0) / PS.SEARCH_USD)), usd)


def last():
    """Which model gave the last answer of write() in this thread, in how many seconds, and who failed before it. For the live log."""
    return getattr(_org, "last", None) or {"model": "", "s": 0, "failed": []}


def plain(text):
    """The words of an answer. The chain is asked for JSON (enrich._call), so a model packs a sentence into {"sentences": [...]}. On 2 Jan 2027 those brackets
    stood in a text for LinkedIn. Every text that a person reads goes through here. PURE"""
    t = str(text or "").strip()
    if t.startswith("```"):                                    # a fence around it, with or without a language
        t = t[3:].removesuffix("```").strip()
        t = t[4:].strip() if t[:4].lower() == "json" else t
    if t[:1] not in "{[":
        return t.strip().strip('"').strip()
    out = []

    def walk(v):
        if isinstance(v, str):
            out.append(v.strip())
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
    try:
        walk(json.loads(t))
    except ValueError:
        out = [x.strip() for x, colon in re.findall(r'"((?:[^"\\]|\\.)*)"(\s*:)?', t) if not colon]           # cut off in the middle: what is whole
    return " ".join(x for x in out if x)


def write(prompt, caller="campaign", other_than=""):
    """One plain question without the web, to the first model of the chain that answers. '' = none. other_than = the author: a checker is never the same model.
    enrich._call asks the platform's budget and writes the call down itself."""
    en = engine()
    _org.last = {"model": "", "s": 0, "failed": []}
    if no_money(0.01):
        return ""
    for m in [m for m in en.MODELS if m != other_than][:3]:
        t0 = time.monotonic()
        try:
            with en.as_caller(caller):
                text, usage = en._call(prompt, m, timeout=60)
        except en.BudgetExceeded:
            return ""
        except Exception as e:
            print(json.dumps({"evt": "campaign_model", "model": m, "err": type(e).__name__}), flush=True)
            _org.last["failed"].append("%s (%s)" % (m, type(e).__name__))
            continue
        from . import store
        store.spend(_who(), 0, en.cost_of(m, usage.get("prompt_tokens"), usage.get("completion_tokens")))
        if text:
            _org.last.update(model=m, s=round(time.monotonic() - t0, 1))
            return text
    return ""


def by(model, prompt, caller="campaign"):
    """One question to ONE named model, as data. For two readers of the same page who must not know of each other. None = no usable answer."""
    en = engine()
    if no_money(0.02):
        return None
    try:
        with en.as_caller(caller):
            text, usage = en._call(prompt, model, timeout=75)
        from . import store
        store.spend(_who(), 0, en.cost_of(model, usage.get("prompt_tokens"), usage.get("completion_tokens")))
        t = str(text or "")
        d = json.loads(t[t.index("{"):t.rindex("}") + 1])
        return d if isinstance(d, dict) else None
    except Exception as e:
        print(json.dumps({"evt": "campaign_model", "model": model, "err": type(e).__name__}), flush=True)
        return None


async def _post(p):
    """The request people_search.py has built. -> (status, body as text)"""
    en = engine()
    import requests
    url = en.BASE + ("/chat/completions" if "messages" in p else "/responses")

    def go():
        r = requests.post(url, json=p, timeout=60, headers={"Authorization": "Bearer " + (en.KEY or "")})
        return r.status_code, r.text
    return await asyncio.get_running_loop().run_in_executor(None, go)


def ask(req, post=None):
    """A question WITH the web search. The answer of people_search.ask; never raises.
    {ok, data, urls, seen: [{url, title, text | name, place, now}], why, off}"""
    from . import store
    from .jobhw import people_search as PS
    from .jobhw.llm_meter import BudgetExceeded
    # The day's number of searches has one home, the settings of the campaign.
    PS.DAY_SEARCHES = int(store.settings(_who())["day_searches"])
    # No page is opened for us either: what the search engine already has is enough.
    req = dict(req, fetch=0)
    who = _who()

    async def go():
        use(who)
        return await PS.ask(req, post or _post)
    try:
        return asyncio.run(go())
    except BudgetExceeded:
        return {"ok": False, "why": no_money(0.02) or "today's money for the campaign is used", "off": True, "data": {}, "seen": [], "urls": []}
    except Exception as e:
        return {"ok": False, "why": "a fault: %s" % type(e).__name__, "data": {}, "seen": [],
                "urls": []}


def api(path, body):
    """The three doors people_graph.py knocks at, as at jobhw.org."""
    from .jobhw import people_search as PS
    if path.endswith("people-search"):
        return ask(body)
    if path.endswith("people-cache"):
        return PS.cache_get(str(body.get("key") or ""))
    if path.endswith("people-done"):
        PS.finished(str(body.get("item") or ""), str(body.get("key") or ""), body.get("result") or {},
                    body.get("by") or {}, body.get("lines") or [])
    return {}
