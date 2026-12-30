"""jev.py - a small judge that answers yes/no questions with a probability.

# from jobhuntwow-app/backend/app/jev.py (system_one, yes, the breaker), made to stand alone here
The model is "System One" by TypeSafe on DigitalOcean. It writes no text and has never written a
line of a deck, so it is the one reviewer that can never review its own work.

The rules: its answer is a VOTE, the code decides. Between SURE and its opposite it abstains.
It has its own key, JEV_API_KEY, the one jobhw.org uses (ship.py copies it). Without it the judge is
off. The purse (llm_meter) is asked before and told after. It never raises.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

URL = os.environ.get("JEV_URL", "https://inference.do-ai.run/v1/systemone")
MODEL = os.environ.get("JEV_MODEL", "typesafe-jev-1.13.0")
IN_USD_PER_M = 0.042                 # DigitalOcean price list, 29 Dec 2026; the answer is free
SURE = 0.8                           # a yes, or below 1 - SURE a no; between them it abstains
TIMEOUT_S, PAUSE_S = 8, 3600
_pause = {"until": 0.0, "why": ""}


def key():
    return os.environ.get("JEV_API_KEY", "").strip()


def enabled():
    return bool(key()) and time.time() >= _pause["until"]


def _post(body):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST", headers={
        "Authorization": "Bearer " + key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def yes(state, questions, caller="jev", post=None):
    """{name: statement} -> {name: probability that it is true}. {} = off, tired, down or no money."""
    if not questions or (post is None and not enabled()):
        return {}
    t0, usage, status = time.time(), {}, "error"
    try:
        import llm_meter
        ok, why = llm_meter.allow(0.001)
        if not ok:
            print("[jev] not asked: %s" % why, file=sys.stderr)
            return {}
        try:
            d = (post or _post)({"state": state, "model": MODEL, "questions": {
                k: {"type": "noul", "instructions": v} for k, v in questions.items()}})
            usage, status = d.get("usage") or {}, "ok"
        finally:
            tin = int(usage.get("prompt_tokens") or usage.get("input_tokens") or len(json.dumps(state)) // 4)
            llm_meter.record(caller, MODEL, tin, 0, tin * IN_USD_PER_M / 1e6,
                             int((time.time() - t0) * 1000), status, os.environ.get("COLT_USER", ""))
        out = {}
        for k in questions:
            try:
                p = float(((d.get("answers") or {}).get(k) or {}).get("noul"))
            except (TypeError, ValueError):
                continue
            if 0.0 <= p <= 1.0:
                out[k] = p
        return out
    except urllib.error.HTTPError as e:
        if e.code in (401, 402, 403, 404):       # the same refusal will come again: stop asking for a while
            _pause.update(until=time.time() + PAUSE_S, why="HTTP %d" % e.code)
        print("[jev] refused: HTTP %d" % e.code, file=sys.stderr)
    except Exception as e:
        print("[jev] no answer: %s" % type(e).__name__, file=sys.stderr)
    return {}
