# Where the inference cost comes from, and why the report could not say (6 Dec 2026)

The operator asked three questions: where is the cost coming from, is the cost correct, and give a
full deep dive on every place the four models are used. Answering the third one honestly is what
revealed that the first two had been unanswerable all along.

## 1. The question behind the question

`cost_report.py` prints a table headed WHERE THE FOUR MODELS ARE USED, joins `llm_meter`'s
per-caller rows to the `MECHANISMS` dictionary, and ends with a TOTAL. The operator was comparing
that total against a prepaid balance draining by roughly $1.50 a day and asking which number was
lying.

Neither was. They measure different sets.

`llm_meter` is called from inside `enrich._call`. That is deliberate and it is the right place: one
chokepoint, per-direction pricing, `allow()` checked before the request, unknown models priced at
the dearest rate we know. But it means the meter can only see calls that go *through* that
function. Anything that POSTs to `https://inference.do-ai.run` itself spends real money on the same
key, contributes to the same invoice, and appears nowhere in that table.

Its absence rendered as a zero rather than as a gap. That is defect class 1 one level above the
ledger bug of the same morning: a check that cannot see part of its subject, reporting innocence
about the part it cannot see. And class 3, because nothing those files could have spent would ever
have changed the total.

## 2. What the scan found

Derived by walking the tree (class 35 — a hand-written list of unmetered callers is wrong the
moment somebody adds the fifth one), excluding `jobhuntwow-app` because it is a separate project
with its own key and its own ship command:

| call site | metered | runs by itself |
|---|---|---|
| `webapp/backend/app/assistant.py` | **no** | yes — one call per question asked in the app |
| `cassandra-bot/cassandra_bot.py` | **no** | yes — one call per Telegram message |
| `patchwatch/patchwatch.py` | **no** | yes — every ~3 days, 500 output tokens |
| `patchwatch/provision_patchwatch.py` | **no** | yes — the installer |
| `diagnose_engine.py`, `modelcheck.py`, `probe_models.py` | no | no — operator-run, one token each |
| `enrich.py` (the chokepoint), `model_watch.py`, `model_probe.py`, `author_geopol.py` | yes | — |

Four spend unattended. Three of those are negligible by construction. The two that are not are the
two assistants, and they share the shape that matters:

- `assistant.py::_post_model` and `cassandra_bot.py` both send `max_tokens` 1200 by default.
- Both prepend fetched web pages to the prompt (`gather_research`, `_fetch`, `_ripe_footprint`).
  A single turn is therefore thousands of **input** tokens, not hundreds.
- Neither calls `llm_meter`. Neither calls `allow()`. So no budget stops them and no report
  attributes them.

That is the one shape that can drain a prepaid balance while a ledger of assessment runs honestly
reports cents. `MECHANISMS` even carried an `"assistant"` row, describing a mechanism the
architecture could never have attributed — the table promised an answer it could not deliver.

## 3. What this does and does not prove

It does **not** prove the assistants caused the December top-ups. Nobody has measured their call
volume, because the only instrument that could was blind to them. Saying "it was the assistant"
now would repeat the mistake of the three wrong root causes already corrected this month
(shipping cadence, the Shodan key, "your own testing" — the last of which was rows this report had
manufactured itself).

What it proves is narrower and more useful: **the total was never the bill.** It is a floor. Until
the two assistants go through `enrich._call`, the honest reading of any reconciliation is
`metered ≥ $X, unattributed = UNKNOWN` — and the number the operator was told to compare against
his bank statement was the wrong side of an incomplete equation.

The invoice remains the primary evidence (November: three keys named, every model priced to the
token, $2.34 for the month — DO itemises per key and per model, which this project's own notes
once denied). `DO_API_TOKEN` is still absent from all three compose-fed homes, so
`RECONCILIATION: not possible` stands and `spend_watch`'s unattributed-spend alarm has still never
been able to fire.

## 4. What was built

- `cost_report.llm_call_sites()` / `unmetered_spenders()` — the scan, derived from the tree.
- `render_unmetered()` — printed **by** `render_mechanisms()`, never behind a flag, because a
  table that is incomplete without it must not be printable without it.
- The total is now labelled a FLOOR in the output when any unattended unmetered site exists.
- `tests/test_unmetered_spenders.py` — eight properties, including the recall ones: a file that
  only reads the config is not a spender, the chokepoint itself is never reported as the gap, and
  an operator tool is not reported as a daily cost.

## 5. Next, in order

1. **Route both assistants through `enrich._call`** with `as_caller("assistant")` and
   `as_caller("cassandra")`. That is what makes the question answerable at all; everything else
   here is bookkeeping about not being able to answer it.
2. Then re-run the report. If metered total still falls far short of the balance delta, the gap is
   real and belongs in a letter to DigitalOcean with per-key itemisation attached.
