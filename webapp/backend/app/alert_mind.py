"""alert_mind.py - the thinking part of a red alert: what kind of incident is it, who is hit, what can each reader do HIMSELF.

On 2 Jan 2027 the report about 18 European banks told bank customers to make new keys, and took "no action is needed" for an advice. Every incident without a clear
word in its title was "a supplier was broken into". Now:

    KIND      Jev, a judge that answers with a probability, reads the proven facts and weighs seven kinds. Code takes the highest, rules by words are the way back
    VICTIMS   each organisation with its country and what is really known: attacked, switched off as a precaution, or not affected
    SORT      each advice that stands in a source: can a company do it, can a private person do it, or is it only news?
    ADVISE    a model writes steps for each reader from the proven facts
    CRITIC    Jev, or a second model that is not the author, asks of each step: can this reader do it without the affected company? Everything else is thrown away

What the readers can and cannot influence is written by people (alert_ways.READERS). Models propose, code decides. PURE but for the hands (yes, write) it is given.
"""
import json
import re

from .alert_ways import KINDS, READERS

SURE, KIND_SURE = 0.7, 0.55
STATUS = {"attacked": "attacked, confirmed", "precaution": "switched off as a precaution", "not affected": "says it is not affected", "unclear": "not clear yet"}
NOTHING = re.compile(r"(?i)\bno (?:action|need)\b|not (?:be )?(?:need|necessary)|\b(?:is|are) (?:working|safe)|\bsays? (?:it|that|no|its)\b|\bhas (?:so far )?found no\b|did not include|is still investigating")
PERSON = re.compile(r"(?i)\b(?:customers?|citizens|people|users|account holders|patients|passengers)\b.*\b(?:can|should|may|must|are (?:urged|asked|advised))\b|\b(?:urge[sd]?|advise[sd]?|ask(?:s|ed)?|tell[s]?|told) (?:its |the )?(?:customers|people|citizens|users)\b|\bapp\b|\bATMs?\b")
TAG = ((r"bank|insur|financ|payment", "#banking"), (r"hospital|health|clinic|pharma", "#healthcare"), (r"airport|airline|aviation", "#aviation"), (r"energy|power|electric|gas\b|water", "#energy"), (r"government|municipal|ministry|state of|council", "#publicsector"), (r"universit|school", "#education"), (r"shop|retail|supermarket", "#retail"))


def rules(text):
    """The kind by words, when the judge is silent. PURE"""
    t = text.lower()
    if re.search(r"\b(banks|hospitals|airports|airlines|universities|schools|municipalities|councils|ministries|retailers|insurers|companies|agencies|states)\b", t) and re.search(r"\b(shut|switch|outage|offline|disrupt|surge|wave|restrict|suspend|hit by|cyber ?attacks)\w*", t):
        return "sector"
    for k, rx in (("package", r"\b(npm|pypi|packages?|extension|plugin|github action|typosquat\w*)\b"), ("extortion", r"\b(ransom\w*|extort\w*)\b"), ("flaw", r"\bcve-\d{4}-\d+|\b(flaws?|vulnerabilit\w+|zero[- ]day|rce)\b"),
                  ("supplier", r"\b(breach\w*|stole\w*|api keys?|tokens?|customer (?:data|records))\b"), ("login", r"\b(phish\w*|social engineering|help ?desk|sim swap\w*)\b"), ("service", r"\b(outage|offline|shut|down|suspend\w*)\b")):
        if re.search(rx, t):
            return k
    return "supplier"


def weigh_kind(title, facts, yes):
    """-> (kind, {kind: probability}, how it was decided)"""
    words = title + " " + " ".join(r["text"] for k in ("what", "who", "why") for r in facts.get(k) or [])
    got = {k: v for k, v in ((yes({"incident": words[:4000]}, KINDS) or {}) if yes else {}).items() if k in KINDS}
    best = max(got, key=got.get) if got else ""
    if best and got[best] >= KIND_SURE:
        return best, got, "judge"
    return rules(words), got, "rules"


def victims(rows, pages, source, fits):
    """Organisations with a proof: the name stands in the page, the sentence is covered by it. -> (rows, thrown away). PURE"""
    out, thrown = [], 0
    for r in [x for x in rows or [] if isinstance(x, dict)][:24] if isinstance(rows, list) else []:
        name, url = " ".join(str(r.get("company") or "").split())[:60], source(r, pages)
        page, text = next((p["text"] for p in pages if p["url"] == url), ""), " ".join(str(r.get("text") or "").replace("\u2014", ",").replace("\u2013", "-").split())[:220]
        if not url or len(name) < 2 or name.lower() not in page.lower() or len(text) < 8 or not fits(text, page):
            thrown += 1
        elif name.lower() not in {x["company"].lower() for x in out}:
            st = str(r.get("status") or "").lower().strip()
            out.append({"company": name, "country": " ".join(str(r.get("country") or "").split())[:30], "status": st if st in STATUS else "unclear", "text": text, "url": url})
    order = list(STATUS)
    return sorted(out, key=lambda x: order.index(x["status"]))[:18], thrown


