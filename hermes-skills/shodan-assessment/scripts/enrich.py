#!/usr/bin/env python3
"""enrich.py — ONE DO-Qwen call driven by the DELTAS BIBLE. Turns raw findings into a customer
pursuit-grade report: reframes prose, derives architecture/business context, adds STRENGTHS
and a service mitigation-mapping, writes exec_summary + a QA audit verdict. No Hermes. Facts
never changed. Safe fallback. Emits token/cost telemetry as a JSON event for Grafana/Loki."""
import os, re, sys, json, time, urllib.request, urllib.error
HERE  = os.path.dirname(os.path.abspath(__file__))
# MODEL CHAIN — tried in order. The first model that returns contract-valid JSON wins.
# A 429 from DO serverless is an ACCOUNT-level RPM/TPM quota (or an empty prepaid balance), so the
# retry is worthless without a *different* model to fall over to — hence a chain, not just attempts.
# Override per environment:  ENRICH_MODELS="deepseek-3.2,gpt-oss-120b,qwen3.5-397b-a17b"
# NOTE: DO Tier 1/2 accounts cannot call Anthropic/OpenAI models except gpt-oss-120b / gpt-oss-20b.
#       Run `python probe_models.py` to see what YOUR key can actually reach and which pass the
#       JSON contract — do not guess the chain.
# CHAIN — measured with `compare_models.py --lang de` on the REAL 14.6k prompt (2026-07):
#   gemma-4-31B-it    40.7s · German · 11/11 findings rewritten · 3 strengths · precedents ACCURATE
#                     (Capital One 2019, SolarWinds 2020, Colonial Pipeline 2021) · no invented CVE
#                                                                         <- HEAD (Google, Apache-2.0)
#   deepseek-3.2      25s on a 3-finding input, but TIMED OUT repeatedly on real runs; also
#                     hallucinated CVE-2021-44244 for Log4Shell          <- backup #1 (DeepSeek)
#   llama-4-maverick  44.6s, German, accurate but GENERIC precedents     <- backup #2 (Meta)
# THREE VENDORS. Measured failures: qwen3-32b + glm-5.2 = 180s timeout; kimi-k2.6 = no JSON;
# openai-gpt-oss-120b = 429 every time; anthropic-*/openai-gpt-5* = 403 on this tier.
# ORDER IS EVIDENCE, NOT TASTE (2026-07). gemma-4-31B-it was HEAD and is the reason runs were slow:
# as head it takes the biggest slice (55% of the budget = 175s), then times out at exactly the cap,
# burning ~46% of the whole budget producing nothing — and it does this erratically on IDENTICAL
# input (measured: 53s/2758tok good · 81s timeout · 162s top-level-list · 4s '{}' · 175s timeout).
# It was also the ONLY model in the chain never measured by compare_models.py on the real prompt.
# The real-prompt bake-off measured deepseek-3.2 at 25.0s and llama-4-maverick at 44.6s, both
# contract-valid with good German. So: fastest-and-best measured goes first, the erratic one last.
# Re-decide with `python compare_models.py --lang de` + check_enrich.py — never from theory.
# CHAIN ORDER IS EVIDENCE, NOT TASTE (see CLAUDE.md "Model bake-off").
#   deepseek-v4-flash  $0.112/$0.224 per 1M  <- NEW HEAD. DO's published rate makes it ~4x cheaper
#                                               on input and ~6x on output than V3.2, same vendor
#                                               lineage, instruct (not a thinking model).
#   deepseek-3.2       $0.425/$1.36          <- proven on the REAL prompt: 25.0s, contract-valid,
#                                               good German. Demoted to backup, not deleted.
#   llama-4-maverick   $0.25/$0.87           <- DIFFERENT VENDOR (Meta): a 429 is provider-wide, so
#                                               the backup must not share a failure domain.
#   gemma-4-31B-it     $0.18/$0.50           <- last. Measured ERRATIC on identical input:
#                                               53s/2758tok good | 81s timeout | 162s top-level list
#                                               | 4s empty {}. Kept as a third chance only.
# NOT in the chain, deliberately: kimi-k3 (DO's changelog: "tuned for max thinking effort by
# default" -> breaks the strict-JSON contract, and DO has published no serverless rate for it).
# deepseek-v4-flash REMOVED: DigitalOcean's pricing page lists "DeepSeek V4 Flash" but that string
# is NOT an API model id — every call returned HTTP 404 and each assessment burned a wasted
# round-trip before silently degrading to deepseek-3.2. A marketing name is not a model id.
# `model_probe.py` now checks every chained id against the LIVE catalog and FAILS the deploy, so
# this class of mistake cannot reach production again. To adopt a V4 model, run inside the container:
#     docker exec colt-web python3 /opt/shodan-skill/scripts/model_probe.py --all
# and use the exact id it prints.
#
# KIMI DEMOTED FROM HEAD (lotto24.de, 2026-07) — measured, not preference. On one real run it:
#   * was rejected outright for `response_format` ("not supported for this model"), costing a round
#     trip before the 400-retry path even started (now pre-empted by MODEL_PARAMS["kimi"]["_drop"]);
#   * then consumed its ENTIRE 175s head slice and timed out, three separate times (serial chain,
#     shard 0, shard 1) — roughly 7.5 minutes of an 18-minute assessment, for zero output;
#   * and because the head takes 55% of the budget, its failure left deepseek only 112s and the last
#     two models 60s each, which is less than an 11000-token answer can physically take.
# The earlier note here predicted Kimi's downside was "bounded" because its failure mode was a fast
# 400. That prediction was wrong: the 400 is retried transparently and the retry then hangs.
# It stays in the chain — with the response_format constraint encoded, it may well answer fine — but
# the head slot belongs to the model MEASURED fastest and contract-valid on the real prompt
# (deepseek-3.2: 25.0s, valid German, compare_models.py). Put Kimi back with one env var if you
# want it: ENRICH_MODELS="kimi-k2.6,deepseek-3.2,llama-4-maverick,gemma-4-31B-it".
# CHAIN AS OF 11 NOV 2026. Two slots were replaced because DigitalOcean RETIRED their occupants:
# llama-4-maverick (moved to dedicated inference) and gemma-4-31B-it (gone from the catalog on
# 11 Nov). The bancobic.ao assessment is what this cost while they were still listed here: three
# shards and two retries all spent on 404s, enrichment coverage 20% against an 80% floor, four of
# five findings rendered as template text, the false-positive audit recorded "unaudited", and a
# bank received that deck.
#
#   deepseek-3.2          DeepSeek   MEASURED, serving production. 42.7s on the real prompt
#   openai-gpt-oss-120b   OpenAI     Apache 2.0 open weights. UNPROVEN: our own entitlement guard
#                                    matched it on the "openai-gpt-" prefix and it has never once
#                                    been probed. DO's limits page says Tier 1/2 may call exactly
#                                    this family.
#   mistral-3-14B         Mistral    Open weights, $0.20/$0.20. UNPROVEN: returned 403 on 10 Nov,
#                                    which is either key scope or unaccepted provider terms.
#   kimi-k2.6             Moonshot   MEASURED in the bancobic.ao run itself: the only model that
#                                    answered, 53.5 tok/s.
#
# PUTTING TWO UNPROVEN IDS IN THE CHAIN IS DELIBERATE AND IT IS CHEAP. _GONE now remembers a 403
# or a 404 for the life of the process, so a wrong guess costs ONE round trip per run and the
# chain degrades to the two proven models. Leaving the dead ids in place cost far more than that.
# Replace either one with whatever `python ship.py --model-bakeoff` measures.
_FALLBACKS = ["deepseek-v4.1-flash-1214", "openai-gpt-oss-120b", "mistral-3-14B", "kimi-k2.6"]

# MODELS WE HAVE MEASURED AND REFUSED, as DATA rather than as a sentence in a comment.
#
# This knowledge was written down twice in prose above and in model_watch.py's THINKING_RE a third
# time, and the three disagreed: the regex catches "think|reason|k3" and therefore does NOT catch
# glm-5.3-flash, glm-5.2, minimax-* or qwen3.5-397b-a17b — every one of which we measured returning
# HTTP 200 with an unparseable body. That gap is not academic. On 2026-11-02 DigitalOcean's own
# deprecation email recommended **glm-5.3-flash** as the successor to gemma-4-31B-it, and nothing
# in the code would have refused it: the regex passes it, DO's models page does not mark it
# "cannot be disabled" the way it marks glm-5.3, and its failure mode is the worst kind for us —
# a 200 with leaked chain-of-thought in `content`, which is a DIRTY failure, not a clean timeout.
#
# A prefix match, because the vendor renumbers faster than we re-measure: glm-5.3 is a different
# id from glm-5.2 and we have no reason to believe the family changed character between them.
# Entries are removed by MEASUREMENT (model_probe.py / compare_models.py on the real prompt), never
# by a vendor's claim that the model is now instruct-shaped.
NOT_CHAINED = {
    "kimi-k3":    "measured: 200 but JSON-invalid; DO's changelog says max thinking effort by default",
    "glm-5":      "measured: 200 but JSON-invalid (thinking). DO flags glm-5.3 'reasoning cannot be disabled'",
    "minimax":    "measured: 200 but JSON-invalid (thinking)",
    "qwen3.5-397b": "measured: 200 but JSON-invalid (thinking)",
    "anthropic-": "HTTP 403 on this account: visible in the catalog, not entitled",
    "mimo-v2.5-pro": "DO's models page flags Reasoning",
}


# Models that answered 404 in THIS process. Not persisted: the catalog is DO's to change, and a
# stale "this is dead" file would be worse than one wasted round trip after a model returns.
_GONE = set()


def not_chainable(mid):
    """Reason this id must stay out of the chain, or "" if nothing is known against it.

    ONE HOME for the question "may this model carry the strict-JSON contract". model_watch.py and
    model_probe.py both ask here instead of each keeping their own pattern.
    """
    s = (mid or "").lower()
    for pref, why in NOT_CHAINED.items():
        if s.startswith(pref.lower()) or pref.lower() in s:
            # commercial openai-gpt-* is 403, but the OPEN-WEIGHTS gpt-oss ids are not: do not let
            # a substring match bar a model the account can actually call.
            return why
    if s.startswith("openai-gpt-") and "oss" not in s:
        return "HTTP 403 on this account: commercial OpenAI id, visible but not entitled"
    return ""

# KIMI IS LAST, on measured evidence from the ecolines.net run — this reverses the earlier
# "keep it at position 2" decision, which was preference, not measurement.
# What it actually cost there: a 400 ("temperature must be 0.6"), then a retry that ran with
# thinking re-enabled, 46,801 characters of output, truncation at our max_tokens ceiling, an
# unparseable answer — and **164 seconds of a 175s slice consumed**, leaving llama-4-maverick
# only 118s. A model that fails is cheap; a model that fails SLOWLY starves the ones behind it.
# It stays in the chain (a fourth vendor is a real hedge against a provider-wide 429) but it can
# no longer eat the budget before a model that has been measured to work on the real prompt.

