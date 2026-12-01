# A brand token is an anchor only if it is rare — and now the engine measures it

**1 December 2026.** Seed `kenya-airways.com`. The delivered deck named eight of the customer's
competitors as the customer, and priced their exposures as the customer's own risk. The operator's
question was the diagnosis:

> "how those other airlines are connected to Kenya airways? just because they have also airways in
> their name? or how? is this a bug?"

Yes, and it is a bug this repo already had a written rule against.

## What the run did

`_brand_tokens_from()` derives distinctive tokens from the seed's registrable label and from the
Organisation on the seed's certificate and whois. The label squashes to one token; the
organisation name "Kenya Airways" is split on non-alphanumerics and each surviving word becomes a
token of its own:

```
[auto] brand tokens: airways, kenya, kenyaairways
```

`_owns_apex()` decides whether a discovered apex is the customer's by testing each brand token as a
**substring** of the apex's registrable label. `airways` is a substring of the label of every
airline on earth. So CT-log adoption claimed, as the customer's own domains:

```
[auto] owned domain (CT): api-des.atlanticairways.com   [brand token 'airways']
[auto] owned domain (CT): api-des.qatarairways.com      [brand token 'airways']
[auto] owned domain (CT): api-des.thaiairways.com       [brand token 'airways']
[auto] owned domain (CT): api-des.kuwaitairways.com     [brand token 'airways']
[auto] owned domain (CT): api-des.iraqiairways.com.iq   [brand token 'airways']
[auto] owned domain (CT): api-des.uzairways.com         [brand token 'airways']        (9 apexes)
```

Then it compounded, because every later stage trusts the scope it is given:

```
[auto] cert-name discovery: ita-airways.com ... — OWNED, added to scope
[auto] whois-org pivot on org:"Bamboo Airways": +10 hosts
[auto] cert discovery crossed into 2 separate domain(s): bambooairways.com, ita-airways.com
```

Final state of the deck: `8 domains: bambooairways.com, iraqiairways.com.iq +6 more (55
hostnames)`, `CRIT 2 · HIGH 6 · MED 7 · LOW 2`, `Priced findings (C-BIQ): 4 · portfolio ALE
EUR 11M–29M`. The EVIDENCE slide the operator screenshotted is eight rival airlines' `api-des.*`
certificates, presented as Kenya Airways' attack surface.

For an airline, a deck that names its competitors' exposures as its own is the single most damaging
artifact this engine can produce. It is wrong, it is commercially embarrassing in both directions,
and it discloses third parties to a party with an interest in them.

## Two guards fired and neither was enough

This is worth recording because it is the reason the blow-out looked survivable in the log.

- Cert-name discovery **refused** `fijiairways.com`, with the right reason: "a brand-token substring
  is not ownership."
- The per-domain budget **rolled back** `atlanticairways.com` and `fijiairways.com`.

Both of those cap the blast radius of a bad token. Neither stops one. A per-domain budget turns
"all of the airlines" into "some of the airlines", which is not a different kind of answer.

## The rule already existed

From `CLAUDE.md`, carried since the abakus incident in August:

> **A brand token is an anchor only if it is RARE.** Test rarity against the index, never against
> intuition — the engineer who picks the token speaks the language and cannot hear that it is a
> dictionary word. [abakus = abacus]

It was implemented for certificate **issuer CNs** — `_private_ca_ok()` asks
`api.count('ssl.cert.issuer.cn:"…"')` and refuses an issuer that signs more than `PIVOT_MAX_HOSTS`
of the internet — and never for the brand tokens themselves. The rule was written down, obeyed in
one place, and the other place was never revisited. Defect class 32 in spirit: the doctrine had two
homes, code and prose, and only one of them was kept current.

## Why the obvious fix is the wrong fix

`_TOKEN_NOISE` already exists — a list of legal-form and filler words that may never become tokens.
Adding `airways` to it makes this run green in one line.

It is still wrong, for three reasons:

