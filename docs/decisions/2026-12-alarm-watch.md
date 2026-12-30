# 30 December 2026: the alarm watch, and documents that renew themselves

**Asked:** the leak watch must watch by itself, find patterns before and during big attacks, and send RED ALERT by Telegram and email for any major
company in Europe and Angola. Add Vulnrichment, endoflife.date and dnstwist. Diagram and documents renew at each major change, business and technical.

**Decided**

- The list of companies comes from Wikidata, not from us and not from this repository.
- Every list is loaded whole and compared here. No source learns whom we watch. Shodan sees groups of 50 names, it is our paid source already.
- Red needs a claim, three newspapers, a big wave, or two different PROVEN signs. An unread headline is never a second sign.
- The machine tells us, never the company. "Claimed by", never "hacked".
- Red is told when Telegram AND Gmail accepted it. The table remembers each channel, a failed one is tried again.
- The test server gets `SENTINEL=0` from stagegate.py: it runs the same image with the same bot.
- Business steps: `process.json` remembers what the parts of a step say about themselves. When it changes, DeepSeek writes the step again and code
  checks the words. A person's edit in archflow.py wins again.

**Corrected**

- Angola was "only after a yes" in our country table. That had no source. Law 22/11, article 19, no. 2 a) and no. 6 let a company write to a person
  as representative or worker of a company, with a free way to say no, a list of objections, the origin of the address and the sender's name. Angola is
  "open" now, the source stands in rules.py. Not legal advice.
- The gate was red because a placeholder in a test looked like a key to gitleaks. The same rule now runs in tests/test_secret_scan.py, so the laptop
  says it before GitHub does.

**Measured**

- Wikidata gave up after 60 s for Poland with its own order of steps. With our order: Poland 8 s, Germany 28 s, UK 22 s, Luxembourg 24 s. France: HTTP 502
  once. A country that fails is asked again after three hours, the others go on.
- Wave rule on 129,410 real entries: finds a real campaign (31 in 6 days, usually 0 or 1 a week), quiet for a shop with hundreds a week.
- Before the big December attack that started this work there was NO wave of fake sites. Only the devices under fresh attack were visible.

**Not seen live yet:** the whole pass on the server, the number of warnings a day, the Shodan credits it uses.

## Evening: the road around urlscan.io

What we wanted was not urlscan.io but new sites that use a company's name, in every country. smet.cz publishes every newly registered name of the world each
day (about 380,000, 90 days back) under CC BY 4.0, commercial use allowed, brand protection named as a use. `newborn()` keeps only the names that carry a
watched company's name and a bait (login, payment, parcel, long number), with their day, so it has eight real weeks to compare with. Measured first: the
name alone gave 1,936 names for 41 brands, name plus bait 160, nearly all fraud. The free hosted certificate stream (certstream.dev) did not answer our test. Nine weeks load in the first day, seven days in each pass.