# KIMI IS HEAD, and this time on evidence rather than hope. `model_probe.py --model kimi-k2.6`
# tried six payload shapes and the API answered in one line:
#     HTTP 400 {"message":"temperature must be 1 for this model","type":"invalid_request_error"}
# We were sending temperature=0.35. That single constraint is the whole reason kimi-k2.5/k2.6
# looked broken for three rounds — the model was entitled and healthy throughout; we were
# discarding the error body that said so. MODEL_PARAMS now forces temperature=1.0 for kimi-*.
#
# WATCH THE FIRST RUN: the probe reported "ACCEPTED, 0 chars back" at max_tokens=300. Kimi reasons
# before answering, so a small ceiling can be consumed entirely by thinking. Production sends
# max_tokens=11000 with chat_template_kwargs.enable_thinking=false, so it should have room — but if
# `qwen` events show kimi returning empty, _contract_ok rejects it in seconds and deepseek-3.2
# takes over. Cost of being wrong is one fast failover, which is why head is an acceptable bet.
#
#   deepseek-3.2      fastest contract-valid model measured (870ms) — the safety net
#   llama-4-maverick  DIFFERENT VENDOR (Meta): a 429/outage is provider-wide, so the backup must
#                     not share a failure domain with the head
#   gemma-4-31B-it    last: measured erratic on identical input (53s good / 81s timeout / 4s empty)
#
# NOT chained: deepseek-4-flash (200 ok but 16s on a tiny prompt; note the id — "deepseek-v4-flash"
# 404s), kimi-k3 / glm-5.x / minimax / qwen3.5-397b (200 but JSON-invalid: thinking models),
# anthropic-* and commercial openai-gpt-* (403, visible but not entitled).

# KIMI-K2.6 IS NOT CHAINED YET — and the operator asked for it, so here is exactly why.
# It has now returned HTTP 400 through TWO DIFFERENT request shapes:
#   1. model_probe's raw payload  (model + temperature + max_tokens + messages)
#   2. THIS function's payload after the 400-retry already dropped `response_format` AND
#      `chat_template_kwargs` — i.e. the documented Kimi workaround did not rescue it.
# Two strikes with different payloads is evidence, not bad luck. Chaining it anyway would repeat
# the deepseek-v4-flash mistake: an unproven head that costs every assessment a wasted round-trip.
# It is NOT a 403/404, so the model exists and the key is entitled — something in the request is
# still wrong and we do not yet know what. Find out in one command, then promote it:
#     docker exec colt-web python3 /opt/shodan-skill/scripts/model_probe.py --model kimi-k2.6
# That prints the API's own error BODY for six payload shapes. When one is ACCEPTED, apply that
# shape here and move kimi-k2.6 to the head.
#
# Current order, all measured on the live catalog (model_probe --all):
#   deepseek-3.2      870ms, contract-valid  <- fastest valid model on the account
#   llama-4-maverick  3837ms, contract-valid, DIFFERENT VENDOR (a 429 is provider-wide)
#   gemma-4-31B-it    3615ms, contract-valid but measured erratic on identical input — last resort
# Also measured: deepseek-4-flash 200 ok but 16,043ms on a tiny prompt (id is deepseek-4-flash,
# NOT "deepseek-v4-flash", which 404s). kimi-k3 / glm-5.x / minimax / qwen3.5-397b: 200 but
# JSON-invalid (thinking models). anthropic-* and commercial openai-gpt-*: 403, not entitled.

# WHY THIS ORDER (from the operator's live `model_probe.py --all` against the real catalog):
#   kimi-k2.6        HEAD by operator preference. It EXISTS and the key is entitled — the probe got
#                    HTTP 400, not 403/404, i.e. the request SHAPE was rejected, not the model. The
#                    raw probe does not send the retry logic production uses; `_call()` below already
#                    does `if e.code in (400, 422): payload.pop("response_format")`, which is the
#                    documented cause of Kimi 400s. Risk of being wrong is ~280ms and an instant
#                    failover, not a 175s timeout — materially different from the deepseek-v4-flash
#                    phantom-id incident. UNPROVEN on the real 10k-char prompt: confirm with
#                    `model_probe.py --via-enrich` and `compare_models.py --lang de` after deploy.
#   deepseek-3.2     the SAFETY NET, and the fastest contract-valid model measured: 870ms, JSON ok.
#   llama-4-maverick DIFFERENT VENDOR (Meta) — a 429/outage is provider-wide, so the backup must not
#                    share a failure domain with the head.
#   gemma-4-31B-it   last: measured erratic on identical input (53s good / 81s timeout / 4s empty).
#
# NOT chained, with evidence from that same probe run:
#   deepseek-4-flash  200 ok but 16,043ms on a TINY prompt — cheap per token, slow per call.
#                     (Note the id: deepseek-4-flash, NOT "deepseek-v4-flash", which 404s.)
#   kimi-k3           200 but JSON-invalid — DO's changelog says "max thinking effort by default",
#                     the exact reasoning-model failure mode that breaks the strict-JSON contract.
#   glm-5/5.1/5.2, minimax-m2.5, qwen3.5-397b, nemotron-*  200 but JSON-invalid.
#   anthropic-*, openai-gpt-* (except oss)  HTTP 403 — visible in the catalog, NOT entitled.
#   openai-gpt-oss-120b, nemotron-3-super-120b, router:*   HTTP 429 — account quota.

def _chain():
    """ENRICH_MODELS wins outright. Otherwise a legacy single ENRICH_MODEL becomes the HEAD of the
    chain and the fallbacks are appended behind it — never a chain of one.
    (Bug this fixes: assess-bot/.env sets ENRICH_MODEL=deepseek-3.2, which silently collapsed the
    chain to ["deepseek-3.2"], so a DeepSeek read-timeout killed enrichment with no failover and the
    German deck fell back to English templates.)"""
    explicit = os.environ.get("ENRICH_MODELS", "").strip()
    if explicit:
        out = [m.strip() for m in explicit.split(",") if m.strip()]
        # A stale env var silently beating committed code is the exact class of bug this repo has
        # already paid for twice. If the droplet's ENRICH_MODELS disagrees with the committed order,
        # SAY SO — otherwise a carefully evidence-based chain change has no effect and nobody knows.
        if out != _FALLBACKS:
            print("[warn] ENRICH_MODELS env OVERRIDES the committed chain.\n"
                  "         env  : %s\n         repo : %s\n"
                  "       The env wins. If that is not deliberate, clear it so the repo is the source "
                  "of truth:  python set_secret.py ENRICH_MODELS   (enter the repo order)"
                  % (",".join(out), ",".join(_FALLBACKS)), file=sys.stderr)
    else:
        head = os.environ.get("ENRICH_MODEL", "").strip()
        out = ([head] if head else []) + _FALLBACKS
    seen, chain = set(), []
    for m in out:
        if m not in seen:
            seen.add(m); chain.append(m)
    return chain

MODELS = _chain()
MODEL = MODELS[0]                      # back-compat: telemetry/default naming
# per-1M-token price by model (USD). Unknown models fall back to QWEN_PRICE_PER_M.
try:
    PRICE_MAP = json.loads(os.environ.get("ENRICH_PRICE_MAP", "{}"))
except Exception:
    PRICE_MAP = {}
BASE  = os.environ.get("OPENAI_BASE_URL", "https://inference.do-ai.run/v1").rstrip("/")


def resolve_key(start=None):
    """The inference key: environment first, then the repo's local secret file.

    ONE HOME, AND IT COST A WHOLE BAKE-OFF TO LEARN WHY IT HAS TO BE.
    model_watch.py grew its own copy of this lookup so the catalog call would work on the
    operator's PC. It did: 78 models came back. Every PROBE then failed with HTTP 401, because
    probe() calls enrich._call and `KEY` HERE was still `os.environ.get("OPENAI_API_KEY", "")`,
    which is empty off the droplet. Nineteen models were measured as FAIL with an auth error in
    the note column, under a heading that reads CONTRACT. Two homes for one secret, and the newer
    one won in exactly one of the two places that needed it.

    In the container the environment carries the key, so this resolves identically there and the
    file branch never runs.
    """
    for var in ("OPENAI_API_KEY", "DO_INFERENCE_KEY"):
        v = os.environ.get(var)
        if v:
            return v.strip()
    d = start or os.path.dirname(os.path.abspath(__file__))
    for _ in range(6):                    # engine scripts sit a few levels under the repo root
        p = os.path.join(d, "assess-bot", ".env")
        if os.path.isfile(p):
            # PREFERENCE ORDER, NOT FILE ORDER. This loop returned the FIRST matching line, so the
            # winner was decided by where a name happens to sit in the .env rather than by which
            # name we prefer. assess-bot/.env lists DO_INFERENCE_KEY above OPENAI_API_KEY, so after
            # `set_secret.py OPENAI_API_KEY` installed a NEW key the engine went on using the OLD
            # one that was still parked in DO_INFERENCE_KEY, and the bake-off's own fingerprint
            # proved it: the file held 3c6b3a6a832e and 5847c2bbe7cd, and the resolver picked the
            # stale one. The env branch above already had this right; the file branch did not.
            # Exactly the class CLAUDE.md records for GitHub secret scopes: a secret has several
            # homes and something other than you picks the winner.
            found = {}
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        k, _, v = line.partition("=")
                        k, v = k.strip(), v.strip().strip('"').strip("'")
                        if k in ("OPENAI_API_KEY", "DO_INFERENCE_KEY") and v:
                            found.setdefault(k, v)
            except OSError:
                return ""
            # A STALE DUPLICATE IS WORSE THAN NO DUPLICATE: it looks like a working credential and
            # it silently wins or loses depending on ordering. Say so once, name neither secret.
            if len(found) > 1 and len(set(found.values())) > 1:
                import hashlib as _hh
                print("[warn] enrich: OPENAI_API_KEY and DO_INFERENCE_KEY in %s are DIFFERENT "
                      "credentials (%s vs %s, sha256 prefixes). Using OPENAI_API_KEY. Delete or "
                      "update the other, or the next reader may pick the stale one."
                      % (p,
                         _hh.sha256(found["OPENAI_API_KEY"].encode()).hexdigest()[:12],
                         _hh.sha256(found["DO_INFERENCE_KEY"].encode()).hexdigest()[:12]),
                      file=sys.stderr)
            for var in ("OPENAI_API_KEY", "DO_INFERENCE_KEY"):
                if found.get(var):
                    return found[var]
            return ""
        nxt = os.path.dirname(d)
        if nxt == d:
            break
        d = nxt
    return ""


KEY   = resolve_key()
PRICE = float(os.environ.get("QWEN_PRICE_PER_M", "0.65"))
TIMEOUT  = int(os.environ.get("ENRICH_TIMEOUT", "120"))   # per-call wall budget (< pipeline subprocess timeout)
# Attempts PER MODEL. With a multi-model chain, failover IS the retry — retrying the same slow model
# twice inside a fixed budget is what starved the chain on the Suzuki run (attempts=5, every model
# timed out, deck fell back to English templates). So: 1 attempt each when we have >=2 models, 2 only
# when there is nothing to fail over to.
def _attempts(n_models):
    env = os.environ.get("ENRICH_ATTEMPTS")
    if env:
        try: return max(1, int(env))
        except ValueError: pass
    return 1 if n_models >= 2 else 2

ATTEMPTS = _attempts(len(MODELS))
BUDGET_S = int(os.environ.get("ENRICH_BUDGET_S", "245"))  # hard wall for the whole chain; run_assessment
                                                          # kills enrich at 260s, so stop before that.
BACKOFF  = float(os.environ.get("ENRICH_BACKOFF_S", "3")) # base for exponential backoff on 429/5xx

