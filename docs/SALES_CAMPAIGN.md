# Sales campaign

Menu "Sales campaign" on herkos.net, below Admin, for every colleague at s4biz.io. The machine finds
companies that can become partners, proves who decides there, writes, waits and listens. A person
starts it, approves the first texts, presses Send on LinkedIn and answers people.

## Before the first email (once)

1. **Admin:** allow reading the mailbox of the person who sends. Without it nobody would hear a "no",
   so the campaign refuses to start.
2. **Rules, My mailbox:** the person switches on the own mailbox. Nobody can do it for somebody else.
3. **Rules, Limits:** the postal address that stands below every email.
4. **Rules, Test the web search:** one real question for one cent.
5. **People:** upload the LinkedIn contacts (ZIP or Connections.csv).
6. **Campaigns:** name, countries, kinds of companies. Then Start.
7. **Emails:** read and approve the first 20.

## What runs, and when

| Step | How often | File |
|---|---|---|
| New names: own contacts, web search, list of networks, by hand | every 10 min when few are left | `finder.py` |
| Check of one company, 100 points, A from 70, B from 50 | one a minute at most | `finder.py`, `rules.py` |
| Three people: owner, head of sales, partners or product | after the check | `people.py` |
| Letters, 4 at most for a company | after the people | `writer.py` |
| One email per mailbox, Monday to Friday 7 to 16 UTC | a pause of 4 min and more | `mailer.py` |
| Answers and returned mails | every 5 min | `mailer.py` |

Everything is in `webapp/backend/app/campaign/`. Tables start with `sc_` and lie in `colt.sqlite`, so
the normal backup carries them.

## Two kinds of campaign

**Find partners** is described here. **Security notices** warn companies that show a flaw attackers use now: `docs/CVE_RADAR.md`.

## The country decides the way

| Way | Countries today | What happens |
|---|---|---|
| email at once | GB IE FR SE FI EE LT BG US TH AO | up to four emails, day 0, 5 and 12 |
| company address first | BE NO PT KE NG SA AE | only the general address |
| one question first | ZA IL | one short question, nothing without a yes |
| only after a yes | all others, for example DE AT CH NL IT ES PL | no email. LinkedIn without an offer, and the page `/partner-news` |

This list is our reading of the rules and no legal advice. A line is changed on the page Rules, with a
note who checked it. A country nobody wrote down is closed.

## Eight questions directly before every email

Did they ever say no? Is it a customer, partner or registered deal? Did we write to them in the last 90
days, from this mailbox, for any reason (the mailbox itself is asked, so letters of jobhw.org count too)?
Did this person get something lately? Does the country allow it? Is the person proven? Is the text checked
and approved? Is there room today, and is the mailbox healthy? An answer that can not be read means: wait.

## Brakes

- New people a day and mailbox: 5, 10, 15, 25 in week 1, 2, 3, 4.
- 3 returned mails and more than 5 % in a week: no address is guessed any more, nothing leaves.
- A complaint: the mailbox pauses, the country closes, a mail goes to the operator.
- Money: 1.50 dollars and 120 searches a day for the campaign, inside the platform's daily AI budget.
- An email whose outcome is not known is never sent again.
- One button stops everything (Rules).

## What is kept

Contacts without email addresses. People we never wrote to: 180 days. A year after the last contact people,
letters and answers are deleted. The stop list holds hashes only. The page `/privacy` says the same.

## Parts from jobhw.org

`campaign/jobhw/` holds five files of jobhw.org, unchanged: contacts, web search, people graph, roles and
addresses, website of a company. Line 1 of each is its passport. `tests/test_campaign.py` fails when one was
edited here. To change one: change it at jobhw.org, then copy it again. Our own three roles are set in
`people.py`; the models are `enrich.MODELS`, no new one.

## Tests

`tests/test_campaign.py` goes from an empty database to a card in the pipeline with an injected Google and an
injected search. The page: `webapp/frontend/tools/campaign_fixture.json` feeds the language audit.
