# The $5 top-ups: read the invoice first

**6 December 2026.** The operator's DigitalOcean Agent & Inference balance auto-reloaded $5 on
3 December and again on 6 December, after seven weeks of nothing. His read was reasonable:
*"serverless means I pay only for what I use and not stupid overcharging every day for 5 USD just
because DO can do it."*

The November invoice answers it, and it answers it better than any log on our droplet.

## What the invoice actually says

`DigitalOcean Invoice 2026 Nov (7402677-562394176)`, issued 1 December:

| Line | Amount |
|---|---|
| Droplets (2 × s-2vcpu-4gb-amd, 720h each) | $56.00 |
| Droplet snapshots (11 × patchwatch-pre-*) | $12.74 |
| Spaces (250GiB + 1TiB bandwidth) | $5.00 |
| **GenAI Serverless Inference** | **$2.34** |
| Total usage | $76.08 |
| Agent and Inference Credit Applied | −$2.34 |
| **Total due** | **$73.74** |

**Inference for the whole of November was $2.34.** About **$0.08/day**. The €72 card charge the
operator originally asked about is the droplets, the snapshots and Spaces — it has nothing to do
with the model chain.

## DigitalOcean itemises per KEY and per MODEL

This is the part that overturns a standing claim in `CLAUDE.md`. That file said, as an "honest
limit", that *"the five projects share ONE DigitalOcean model access key, so DO's own per-key usage
cannot attribute the invoice."* That is false, and has been for as long as there have been three
keys. The November invoice groups every charge under a **named key**:

| Key | November |
|---|---|
| `Deepseek_kimi_mistral_openai120` | $1.06 |
| `Keycybergod` | $0.70 |
| `Deepseek4added` | $0.58 |
| | **$2.34** |

and inside each key, every model is priced to the token — input, cache-read and output separately,
e.g. `Kimi K2.6 Output tokens (38411 @ $0.004/thousand) $0.15`.

The line was wrong, nobody re-checked it, and it cost real investigation time: two turns were spent
theorising about attribution that the invoice had been performing all along. Defect class 1 applied
to a document rather than a check — a stated blindness that was never true.

## There is no overcharging, and no stranger

Three independent things rule it out:

1. **Every model billed in November is one of ours.** Kimi K2.6, OpenAI GPT-Oss-120B, Ministral 3
   14B and DeepSeek V4.1 Flash 1017 are the current `enrich._FALLBACKS` chain; Deepseek 3.2,
   Llama 4 Maverick and Gemma 4 are the chain we replaced. The September abuse was found precisely
   by the opposite signature — two model ids that appeared in none of our configuration files.
   There are none here.
2. **The charge is itemised to the token at published rates.** $2.34 against roughly 2.1M tokens.
   Nothing resembles a flat daily fee.
3. **A $5 auto-reload is a TOP-UP, not a charge for $5 of usage.** The money becomes balance and
   sits there. The 6 December receipt shows the balance going to **$8.10**, i.e. $3.10 remained
   before the reload. Reading two reloads as "$10 of consumption in three days" overstates it;
   the actual drain is the reload amount minus what is still sitting unspent.

## So what changed between 12 October and 3 December

Two candidate explanations were tested and **both are dead**:

- *"The staging panel and release notes run four models on every ship."* Dead: he shipped heavily
  through November and November has zero top-ups.
- *"The Shodan key was broken so assessments returned nothing to enrich."* Dead: the operator
  states the key problem was created and fixed inside one day (a card decline, repaid the same
  day), which cannot explain seven weeks.

What survives, and what the numbers support:

**November ran at ~$0.08/day. Early December is running at roughly $1.5/day — close to twenty
times higher.** That is a genuine step change in *consumption*, not in billing. The things that
changed in exactly that window:

- The Shodan plan moved to Freelancer around 30 Nov. Before, `plan=oss credits=0` was measured in
  production and the Search API answered 403; after, assessments return real estates. The same
  "test assessment" that cost almost nothing in November now produces findings, and every finding
  is written up by four models.
- The Kenya Airways run on 1 December adopted **eight rival airlines** through the `airways` brand
  token, and enriched their findings as if they were the customer's. commerzbank.de produced three
  decks. One inflated run of that shape plausibly costs more than all of November.

Both point the same way: the spend is ours, it is per-assessment, and it scales with how much
estate the engine finds. The brand-token fix that stops the inflation is written and tested.