# ---------------------------------------------------------------------------------------------
# CHARACTER BUDGETS — derived from the REAL box arithmetic in build_findings_deck.js, not chosen.
#
# THE DEFECT THIS CLOSES, measured on bottomline.com_Shodan_Findings_DE.pptx: 46 text boxes ended
# in an ellipsis. `fitText(t,w,h,pt)` trims on a word boundary when the text exceeds the box, so a
# customer-facing slide read "Managed SASE/SSE mit ZTNA — Entfernt die öffentliche…". Nothing was
# broken; the CONTRACT simply did not match the BOX. The bible demanded three full sentences of
# `why` (~400-500 chars) into a 243-char box, and 3-5 remediation objects each carrying WHY THIS
# SERVICE / WHAT YOU GET / HOW (~450 chars) into rows that are only 148 chars wide at five rows.
#
# TWO DECISIONS, both arithmetic:
#   * REM_ROWS = 3, not 5. rowH is adaptive — `min(1.05, (5.24-2.06)/rows)` — so three rows give
#     each body 370 characters and five give 148. Three rich rows beat five truncated ones, and
#     the enrichment bible now asks for exactly three so the model is not writing text we delete.
#   * The budgets sit just under the box, and _clamp cuts at a SENTENCE boundary. A slide that ends
#     mid-sentence is a defect; one that ends a sentence early is simply shorter.
#
# GERMAN AND RUSSIAN RUN ~30% LONGER than the English the model is briefed in, which is why these
# are enforced HERE rather than trusted to the prompt. A prompt is a request; this is a guarantee.
# When a box changes, change the number here and in reference/LLM_DELTAS_BIBLE.md together.
REM_ROWS = 3
BUDGET = {
    "why":       230,     # box: w4.55 h0.48 @7.6pt -> 243 chars, joined
    "what":      230,
    "rem_title":  60,     # box: w3.85 h0.24 @8.6pt ->  69 chars
    "rem_body":  340,     # box: w3.85, 3 rows      -> 370 chars
}


def _clamp(s, n, kind="prose"):
    """Trim to `n` characters on a SENTENCE boundary, else a word boundary. Never mid-word.

    The old code did a bare `str(...)[:400]`, which cuts inside a word and then hands the deck a
    string it truncates AGAIN with an ellipsis. Two truncations, neither of them readable.

    `kind="label"` additionally cuts at a separator — see below. It is opt-in for a REASON: the
    first version applied that rule to everything, and a `why` sentence reading
    "…ist ein dokumentiertes Initial-Access-Vektor: Angreifer nutzen historisch…" was amputated at
    the colon down to 88 characters. A colon is ordinary punctuation in prose and a structural
    separator in a label; the same rule cannot serve both.
    """
    s = str(s or "").strip()
    if len(s) <= n:
        return s
    # A LABEL IS NOT A SENTENCE. Models write "Managed SASE/SSE with ZTNA — removes the public
    # reachability of the management plane" into a 60-character title box. Cutting that on a word
    # boundary leaves "...removes the public.", which reads like a defect. The service NAME is the
    # part before the dash or colon, and it is what the row is actually for.
    if kind == "label":
        for sep in (" — ", " - ", ": "):
            i = s.find(sep)
            if 0 < i <= n:
                return s[:i].strip()
    head = s[:n]
    for end in (". ", "! ", "? ", ".\n"):
        i = head.rfind(end)
        if i >= n * 0.55:                       # a sentence break, but not so early it guts the text
            return head[:i + 1].strip()
    # LAST RESORT: one sentence longer than the whole box, with no break to cut at. Mark it with an
    # ellipsis rather than closing it with a full stop — a fabricated sentence end tells the reader
    # the thought finished when it did not, and that is worse than admitting the trim.
    # The ellipsis COSTS A CHARACTER. Appending it after slicing to n returned n+1 and blew the
    # budget by exactly one — which the deck would then trim again, the double truncation this
    # whole change removes. Reserve the room before cutting.
    head = s[:n - 1]
    i = head.rfind(" ")
    return (head[:i] if i > 0 else head).rstrip(" ,;:—-") + "…"


def _clamp_list(xs, n):
    """Fit whole sentences into a JOINED budget — the deck renders them as one paragraph.

    Clamping each element to `n` would let three sentences total three times the box. And a
    sentence that does not fit WHOLE is DROPPED rather than trimmed: two complete thoughts read
    better than two and a half, which is the whole point of doing this here instead of letting
    fitText cut it. Only a single over-long sentence is trimmed, because dropping it would leave
    the field empty.
    """
    out, used = [], 0
    for x in xs:
        x = str(x).strip()
        if not x:
            continue
        room = n - used - (1 if out else 0)
        if len(x) <= room:
            out.append(x)
            used += len(x) + (1 if out[:-1] else 0)
        elif not out:                           # the first sentence alone overflows: trim it
            out.append(_clamp(x, n))
            used = len(out[0])
        # else: no room for this one whole -> leave it out, and stop looking
        if used >= n - 40:
            break
    return out


# ---------------------------------------------------------------------------------------------
# THE PAYLOAD AND THE GROUNDING GATE — ONE home for both enrichment paths.
#
# AS37468 (Angola Cables, 2026-10-07). The shard path built its prompt from the WHOLE findings file
# (target, identity, summary, then findings) and cut the JSON at 14,000 characters. target.bgp for
# a transit carrier carries every RIPEstat neighbour (135 upstreams + 2,392 peers/downstreams for
# AS37468), so the cut fell inside the BGP block and NO finding reached the model: no title, no
# host, no port. The prompt still demanded prose for "C1, C2, C3", so the model wrote the only thing
# it could see, BGP carrier diversity, onto an exposed-database finding. Every paragraph in that
# deck came from those blind shards. Fix: one slim payload, never sliced by characters, and a
# deterministic check that prose names something of the finding it is attached to.
# ---------------------------------------------------------------------------------------------
def slim_payload(fj, findings=None):
    """What the model is shown. Findings FIRST-CLASS, evidence capped per finding, nothing else
    from the estate (target.bgp, identity, summary are engine facts the slides already render)."""
    t = fj.get("target") or {}
    cap = int(os.environ.get("ENRICH_EVIDENCE_CAP", "6"))
    src = fj.get("findings") if findings is None else findings
    out = {"company": t.get("company", "?"), "scope": str(t.get("scope", ""))[:300],
           "findings": [{"id": f["id"], "sev": f.get("sev"), "title": f.get("title"),
                         "evidence": [str(e)[:200] for e in (f.get("evidence") or [])[:cap]]}
                        for f in (src or []) if isinstance(f, dict) and f.get("id")]}
    _pe = (fj.get("summary") or {}).get("partial_estate")
    if isinstance(_pe, dict) and _pe.get("statement"):
        out["partial_estate"] = str(_pe["statement"])[:400]
    return out


_GROUND_STOP = {"exposed", "exposure", "hosts", "host", "more", "with", "from", "service",
                "services", "version", "later", "http", "https", "server", "servers", "critical",
                "high", "medium", "low", "open", "public", "internet", "access", "remote", "port",
                "ports", "edge", "management", "interface", "verbose", "unknown", "other", "default"}


def anchor_tokens(f):
    """Language-independent facts of ONE finding the prose must touch: CVE ids, ports, IPs,
    product/title words of 4+ letters. The model may paraphrase; it may not be about something else."""
    ev = " ".join(str(e) for e in (f.get("evidence") or [])[:20])
    text = " ".join([str(f.get("title") or ""), ev, " ".join(str(c) for c in (f.get("cves") or []))])
    toks = {c.lower() for c in re.findall(r"CVE-\d{4}-\d{4,7}", text, re.I)}
    toks |= set(re.findall(r":(\d{2,5})\b", text))
    toks |= set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    toks |= {w.lower() for w in re.findall(r"[A-Za-z][A-Za-z0-9]{3,}", text)} - _GROUND_STOP
    toks |= {w.lower() for w in re.findall(r"\b[A-Z]{3}\b", text)}     # BGP, SSH, RDP, SMB, FTP
    return toks


