#!/usr/bin/env python3
"""
enrich_parallel.py — MAP-REDUCE enrichment with an enforced coverage contract.

THE DEFECT THIS FIXES (measured, not theorised)
-----------------------------------------------
One LLM call received the whole estate and returned prose for whichever findings it felt like.
Nothing enforced or measured completeness, so a model that rewrote finding C1 and stopped was
logged `status=ok` — and the remaining findings silently rendered canned TEMPLATES text, which is
visually indistinguishable in the deck. That is exactly the observed
"AI just added something to the first critical and then bubkes".

ARCHITECTURE (and why THIS shape of parallelism)
------------------------------------------------
The research is explicit that multi-agent LLM topologies are NOT uniformly better: one systematic
evaluation found ALL 28 multi-agent configurations degraded versus a single-agent baseline, from
-4.4% to -35.3%, with degradation concentrated in SEQUENTIAL or TIGHTLY COUPLED workflows because
of communication overhead and coordination error, at 4-220x the token cost
(arxiv.org/pdf/2603.12229). Gains appear where agents work on INDEPENDENT sub-problems and results
are aggregated (mdpi.com/2079-9292/14/24/4883, arxiv.org/pdf/2505.09787).

Findings are mutually independent — C1's prose does not depend on H2's. So this is a MAP-REDUCE
(embarrassingly parallel) topology, NOT a committee of debating agents:

        findings[]
            |  shard(SHARD_SIZE)            <- deterministic split, severity-interleaved
            v
    +-------+-------+-------+
    | map   | map   | map   |               <- N concurrent calls, each the FULL rich contract
    +-------+-------+-------+                  scoped to 2-3 findings (short prompt = fast, and
            |                                  no truncation, which is what killed whole-estate
            v                                  answers at max_tokens)
        reduce(merge by id)
            |
            v
    COVERAGE CONTRACT: every id must come back REWRITTEN.
    Missing ids -> one targeted retry round for only those ids.
    Still missing -> enrich_coverage < 1.0 is EMITTED and the caller decides.

Wall-clock is set by the SLOWEST shard, not the sum — so a 6-finding estate that took ~40s serially
completes in roughly one shard's time.

    python enrich_parallel.py findings.json -o findings.enriched.json
    python enrich_parallel.py findings.json --lang de --shard-size 3 --workers 4
"""
import argparse, json, os, sys, time
from concurrent.futures import ThreadPoolExecutor, as_completed

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

SHARD_SIZE = int(os.environ.get("ENRICH_SHARD_SIZE", "3"))
WORKERS = int(os.environ.get("ENRICH_WORKERS", "8"))
MIN_COVERAGE = float(os.environ.get("ENRICH_MIN_COVERAGE", "0.8"))
# The fewest findings worth giving a vendor its own call. The contract prompt is ~16,700 characters
# and dominates a small shard, so splitting two findings into two calls doubles the input tokens to
# ask the same question twice. Below this, filling shards greedily is the cheaper arrangement.
MIN_SPREAD = int(os.environ.get("ENRICH_MIN_SPREAD", "2"))


def _log(m):
    print(m, file=sys.stderr, flush=True)


# ---- THE ENRICHMENT PHASE IS BOUNDED, END TO END ------------------------------------------------
# ENRICH_BUDGET_S bounds the serial chain and the 430s kill bounds the enrich.py subprocess, but the
# map-reduce top-up runs AFTER both, in-process, with nothing above it: 6 shards at 150s on 4
# workers is two waves, and the targeted retry then runs SERIALLY at 150s per batch. On AS37468
# (Angola Cables, 2026-10-07) that put the run past 19 minutes with recon done at 118s. Every call
# below now takes min(its own cap, time left before the phase deadline), and a call that would get
# less than SHARD_FLOOR_S is not issued at all: its findings keep their template text and the report
# says so. ONE home: WALL_S_DEFAULT and phase_deadline().
WALL_S_DEFAULT = 540          # whole enrichment phase (chain + top-up), from the start of enrich.py
SHARD_FLOOR_S = 45            # a shard call shorter than this cannot finish the rich contract


def wall_s():
    try:
        return max(60, int(os.environ.get("ENRICH_WALL_S", WALL_S_DEFAULT)))
    except ValueError:
        return WALL_S_DEFAULT


def phase_deadline(t0):
    """Absolute epoch by which the whole enrichment phase must be finished."""
    return float(t0) + wall_s()


