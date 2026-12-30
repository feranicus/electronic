# Herkos: first result in minutes, better result later

Built 30 December 2026. Tested here with replayed data. The first live run is the acceptance test, see the end.

## In one page

| | First result | Deep pass (version 2) |
|---|---|---|
| When | 3 to 7 minutes, somebody waits for it | starts by itself after it, 30 to 60 minutes, one at a time |
| Looks at | certificates, DNS, Shodan, the servers next door | the same with ten times the time, plus the web |
| Asks | nothing | "Did they buy this bank?", "Is this server yours?", each with the sentence and its source |
| Delivers | decks on the page | version 2 beside version 1, list of what is new, one email with a link |

```mermaid
flowchart LR
  A[company or domain<br/>+ companies they took over] --> B[first result<br/>3 to 7 min]
  B --> P[(page: version 1)]
  B --> Q[queue]
  subgraph deep pass, LangGraph
  Q --> W[web search<br/>DeepSeek V4.1 Flash 1214 + Exa<br/>3 questions]
  W --> C[code proves<br/>quote, domain, registry]
  C --> J[Jev reads<br/>the doubtful ones]
  J --> S[Shodan, certificates, DNS<br/>with time]
  S --> K[claim check by code<br/>then a second reader]
  end
  K --> V[(page: version 2)]
  V --> M[email with a link]
  V --> F[questions]
  F -- a yes --> B
```

## Who does what

| Part | Its job | What it may not do |
|---|---|---|
| Code | decides: who owns a server, how severe it is, what is counted | guess |
| Shodan, certificates, DNS, registries | facts | |
| Web search (Exa behind DigitalOcean, on the key we have) | company facts: legal name, purchases, own sites, networks | put anything into scope without proof |
| DeepSeek V4.1 Flash 1214 | asks the web, writes the text of the report | write a fact that the evidence does not carry |
| The other models | write parts, read the parts of others | read their own text |
| Jev | yes or no with a probability: "these servers belong to another company" | write; decide; vote when it is unsure |
| LangGraph | the order of the steps, trying a broken line again | |

One flow of steps, not a group of agents that talk to each other. The steps depend on each other, and
studies find that the gain of several agents gets smaller as the models get better, and that much tool use
makes them slower ([arXiv 2505.18286](https://arxiv.org/pdf/2505.18286)). What can run side by side does: name lookups, parts of the text.

## The three answers about ownership

| Answer | Needs | Effect |
|---|---|---|
| Confirmed | name in the certificate, or a host name that exists today, or the address is registered to the full name, or a person said yes | a finding |
| Owner to confirm | two confirmed servers in the same block of 16, or only an old name | its own slide and a question. Never counted |
| Not theirs | somebody else's name, shared cloud | dropped, with the reason |

**Nearness asks, a name proves.** A company they bought is never added by itself. The makers of such
tools say the same from their side: discovery starts from known seeds, and for a purchase the seeds of the
bought company must be added ([Censys](https://docs.censys.com/docs/asm-secure-subsidiaries-acquisitions-and-mergers)).

## Severity comes from evidence

| Seen | Severity |
|---|---|
| a flaw on CISA's list of exploited flaws on this service | Critical ("confirm" when it was guessed from a version number) |
| a firewall or VPN of a company they took over | Critical, nobody looks after it |
| a firewall or VPN whose family has a flaw on the list, version not visible | High, "check the version against CVE-..." |
| Kubernetes, etcd, Docker management port that names itself | Critical |
| Windows without support behind a web server | High |
| old IKEv1 | High on Check Point, otherwise Medium |

CISA's list is loaded once a day. When it can not be loaded, the last copy is used.

## Delivery: page and email, never to the assessed company

The email goes to the person who started the run and holds a link and three numbers. No finding, no address and no
file: the decks describe open doors, and a mailbox is the wrong place for them. The person decides what the customer gets.
When no independent reader answered, the cover says NOT AUDITED.

## Money and limits

| Limit | Value | Where |
|---|---|---|
| Web search | about 3 searches in 3 questions, own purse `herkos-deep`, $1.50 a day | `campaign/rules.DEFAULTS` |
| Text of the report | as in the first result, a second time | `llm_meter`, the daily limit of the platform holds |
| Jev | $0.042 per million input tokens, answers are free: far below a cent per report | `jev.py` |
| Shodan | one credit per 100 results after the first page; at most 64 blocks of neighbours | `NEIGHBOUR_MAX_BLOCKS` |
| Deep passes | 25 a day, one at a time, 90 minutes at most for the long run | `DEEP_PER_DAY`, `DEEP_WALL_S` |

`DEEP_PASS=0` in the server's `.env` switches it off. Then the first result takes its old, longer time.
Jev has its own key. `python ship.py` takes it from jobhw.org on the owner's PC, nothing to enter. `modelcheck.py` then asks it one question and prints `JEV OK`, `JEV NO` or `JEV OFF`. Without it the reports are read by the other models only.

## Where it lives

- `webapp/backend/app/deep/`: `research.py` (questions and proof), `graph.py` (order), `runner.py` (queue, version 2, letter)
- `hermes-skills/shodan-assessment/scripts/`: `kev.py`, `jev.py`, `places.py`, `claims.py`, `shodan_recon.py`, `audit_fp.py`
- page: `components/DeepPanel.jsx`. Tests: `test_missed_estate.py`, `tests/test_deep.py`
- reused: jobhw.org's `jev.py` and the step runner of `people_graph.py`, the web door and the quote proof of the Sales campaign

## Acceptance, live

1. Run one company whose estate a person has reviewed. Write down: findings a reviewer accepts, findings missed, servers dropped without a reason (must be 0).
2. Compare version 1 and version 2. Answer the questions with yes, run again.
3. A release may not lower these numbers. Collect 10 reviewed companies, then set the limits (block size, Jev's 80 percent) from numbers instead of from feeling.
