# 2026-12-29: the sales campaign, and why it is built like this

**The order:** "impement everything in code for the sales campaign for herkos.net ... reuse as much code as
possible from jobhw.org project". Design: Sales Campaign white paper v2.0 of the same day.

**Found on the way, at jobhw.org.** Its page said "came back 0" while Gmail held 16 returned mails. The reader
called `tracker.recent()`, a function that never existed. The fault was caught, noted, and every pass ended before
the first mail. So no answer of an employer was read either. Its test called the bounce function directly and
stayed green. Repaired there first, then the lesson was built in here: one pass reads answers and returned mails, a
mail is remembered as seen only AFTER the work, and the test goes through the reader.

**Found on the way, here.** `dealreg_panel.ask` called `enrich._call(model, prompt)`; the signature is `(text, model)`.
Each model got its own name as the question, so the panel could never flag a double registration. Repaired, with a test.

**Decisions**
- Five files are copied unchanged with a passport, not rewritten. What differs lives in small files that carry the names
  the copies import (`autopilot`, `llm`, `llm_meter`, `portfolio`, `settings`) and in `people.py` (the three roles).
- No page of a company is opened by our server. Facts come from the search engine's copy of the page. That keeps the
  promise "not one packet" and removes a whole class of attacks (a model naming an address inside our network).
- The model copies a sentence, the code looks for it on the company's own domain, word for word. No sentence, no points.
- "Did we write to them already?" is asked from the mailbox itself. No second contact book is needed between jobhw.org and
  Herkos: both send from the same mailbox, so the mailbox is the shared truth.
- Reading of answers is a condition for sending. A campaign that can not hear a no must not speak.
- Opening the stop link decides nothing, the button does: mail scanners open every link.
- `campaign.view` and `campaign.work` hang on the company s4biz.io (`roles.ORG_PERMS`), because a partner's sales person
  holds the role `sales_rep` too. Start and rules hang on the two S4biz roles.

**Not seen live yet:** the web search with the key of Herkos, and sending in the name of a colleague's mailbox. The page has a
button for the first; the second says by itself when Google refuses it.

**Seen live, 30 Dec 2026.** The web search works with the key of Herkos (2.7 s, 0.013 dollars), the page and its loop run. Three things a
look at the real page showed: the row of tabs had a scroll bar, the list "Before the first email" left out the permission to read the
mailbox, and `sign.herkos.net` asked people to sign in to "Herkos CRM". All three repaired.
