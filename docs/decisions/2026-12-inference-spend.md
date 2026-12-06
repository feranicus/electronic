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
- The `cost_report.py --whodunit` verdict bug found alongside this is fixed and mutation-proved in
  `tests/test_whodunit_verdict.py`; it had named the jobhuntwow proxy as the spender on the
  strength of twelve GET probes.
- `spend_watch` alerts above **$1.00/day of unattributed** spend and the account has been burning
  ~$1.5/day since 3 December without paging. Either the meter is attributing it to us correctly, or
  the watchdog is blind. Unresolved, and worth settling next.