1. **It does not generalise.** `airlines`, `bank`, `banca`, `motors`, `pharma`, `telecom`,
   `logistics`, `seguros`, `energia`, `holdings`, `clinic` — every industry word in every language
   we have not yet had a customer in. We would learn each one the way we learned this one: from a
   delivered deck.
2. **It cannot be completed even in principle.** The S-KON recall depends on the token `kontor`, an
   ordinary German noun, and rightmart's on `rightmart`. A word list would have to classify two
   dictionary words differently according to which customer we happen to be assessing. That is not
   a list, it is a measurement wearing a list's clothes.
3. **It is precisely the failure mode the abakus lesson names.** The engineer choosing the token
   speaks the language and therefore cannot hear that the word is common. My own instinct on
   reading this log was "add airways", which is the instinct the rule exists to override.

## What was built

### Ask the index the same question the gate asks

`_owns_apex()` matches a token as a **substring of a registrable label**. Shodan's `hostname:`
filter is a substring filter. So the measurement is the gate's own operation, run against the whole
index and faceted by domain:

```
GET /shodan/host/count?query=hostname:airways&facets=domain:100
```

and the answer that matters is **how many distinct registrable apexes carry this token**, not how
many hosts. `airways` saturates the facet; `kenyaairways` returns one or two. `TOKEN_MAX_APEXES`
defaults to 8. The count endpoint consumes no query credits, and there are typically one to four
tokens in a run, so the cost is a handful of free round-trips.

Choosing a host-count threshold instead would have been wrong: a large customer legitimately has
thousands of hosts spelling its own brand. Distinct apexes is the quantity that distinguishes "one
organisation, many hosts" from "many organisations, one word".

### UNKNOWN is never a pass, but it is not symmetric either

Defect class 1: a check that cannot see its subject must not answer. `_token_apex_spread()`
returns `None` for the spread when the key is absent, Shodan refuses, the request fails, or the
domain facet comes back empty — and it names which, because a 403 and a timeout need opposite
repairs. A measured **zero** is a different thing and is treated as a measurement: nothing in the
index spells the token, so it cannot drag a stranger in.

On UNKNOWN, `anchor_tokens()` splits by how the token was obtained:

- **A name keeps its anchor.** The squashed seed label is what the operator typed. A single-word
  organisation name (after noise removal) is that organisation. Neither is a guess the engine made,
  so neither loses anything when Shodan is unreachable — today's behaviour is preserved exactly.
- **A fragment does not.** `airways` is one word of "Kenya Airways"; the customer is the
  conjunction, and dropping half the identity to match on the remaining half is a scope-widening
  guess the engine invented. An unjustifiable widening gets refused, with the narrowing announced.

That asymmetry is the engine's standing trade-off, applied at the right grain: a narrow estate is a
recall bug, a wide one puts strangers in a customer's deck.

A **measured-shared** verdict overrules the name rule in both directions. `kenyaairways` will never
measure shared, but `shell`, `apple` or `delta` as a seed label can, and when the index says so we
believe the index rather than the fact that someone typed it.

### One set, five consumers

The Kenya log shows five distinct paths turning `airways` into an ownership claim, and the deck
needed only one of them to stay open. They read their tokens from three different places, which is
why this had to be fixed at derivation rather than at any one gate:

| Consumer | Reads | The line in the Kenya log |
|---|---|---|
| CT / SAN / DNS adoption (`_owns_apex`) | local `btoks` | `owned domain (CT): api-des.qatarairways.com` |
| cert-name discovery | `ident["brand_tokens"]` | `cert-name discovery: ita-airways.com — OWNED` |
| cert-subject-O pivot (`_brandish`) | `ident["brand_tokens"]` | `cert subject-O pivot` |
| whois-org pivot (`_brandish`) | `ident["brand_tokens"]` | `whois-org pivot on org:"Bamboo Airways": +10 hosts` |
| host attribution (`_corroborates`) | `_brand_tokens(ident)` | hosts kept whose whois-O merely contains a token |
| the FP auditor's context | `ident["brand_tokens"]` via `run_assessment.py` | — |