**This is a hypothesis with arithmetic behind it, not a conclusion.** December's own invoice lines
settle it, and they are visible during the month on the billing page — per key, per model, exactly
as above. If December shows a key we do not recognise, or a model outside the chain, this document
is wrong and the answer is abuse after all.

## What to do instead of writing to support

Nothing here supports a complaint, and sending one would have been answered with this invoice.
What does help, from DigitalOcean's own documentation:

- **Per-key budgets can pause a Serverless Inference key.** That is a real hard stop, scoped to one
  key, and we already have three named keys to scope it to.
- **Auto-reload is the opposite of a spending cap.** It is on by default when funds are added, and
  it refills on every drop below the threshold. Turning it off is the hard stop; spend alerts alone
  stop nothing.
- Since **18 November 2026** every add-funds event, auto-reload included, issues its own invoice.
  That is why the December top-ups arrived as separate receipts and the October ones did not — a
  visibility change, not a billing change.
- One key per project, VPC-restricted, then regenerate the shared one. Console job.

## Not done

- **December's per-key itemisation has not been read.** It is the one measurement that converts the
  hypothesis above into a finding, and it needs the billing page, not the droplet.

### Postscript: the token was never missing (6 Dec)

`cost_report.py` printed `SKIPPED - no DO_API_TOKEN` and told the operator to mint one. The token
had been deployed in the droplet's env files for months. `_do_token()` searched this process's
environment and three files **on the operator's PC** and nowhere else, so a deployed credential read
as an absent one, the DigitalOcean half never ran, and the reconciliation that would have settled
this on day one was never attempted. Three defects in eight lines: class 1 (it reported its own
blindness as a finding about the account), class 26 (it never said where it looked), and a
prescribed remedy that was the one thing already done.

It now searches the droplet as well, over the ssh this script already opens, reading the paths
DERIVED from `deploy.BOTS_SECRETS` + `deploy.REMOTE` — the same files compose feeds colt-web
through `env_file:`. It names which home answered, and never prints the value (public repo).

**And it asks a second question in the same session, which may matter more:** whether the RUNNING
`colt-web` carries the token. `spend_watch` lives in that process and a container's environment is
baked at CREATION, so a token added to `assess-bot/.env` after the last recreate is present on the
droplet and invisible to the watchdog. If the report says `does NOT carry`, that is the full
explanation for why a >$1.00/day unattributed-spend alarm stayed silent through a $1.50/day drain,
and the repair is to recreate the container, not to mint anything.

`tests/test_do_token_lookup.py`, five mutations, all caught.

**Measured 6 Dec:** the token is in NONE of the three files compose feeds colt-web
(`assess-bot/.env`, `cassandra-bot/.env`, `/opt/colt-stack/.env`), and colt-web — recreated that
morning at 10:37 — does not carry it. So the alarm is genuinely unarmed. The lookup now also
sweeps `*.env` under `/opt` (depth 3) and, if it finds the token in a file compose does *not*
feed, says so by path: "present here, but not where colt-web reads" is a different problem from
"absent", with a different repair.

### Postscript 2: the report was leading with the wrong number (6 Dec)

The operator again: *"except for assessments we have release notes and all the perseus AI SOC is
using also our AI models — it needs to provide deep dive assessment for all of the mechanisms."*

Correct, and the report was actively misleading. It opened with `LIFETIME COST : $3.4069 over 664
assessment(s)` — one mechanism — while the meter underneath showed the biggest single spender was
`perseus-incident`. Over his 30-day window:

| | 30 days | share |
|---|---|---|
| AI SOC (`perseus-incident` + `perseus-rule-review`) | $0.9430 | **50.9%** |
| Customer assessments (`run_assessment`, `enrich`, `author_geopol`, `audit_fp`) | $0.4806 | 25.9% |
| Everything else (release notes + the unlabelled bucket) | $0.4286 | 23.1% |
| **Total** | **$1.8522** | $0.0617/day |

The AI SOC costs twice what assessments do, and the report had no section that said so.

**And 18% of it had no mechanism at all.** `enrich._caller()` falls back to `__main__.__file__`,
which is right for a script and useless inside a long-lived server: every in-process mechanism —
shield panel, attack digest, dealreg panel, assistant, in-app release notes — recorded itself as
**`uvicorn`**, $0.3413 of $1.8522 attributed to "the web server".