3. `DO_API_TOKEN` — the one irreducible human step. Without it there is no reconciliation and no
   alarm.
4. `enrich.MODEL_TOK_S` keys are `deepseek / gemma / llama / kimi` while the live chain is
   `deepseek / openai-gpt-oss / mistral / kimi`. Two of four chain models fall through to the
   default throughput silently (class 37). Measure them or flag the fallthrough out loud.

## 6. The format rule that came with the question

Standing instruction, same message: every reply and every release note is three buckets — FIXED,
NEW, NEXT. One line each. An empty NEW is normal and padding it is the noise the rule exists to
remove; a NEXT item must come from something measured, never from "monitor this". The release-notes
prompt now specifies exactly that JSON shape and the renderer prints `none` rather than letting an
empty bucket vanish, because a heading that disappears leaves the reader unable to tell a skipped
bucket from an empty one.

## 7. Later the same day: every project, the right period, and a daily alarm

The operator: *"we definitely need mechanism to count all our projects that are using the DO
serverless, and for now I still do not have answer to any of my finops questions"*, and then
*"every day ... end of day correlation between what we used and what DO is counting ... to be sure
we are not being overcharged or there is no hack that is using our Serverless DO LLM"*.

### What measuring found before anything was built

- **jobhuntwow shares the key.** `OPENAI_API_KEY` and `DO_INFERENCE_KEY` are twins
  (`set_secret.TWINS`, sha256 `b4bb02748df6`). A comment in `cost_report.py` said jobhuntwow had
  "its own key"; it was corrected.
- **A retired project can still hold the key.** Retiring a site removes its proxy route; it
  does not stop its container or remove the key from its env. The inventory reports every
  container that holds the key, running or stopped, and whether it publishes a public port.
  (A retired project's names were removed from this record on 6 Dec 2026 at the operator's
  request. It was also removed from `perseus.py`'s rollout, which would otherwise have redeployed
  it, and from both fleet lists. Its `estate.RETIRED` entry stays: that is what keeps it off the
  proxy. klimaanlage-preise.de followed the same day on the operator's word: out of the rollout,
  the client targets, both fleet lists and the Perseus hub's Loki selectors. Two tests derived
  from `estate.RETIRED` now fail the build if any retired site is back in the rollout or on a
  fleet page; both were proved by putting Klima back.)
- **The only DigitalOcean API token found was a personal access token** of unknown scope, kept
  outside the repo. It was copied to the gitignored `.do.env` on the operator's PC so the billing
  reader can run, and put in no container. It should be replaced by a read-scoped billing token.
- **The sandbox cannot reach `api.digitalocean.com`** (allow-list). The DO numbers therefore come
  from the first run on the operator's PC, not from this session. Nothing here states them.

### Three defects in the existing reconciliation

1. **The project list was a list** (`KEY_VARS`, three containers). Replaced by `estate_inventory()`:
   `docker inspect` on every container, running or stopped, fingerprinting the key ON the droplet.
2. **The periods did not match** - DO's calendar month against a rolling 30-day meter, so the gap
   described when we started looking (class 31). Both sides are now summed from the first of the
   UTC month, from per-day figures.
3. **One project's meter against a shared key.** Every `evt=llm_call` (jobhuntwow) and `evt=chat`
   (Cassandra and any other project) in every events log a container mounts is now counted, by service and
   model. Paths come from the mounts, never a guessed volume name (class 39).

### Four verdicts

`MATCH` · `EXPLAINABLE` (the gap fits inside what our own unpriced callers could have spent - a
blind spot, not a thief) · `UNEXPLAINED` (DO charged more than all of that - the alarm) ·
`UNKNOWN` (never a pass). `--reconcile` exits 0 / 0 / 3 / 2.

### Why the daily check is off-box

It runs off the box so it still runs when the box is down. The same token is also installed into
colt-web, as ship.py has done since 1 Sep 2026 for the spend watcher's account-wide half; that
mechanism existed all along and fired for the first time on 6 Dec, when a token was found locally.
The operator chose to keep the existing token rather than mint a read-only one (7 Dec).
`.github/workflows/finops-daily.yml` runs the operator's own
`cost_report.py --reconcile` at 06:20 UTC with the token as an encrypted GitHub secret and the
deploy key CI already holds. Any non-zero exit fails the run and GitHub emails the owner.
`ship.py` uploads the secret from `.do.env` when the repository lacks it (`ci_key.push_value`,
bytes on stdin) and prints the verdict on every ship, never fatally.

Proven: 33 tests, 12 mutations caught. One first ran MISSED - deleting the `evt` filter changed
nothing, because the byte prefilter in front of it already dropped the fixture's line (class 13).
The fixture now carries a line that survives the prefilter.