def sort_advice(rows, yes):
    """Each sentence of a source: for a company, for a private person, or only news. -> {"company": [], "person": [], "news": []}"""
    out = {"company": [], "person": [], "news": []}
    for a in range(0, len(rows), 8):
        part = rows[a:a + 8]
        q = {}
        for n, r in enumerate(part):
            q["c%d" % n] = "This sentence tells a company something it can do itself now, and it is not only for private customers: %s" % r["text"]
            q["p%d" % n] = "This sentence tells private persons something they can do or should not do: %s" % r["text"]
        got = (yes({"sentences": [r["text"] for r in part]}, q) or {}) if yes else {}
        for n, r in enumerate(part):
            c, p = got.get("c%d" % n), got.get("p%d" % n)
            if c is None or p is None:
                k = "news" if NOTHING.search(r["text"]) else "person" if PERSON.search(r["text"]) else "company"
            else:
                k = "company" if c >= SURE and c >= p else "person" if p >= SURE else "news"
            out[k].append(r)
    return out


def _json(t):
    try:
        t = str(t or "")
        d = json.loads(t[t.index("{"):t.rindex("}") + 1])
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def advise(title, kind, facts, write, good):
    """Steps of a model for each reader, still unchecked. -> [(number of the reader, step)]"""
    rd = READERS[kind]
    known = [r["text"] for k in ("what", "who", "data", "why", "claims", "next") for r in facts.get(k) or []][:24]
    if not write or not known:
        return []
    said = write("You advise readers of a report about a security incident. Below are the proven facts and the kinds of readers, each with what he CAN and what he CANNOT influence.\n"
                 "Write for each reader 2 to 4 steps for exactly this incident. Each step: one sentence, 8 to 28 words, starts with a verb, something this reader can do himself without the affected organisations. "
                 "Name the company, the date or the supplier from the facts where it helps. Nothing that only the affected organisations can do, nothing about changing keys or passwords unless the facts say they were stolen, nothing general like 'stay alert'. "
                 "No number that is not in the facts, no dash. Do not repeat the known steps.\nReply with ONLY this JSON: {\"steps\": {\"1\": [\"...\"], \"2\": [\"...\"]}}\n\nINCIDENT: %s\nFACTS\n%s\nREADERS\n%s" % (
                     title, "\n".join("- " + x for x in known), "\n".join("%d. %s. CAN: %s. CANNOT: %s. KNOWN STEPS: %s" % (n + 1, who, can, cannot, " ".join(now + week)) for n, (who, can, cannot, now, week) in enumerate(rd))))
    steps, out = _json(said).get("steps"), []
    for k, xs in (steps.items() if isinstance(steps, dict) else []):
        if str(k).isdigit() and 1 <= int(k) <= len(rd) and isinstance(xs, list):
            for x in xs[:4]:
                x = " ".join(str(x).replace("\u2014", ",").replace("\u2013", "-").split())
                if 6 <= len(x.split()) <= 34 and good(x, title + " " + " ".join(known)):
                    out.append((int(k) - 1, x.rstrip(".") + "."))
    return out


def critic(title, kind, facts, steps, yes, second):
    """Only steps the reader can really do. Jev first; when he is silent, a model that is not the author. Both silent: no step of a model is printed. -> (steps, who judged)"""
    if not steps:
        return [], "nobody"
    rd, known = READERS[kind], " ".join(r["text"] for k in ("what", "who", "data", "why") for r in facts.get(k) or [])[:3000]
    got = {}
    for a in range(0, len(steps), 6):
        q = {}
        for n, (r, x) in enumerate(steps[a:a + 6], a):
            q["a%d" % n] = "This reader (%s) can do the following himself, without the affected organisations doing anything: %s" % (rd[r][0], x)
            q["b%d" % n] = "The following makes sense for this reader (%s) in exactly this incident and contradicts nothing in the facts: %s" % (rd[r][0], x)
        got.update({k: v for k, v in ((yes({"incident": title, "facts": known}, q) or {}) if yes else {}).items() if k in q})
    if got:
        return [s for n, s in enumerate(steps) if got.get("a%d" % n, 0) >= SURE and got.get("b%d" % n, 0) >= SURE], "judge"
    if second:
        ok = _json(second("You are the critic. Below is a security incident and numbered steps, each for one kind of reader. Keep a step only when this reader can do it himself without the affected organisations, it fits exactly this incident, and no fact speaks against it. "
                          "Reply with ONLY this JSON: {\"keep\": [1, 2]}\n\nINCIDENT: %s\nFACTS: %s\nSTEPS\n%s" % (title, known, "\n".join("%d. (%s; cannot %s) %s" % (n + 1, rd[r][0], rd[r][2], x) for n, (r, x) in enumerate(steps))))).get("keep")
        if isinstance(ok, list):
            keep = {int(x) for x in ok if str(x).isdigit()}
            return [s for n, s in enumerate(steps, 1) if n in keep], "second model"
    return [], "nobody"


def tag(text):
    return next((t for rx, t in TAG if re.search(rx, text, re.I)), "")