`enrich.as_caller(name)` is now the one home for that label (perseus had hand-rolled the same
stash/set/restore idiom twice; a third copy is how the pop-versus-restore asymmetry gets quietly
wrong). The five in-process sites use it, so the next deploy splits that bucket by mechanism.

`cost_report.py` gained a `WHERE THE FOUR MODELS ARE USED` section printed **before** the
assessment ledger: every mechanism with calls, cost, cost/day, share, and **what fires it** — a
cost without a trigger cannot be acted on, and "every 10 min (144/day)" is what explains a steady
daily drip. The join runs over the METER's rows, never over the description table, so a spender
nobody has described is printed as UNKNOWN rather than dropped.

`tests/test_mechanisms_report.py`, four mutations, all caught.

### Postscript 4: the report was manufacturing the history it reported (6 Dec)

The operator: *"I hadn't made any assessments today. According to my colt bot the last assessment
was done on 02/12 and it was done by me. So what kind of 50 assessments are we talking about?"*

None. He made none. The report created them.

`cost_report.py` ran `--backfill --snapshot` on **every** invocation, two lines under a docstring
promising it "reads it READ-ONLY ... it changes nothing on the droplet". And
`cost_ledger.backfill_from_events()`, whose docstring said *"idempotent -- re-running never
double-counts"*, contained:

```python
ts = float(ts or 0) or time.time()
```

An `assess_done` event with no usable timestamp was given **the moment the backfill ran**. The
dedupe key is `(ts, company)`, so such a row could never match an existing one and was re-inserted
every single time — dated **today**, because `day` comes from the same invented timestamp.

Three of his report runs, with no assessments in between:

| run | lifetime | "today" |
|---|---|---|
| 10:21 | 639 | 25 runs, $0.0949 |
| 10:55 | 664 | 50 runs, $0.1898 |
| 11:54 | 689 | 75 runs, $0.2848 |

Exactly **+25 per run**. The 11:54 output names them outright: `honda`, `Volkswagen AG`,
`renishaw.com`, `aok.de`, `co.uk`, all stamped `2026-12-06 11:54`. `honda` is the example the
backfill docstring gives for *pre-ledger* history; `Volkswagen AG` is ship.py's sample command.
Ancient undated events, re-dated to now.

**And the assistant made it worse, twice.** It told him to run `cost_report.py` repeatedly during
a spend investigation — each run adding 25 rows — and then read those rows back to him as "50
assessment runs today, that's your testing". He had to produce his own Telegram log to refute it.
A measurement tool that mutates its subject (class 1), reporting numbers nothing could contradict
(class 3), used as evidence about the very thing it was corrupting.

What changed:

- **No invented timestamp.** An undated event is SKIPPED and COUNTED, and the count is printed. A
  row dated "whenever somebody ran the report" is indistinguishable from real work.
- **The report is read-only by default.** `--backfill` is an explicit one-off; `--snapshot` too.
  The instrument you reach for *because* the numbers look wrong must not change the numbers.
- **`--duplicates`** finds the re-inserted rows (exact match on company + cost + all four severity
  counts + `total_ms`, keeping the earliest), reports how much lifetime cost is overstated, and
  deletes only with `--apply`. Dry run by default: these are the operator's books.
- **ship.py reports the count** every ship, never removes.

Scope of the damage: assessment COUNTS and lifetime COST in `cost_ledger.sqlite`. It does **not**
touch `llm_meter`, which records actual model calls at `enrich._call` and is the number the spend
investigation rests on. The meter's picture is unchanged: ~$0.06/day measured against a balance
draining ~$1.50/day.

`tests/test_cost_ledger_backfill.py`, five mutations, all caught — including re-introducing the
`time.time()` fallback.

### Postscript 3: the fix wrote garbage into a credential file (6 Dec)

Changing `_do_token()` from returning a string to returning `(token, source)` broke a caller I
never looked for. I derived the call sites from **one file** instead of the repo — class 35, in a
change whose whole subject was deriving things properly — and missed `ship.py:828`:

```python
_tok = _cr._do_token()          # now a 2-tuple, and a tuple is TRUTHY
...
_ss.run('DO_API_TOKEN', _tok)   # writes str(tuple) into assess-bot/.env
```

So the operator's `assess-bot/.env` — the file `deploy.py` ships to the droplet — acquired

```
DO_API_TOKEN=('', 'not in any of <stack>/assess-bot/.env, ... on the droplet')
```