def _slice(per, deadline, floor=SHARD_FLOOR_S):
    """Timeout for a call starting NOW: its own cap, never past the deadline. None = do not call."""
    if deadline is None:
        return per
    left = deadline - time.time()
    if left < floor:
        return None
    return int(min(per, left))


def _cost(E, model, n):
    """Seconds this model needs to write n findings."""
    tokens = E.tokens_for(model, n) if hasattr(E, "tokens_for") else 1500 * n
    return tokens / max(1.0, E.tok_s(model) if hasattr(E, "tok_s") else 15.0)


def _floor(E, model, n):
    """The least time worth starting a call with: what this model needs for n findings, at least 12 s, at most the old 45."""
    return max(12, min(SHARD_FLOOR_S, 1.3 * _cost(E, model, n))) if hasattr(E, "tokens_for") else SHARD_FLOOR_S


def shard(findings, size=SHARD_SIZE):
    """Split findings into batches, INTERLEAVED by severity.

    Round-robin rather than contiguous slicing, so no single shard gets all the CRITICALs. If one
    shard fails we lose a spread of findings rather than the entire critical section, and every
    shard's prompt contains a comparable mix (which keeps the per-call latency even).
    """
    order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
    ranked = sorted(findings, key=lambda f: (order.get(str(f.get("sev", "")).upper(), 9),
                                             str(f.get("id", ""))))
    n = max(1, (len(ranked) + size - 1) // size)
    buckets = [[] for _ in range(n)]
    for i, f in enumerate(ranked):
        buckets[i % n].append(f)
    return [b for b in buckets if b]


def shard_prompt(E, fj, batch, lang="en"):
    """(prompt, blind_ids) for ONE shard - the ONE HOME for what a shard is asked.

    Used by _call_shard AND by model_watch.probe(), so a model is health-checked on exactly the
    contract production sends it (19 Dec 2026: the probe asked kimi for the WHOLE estate inside a
    60s ceiling it could never meet, while production gives it one finding per shard).
    """
    _lang = E.lang_block(lang)      # one registry; a per-file `if de` is how a language gets missed
    # THE SAME PAYLOAD AS THE SERIAL PATH, NEVER SLICED. It used to be json.dumps(the WHOLE file)
    # [:14000]; on AS37468 target.bgp alone passed 14,000 chars and the findings were cut off, so
    # the model wrote BGP prose onto a database finding. Fail CLOSED if a finding is not visible.
    _payload = E.slim_payload(fj, batch)
    _pj = json.dumps(_payload, ensure_ascii=False)
    _blind = [str(f.get("id")) for f in batch
              if ('"id": %s' % json.dumps(f.get("id"), ensure_ascii=False)) not in _pj
              or (f.get("title") and json.dumps(f.get("title"), ensure_ascii=False) not in _pj)]
    if _blind:
        return None, _blind
    prompt = E.PROMPT % (E._bible(), _lang, _pj)
    ids = [f.get("id") for f in batch]
    prompt += ("\n\nYou are enriching a SUBSET of the estate. You MUST return a rewritten object "
               "for EVERY one of these finding ids, with no omissions: %s\n"
               "Every rule in the bible above applies in full to each of them — 3 sentences of "
               "`why`, and 3-5 `rem` objects with COLT first." % ", ".join(str(i) for i in ids))
    return prompt, []


def shard_collect(E, batch, j):
    """({id: finding}, ungrounded_ids) - what a shard answer contributes. ONE HOME, as above."""
    got, ungrounded = {}, []
    by_id = {str(f.get("id")): f for f in batch}
    for x in ((j or {}).get("findings") or []):
        if not (isinstance(x, dict) and x.get("id")):
            continue
        fid = str(x["id"])
        if fid not in by_id:
            continue                 # a shard may only write the findings it was given
        ok_g, _hit = E.grounded(by_id[fid], x)
        if not ok_g:
            ungrounded.append(fid)   # stays MISSING -> retried on another vendor, else template
            continue
        got[fid] = x
    return got, ungrounded


def _call_shard(E, fj, batch, lang, idx, model=None, timeout=None, deadline=None):
    """One map task: full contract, but only this batch's findings. Returns (dict_by_id, meta).

    `model` is explicit because the shards used to inherit E.MODEL — the HEAD of the chain — with no
    failover of any kind. On lotto24.de the head was a model that could not answer at all, so all
    three top-up attempts hit exactly the same wall the serial chain had just hit.
    """
    ids = [f.get("id") for f in batch]
    t0 = time.time()
    # Sized when the call STARTS, not when it was queued: with 4 workers a 5th shard begins only
    # when one of the first four ends, and its cap must come out of what is left by then.
    if deadline is not None:
        timeout = _slice(timeout if timeout else int(os.environ.get("ENRICH_SHARD_TIMEOUT", "150")),
                         deadline, _floor(E, model, len(batch)))
        if timeout is None:
            return {}, {"shard": idx, "ids": ids, "returned": [], "model": model,
                        "error": "skipped: enrichment phase deadline", "skipped": True, "ms": 0}
    # BUILD THE PROMPT EXACTLY AS THE SERIAL PATH DOES.
    #
    # E.PROMPT is a %-FORMAT TEMPLATE with three placeholders: (bible, language block, findings).
    # This function used to CONCATENATE instead of formatting, which did two invisible things:
    #   * left three literal "%s" in the text the model was asked to follow, and
    #   * dropped the DELTAS BIBLE entirely — 10,435 characters that define the whole contract
    #     (3 full sentences of `why`; 3-5 remediation OBJECTS each answering WHY COLT / WHAT YOU
    #     GET / HOW). The shard prompt was 2,462 chars against the serial path's 12,844.
    # So the shards asked for a vague rewrite with no contract, the model obliged with one short
    # sentence and a single remediation row, and the deck rendered exactly that: lotto24.de finding
    # H1 came back with a 38-char `what`, a 259-char `why` and ONE `rem` where the slide has room
    # for five. Coverage said 100% because every id came back. Presence is not depth.
    prompt, _blind = shard_prompt(E, fj, batch, lang)
    if _blind:
        return {}, {"shard": idx, "ids": ids, "returned": [], "model": model, "ms": 0,
                    "error": "refused: findings not in the payload: %s" % ", ".join(_blind)}
    try:
        # E._call returns (text, usage). Passing the TUPLE to _json() raised
        #     'tuple' object has no attribute 'find'
        # inside every shard, so the map-reduce top-up has NEVER once succeeded — it reported
        # "0/3 ids ... ERROR" and the deck fell back to template text. It looked like a model
        # problem in the logs; it was a two-value return being caught in one name.
        raw, _usage = E._call(prompt, model=model, timeout=timeout)
        j = E._json(raw)
        _out = int((_usage or {}).get("completion_tokens") or 0)
        if not isinstance(j, dict):
            j = {}
        got, ungrounded = shard_collect(E, batch, j)
        if ungrounded:
            _log("[enrich-mr]   shard %d (%s): REJECTED prose for %s - it names nothing of the "
                 "finding it was written for" % (idx, model, ", ".join(ungrounded)))
        _ms = int((time.time() - t0) * 1000)
        return got, {"shard": idx, "ids": ids, "returned": sorted(got),
                     # MEASURE THROUGHPUT. Every timeout diagnosis so far has turned on "how many
                     # tokens per second does this account actually deliver", and we have been
                     # estimating it. Record it per shard so the next answer is read, not guessed.
                     "tokens_out": _out, "tok_s": round(_out / max(0.001, _ms / 1000.0), 1),
                     "model": model or getattr(E, "MODEL", "?"),
                     "ms": _ms, "exec": j.get("exec_summary") or "",
                     "extra": {k: v for k, v in j.items()
                               if k in ("geopol_context", "strengths", "posture")}}
    except Exception as e:
        # NAME THE MODEL ON THE FAILURE PATH TOO (class 26). This branch omitted it, so the
        # per-shard log line rendered `(?)` for exactly the shards worth investigating, and
        # "which vendor is having a bad minute" — the question round-robin exists to answer —
        # could not be read off the run at all.
        return {}, {"shard": idx, "ids": ids, "returned": [], "error": str(e)[:120],
                    "model": model or getattr(E, "MODEL", "?"),
                    "ms": int((time.time() - t0) * 1000)}


def run(fj, lang="en", shard_size=SHARD_SIZE, workers=WORKERS, deadline=None):
    """Map-reduce enrich. Returns (merged_findings_by_id, report)."""
    import enrich as E
    findings = [f for f in (fj.get("findings") or []) if isinstance(f, dict) and f.get("id")]
    if not findings:
        return {}, {"coverage": 1.0, "total": 0, "rewritten": 0, "shards": []}

    # A shard is SMALL, so it needs far less wall-clock than the monolithic call — give it a cap that
    # is actually achievable rather than inheriting the chain's.
    _per = int(os.environ.get("ENRICH_SHARD_TIMEOUT", "150"))
    _chain = list(getattr(E, "MODELS", None) or [getattr(E, "MODEL", None)])
    _fit = getattr(E, "findings_that_fit", None)

    # SIZE EACH SHARD TO ITS MODEL. A flat 3 findings is ~1,800 output tokens: 90s on deepseek,
    # ~360s on llama at the 5 tok/s measured on AS37468, against a 150s cap. Round-robin the vendors
    # as before (one vendor's bad minute must not take all the work), but each takes only what it
    # can finish. Never fewer than one finding: a model that cannot fit one is still the only way
    # that finding gets prose, and the deadline bounds it.
    def _plan(items, offset=0, avoid=()):
        """Split the findings into shards and name the model for each.

        USE EVERY VENDOR WE HAVE, when there is enough work to go round. This used to fill each
        shard to its model's capacity and stop as soon as the findings ran out, so the number of
        shards was set by capacity alone: 9 findings at a cap of 3 produced exactly 3 shards, took
        chain indices 0, 1, 2 — and kimi-k2.6, the fourth vendor, drew nothing. The operator saw
        it in the verint log and asked why twice.

        That is worse than idle. The chain is four vendors so that no outage can take all of the
        work, and a slot that only runs when a run is big enough is a slot nobody has watched
        succeed — which is the definition of a feature that is off (class 53). We would be
        discovering kimi was broken during the outage it exists for.

        So: aim for one shard per chain model, with the findings spread as evenly as the counts
        allow (9 over 4 -> 3,2,2,2), then cap each by what that model can actually finish inside
        its slice. A model that cannot fit its group still gets split further, exactly as before,
        so nothing changes for a large estate where capacity, not vendor count, is the binding
        constraint. Severity order is preserved, so the first (largest) group is still the most
        serious findings and still goes to the head of the chain.
        """
        # 30 Dec 2026: BY SPEED, NOT BY TURNS. Every vendor still gets work, so that each one is seen working, but one finding, and
        # from the end of the list. All the rest goes to whoever would be finished first. With turns, a model that writes 300
        # tokens in a second waited for three that write 60, and the last third of a bank's findings was never sent.
        q = list(items)
        if not q:
            return []
        if not _chain or not _fit:
            return [(q[k:k + shard_size], _chain[(offset + k // shard_size) % len(_chain)] if _chain else None) for k in range(0, len(q), shard_size)]
        cap = {m: min(shard_size, _fit(m, _per)) for m in _chain}
        secs = lambda m, n: _cost(E, m, n)      # noqa: E731
        fast = sorted(_chain, key=lambda m: (secs(m, 1), _chain.index(m)))
        fast = [m for m in fast if m not in avoid] or fast      # a second try never goes to a vendor that just failed
        out, tail = [], []
        if not offset and len(q) >= MIN_SPREAD * len(fast):
            for m in fast[1:]:
                if cap[m] >= 1:
                    tail.append(([q.pop()], m))
        free = {m: 0.0 for m in fast if cap[m] >= 1} or {fast[0]: 0.0}
        lanes = max(1, (workers - len(tail)) if not offset else workers // len(free))      # calls that can run beside each other
        while q:
            m = min(free, key=lambda x: (free[x] + secs(x, 1), fast.index(x)))
            n = max(1, min(len(q), cap[m]))
            out.append((q[:n], m))
            q = q[n:]
            free[m] += secs(m, n) / (lanes if offset or m == fast[0] else 1)
        out += tail
        return out

    ranked = [f for b in shard(findings, 1) for f in b]       # severity order, deterministic
    plan = _plan(ranked)
    batches = [b for b, _ in plan]
    _log("[enrich-mr] %d finding(s) -> %d shard(s) sized per model (<=%d), %d worker(s)"
         % (len(findings), len(batches), shard_size, workers))

    # SPREAD THE SHARDS ACROSS VENDORS. Every shard used to be sent to _chain[0], so the four of them
    # shared ONE failure domain: on bottomline.com the head model was already stalling (it had just
    # burned its full 175s cap in the serial chain returning nothing), and all four shards then timed
    # out together at 150s — 150 seconds of wall clock, four calls, zero findings, and only then did
    # the targeted retry start. CLAUDE.md has said since the first 429 that a backup must be a
    # DIFFERENT VENDOR because an outage is provider-wide; that rule was written for the serial chain
    # and never carried across to the shards, which is where most large estates are actually enriched.
    # Round-robin bounds a single vendor's bad minute to 1/N of the work instead of all of it, and the
    # targeted retry below still re-asks anything a weaker model missed.
    _for = lambda i: plan[i][1]
    _log("[enrich-mr] shard models: %s" % ", ".join("%s x%d" % (m, len(b)) for b, m in plan))

    merged, metas = {}, []
    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(batches)))) as pool:
        futs = {pool.submit(_call_shard, E, fj, b, lang, i, _for(i), _per, deadline): i
                for i, b in enumerate(batches)}
        for fut in as_completed(futs):
            got, meta = fut.result()
            merged.update(got)
            metas.append(meta)
            _log("[enrich-mr]   shard %d: %d/%d ids in %dms  %s tok out @ %s tok/s (%s)%s"
                 % (meta["shard"], len(meta["returned"]), len(meta["ids"]), meta["ms"],
                    meta.get("tokens_out", "?"), meta.get("tok_s", "?"), meta.get("model", "?"),
                    "  ERROR: " + meta["error"] if meta.get("error") else ""))

    # ---- COVERAGE CONTRACT: retry ONLY the ids nobody returned --------------------------------
    want = {str(f["id"]) for f in findings}
    missing = sorted(want - set(merged))
    _retry_cut = False
    if missing:
        _log("[enrich-mr] %d finding(s) not rewritten -> targeted retry: %s"
             % (len(missing), ", ".join(missing)))
        retry = [f for f in findings if str(f["id"]) in set(missing)]
        # FAIL OVER TO A DIFFERENT MODEL on the retry. Re-asking the model that just failed to answer
        # is not a retry, it is the same call again — which is precisely what produced three
        # identical failures on lotto24.de. A different vendor does not share the failure domain.
        # Side by side, like the first round: one after another they ran into the deadline.
        _again = _plan(retry, 1, {m["model"] for m in metas if m.get("error") and not m.get("skipped")})
        with ThreadPoolExecutor(max_workers=max(1, min(workers, len(_again)))) as pool:
            for got, meta in pool.map(lambda x: _call_shard(E, fj, x[1][0], lang, 900 + x[0], x[1][1], _per, deadline), enumerate(_again)):
                merged.update(got)
                metas.append(meta)
                _retry_cut = _retry_cut or bool(meta.get("skipped"))
                _log("[enrich-mr]   second try with %s: %d/%d%s"
                     % (meta.get("model"), len(meta["returned"]), len(meta["ids"]), "  (%s)" % meta["error"] if meta.get("error") else ""))

    # COVERAGE MUST MEASURE DEPTH, NOT PRESENCE. run_assessment already learned this the hard way
    # and applies a `_depth()` floor to the serial call — but this function reported its own
    # coverage as "did an id come back", so a shard that returned one thin sentence per finding
    # scored 100% and the caller stopped worrying. Same rule, same floor, both sides.
    _min = int(os.environ.get("ENRICH_MIN_CHARS", "420"))

    def _depth(x):
        n = len(str(x.get("what") or "")) + len(str(x.get("why") or ""))
        for r in (x.get("rem") or []):
            n += (len(str(r.get("body") or "")) + len(str(r.get("title") or ""))
                  if isinstance(r, dict) else len(str(r)))
        return n

    _thin = sorted(i for i in (set(merged) & want) if _depth(merged[i]) < _min)
    if _thin:
        _log("[enrich-mr] %d id(s) came back THIN (<%d chars) and do not count as covered: %s"
             % (len(_thin), _min, ", ".join(_thin)))
    rewritten = len((set(merged) & want) - set(_thin))
    cov = rewritten / float(len(want)) if want else 1.0
    # REPORT THE RATE WE MEASURED, so the throughput table cannot silently go stale again.
    _rates = {}
    for m in metas:
        if m.get("model") and isinstance(m.get("tok_s"), (int, float)) and m.get("tokens_out", 0) >= 50:
            _rates.setdefault(m["model"], []).append(float(m["tok_s"]))
    for _m, _v in sorted(_rates.items()):
        _med = sorted(_v)[len(_v) // 2]
        _tab = E.tok_s(_m) if hasattr(E, "tok_s") else None
        _log("[enrich-mr] measured %s: %.1f tok/s over %d call(s) (table %s)%s"
             % (_m, _med, len(_v), _tab,
                "  !! table is >2x off - update enrich.MODEL_TOK_S" if _tab and
                (_med < _tab / 2.0 or _med > _tab * 2.0) else ""))
    report_rates = {k: sorted(v)[len(v) // 2] for k, v in _rates.items()}
    # WHO ACTUALLY WROTE THE PROSE. ONE HOME, derived from the shards that RETURNED ids rather
    # than from the plan: a shard that was planned for a model and then failed did not author
    # anything, and the FP auditor must be independent of every model that DID.
    #
    # This was invisible until the sharded path became the normal one. `target.qwen.model` names
    # the single model that won the SERIAL chain, and on a target where the whole-estate call is
    # skipped as infeasible there is no such model — it stays null, and "never self-audit" then
    # has nothing to compare against. On verint (11 Nov 2026, 9 findings, 3 shards) the auditor
    # was openai-gpt-oss-120b, which had authored three of the nine itself.
    authors = sorted({m["model"] for m in metas
                      if m.get("model") and (m.get("returned") or [])})
    for m in metas:                       # who wrote WHICH finding: the audit then finds a reader for each
        for i in m.get("returned") or []:
            if isinstance(merged.get(str(i)), dict):
                merged[str(i)]["_author"] = m.get("model")
    report = {"coverage": round(cov, 3), "total": len(want), "rewritten": rewritten,
              "missing": sorted(want - set(merged)), "shards": metas, "authors": authors,
              "exec_summary": next((m["exec"] for m in metas if m.get("exec")), ""),
              "deadline_hit": _retry_cut or any(m.get("skipped") for m in metas),
              "measured_tok_s": report_rates,
              "wall_ms": max([m["ms"] for m in metas] or [0]),
              "serial_ms_equiv": sum(m["ms"] for m in metas)}
    _log("[enrich-mr] COVERAGE %d/%d = %.0f%%  (wall %dms vs %dms serial-equivalent)"
         % (rewritten, len(want), cov * 100, report["wall_ms"], report["serial_ms_equiv"]))
    if cov < MIN_COVERAGE:
        _log("[enrich-mr] !! coverage %.0f%% is BELOW the %.0f%% floor — the deck would render "
             "template text for %d finding(s). Caller should treat this as a quality failure."
             % (cov * 100, MIN_COVERAGE * 100, len(report["missing"])))
    return merged, report


def apply(fj, merged):
    """Merge rewritten prose back onto the findings, preserving engine-owned facts.

    HARD RULE (CLAUDE.md): the LLM rewrites PROSE only. Severity, evidence and CVE ids are engine
    facts and are never taken from the model.
    """
    import enrich as E                 # module-local, like _call_shard: enrich imports lazily here
    KEEP_ENGINE = ("id", "sev", "evidence", "cves", "kind", "hosts")
    out = []
    for f in (fj.get("findings") or []):
        if not isinstance(f, dict):
            continue
        x = merged.get(str(f.get("id")))
        if not x:
            f["_enriched"] = False
            out.append(f)
            continue
        nf = dict(f)
        for k, v in x.items():
            if k in KEEP_ENGINE:
                continue
            nf[k] = v
        # THE SAME NORMALISATION THE SERIAL CHAIN APPLIES. Without this the shards wrote the model's
        # fields on verbatim — unvalidated tags, five remediation rows squeezed into a box that fits
        # three, and text past what the slide can render (46 truncated boxes on bottomline.com, a
        # deck the shards built because the monolithic call had timed out).
        nf.update(E.normalise_prose(nf))
        nf["_enriched"] = True
        out.append(nf)
    fj["findings"] = out
    return fj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("findings")
    ap.add_argument("-o", "--out")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--shard-size", type=int, default=SHARD_SIZE)
    ap.add_argument("--workers", type=int, default=WORKERS)
    a = ap.parse_args()
    fj = json.load(open(a.findings, encoding="utf-8"))
    merged, rep = run(fj, a.lang, a.shard_size, a.workers)
    fj = apply(fj, merged)
    fj.setdefault("target", {})["enrich_coverage"] = rep["coverage"]
    txt = json.dumps(fj, ensure_ascii=False, indent=2)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt)
        print(json.dumps({k: v for k, v in rep.items() if k != "shards"}, indent=2))
    else:
        print(txt)
    return 0 if rep["coverage"] >= MIN_COVERAGE else 2


if __name__ == "__main__":
    sys.exit(main())
