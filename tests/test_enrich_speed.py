"""30 Dec 2026: 21 findings of a bank, four models. The slow ones got as much as the fast one, one of them a limit it could not keep, and
seven findings were never sent. Replayed here with the measured speeds, a hundred times faster than life."""
import json
import os
import sys
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts"))
import enrich as E  # noqa: E402
import enrich_parallel as P  # noqa: E402

CHAIN = ["deepseek-v4.1-flash-1214", "openai-gpt-oss-120b", "mistral-3-14B", "kimi-k2.6"]
SPEED = {"deepseek": 280, "openai-gpt-oss": 66, "mistral": 64, "kimi": 60}           # tokens in a second, measured
NEED = {"deepseek": 1400, "openai-gpt-oss": 3750, "mistral": 1750, "kimi": 1500}      # tokens for one finding, measured
FAST = 100.0


def of(table, model):
    return next(v for k, v in table.items() if model.startswith(k))


@pytest.fixture()
def bank(monkeypatch):
    log, dead = [], set()
    lock = threading.Lock()

    def prompt(_E, fj, batch, lang="en"):
        return json.dumps([f["id"] for f in batch]), []

    def call(text, model=None, timeout=None, max_tokens=None):
        ids = json.loads(text)
        need = of(NEED, model) * len(ids)
        if model in dead:
            raise RuntimeError("HTTP 500")
        allowed = E.feasible_max_tokens(timeout, model=model)
        took = min(need, allowed) / of(SPEED, model)
        time.sleep(min(took, timeout) / FAST)
        with lock:
            log.append((model, len(ids), round(took)))
        if took > timeout:
            raise TimeoutError("timed out")
        if need > allowed:
            return '{"findings": [{"id": "cut', {"completion_tokens": allowed}
        return json.dumps({"findings": [{"id": i, "what": "w" * 300, "why": "y" * 300} for i in ids]}), {"completion_tokens": need}
    monkeypatch.setattr(P, "shard_prompt", prompt)
    monkeypatch.setattr(E, "_call", call)
    monkeypatch.setattr(E, "grounded", lambda f, x: (True, ""))
    monkeypatch.setattr(E, "MODELS", CHAIN)
    monkeypatch.setenv("ENRICH_SHARD_TIMEOUT", "70")
    monkeypatch.delenv("ENRICH_WORKERS", raising=False)
    return log, dead


def findings(n):
    return {"findings": [{"id": "F%02d" % i, "sev": "HIGH", "title": "t"} for i in range(n)]}


@pytest.mark.parametrize("n", [1, 5, 12, 21, 40])
def test_every_finding_is_written_and_nothing_is_cut(bank, n):
    log, _ = bank
    got, rep = P.run(findings(n), shard_size=3)
    assert len(got) == n and rep["coverage"] == 1.0 and not [m for m in rep["shards"] if m.get("error")], [m for m in rep["shards"] if m.get("error")]
    assert max(t for _m, _n, t in log) <= 65, "no call is longer than its limit"


def test_the_fast_one_does_the_most_and_everybody_is_seen_working(bank):
    log, _ = bank
    P.run(findings(21), shard_size=3)
    share = {m: sum(k for x, k, _t in log if x == m) for m in CHAIN}
    assert share[CHAIN[0]] >= 14 and share[CHAIN[2]] and share[CHAIN[3]], share
    assert share[CHAIN[1]] == 0, "it thinks first and can not finish one finding in 70 seconds: asked only when there is time"
    lanes = sorted(t for m, _n, t in log if m == CHAIN[0])
    assert sum(lanes) / 5.0 < 45, "with five lanes the fast one is done before the slow ones"


def test_with_time_all_four_work(bank, monkeypatch):
    monkeypatch.setenv("ENRICH_SHARD_TIMEOUT", "150")
    P.run(findings(21), shard_size=3)
    assert {m for m, _n, _t in bank[0]} == set(CHAIN)


def test_the_most_serious_findings_go_to_the_fast_one(bank):
    _, rep = P.run(findings(21), shard_size=3)
    first = [m for m in rep["shards"] if "F00" in m["ids"]][0]
    assert first["model"] == CHAIN[0]


def test_a_dead_vendor_costs_a_second_try_and_no_finding(bank):
    log, dead = bank
    for m in (CHAIN[0], CHAIN[2]):
        dead.clear()
        dead.add(m)
        got, rep = P.run(findings(12), shard_size=3)
        assert len(got) == 12 and rep["coverage"] == 1.0, (m, rep["missing"])


def test_the_limit_fits_one_finding_of_each_model():
    for m in CHAIN:
        n, t = E.findings_that_fit(m, 70), 70
        if not n:
            n, t = E.findings_that_fit(m, 150), 150
        assert n >= 1 and E.feasible_max_tokens(t, model=m) >= of(NEED, m) * min(n, 3), m
    assert E.findings_that_fit(CHAIN[0], 9999) * 1500 <= E.MAX_OUT