126 characters of Python repr, one green ship away from production. His ship failed at the unit
suite, which is the only reason it stopped there. The line was removed by an atomic rewrite that
left the other 55 lines byte-identical; measured afterwards: 25 keys, no `DO_API_TOKEN`, no
malformed keys. No real token was lost, because none had ever been in that file.

Three further things it exposed:

1. **The gate phase could have opened an ssh.** `do_tests()` is asserted by AST to make zero ssh
   calls and runs in CI with `--network none`; the droplet fallback would have sat inside it.
   `ship.py` now calls `_do_token(allow_remote=False)`, and a test pins that rather than a comment.
2. **The suite was machine-dependent.** All eight failures were green in a Linux sandbox and red on
   Windows, because no `assess-bot/.env` exists in the sandbox: the local branch returned first on
   his box and the remote stub was never reached. A fixture that reproduces a different condition
   on each machine is a test of the machine (class 19 + class 12). `_local_env_candidates()` is now
   a function the fixture empties, with one test that exercises the real branch so it cannot rot.
3. **`set_secret` wrote it without looking.** "A credential nobody can read back must be proven
   before it is written" already existed as `VALIDATORS`, but that asks the *vendor* and only for
   keys that have one. `credential_shape()` now runs first for every name and refuses what is
   obviously not a secret — whitespace, parentheses, commas, quotes, a non-string. It carries **no
   length or alphabet rule**: a first draft had a 12-character floor, which both invented a format
   and pre-empted the vendor check that actually knows whether a key is real, and an existing test
   caught it. The refusal says *BUG IN THE CALLER*, because that is what it is.

Five mutations, all caught, including both halves of the ship.py call.
- The `cost_report.py --whodunit` verdict bug found alongside this is fixed and mutation-proved in
  `tests/test_whodunit_verdict.py`; it had named the jobhuntwow proxy as the spender on the
  strength of twelve GET probes.
- `spend_watch` alerts above **$1.00/day of unattributed** spend and the account has been burning
  ~$1.5/day since 3 December without paging. Either the meter is attributing it to us correctly, or
  the watchdog is blind. Unresolved, and worth settling next.

## 19 Dec 2026: UNEXPLAINED was a price table, not a thief

The reconciliation read UNEXPLAINED: DO's AI line $29.58, our measurement $5.17, a gap of $24.41
against a $23.22 ceiling. DigitalOcean's own line items put $20.79 of it on DeepSeek V4.1 Flash
1017, the chain head of BOTH projects, and cybergod's meter accounts for $1.10 of all models.

The cause was one missing row. jobhw.org's head moved to `deepseek-v4.1-flash-1017` on 8 Dec in
`llm.py` and never reached `llm_events.RATES`, so every answer, driver, extract, content and chat
call was written `priced: false`. The bill check discarded those lines from the measurement and
counted them as blind calls at a 1,200-token ceiling, although each one carried the API's own token
counts. Two more rows were wrong against the invoice (kimi-k2.6 at a third of its price,
mistral-3-14B at half its input price).

- jobhuntwow `llm_events.RATES`: the head added, kimi and mistral corrected, all from the invoice.
  `tests/test_model_rates.py` DERIVES every model jobhw.org can call from `llm.py` and fails on any
  without a rate.
- `cost_report.py`: three kinds of call, never blended. Priced by the caller = measured. Tokens but
  no price = priced from the tokens with `model_watch.PRICES` (snapshot suffix matches its product).
  No usage block (a stream) = the only blind call, and no longer a measured $0. The verdict now
  prints spend **by project**.

## 19 Dec 2026: "the chain is effectively 2 deep" was the probe, not the chain

`model_watch.probe()` asked every chain model for the WHOLE estate inside a 60s timeout. kimi is
held to a feasibility ceiling (700 tokens at its measured rate), so it was cut mid-JSON
("Unterminated string"). Production never asks that: the serial call is skipped when it cannot
fit, and each shard is sized to the model. The probe now builds its request with
`enrich_parallel.shard_prompt()` and judges it with `shard_collect()` (one home for both, shared
with production), sized by `findings_that_fit()` and given the shard slice, and it names the
failure ("1/2 ids; missing H2", "unparseable after N tokens", "no findings[]; keys: ...") where it
used to print `contract-invalid`. mistral-3-14B's real reason is unknown until the next run prints it.
