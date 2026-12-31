# When something breaks: the root cause report

Operator's rule, 23 Dec 2026: every break ends with a full root cause analysis (RCA) as an HTML report. Not a
sentence in chat.

A break is: a site, bot, database or backup that stopped working, data lost or at risk, a ship that reported success
while something was down, **every `ship.py` that ended red, was refused or was cancelled**, a false alarm, and every mistake of
Claude that cost him a run. He never has to ask for the report. (Until 31 Dec 2026 this page said "a gate that refused a
release and changed nothing is not a break". So he got no report for a refused release, and had to ask twice.)
A gate that found a real fault in new code before it left the PC gets a short report with the same sections.

## The order

1. **Evidence before repair.** A repair destroys it. `python ship.py` (or `--databases` in an outage) saves the
   state, first trouble and last log lines of any broken database to `rca-reports/<date>_evidence_<name>.json`
   before it touches it.
2. **Restore service.** Known repair, else rollback, else restore from the last proven backup into a NEW volume.
   The damaged volume is kept until the report is closed.
3. **Write the report** the same day: `rca-reports/<YYYY-MM-DD>_<what>.html`.
4. **Ship the prevention** in the same change, each item with a test that fails without it.
5. **Close it** with the measurement that shows service is back: the page a person opens, not a health address
   (23 Dec 2026: the CRM was called repaired while every page answered 500). Until then its status is OPEN.

`rca-reports/` is gitignored. This repository is public and the reports name internals.

## What the report contains

| Section | What must be in it |
|---|---|
| Header | what broke, status (OPEN / CLOSED), start, detected, restored, duration, who noticed |
| In short | five sentences a non-engineer understands: what, why, impact, what is fixed, what is still unknown |
| Impact | who could not do what; data lost, at risk, or safe, with the last proven backup and its row count |
| Timeline | UTC times, each row with its source (log file and line, or the probe) |
| Cause chain | the five whys, each step marked PROVEN, LIKELY or UNKNOWN |
| Other explanations | every alternative considered, what speaks for and against it |
| What let it happen | missing guard, missing alert, misleading message, human or AI decision |
| Our own part | if our change, script or advice contributed, it says so by name |
| Fixed | what changed, in which file, and the test that holds it |
| Still open | what is not known or not protected, and what will settle it |
| Evidence | the raw lines the conclusions rest on |

## Rules for the words

- PROVEN needs a log line or a measurement. "It fits" is LIKELY. No LIKELY step is written as a fact.
- An outage starts at the last proof that it worked and the first proof that it did not. If those are far apart,
  give both times, never a guess in between.
- Correct earlier statements that turned out wrong, by name.
- No secrets, no customer data, no passwords in the report.

## Before any change that touches data

1. Backup, copied off the server.
2. Prove it: restore into a throwaway container and count every table.
3. Check free disk. Production stops building under 4 GB (`critfix`), 3 GB (jobhw.org, s4biz.io).
4. Change one thing. Know the way back before starting.
5. Verify the data, not just the container: tables readable, the site's own health page answers 200.
6. No proven backup means no change. There is no flag to skip it.