`autodiscover()` now derives candidates, partitions them once with `anchor_tokens()`, and publishes
both halves: `ident["brand_tokens"]` is the anchor set and `ident["brand_words"]` is the refusals
with reasons. Every consumer above is fed from those two values.

### The hole the test found

`_brand_tokens(ident)` is a deliberate second home: it re-derives from the ident block, including
domains discovered mid-sweep, which `_brand_tokens_from()` cannot see. The two agree on what a
token *is* — except that this one **splits** a label where the other **squashes** it. For
`kenya-airways.com` that means `{kenya, airways}` here and `{kenyaairways}` there.

So subtracting the refusals without union'ing the anchors emptied the set completely for every
hyphenated seed. That is not a cosmetic difference: an empty token set makes `_private_ca_ok()`
refuse every pivot with "no brand token known for the target" and removes the corroboration test
altogether. A precision fix would have shipped as a silent recall collapse for a whole class of
customer.

Found by the assertion `"kenyaairways" in R._brand_tokens(_ident_gated)`, which was written as an
afterthought to check for collateral damage. The fix is to union the anchors in before subtracting
the words, so the two homes agree by construction rather than by coincidence.

### The narrowing is said out loud

A token refused as an anchor makes the estate smaller on purpose, and an operator who asks "where
are the rest of their domains?" should not have to read the engine to find out. Every verdict is
printed with the number behind it:

```
[auto] brand token candidates: airways, kenya, kenyaairways
[auto] brand token 'airways' REFUSED as an ownership anchor — 100 distinct apex(es) (facet
       saturated) over 41234 host(s). It is a word, not a brand: matching it would adopt other
       organisations that merely spell it.
[auto] brand token 'kenyaairways': ANCHOR — 2 distinct apex(es) over 31 host(s)
[auto] brand tokens: kenyaairways
```

and `ident["brand_words"]` is carried into the run summary alongside `denied`, so the deck builders
and the LLM prose can state the reason rather than rendering a confidently small estate.

## Mutation proof

Baseline green first (class 14), then five mutations, each restored byte-for-byte and the file
hashed afterwards:

| Mutation | Result |
|---|---|
| `verdict = n <= TOKEN_MAX_APEXES` → `verdict = True` | caught |
| unmeasured fragment waved through (`elif t in whole` → `elif True`) | caught |
| `_brand_tokens()` stops subtracting the refusals | caught |
| the measurement asks `ssl.cert.subject.cn:` (a token field) instead of `hostname:` | caught |
| a missing domain facet scored as rare instead of UNKNOWN | caught |

The first one is worth noting: it survived the first run of the harness. Every partition test
injects `rarity=`, so the one line that compares a measurement against the threshold was never
executed — defect class 3, a check that cannot fail. The test now exercises `_token_rarity()`
itself, at the threshold and one past it.

`hermes-skills/shodan-assessment/scripts/test_brand_rarity.py`, wired into `python ship.py --test`
beside `test_recall.py` and `test_ca_pivot.py`, because the precision half and the recall half of
this gate pull against each other and neither may be "fixed" alone.

## Not done

- **The nine adopted apexes are in the delivered Kenya Airways deck.** Nothing here retracts an
  artifact that already exists; the run has to be repeated.
- The rarity verdict is not cached across runs. Each assessment re-measures its own tokens. Tokens
  recur across customers in the same industry, so a small persistent cache would save round trips —
  but it would also pin a verdict past the point where the index moved, so it is deliberately left
  out until there is a reason.
- `_brand_tokens()` and `_brand_tokens_from()` remain two homes for deriving a token, reconciled by
  a union rather than merged. Merging them means giving `_brand_tokens_from()` sight of
  mid-sweep discoveries, which is a larger change than this incident justifies.
