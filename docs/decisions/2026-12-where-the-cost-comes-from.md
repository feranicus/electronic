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