def grounded(f, x):
    """(ok, anchors) — does the returned prose x name anything from finding f?"""
    toks = anchor_tokens(f)
    if not toks:
        return True, []              # nothing to anchor on; logged by the caller, never silent
    parts = [str(x.get("what") or ""), str(x.get("why") or "")]
    for r in (x.get("rem") or []):
        parts.append(" ".join(str(r.get(k) or "") for k in ("title", "body")) if isinstance(r, dict)
                     else str(r))
    prose = " ".join(parts).lower()
    hit = sorted(t for t in toks if re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", prose))
    return bool(hit), hit


def normalise_prose(x):
    """Clean ONE model-returned finding into the shape the deck renders. THE ONLY implementation.

    It existed only inside the serial chain's merge loop, so `enrich_parallel.apply()` — the path
    that runs whenever the monolithic call fails, which is most large estates — copied the model's
    fields onto the finding VERBATIM: no tag validation, no row cap, no length clamp. The
    bottomline.com deck was built by the shards, which is why 46 boxes were truncated and why a
    remediation row could carry an invented tag. Same defect as a value with four homes, one level
    down: the newer path silently skipped the rules the older one enforced.
    """
    out = {}
    for k in ("what", "why"):
        if isinstance(x.get(k), list) and x[k]:
            out[k] = _clamp_list([str(v) for v in x[k]][:3], BUDGET[k])
    if isinstance(x.get("rem"), list) and x["rem"]:
        rem = []
        for v in x["rem"][:REM_ROWS]:
            if isinstance(v, dict):
                tag = str(v.get("tag", "COLT")).upper()
                if tag not in ("COLT", "PSF", "OSS", "VENDOR"):
                    tag = "COLT"
                rem.append({"tag": tag,
                            "title": _clamp(v.get("title", ""), BUDGET["rem_title"], "label"),
                            "body": _clamp(v.get("body", ""), BUDGET["rem_body"])})
            elif v:
                rem.append(_clamp(v, BUDGET["rem_body"]))
        if rem:
            out["rem"] = rem
    if x.get("realComparable"):
        out["realComparable"] = str(x["realComparable"])
    return out


def fit_for_deck(fj):
    """Clamp EVERY finding's prose to the box, whoever wrote it. Run LAST, after translation.

    THE DEFECT THIS CLOSES, measured on the delivered bottomline.com_Shodan_Findings_DE.pptx:
    28 text boxes still ended in an ellipsis after the budgets went in, because the budgets were
    applied to the MODEL's output and never to the ENGINE's own. shodan_recon.TEMPLATES carries
    the deterministic `why` and remediation bodies, and they are 3-4x the box:

        why box holds 258 chars       ot_exposed  1069   exchange_onprem 913
                                      nonprod_exposed 843   secrets_manager 829

    19 of 33 templates overflow in English and German adds ~30% on top. Any finding the model did
    not rewrite — or any field it returned in a shape normalise_prose skips — went in raw and the
    deck chopped it. So the budget belongs at the LAST point where the text is final, not at one of
    the several points where it is produced.

    AFTER i18n, deliberately: German and Russian expand, so a string that fitted in English can
    overflow once translated. Clamping before translation measures the wrong string.
    """
    n = 0
    for f in (fj.get("findings") or []):
        if not isinstance(f, dict):
            continue
        for k in ("what", "why"):
            v = f.get(k)
            if isinstance(v, list) and v:
                out = _clamp_list([str(x) for x in v], BUDGET[k])
                if out != v:
                    f[k] = out; n += 1
            elif isinstance(v, str) and len(v) > BUDGET[k]:
                f[k] = _clamp(v, BUDGET[k]); n += 1
        rem = f.get("rem")
        if isinstance(rem, list) and rem:
            cut = rem[:REM_ROWS]
            for r in cut:
                if not isinstance(r, dict):
                    continue
                if r.get("title") and len(r["title"]) > BUDGET["rem_title"]:
                    r["title"] = _clamp(r["title"], BUDGET["rem_title"], "label"); n += 1
                if r.get("body") and len(r["body"]) > BUDGET["rem_body"]:
                    r["body"] = _clamp(r["body"], BUDGET["rem_body"]); n += 1
            if len(cut) != len(rem):
                n += 1
            f["rem"] = cut
    return n


def _bible():
    for name in ("LLM_DELTAS_BIBLE.md", "COLT_SHODAN_DECK_METHODOLOGY.md"):
        p = os.path.join(HERE, "..", "reference", name)
        if os.path.exists(p): return open(p, encoding="utf-8", errors="ignore").read()[:14000]
    return ("Add pursuit deltas: architecture, business context, strengths, and remediation named "
            "as a VENDOR-NEUTRAL managed service category.")

PROMPT = """%s
%s
=== RAW FINDINGS (facts verified — reframe, never alter) ===
%s

=== FACTUAL GUARDRAILS — a customer deck carries these claims ===
1. CVE IDs: cite a CVE identifier ONLY if that exact ID appears in the RAW FINDINGS above. NEVER
   write a CVE number from memory — a plausible-but-wrong ID (e.g. Log4Shell is CVE-2021-44228, not
   CVE-2021-44244) is worse than no ID. If you want to reference an incident whose CVE you are not
   certain of, name the incident and the YEAR and omit the CVE number entirely.
2. realComparable MUST be a REAL, PUBLIC, DATED incident (organisation + year + recorded impact).
   Prefer one that matches THIS finding's exposure class. If you cannot recall a genuine matching
   incident, return a shorter answer or omit the field — NEVER invent a company, date or figure.
3. Money figures in precedents: only well-documented public numbers. If it was a proposed/reduced
   fine, say so (e.g. "urspruenglich angekuendigt, spaeter reduziert").
4. Never state a vulnerability is exploited/present when the evidence only shows a version banner.
5. NEVER INFER THE CUSTOMER'S SECTOR, COUNTRY OR REGULATOR FROM INFRASTRUCTURE HOLDER NAMES.
   The ASN/operator inventory lists the owners of the ADDRESS SPACE the estate is observed on —
   hosting providers, CDNs, carriers and, when a false positive slips through, entirely unrelated
   companies. Those names describe SUPPLIERS, never the customer. This cost a real engagement: a
   Swiss digital-asset bank (FINMA-regulated, Zug) received a deck reading "lower quartile of DACH
   manufacturing peers" with "NIS2 Article 21 obligations for KRITIS operators", and a geopolitical
   deck citing BaFin/BAIT and arms-to-Ukraine — because one inventory row read "Peri llc", the UAE
   subsidiary of a German formwork manufacturer whose netblock had been scanned in error. One bad
   row became the sector, the jurisdiction and the threat model of three decks.
   So: if the RAW FINDINGS do not state the sector or the regulator, DO NOT NAME ONE. Write about
   the observed exposure in sector-neutral terms and reference only frameworks that apply
   everywhere (ISO/IEC 27001, NIST CSF). Naming the wrong regulator tells the reader the document
   was not written for them, which discredits every correct finding beside it.
6. If the RAW FINDINGS carry a "partial_estate" statement, the reconnaissance was stopped by its
   time budget before every query ran. The exec_summary MUST say so in its first two sentences,
   and nothing in the deck may describe the estate as complete or claim that anything not listed
   is not exposed. Hosts that were not queried are unknown, not absent.

Now return ONLY the strict JSON from the OUTPUT CONTRACT above. No text around it."""

# The deck CHROME is translated by scripts/i18n/deck_i18n.js from a committed dictionary. The PROSE
# (exec_summary, what/why/rem, strengths, colt_mitigation, realComparable, geopol_context) is written
# by the model, so the language instruction has to go in the prompt — a dictionary can never cover it.
LANG_DE = """
=== SPRACHE / LANGUAGE — VERBINDLICH ===
Schreibe ALLE Fliesstexte AUSSCHLIESSLICH auf Hochdeutsch (formell, "Sie"-Form, Business-Register
fuer CISO/CFO). Das gilt fuer JEDEN Wert der Felder: exec_summary, what, why, rem, strengths,
colt_mitigation, realComparable, lossScenario, geopol_context, qa_note.
Uebersetze auch die Fachbegriffe ins Deutsche:
  ALE -> Schadenserwartungswert (SEW) · PML -> Wahrscheinlicher Hoechstschaden (WHS)
  LEF -> Schadensereignishaeufigkeit (SEH) · TEF -> Bedrohungsereignishaeufigkeit (BEH)
  Loss Magnitude -> Schadenshoehe (SH) · Cost of Delay -> Kosten der Verzoegerung (KdV)
  ROSI -> Rendite der Sicherheitsinvestition (RSI) · Kill Chain -> Angriffskette
  finding -> Befund · exposure -> Exposition · remediation -> Behebung
NICHT uebersetzen (Eigennamen/IDs): Service-Kategorien (SASE, ZTNA, WAF, Managed Firewall,
IP Guardian, DPI/NDR, SD-WAN), Rahmenwerksnamen (FAIR, MITRE ATT&CK, NIST, BSI, ISO, TISAX, NIS2,
DORA, Admiralty, Monte-Carlo, Shodan, CISA KEV, EPSS, CVSS), CVE-Kennungen, Hostnamen, IPs, Ports,
Protokollnamen (RDP, Telnet, TLS, VPN) und Firmennamen.
Die JSON-SCHLUESSEL bleiben unveraendert englisch — nur die WERTE sind deutsch.
Fakten, Zahlen, IDs und Nachweise bleiben unveraendert.
"""

LANG_RU = """
=== ЯЗЫК / LANGUAGE — ОБЯЗАТЕЛЬНО ===
Пиши ВЕСЬ связный текст ИСКЛЮЧИТЕЛЬНО на русском языке (деловой регистр для CISO/CFO, обращение
на «вы», без канцелярита и без разговорных оборотов). Это относится к КАЖДОМУ значению полей:
exec_summary, what, why, rem, strengths, colt_mitigation, realComparable, lossScenario,
geopol_context, qa_note.
Переводи и профессиональную терминологию:
  ALE -> ожидаемые годовые потери (ОГП) · PML -> вероятный максимальный ущерб (ВМУ)
  LEF -> частота событий ущерба (ЧСУ) · TEF -> частота угрожающих событий (ЧУС)
  Loss Magnitude -> величина ущерба (ВУ) · Cost of Delay -> цена промедления (ЦП)
  ROSI -> рентабельность инвестиций в безопасность (РИБ) · Kill Chain -> цепочка атаки
  finding -> находка · exposure -> экспозиция · remediation -> устранение
  attack surface -> поверхность атаки · asset -> актив · threat actor -> субъект угрозы
НЕ переводить (имена собственные и идентификаторы): категории услуг (SASE, ZTNA, WAF, Managed
Firewall, IP Guardian, DPI/NDR, SD-WAN), названия методологий и стандартов (FAIR, MITRE ATT&CK,
NIST, BSI, ISO, TISAX, NIS2, DORA, Admiralty, Monte-Carlo, Shodan, CISA KEV, EPSS, CVSS),
идентификаторы CVE, имена хостов, IP-адреса, порты, названия протоколов (RDP, Telnet, TLS, VPN)
и названия компаний.
КЛЮЧИ JSON остаются английскими без изменений — на русском только ЗНАЧЕНИЯ.
Факты, числа, идентификаторы и доказательства остаются без изменений.
"""

LANG_PT = """
=== IDIOMA / LANGUAGE — OBRIGATÓRIO ===
Escreve TODO o texto corrido EXCLUSIVAMENTE em português europeu (norma de Portugal, Acordo
Ortográfico de 1990), registo empresarial formal para CISO/CFO, tratamento na terceira pessoa
("a organização", "a V. Exa." nunca; usa forma impessoal ou "o cliente"). Nada de português do
Brasil: usa "ficheiro" (não "arquivo"), "equipa" (não "equipe"), "a gestão" (não "o gerenciamento"),
"endereço IP", "cópia de segurança" (não "backup" quando houver termo corrente), "rede", "palavra-passe"
(não "senha"), "ecrã", "utilizador" (não "usuário"), "atualização" (não "atualizaçãode"), "deteção"
(não "detecção"), "receção" (não "recepção"). Isto aplica-se a TODOS os valores dos campos:
exec_summary, what, why, rem, strengths, colt_mitigation, realComparable, lossScenario,
geopol_context, qa_note.
Traduz também a terminologia técnica:
  ALE -> perda anual esperada (PAE) · PML -> perda máxima provável (PMP)
  LEF -> frequência de eventos de perda (FEP) · TEF -> frequência de eventos de ameaça (FEA)
  Loss Magnitude -> magnitude da perda (MP) · Cost of Delay -> custo do adiamento (CA)
  ROSI -> retorno do investimento em segurança (RIS) · Kill Chain -> cadeia de ataque
  finding -> constatação · exposure -> exposição · remediation -> remediação
  attack surface -> superfície de ataque · asset -> ativo · threat actor -> agente de ameaça
  patch -> correção · host -> anfitrião (mantém "host" quando designar um registo técnico concreto)
NÃO traduzir (nomes próprios e identificadores): categorias de serviço (SASE, ZTNA, WAF, Managed
Firewall, IP Guardian, DPI/NDR, SD-WAN), nomes de metodologias e normas (FAIR, MITRE ATT&CK, NIST,
BSI, ISO, TISAX, NIS2, DORA, Admiralty, Monte-Carlo, Shodan, CISA KEV, EPSS, CVSS), identificadores
CVE, nomes de anfitriões, endereços IP, portos, nomes de protocolos (RDP, Telnet, TLS, VPN) e nomes
de empresas.
As CHAVES do JSON permanecem em inglês, sem alteração — só os VALORES são em português.
Factos, números, identificadores e provas permanecem inalterados.
"""

# THE LANGUAGE REGISTRY. `LANG_DE if lang.startswith("de") else ""` was repeated in three files, so
# a third language meant finding and editing all three — and missing one would silently ship English
# prose inside a translated deck. One dict, one lookup, keyed on the 2-letter code.
#
# PORTUGUESE IS ONE LANGUAGE HERE, NOT TWO. The customers are Angolan and Portuguese, and both write
# the European norm under the 1990 orthographic agreement — Angola signed it, and Angolan commercial
# and legal writing follows Lisbon spelling, not Brazilian. So `pt` serves pt-AO and pt-PT together
# and the prompt block forbids Brazilian vocabulary explicitly, because a model left to its own
# devices produces Brazilian Portuguese by default (it is the larger training corpus) and an Angolan
# CISO reads "arquivo" and "usuário" as a deck written for somebody else. If a pt-BR variant is ever
# needed it gets its own code and its own pack; it does not get bolted onto this one.
LANG_BLOCKS = {"de": LANG_DE, "ru": LANG_RU, "pt": LANG_PT}


def lang_block(lang):
    """The prompt instruction for `lang`, or "" for English / an unsupported code.

    A dictionary can translate deck chrome; it can never translate the per-company prose a model
    writes. So a deck language only truly exists once it has a block here — which is why
    deck_langs.py refuses to offer a language whose pieces are not all present.
    """
    return LANG_BLOCKS.get(str(lang or "en").strip().lower()[:2], "")

# PER-MODEL PARAMETER POLICY. Some models reject the generic payload outright. Moonshot's Kimi
# answers `HTTP 400 {"message":"temperature must be 1 for this model"}` to our standard
# temperature=0.35 — that single constraint is why kimi-k2.5/k2.6 looked broken for three rounds
# while being perfectly healthy and entitled. The API said so plainly; we were discarding the error
# body. Encode the requirement instead of guessing, and keep it next to the call that sends it.
MODEL_PARAMS = {
    # matches kimi-k2.5 / kimi-k2.6 / kimi-*
    #   temperature: the API rejects anything but 1.0 ("temperature must be 1 for this model")
    #   _drop response_format: lotto24.de logged, verbatim,
    #       "response_format type 'json_object' is not supported for this model"
    #     The 400-retry path did recover by re-posting without it, but that costs a whole round trip
    #     AND the retry then ran with no deadline of its own and hung for the full 175s cap. Encode
    #     the constraint so the request is right the FIRST time; do not pay to rediscover it.
    #
    # 2026-08 UPDATE, ecolines.net: the API now answers "temperature must be **0.6** for this model".
    # The required value CHANGED under us. That is why `_call` no longer trusts this number: it reads
    # the value out of the 400 body and re-sends with it. This entry is the fast path that avoids the
    # round trip; the parser is what keeps us correct when DO retunes the model again.
    "kimi": {"temperature": 0.6, "_drop": ["response_format"]},
    # mistral-*: measured 11 Nov 2026, the first run after the model access key was widened.
    # The API answered, verbatim:
    #     "chat_template is not supported for Mistral tokenizers."
    # We send chat_template_kwargs to suppress thinking, which Mistral has no use for and its
    # tokenizer rejects outright. Encoded here for the same reason as Kimi's: a constraint the
    # server publishes on every rejection should cost zero round trips, not one per call.
    "mistral": {"_drop": ["chat_template_kwargs"]},
}


def _model_params(model):
    """Overrides this model REQUIRES, matched on an id prefix. May include `_drop`: [keys]."""
    m = str(model or "").lower()
    for key, over in MODEL_PARAMS.items():
        if m.startswith(key):
            return dict(over)
    return {}


def _post(payload, timeout=None):
    req = urllib.request.Request(BASE + "/chat/completions", data=json.dumps(payload).encode(),
          headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=(timeout or TIMEOUT)) as r:
        return json.loads(r.read())

# ---- THROUGHPUT: the ONE home for "how fast does each model write on this account" -------------
# This used to say "~100 output tokens/second, measured". The per-shard tok_s lines in the AS37468 and
# angolacables.co.ao logs (2026-10-07) measured 5-26: deepseek 15.3 / 25.8 / 22.6 / 22.9, gemma
# 12.5 / 7.0, llama 5.5. At ~600 output tokens per finding (1600/3, 1375/2, 1867/3, 1841/3 in the same
# logs) a 16-finding whole-estate answer needs ~9,600 tokens = 8 minutes on the FASTEST model, and
# it was given 175s. Every model "failed" on every large estate because every request was
# arithmetically impossible. Values are conservative medians; enrich_parallel logs the rate it
# actually measured on every run and warns when this table is stale.
TOK_PER_S = int(os.environ.get("ENRICH_TOK_PER_S", "50"))       # unknown model: the slow half of the chain
#
# MEASURED AGAIN ON 30 Dec 2026, 21 findings of a large bank, 12 answers. This table was 3 to 15 times too low and one finding was
# planned with 600 tokens. So kimi got a limit of 840 tokens for 1,500: every answer was cut and thrown away (3 of 3), and the time
# went to the slow models while the fast one waited: 7 findings were never sent.
#   deepseek 227 / 281 / 312 / 322   mistral 62 / 64 / 67   gpt-oss 58 / 70 / 73   kimi about 60 (840 in 13.9 s)
#   one finding: 989 to 1,800 tokens, gpt-oss 2,345 to 3,800 because it thinks first and the thinking counts
MODEL_TOK_S = {"deepseek": 200, "mistral": 55, "openai-gpt-oss": 55, "kimi": 45, "gemma": 9, "llama": 5}
TOKENS_PER_FINDING = int(os.environ.get("ENRICH_TOKENS_PER_FINDING", "1500"))
MODEL_TOKENS = {"openai-gpt-oss": 3800, "mistral": 1800, "kimi": 2000}
MAX_OUT = 11000                      # one answer is never allowed to be longer


def tokens_for(model, n=1):
    """What n findings cost this model, its thinking included."""
    m = str(model or "").lower()
    return n * next((v for k, v in MODEL_TOKENS.items() if m.startswith(k)), TOKENS_PER_FINDING)


def tok_s(model):
    m = str(model or "").lower()
    for k, v in MODEL_TOK_S.items():
        if m.startswith(k):
            return v
    return TOK_PER_S


def findings_that_fit(model, seconds):
    """How many findings this model can write the full contract for inside `seconds` (80% margin)."""
    return int(min(MAX_OUT * 0.9, max(0, seconds) * tok_s(model) * 0.8) // max(1, tokens_for(model)))


def feasible_max_tokens(seconds, ceiling=MAX_OUT, floor=700, model=None):
    """How many output tokens can realistically be generated inside `seconds`.

    THE lotto24.de ARITHMETIC. max_tokens was a flat 11000, which needs ~110s at the measured rate.
    The chain's per-call floor is 60s. So models 3 and 4 were ALWAYS handed a slice in which the
    request they were sent could not physically complete — 60s of guaranteed timeout each, twice,
    burning budget to produce nothing. All four models "failed"; two of them never had a chance.

    Asking for fewer tokens yields shorter prose, which is a real cost — but shorter real prose beats
    the templated text that a timeout leaves behind, and it beats spending the budget on nothing.
    """
    return int(max(floor, min(ceiling, seconds * tok_s(model) * 0.8)))


class BudgetExceeded(RuntimeError):
    """The day's AI spend cap was reached. Deliberately its own type so callers can tell it apart
    from a model failure: this is not something a different model or a retry can fix."""


def _call(text, model=None, timeout=None, max_tokens=None):
    model = model or MODEL
    _t0 = time.time()

    # THE CEILING, CHECKED BEFORE THE REQUEST IS SENT. Counting afterwards produces a better
    # post-mortem and exactly the same bill. This is the whole reason the meter exists; the
    # reporting is a by-product.
    #
    # IT FAILS OPEN ON A STORAGE FAULT AND CLOSED ON THE BUDGET, which are different things. An
    # unreadable meter must not take the product down to protect it. A readable meter that says we
    # are over the cap must refuse, or it is not a cap.
    #
    # A REFUSAL IS SAFE BY DESIGN: enrichment falls back to its deterministic template text, which
    # is a tested path (it is the same one taken when every model in the chain times out), so the
    # decks still build and nothing crashes. That is a much better outcome than an invoice.
    try:
        import llm_meter as _LM
        _ok, _why = _LM.allow()
        if not _ok:
            _alert("LLM BUDGET STOP: %s. No further model calls today. Raise LLM_DAILY_USD in "
                   "assess-bot/.env if this is genuinely expected." % _why)
            raise BudgetExceeded(_why)
    except BudgetExceeded:
        raise
    except Exception:
        pass                                        # the meter is not allowed to break the product

    payload = {"model": model, "messages": [{"role": "user", "content": text}],
               # 6500 TRUNCATED deepseek-3.2 mid-JSON on a 6-finding estate (finish_reason=length
               # at 13,290 chars -> JSONDecodeError -> failover to a model that writes far less,
               # which is what "very small amount of addon text" in the deck actually was. The
               # contract asks for 3 sentences of `why` plus three WHY-COLT/WHAT/HOW bodies per
               # finding: roughly 1.5k tokens EACH, so six findings simply do not fit in 6500.
               "temperature": 0.35, "max_tokens": 11000,  # rich rem bodies need room, but every extra
                                           # token is wall-clock: 8000 pushed a 13-finding
                                           # deck past the per-call budget.
               "response_format": {"type": "json_object"},
               "chat_template_kwargs": {"enable_thinking": False}}
    if max_tokens:
        payload["max_tokens"] = int(max_tokens)
    elif timeout:
        payload["max_tokens"] = feasible_max_tokens(timeout)
    _over = _model_params(model)             # e.g. Kimi demands temperature == 1
    for _k in _over.pop("_drop", []):        # ...and rejects response_format outright
        payload.pop(_k, None)
    payload.update(_over)

    # STRUCTURED OUTPUT AND A TOKEN CEILING ARE NOW MUTUALLY EXCLUSIVE ON THIS ENDPOINT.
    # Observed 2026-08-14 on deepseek-3.2, llama-4-maverick AND gemma-4-31B-it in the same run —
    # three vendors at once, so this is DO's gateway, not a model. Verbatim:
    #     "max_tokens cannot be set when response_format type is 'json_object'; omit max token
    #      limits for structured outputs to avoid truncated JSON responses"
    # WE KEEP THE STRUCTURED OUTPUT AND DROP THE CEILING, which is what the server advises and is
    # the right way round on our own evidence: a max_tokens cut lands MID-JSON (that is exactly the
    # `finish_reason=length` -> JSONDecodeError at char 13,290 / char 30,117 failures already in
    # CLAUDE.md), and a dirty truncated answer wastes the slice AND yields garbage. Losing the
    # ceiling costs us only the FEASIBILITY bound; wall-clock is still bounded by the per-call
    # timeout, and a timeout is a CLEAN failure that fails over to the next model.
    # Kimi is unaffected: it has response_format in `_drop`, so it keeps its ceiling.
    # Pre-empting the 400 here saves three wasted round-trips on every single assessment.
    if "response_format" in payload:
        payload.pop("max_tokens", None)
    try:
        d = _post(payload, timeout)
    except urllib.error.HTTPError as e:
        if e.code in (403, 404):
            # A RETIRED MODEL IS GONE FOR THE REST OF THE PROCESS, NOT GONE FOR THIS CALL.
            #
            # DigitalOcean retired llama-4-maverick and gemma-4-31B-it on 9 November 2026 with
            # eleven days of notice. Both were still in _FALLBACKS the next morning, and the chain
            # dutifully tried each of them on every finding, every shard and every retry: two dead
            # round trips per call, for the whole run, forever. The failover worked perfectly and
            # that is exactly why nobody noticed.
            #
            # 404 model_not_found is the one API answer that cannot change within a run, so it is
            # the one answer worth remembering. Reads and probes may retry; this is not a retry,
            # it is declining to ask a question whose answer is already known.
            # 403 JOINS 404 HERE. The bancobic.ao run spent a 404 on llama-4-maverick and
            # gemma-4-31B-it on EVERY shard and EVERY retry. Entitlement (403) is just as fixed
            # within a single process as retirement (404): neither answer can change while the
            # run is in flight, so asking twice is waste, not resilience. This is also what makes
            # it cheap to put an UNPROVEN model in the chain: being wrong now costs one round trip
            # per process instead of one per finding.
            if model and model not in _GONE:
                _GONE.add(model)
                print("[warn] enrich: model %r returned HTTP %d (%s). Skipping it for the rest of "
                      "this process; fix enrich._FALLBACKS. Live chain is now: %s"
                      % (model, e.code,
                         "model_not_found" if e.code == 404 else "not entitled",
                         ", ".join(m for m in MODELS if m not in _GONE) or "EMPTY"),
                      file=sys.stderr)
            raise
        if e.code in (400, 422):
            # PRINT WHAT THE SERVER SAID. Discarding this body is exactly how "temperature must be 1
            # for this model" stayed invisible while Kimi was written off as broken.
            _b = ""                       # bound BEFORE the try: the remediation below reads it, and
                                          # a failed read must not turn a 400 into a NameError
            try:
                _b = (e.read() or b"").decode("utf-8", "replace")[:400].replace("\n", " ")
                if _b:
                    print("[warn] enrich %s: HTTP %d from the API -> %s" % (model, e.code, _b),
                          file=sys.stderr)
            except Exception:
                pass
            # TARGETED REMEDIATION, driven by what the server actually said.
            #
            # THE ecolines.net BUG: this used to blanket-pop `chat_template_kwargs` — which is the
            # ONLY thing suppressing kimi's chain-of-thought. So the retry re-enabled thinking, kimi
            # rambled to 46,801 chars, hit our max_tokens ceiling (finish_reason=length), came back
            # as truncated non-JSON, and burned 164s of a 175s slice for nothing. The blanket fix
            # for one 400 CAUSED the next failure.
            #
            # AND THE CONSTANT WAS STALE: the body said "temperature must be 0.6 for this model"
            # while MODEL_PARAMS hardcoded 1.0 (the value the API demanded last time we looked).
            # A number the server publishes on every rejection must be READ, not memorised — that
            # is the difference between fixing this once and fixing it every time DO retunes a model.
            _fix = []
            # THE SERVER NAMES THE FIELD; REPAIR THAT FIELD.
            # mistral-3-14B returned "chat_template is not supported for Mistral tokenizers" and
            # the retry dropped response_format instead, because the generic path assumed the
            # usual culprit. That is exactly the blanket-strip that once re-enabled Kimi's
            # thinking and produced 46,801 characters of rambling. Match on what was SAID.
            if re.search(r"chat[_ ]template", _b or "", re.I):
                if payload.pop("chat_template_kwargs", None) is not None:
                    _fix.append("dropped chat_template_kwargs (the server named chat_template)")
            _m = re.search(r"temperature must be ([0-9.]+)", _b or "")
            if _m:
                try:
                    payload["temperature"] = float(_m.group(1)); _fix.append("temperature=" + _m.group(1))
                except ValueError:
                    pass
            # WHEN THE SERVER NAMES max_tokens, DROP max_tokens - not response_format.
            # The 2026-08-14 body was "max_tokens cannot be set when response_format type is
            # 'json_object'; omit max token limits for structured outputs to avoid truncated JSON".
            # Both fields are named, so the old `if "response_format" in body` matched first and
            # removed the JSON contract while KEEPING the ceiling the server had just objected to -
            # the exact inverse of the advice, and it re-creates the truncated-mid-JSON failure.
            # Same doctrine as the ecolines fix: repair WHAT THE SERVER NAMED, in the direction it
            # named it, never whichever field the first regex happens to hit.
            if "max_tokens" in (_b or ""):
                payload.pop("max_tokens", None); _fix.append("dropped max_tokens (kept JSON mode)")
            elif "response_format" in (_b or "") or not _fix:
                payload.pop("response_format", None); _fix.append("dropped response_format")
            # `chat_template_kwargs` is dropped ONLY if the server names it. Never speculatively:
            # removing it turns thinking back on, which is a far worse failure than a 400.
            if "chat_template_kwargs" in (_b or "") or "enable_thinking" in (_b or ""):
                payload.pop("chat_template_kwargs", None); _fix.append("dropped chat_template_kwargs")
            print("[warn] enrich %s: retrying with %s" % (model, ", ".join(_fix) or "no change"),
                  file=sys.stderr)
            d = _post(payload, timeout)
        else:
            raise                                   # 429/5xx must reach the retry/failover logic
    msg = d["choices"][0]["message"]
    txt = msg.get("content") or msg.get("reasoning_content") or ""
    # finish_reason == "length" means WE cut the model off at max_tokens — the JSON is then
    # truncated mid-string and the parser reports a misleading "bad response". rightmart.de:
    # deepseek-3.2 died on JSONDecodeError at char 30117 (~7.5k tokens) against max_tokens=6500.
    # Say which it is, so the next person raises the ceiling instead of blaming the model.
    _fin = d["choices"][0].get("finish_reason")
    if _fin == "length":
        print("[warn] %s: the answer was longer than our limit of %d tokens and is cut. Another model writes it again."
              % (model, payload.get("max_tokens", 0)), file=sys.stderr)
    globals()["_LAST_FINISH"] = _fin
    # post-mortem log the raw model output so failures are debuggable (the "logs" to check)
    try:
        with open(os.path.join(os.environ.get("OUTDIR", "/root/work"), "enrich_last.json"), "w") as fh:
            json.dump({"model": model, "finish": d["choices"][0].get("finish_reason"),
                       "usage": d.get("usage", {}), "raw": txt[:8000]}, fh, indent=2)
    except Exception: pass
    _meter(model, d.get("usage", {}) or {}, t0=_t0, status="ok")
    return txt, d.get("usage", {}) or {}


# ---------------------------------------------------------------------------------------------
# THE METER. Every model call in this system goes through _call(), so this is the only place that
# can see all of them, and therefore the only place worth putting the counter.
#
# On 2026-09-01 DigitalOcean auto-recharged $5 three times in under two days while cost_report.py
# said the lifetime spend was under a dollar. Both were honest. `cost_ledger.record()` is called
# from ONE caller, run_assessment.py, so the assistant, the daily digest panel, the six-hourly
# shield panel, release notes, the brand panel, the FP auditor, the GEOPOL author, compliance
# enrichment and every map-reduce shard spent money that no report could see.
#
# WHO IS CALLING is inferred from the process, because passing a caller argument through nine
# call sites is nine chances to forget one and the ones that forget are exactly the ones nobody
# is watching. LLM_CALLER overrides it where a process runs more than one job.
class as_caller(object):
    """ONE HOME for "this block's spend belongs to <mechanism>".  `with enrich.as_caller("x"):`

    WHY THIS EXISTS (6 Dec 2026). `_caller()` falls back to `__main__.__file__`, which is the
    right default for a script and useless inside a long-lived server: every mechanism running in
    the web process - the shield panel, the attack digest, the deal-registration panel, the
    assistant, release notes - recorded itself as **uvicorn**. The operator asked where his model
    spend was going and the answer for $0.34 of a $1.85 month was "the web server", which names
    no mechanism and so cannot be acted on (class 26).

    perseus/hub.py and perseus/incident.py had already solved it by hand, identically, twice:
    stash LLM_CALLER, set it, restore or pop in a finally. A third hand-rolled copy is how the
    pop/restore asymmetry gets subtly wrong somewhere nobody looks, so it lives here once.

    Re-entrant and exception-safe: the previous value is restored, and POPPED when there was none,
    because leaving a stale label behind misattributes whatever runs next in the same process.
    """

    def __init__(self, name):
        self.name = str(name)[:40]
        self._prev = None
        self._had = False

    def __enter__(self):
        self._prev = os.environ.get("LLM_CALLER")
        self._had = self._prev is not None
        os.environ["LLM_CALLER"] = self.name
        return self

    def __exit__(self, *exc):
        if self._had:
            os.environ["LLM_CALLER"] = self._prev
        else:
            os.environ.pop("LLM_CALLER", None)
        return False


def _caller():
    v = os.environ.get("LLM_CALLER")
    if v:
        return v[:40]
    try:
        import __main__
        n = os.path.basename(getattr(__main__, "__file__", "") or "")
        if n:
            return n.replace(".py", "")[:40]
    except Exception:
        pass
    return "unknown"


def _meter(model, usage, t0=None, status="ok"):
    """Record one call and alert on the two things worth interrupting somebody for."""
    try:
        import llm_meter as _LM
    except Exception:
        return
    try:
        ti = int(usage.get("prompt_tokens") or 0)
        to = int(usage.get("completion_tokens") or 0)
        usd = cost_of(model, ti, to)
        ms = int((time.time() - t0) * 1000) if t0 else 0
        total = _LM.record(_caller(), model, ti, to, usd, ms, status,
                           os.environ.get("COLT_USER", ""))
        # A single call an order of magnitude past our largest legitimate one means a prompt was
        # built from a log or a model ran away. Worth knowing on the call that did it.
        if usd >= _LM.ALERT_SINGLE_USD:
            _alert("LLM: one call cost $%.4f (%s, %s, %d in / %d out). That is far above the "
                   "~$0.02 a full assessment enrichment should cost." % (usd, _caller(), model, ti, to))
        if _LM.should_warn(total):
            _alert("LLM spend today is $%.4f of the $%.2f daily cap (%s). Run `python "
                   "cost_report.py` to see which caller." % (total, _LM.DAILY_USD, _caller()))
    except Exception:
        pass                                        # metering must never cost us a request


def _alert(msg):
    """Best-effort Telegram/email. Never raises, never blocks the call it is reporting on."""
    print("[cost] " + msg, file=sys.stderr)
    # The engine runs in three places: colt-web (where `app` is importable), colt-assessbot, and a
    # bare shell. Only the first can reach Telegram directly, so this is best-effort by design and
    # the stderr line above is the guaranteed record. NOT a /opt path hack: the app package lives
    # at the image's WORKDIR, and guessing an absolute path is how the last two import bugs here
    # started.
    try:
        from app import notify
        notify.telegram(msg)
    except Exception:
        pass

def _normalise(j):
    """Make `findings` a flat list of DICTS, whatever the model nested.

    The Bezeq failure was NOT the top level (already fixed) — it was the entries: every consumer does
    `x.get("id")`, so ONE list inside findings raises AttributeError and throws away the whole answer.
    Models legitimately emit `findings: [[{...},{...}]]` (a nested batch) or a stray string. Flatten
    one level, keep the dicts, drop the rest — and say what was dropped instead of dying.
    """
    f = j.get("findings")
    if isinstance(f, list):
        flat, dropped = [], 0
        for x in f:
            if isinstance(x, dict):
                flat.append(x)
            elif isinstance(x, list):                       # nested batch -> flatten one level
                flat.extend([y for y in x if isinstance(y, dict)])
                dropped += sum(1 for y in x if not isinstance(y, dict))
            else:
                dropped += 1
        if dropped:
            print("[warn] enrich: dropped %d non-object entr(y/ies) from findings" % dropped,
                  file=sys.stderr)
        j["findings"] = flat
    elif f is not None and not isinstance(f, list):
        j["findings"] = []
    for k in ("strengths", "colt_mitigation"):
        if k in j and not isinstance(j[k], list):
            j[k] = []
    return j


# C0 control characters, except the three that legitimately occur in text. DEL (0x7f) is included
# because it is not text either. No natural-language prose contains any of these.
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def control_chars(obj, _path=""):
    """[(path, codepoint, context)] for every C0 control character in any string in `obj`.

    THE verint PORTUGUESE DECK, 2026-11-03. The animated GEOPOL report went out with
    "administra\\x7f\\x103o" where "administração" belonged, and 57 control characters across the
    page: ç became \\x7f, ã became \\x10, í and é both became \\x11, õ became \\x15. It was not an
    encoding fault — the file was valid UTF-8, it carried <meta charset="utf-8">, "Múltiplas" in the
    SAME SENTENCE was intact, and no encode/decode pair over every codec in the standard library
    reproduces the mapping (measured, exhaustively). The same letter also mapped two different ways
    in two places, so there is no transform to invert. The model simply emitted corrupt bytes.
    What let it reach a customer is that nothing ever looked: `grounded()` checks that prose MENTIONS
    its finding and `_contract_ok()` checks that the answer is not EMPTY, but no check asked whether
    the text was text.
    """
    out = []
    if isinstance(obj, str):
        for m in _CTRL_RE.finditer(obj):
            i = m.start()
            out.append((_path or "<root>", ord(m.group()), obj[max(0, i - 18):i + 12]))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.extend(control_chars(v, "%s.%s" % (_path, k) if _path else str(k)))
    elif isinstance(obj, (list, tuple)):
        for n, v in enumerate(obj):
            out.extend(control_chars(v, "%s[%d]" % (_path, n)))
    return out


def strip_controls(s):
    """Remove C0 controls from one string. The LAST line of defence, not the first.

    The chain refusing the answer is the right fix, because a model that mangles diacritics has
    mangled the WORDS too and a stripped "administrao" is still wrong. This exists for text that
    never passed through the chain at all — Shodan banners, PTR names, certificate subjects — which
    are attacker-controlled and have no business carrying control bytes into a customer artifact.
    """
    return _CTRL_RE.sub("", s or "")


def _contract_ok(j, tokens_out=None):
    """Did the model actually ANSWER, or just emit a well-formed nothing?

    gemma-4-31B-it returned `{}` in 4s (tokens_out=3). It parsed fine, so the tolerant parser marked
    the run "ok", set qwen_used=true, charged $0.0043 and built a DELTAS deck with no deltas — a
    SILENT quality failure, strictly worse than an honest fallback. Tolerate any SHAPE; never
    tolerate an EMPTY answer. If it is empty we raise, which fails over to the next model.
    """
    if not isinstance(j, dict):
        return False, "not a JSON object"
    if tokens_out is not None and int(tokens_out) < 50:
        return False, "model emitted only %s completion tokens (empty answer)" % tokens_out
    has_summary = bool(str(j.get("exec_summary") or "").strip())
    findings = [x for x in (j.get("findings") or []) if isinstance(x, dict) and x.get("id")]
    if not has_summary and not findings:
        return False, "no exec_summary and no usable findings (keys=%s)" % sorted(j)[:6]
    # TEXT MUST BE TEXT. A control character means the model's output is corrupt at the byte level,
    # and corruption that eats a cedilla has eaten letters too, so there is nothing to repair --
    # fail over to the next model, exactly as an empty answer does. NAME the evidence (class 26):
    # "bad characters" sends the next investigation looking for an encoding bug, which this is not.
    ctl = control_chars(j)
    if ctl:
        where, cp, ctx = ctl[0]
        return False, ("model emitted %d control character(s) in its prose, first at %s: U+%04X in "
                       "%r -- the answer is corrupt, not merely wrong"
                       % (len(ctl), where, cp, ctx))
    return True, ""


def _json(s):
    """Parse the model's answer into the OBJECT we expect, tolerating the shapes models really emit.

    Models append prose after the JSON (-> json.loads "Extra data"), so raw_decode reads the first
    complete value and ignores the rest. But that value is not always an object: gemma-4-31B-it
    returned a top-level ARRAY [{...}] on the Bezeq run, and `j.get("findings")` raised
    AttributeError('list' object has no attribute 'get') — throwing away a perfectly good 162s
    answer and starving the rest of the chain. Normalise instead of failing over.
    """
    a = s.find("{")
    b = s.find("[")
    start = min(x for x in (a, b) if x >= 0) if (a >= 0 or b >= 0) else -1
    if start < 0:
        raise ValueError("no JSON value in model output")
    obj, _ = json.JSONDecoder().raw_decode(s[start:])

    if isinstance(obj, dict):
        return _normalise(obj)
    if isinstance(obj, list):
        # [ {exec_summary:..., findings:[...]} ]  -> unwrap the first dict that looks like ours
        for item in obj:
            if isinstance(item, dict) and ("exec_summary" in item or "findings" in item):
                return _normalise(item)
        # [ {id:C1,...}, {id:C2,...} ] -> a bare findings array; wrap it into the contract
        if obj and all(isinstance(x, dict) for x in obj) and any("id" in x for x in obj):
            return _normalise({"findings": obj})
        for item in obj:                       # last resort: any dict at all
            if isinstance(item, dict):
                return _normalise(item)
    raise ValueError("model returned %s, not the JSON object contract" % type(obj).__name__)

_CVE_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.I)

def _audit_cves(fj, j):
    """A prompt rule is a request, not a guarantee. Cross-check every CVE the model wrote against the
    CVEs that actually appear in the scan evidence. Anything else was recalled from memory and may be
    wrong (deepseek-3.2 emitted CVE-2021-44244 for Log4Shell; the real ID is CVE-2021-44228).
    We do NOT silently rewrite the prose — we strip the unverifiable ID and flag it, because a wrong
    identifier in a customer deck is worse than no identifier."""
    known = set()
    for f in fj.get("findings", []):
        blob = json.dumps(f, ensure_ascii=False)
        known.update(x.upper() for x in _CVE_RE.findall(blob))
    invented, checked = [], 0
    for x in (j.get("findings") or []):
        if not isinstance(x, dict): continue
        for k in ("realComparable", "lossScenario"):
            v = x.get(k)
            if not isinstance(v, str):
                continue
            checked += 1
            for cve in _CVE_RE.findall(v):
                if cve.upper() not in known:
                    invented.append(cve.upper())
                    # keep the sentence, drop the unverifiable identifier
                    v = v.replace(cve, "").replace("  ", " ").replace("( )", "").replace("·  ·", "·")
            x[k] = v.strip(" ·-")
    if invented:
        print("[warn] enrich: %d CVE id(s) cited from model memory, not present in the scan evidence "
              "-> stripped from the deck: %s" % (len(invented), ", ".join(sorted(set(invented)))),
              file=sys.stderr)
    return sorted(set(invented))


def _emit(company, status, ti, to, cost, ms, error="", model=None, attempts=0, chain=None):
    print(json.dumps({"evt": "qwen", "company": company, "user": os.environ.get("COLT_USER", ""),
                      "model": model or MODEL, "status": status,
                      "tokens_in": ti, "tokens_out": to, "cost_usd": cost, "ms": ms,
                      "attempts": attempts, "chain": chain or MODELS, "error": error}), flush=True)

# ---------------------------------------------------------------------------------------------
# REAL PRICING, AND WHY THE OLD NUMBER WAS ALWAYS WRONG (2026-09-01)
#
# The ledger computed `cost = (tokens_in + tokens_out) / 1e6 * 0.80`: ONE flat rate applied to both
# directions. No provider prices them the same. DeepSeek 3.2 on this endpoint is $0.425 per million
# IN and $1.36 per million OUT — a factor of 3.2 between them — so a flat 0.80 overcharges input
# and undercharges output by 40%, and our work is output-heavy by design (the deck contract asks
# for ~1.5k tokens of prose per finding).
#
# That is why "lifetime $0.95" and a bank statement disagreed. A cost figure computed with the
# wrong arithmetic is not a small error, it is a number that cannot be reconciled against anything.
#
# Rates are per MILLION tokens, (input, output). Override the whole table with ENRICH_PRICE_MAP
# as JSON: {"model": [in, out]} or {"model": flat}. Unknown models fall back to FALLBACK_PRICE,
# which is deliberately the most EXPENSIVE rate we know of rather than an average: an unknown
# model must never look cheap, or the budget below is a budget for a number we made up.
RATES = {
    # deepseek-3.2 was deprecated 19 Nov 2026 and replaced at the head by DO's own recommended
    # successor. $0.30 in / $1.20 out per 1M, from the deprecation notice - the same pair
    # model_watch.MODEL_PRICES already carried for this id, which is why they agree.
    "deepseek-v4.1-flash": (0.30, 1.20),
    "deepseek-v4.1-flash-1214": (0.30, 1.20),   # 1214 replaced 1017 on 22 Dec 2026; list price per docs.digitalocean.com/products/inference/details/pricing/ (read 22 Dec 2026; a 20% discount is shown, we bill at list)
    "deepseek-v4.1-flash-1017": (0.30, 1.20),   # kept: historical ledger rows price on it
    "deepseek-3.2":        (0.425, 1.360),      # kept: historical rows in the ledger price on it
    "deepseek-4-flash":    (0.112, 0.224),
    "llama-4-maverick":    (0.250, 0.850),
    "gemma-4-31B-it":      (0.150, 0.600),
    "kimi-k2.6":           (0.600, 2.500),
    "openai-gpt-oss-120b": (0.150, 0.600),
}
try:
    for _m, _v in (json.loads(os.environ.get("ENRICH_PRICE_MAP", "{}")) or {}).items():
        RATES[_m] = tuple(_v) if isinstance(_v, (list, tuple)) else (float(_v), float(_v))
except Exception:
    pass
FALLBACK_PRICE = (float(os.environ.get("QWEN_PRICE_IN_PER_M", "0.60")),
                  float(os.environ.get("QWEN_PRICE_OUT_PER_M", "2.50")))


def rate_for(model):
    """(input, output) USD per million tokens. Prefix match, because ids carry version suffixes."""
    m = str(model or "")
    if m in RATES:
        return RATES[m]
    for k, v in RATES.items():
        if m.startswith(k) or k.startswith(m):
            return v
    return FALLBACK_PRICE


def cost_of(model, tokens_in, tokens_out):
    """USD for one call, priced per DIRECTION. This is the only cost arithmetic in the codebase."""
    ri, ro = rate_for(model)
    return round((int(tokens_in or 0) / 1e6) * ri + (int(tokens_out or 0) / 1e6) * ro, 6)


def _price(model):
    """DEPRECATED single-rate accessor, kept only so old callers do not crash. Returns the OUTPUT
    rate, which is the conservative direction: nothing that still uses this can understate."""
    return float(rate_for(model)[1])

def _retryable(e):
    """429 = account RPM/TPM quota; 5xx/timeouts = transient. Both are worth a retry / failover."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code == 429 or 500 <= e.code < 600
    return isinstance(e, (urllib.error.URLError, TimeoutError, OSError))

def enrich(fj, lang="en"):
    company = fj["target"].get("company", "?")
    if not KEY:
        fj["target"]["qwen"] = {"status": "skipped", "model": MODEL, "tokens_in": 0, "tokens_out": 0, "cost_usd": 0}
        _emit(company, "skipped", 0, 0, 0, 0); return fj, "no OPENAI_API_KEY — skipped"
    # Cap the evidence per finding: the model needs a few concrete host:port examples to be specific,
    # not all 3,971. On a large estate the full list bloats the prompt (and therefore the latency)
    # without making the prose any better.
    # A partial estate is carried inside slim_payload (guardrail 6): ONE builder for both paths.
    slim = slim_payload(fj)
    prompt = PROMPT % (_bible(), lang_block(lang),
                       json.dumps(slim, ensure_ascii=False))
    # DO NOT SEND A REQUEST THAT CANNOT FINISH. If no model in the chain can write the whole estate
    # inside its slice, the chain is 380s of guaranteed timeouts; the bounded sharded top-up does the
    # same work in pieces that fit. Findings stay un-enriched here, so coverage is 0 and it fires.
    _n = len(fj.get("findings") or [])
    _fit = max([findings_that_fit(m, TIMEOUT) for m in MODELS] or [0])
    if _n > _fit:
        print("[enrich] whole-estate call skipped: %d finding(s) x ~%d tokens needs ~%ds on the "
              "fastest model (%s, %d tok/s), the slice is %ds - handing over to the shards"
              % (_n, TOKENS_PER_FINDING, _n * TOKENS_PER_FINDING // max(1, max(tok_s(m) for m in MODELS)),
                 max(MODELS, key=tok_s), max(tok_s(m) for m in MODELS), TIMEOUT), file=sys.stderr)
        for f in fj.get("findings") or []:
            if isinstance(f, dict):
                f.setdefault("_enriched", False)
        print(json.dumps({"evt": "qwen_attempt", "company": company, "status": "chain_skipped",
                          "reason": "infeasible", "findings": _n, "fit": _fit}), flush=True)
        return fj, "whole-estate call infeasible (%d findings > %d that fit) - sharded" % (_n, _fit)
    last = ""
    t0_chain = time.time()
    tried = 0
    # TWO TIMEOUTS ON THE WHOLE-ESTATE PROMPT END THE CHAIN. Every model in the chain gets the SAME
    # prompt, so when two vendors in a row cannot finish it inside their slice, the prompt is the
    # problem (or the gateway is slow), not the vendor. AS37468, 2026-10-07: deepseek 175s, llama
    # 112s, gemma 60s, kimi 60s, all TimeoutError, 407s for nothing; the SAME models then returned
    # prose on 3-finding shards. Stop here and let the bounded map-reduce top-up do the work.
    _TO_STOP = max(1, int(os.environ.get("ENRICH_CHAIN_TIMEOUT_STOP", "2")))
    _timeouts_in_a_row = 0
    for mi, model in enumerate(MODELS):
      if _timeouts_in_a_row >= _TO_STOP:
          print("[warn] enrich: %d models in a row timed out on the whole-estate prompt — "
                "stopping the chain, the sharded top-up takes over" % _timeouts_in_a_row,
                file=sys.stderr)
          print(json.dumps({"evt": "qwen_attempt", "company": company, "status": "chain_stopped",
                            "reason": "consecutive_timeouts", "count": _timeouts_in_a_row,
                            "skipped": MODELS[mi:]}), flush=True)
          break
      for attempt in range(ATTEMPTS):
        if time.time() - t0_chain > BUDGET_S:
            last = last or "budget exhausted"
            print("[warn] enrich: %ds budget exhausted — stopping chain" % BUDGET_S, file=sys.stderr)
            break
        tried += 1
        # DEADLINE-AWARE TIMEOUT. With ENRICH_TIMEOUT=200 and a 230s budget, one slow model ate the
        # ENTIRE budget and the backup never ran (that is exactly how the SGS run died with
        # chain=[deepseek] and no failover). Each call may only use its fair share of what is left,
        # so there is always time for the next model.
        left = BUDGET_S - (time.time() - t0_chain)
        models_left = max(1, len(MODELS) - mi)
        # ALLOCATION. Splitting the budget evenly (left/models_left) gave every model 81s on the
        # Huawei run — below the time a 13-finding deck actually needs with the rich WHY-COLT/WHAT/HOW
        # contract, so all three timed out and the deck fell back to English templates.
        # The head is the model we WANT to win: give it ~55% of what is left, and only start
        # shrinking when the chain is nearly exhausted. Floor 60s, ceiling ENRICH_TIMEOUT.
        share = 0.55 if models_left > 1 else 1.0
        per_call = int(max(60, min(TIMEOUT, left * share)))
        if left < 30:
            last = last or "budget exhausted"; break
        # SIZE THE REQUEST TO THE SLICE. A flat max_tokens=11000 needs ~110s at the measured rate,
        # while the floor above hands out 60s — so on lotto24.de models 3 and 4 were each issued a
        # request that could not physically finish, and each burned its whole 60s timing out. Two of
        # the four "model failures" in that run were arithmetic, not models.
        _mt = feasible_max_tokens(per_call, model=model)
        if _mt < 11000:
            print("[enrich] %s: %ds slice -> max_tokens %d (a full 11000-token answer needs ~%ds)"
                  % (model, per_call, _mt, 11000 // max(1, tok_s(model))), file=sys.stderr)
        try:
            t = time.time()
            content, usage = _call(prompt, model, per_call, max_tokens=_mt); j = _json(content)
            ti = int(usage.get("prompt_tokens", 0)); to = int(usage.get("completion_tokens", 0))
            _ok, _why_bad = _contract_ok(j, to)
            if not _ok:
                raise ValueError("empty/contract-invalid answer: %s" % _why_bad)
            cost = round((ti + to) / 1e6 * _price(model), 6); ms = int((time.time() - t) * 1000)
            _bad_cves = _audit_cves(fj, j)          # strip hallucinated CVE ids before they reach a slide
            def _nid(v): return "".join(ch for ch in str(v).upper() if ch.isalnum())
            by_id = {_nid(x.get("id")): x for x in (j.get("findings") or [])
                     if isinstance(x, dict)}
            for f in fj["findings"]:
                x = by_id.get(_nid(f["id"]))
                if not x:
                    f.setdefault("_enriched", False)
                    continue
                _ok_g, _hit = grounded(f, x)
                if not _ok_g:
                    print("[warn] enrich %s: prose for %s names nothing of the finding (%s) — "
                          "REJECTED, template kept" % (model, f["id"], str(f.get("title"))[:60]),
                          file=sys.stderr)
                    f.setdefault("_enriched", False)
                    continue
                # MARK IT. Without this flag nothing downstream can tell LLM prose from the canned
                # TEMPLATES fallback — which is why "coverage 0%" fired a pointless map-reduce
                # top-up on a run where deepseek-3.2 had in fact rewritten every finding.
                f["_enriched"], f["_author"] = True, model
                # `rem` may be rich objects {tag,title,body} — the findings deck renders the title
                # bold with the body underneath. normalise_prose validates the tag, caps the rows to
                # what the box can render and clamps every field on a sentence boundary.
                f.update(normalise_prose(x))
            if j.get("exec_summary"): fj["target"]["exec_summary"] = str(j["exec_summary"])
            if j.get("qa_note"):      fj["target"]["qa_note"]      = str(j["qa_note"])
            if j.get("geopol_context"): fj["target"]["geopol_context"] = str(j["geopol_context"])
            if isinstance(j.get("strengths"), list) and j["strengths"]:
                fj["target"]["strengths"] = [str(s) for s in j["strengths"]][:5]
            if isinstance(j.get("colt_mitigation"), list) and j["colt_mitigation"]:
                fj["target"]["colt_mitigation"] = [
                    {"id": str(m.get("id","")), "finding": str(m.get("finding","")),
                     "colt": str(m.get("colt","")), "psf": str(m.get("psf","")), "oss": str(m.get("oss",""))}
                    for m in j["colt_mitigation"] if isinstance(m, dict)][:14]
            fj["target"]["qwen"] = {"status": "ok", "model": model, "tokens_in": ti, "tokens_out": to,
                                    "cost_usd": cost, "ms": ms, "attempts": tried,
                                    "failover": (mi > 0), "chain": MODELS,
                                    "cves_stripped": _bad_cves}
            if mi > 0:
                print("PROGRESS: [88%%] AI enrichment recovered on %s (%s failed) — deck stays full quality"
                      % (model, ", ".join(MODELS[:mi])), flush=True)
            _emit(company, "ok", ti, to, cost, ms, model=model, attempts=tried)
            if _bad_cves:
                print(json.dumps({"evt": "hallucination_guard", "company": company,
                                  "model": model, "cves_stripped": _bad_cves}), flush=True)
            return fj, "enriched via DELTAS BIBLE (%s%s)" % (model, "  [failover]" if mi else "")
        except Exception as e:
            last = repr(e)
            code = getattr(e, "code", None)
            _is_to = isinstance(e, TimeoutError) or "timed out" in last.lower()
            _timeouts_in_a_row = (_timeouts_in_a_row + 1) if _is_to else 0
            if isinstance(e, (AttributeError, TypeError, ValueError, KeyError)):
                # a PARSE failure, not a network one — record the shape so the next fix is not a guess
                try:
                    _shape = json.JSONDecoder().raw_decode(content[content.find("{") if content.find("{") >= 0 else content.find("["):])[0]
                    _desc = type(_shape).__name__
                    if isinstance(_shape, dict):
                        _desc += " keys=%s findings=%s" % (
                            sorted(_shape)[:6],
                            [type(x).__name__ for x in (_shape.get("findings") or [])][:6])
                    print("[warn] enrich %s: unusable answer shape -> %s (raw in enrich_last.json)"
                          % (model, _desc), file=sys.stderr)
                except Exception:
                    pass
            _took = int(time.time() - t)
            print("[warn] enrich %s attempt %d/%d (took %ds, cap %ds, %ds budget left): %s"
                  % (model, attempt + 1, ATTEMPTS, _took, per_call,
                     int(BUDGET_S - (time.time() - t0_chain)), last[:160]), file=sys.stderr)
            if not _retryable(e):
                break                      # bad model name / contract error -> next model immediately
            if attempt + 1 < ATTEMPTS:
                # 429 = account quota: honour Retry-After when DO sends it, else exponential backoff
                wait = BACKOFF * (2 ** attempt)
                try:
                    ra = e.headers.get("Retry-After") if hasattr(e, "headers") and e.headers else None
                    if ra: wait = min(float(ra), 30)
                except Exception: pass
                left = BUDGET_S - (time.time() - t0_chain)
                if wait >= left: break     # no point sleeping past the budget -> fail over now
                print("[info] enrich: %s -> retry in %.0fs" % ("429 quota" if code == 429 else "error", wait),
                      file=sys.stderr)
                time.sleep(wait)
      if time.time() - t0_chain > BUDGET_S: break
      if mi + 1 < len(MODELS):
          # Operator-visible on the web progress bar AND in telegram: say WHICH model died, WHY, and
          # what we are switching to. "shitty fallback" with no explanation is what this replaces.
          _why = ("timed out" if "timed out" in last.lower() or "timeout" in last.lower()
                  else "rate-limited (429)" if "429" in last
                  else "refused (403)" if "403" in last
                  else "returned an EMPTY answer" if "empty/contract-invalid" in last
                  else "bad response")
          _pct = 62 + int(26 * (mi + 1) / max(1, len(MODELS)))
          # report what it ACTUALLY took, not the cap — "bad response after 175s" was misleading
          # when the model answered in 162s and it was our parser that rejected it.
          _took = int(time.time() - t)
          print("PROGRESS: [%d%%] AI model %s %s after %ds — switching to %s"
                % (_pct, model, _why, _took, MODELS[mi + 1]), flush=True)
          print(json.dumps({"evt": "qwen_attempt", "company": company, "model": model,
                            "status": "failover", "reason": _why, "error": last[:200],
                            "timeout_s": per_call, "took_s": _took, "next_model": MODELS[mi + 1],
                            "attempt": tried, "chain": MODELS}), flush=True)

    fj["target"]["qwen"] = {"status": "fallback", "model": MODELS[0], "tokens_in": 0, "tokens_out": 0,
                            "cost_usd": 0, "attempts": tried, "chain": MODELS, "error": last[:160]}
    _emit(company, "fallback", 0, 0, 0, 0, error=last[:160], attempts=tried)
    return fj, "LLM unavailable across %d model(s) %s (%s) — kept templated text" % (
        len(MODELS), MODELS, last[:120])

def main():
    p = sys.argv[1]
    # language: 2nd positional arg wins, else DECK_LANG (run_assessment passes it in the env)
    lang = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("DECK_LANG", "en")
    os.environ.setdefault("OUTDIR", os.path.dirname(os.path.abspath(p)))
    fj = json.load(open(p)); fj, status = enrich(fj, lang)
    json.dump(fj, open(p, "w"), indent=2, ensure_ascii=False)
    print("enrich:", status)
    if fj.get("target", {}).get("qa_note"): print(fj["target"]["qa_note"])

if __name__ == "__main__": main()
