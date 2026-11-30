# Shodan refused every request, and the engine called it a finding — 30 November 2026

## What happened

A run against `commerzbank.de`. Every one of the 36 Shodan queries and all 13 pinned host lookups
came back `Access denied (403 Forbidden)`:

    [shodan] plan=oss  vuln:=False  tag:=False  credits=0
    [warn] query 'asn:AS16365,AS16107': Access denied (403 Forbidden)        ...x36
    [auto] host lookup 212.149.50.192: Access denied (403 Forbidden)          ...x13

The cause is an account state, not a bug: the operator had accidentally created a second Shodan
account under a Google-for-Business login, and that account is on the free `oss` membership. `oss`
carries no search credits, so the Search API and the host endpoint both answer 403. CLAUDE.md had
recorded the plan as `basic` (Freelancer) — a settled fact that had silently gone stale.

That part is a five-minute fix. The part that matters is what the engine did next:

    [auto] NO ATTRIBUTABLE ESTATE: every observed record belonged to a co-tenant or a provider.
           The customer's own addresses are known (13 pinned) but nothing on them identifies
           itself as theirs. That is a finding, not a failure.
    ==== ASSESSMENT COMPLETE ====
    OK  commerzbank.de_Shodan_Findings.pptx
    OK  commerzbank.de_C-BIQ.pptx
    OK  commerzbank.de_GEOPOL.pptx

Three decks for a DAX-listed bank, built on a data source that never answered once.

## Why it got through

Every `shodan.APIError` was swallowed into a single warn line and the loop carried on:

```python
except shodan.APIError as e:
    print(f"[warn] query {q!r}: {e}", file=sys.stderr)
```

Nothing counted the refusals, so "Shodan holds nothing for this clause" and "Shodan would not
answer the question" reached the estate logic as the same thing: an empty result set. That is the
engine's **first** non-negotiable broken by its own plumbing — *absence of evidence is never a
finding* — and it is class 38 (a swallowed exception returning a plausible default is
indistinguishable from a measurement) feeding class 1.

The guard for the *clock* already existed, eleven hundred lines further down:

```python
# ...unless the recon budget stopped the sweep: then an empty host set says nothing about the
# estate, only about the clock, and "nothing of yours is observable" would be a false claim.
if not hosts and (...) and not _trunc:
```

The identical sentence about the *account* was simply never written. One guard, two causes, and
only one of them covered.

## The customer-facing end of it

From the earlier Commerzbank deck, slide 5, under **STRENGTHS · WHAT NOT TO TOUCH**:

> ✓ No unauthenticated high-severity service banners were returned in the partial scan, indicating
> a baseline of edge hygiene.

An absence scored as a *strength*, three slides after the executive summary said "the absence of a
finding is not evidence of absence". Class 49 again: the defect was invisible in the logs and
obvious in the file.

## The fix

**`_api_denied()` is the one home for the distinction.** A 403, a 401, an invalid key, a
membership or credit refusal is a REFUSAL — about us, not about the customer. `No information
available` is explicitly NOT one: that is Shodan answering that it has never scanned the address,
which is evidence the engine already relies on, and it is the string most likely to be swept up by
a careless matcher.

**Refusals are counted and carried.** `ident["recon_denied"]` records how many were refused, how
many ANSWERED, the plan, and a hint naming the account as the subject. It rides alongside
`recon_truncated` so every later phase reads one recorded fact instead of re-deriving it.

**They gate the verdicts.** `no_attributable_estate` and `scanner_blind` both now require that
nothing was refused, exactly as they already required that the clock had not stopped.

**The sweep stops early.** Five consecutive refusals with nothing answered breaks the loop, after
saying so. The 36 futile round-trips cost 45 seconds of a 300-second recon budget and taught
nothing.

**A total blackout refuses the run.** `ScopeRefused(code="shodan_denied")` → exit 4 → the amber
panel with the reason, the repair and an operator override. Deliberately narrow: if *some* query
answered, even with zero records, that is a measurement and the run proceeds with the refusals
recorded beside it. Refusing those would make the guard the reason a usable assessment cannot
ship — the mistake made with the chain-head check a week earlier.

## And the key is now proven before it is written

The third instance of one class. The CI ssh key was uploaded from a file nobody parsed; the
inference key was written under one of its two names; this key was *valid* and on a plan that
cannot search. All three reported "set, N chars".

`set_secret.py` now carries `VALIDATORS`, keyed by secret name, with `SHODAN_API_KEY` as the first
entry. Before any write it asks api-info and:

* refuses outright a key the vendor does not recognise — writing a dud replaces a working
  credential across four env files and three containers, which is strictly worse than changing
  nothing;
* **warns but still writes** a key whose plan cannot search, naming which of the two causes it is
  (`oss` can never search; a paid plan at 0 credits has spent this month and resets) — a guard an
  informed operator cannot get past is a bug, and he may be staging the key before upgrading;
* treats an unreachable api.shodan.io as an UNKNOWN, writes, and says the key was not checked.

A secret with no validator is written exactly as before. This adds a gate where one is possible; it
does not invent one.

## Mistakes made while doing this

**My mutation harness left a mutation on disk.** The batch timed out at 120s — the suite's droplet
fixture makes each run 22 seconds — and `finally` never ran. `if not r.get("searchable"):` was
still `if True:` when I next looked. Class 16, in the harness written to enforce class 16. The
repair: restore after EACH mutation rather than only in `finally`, scope the run with `-k` so it
takes under a second, and scan the file for every marker the harness could have left.

**Two assertions matched the wrong thing.** `'"plan"' in rec` was satisfied by `_pl.get("plan")`
two lines below, so renaming the recorded field left the test green; `"answered"` matched the hint
prose. Both fixed by anchoring on the dict key with its colon.

**And one assertion matched too much.** `main.find("run(")` matches inside `subprocess.run(`, which
the `--list` branch calls long before any proof — so the first version of the ordering test failed
on correct code. Caught by running the baseline first (class 14), fixed with a word boundary. The
same test originally named one writer and let `upsert_local` slip past it; the write surface is now
derived from the AST, because the local `.env` is what `deploy.py --reuse` ships to the droplet.

Nine mutations on the recon guard, nine caught. Nine on the key proof, nine caught, after three
false starts above.
