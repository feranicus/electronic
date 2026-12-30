# Herkos Sign: NDAs, agreements and other documents, signed online

https://sign.herkos.net, open source (Documenso 2.23.1, AGPL-3.0, unchanged), on our **test platform**.

## Install, repair, look, stop

    cd "C:\Python SW\Linkedin Scraper"
    python ship.py --sign             install, update or repair
    python ship.py --sign status      awake or asleep, how many documents wait, the last backup
    python ship.py --sign off         backup, then stop everything (open links do not work until it is on again)
    python ship.py --sign restore     the last backup back into the live service

The first run asks for one DNS record at Squarespace (`A`, name `sign`, data `165.245.244.174`), opens the page for it and waits.

## Why it does not bother the tests

Only a small web front and a waker run all the time. Documenso, its database and the mail part start when somebody opens a page
(a short "is starting" page, usually under a minute) and stop after an hour without use. So a link in a mailbox works next week too.
It has the lowest CPU priority. It does not start while a release test has the memory; the page then tries again by itself.
A release test restarts the whole server: somebody who is signing at that moment waits about two minutes and opens the link again.

## For the team

1. Open https://sign.herkos.net and sign in with your @s4biz.io address and the e-mailed code, as on crm.herkos.net.
2. Once, one person: **Organisations, Create**, name "S4Biz", then invite the others. Documents in the organisation's team are visible
   to its members; documents in a personal space are not.
3. Upload the PDF, add the people who sign, put the signature fields on it, send. The other side needs no account.
4. For every document you send often (NDA): **Templates**, once. After that it is two clicks.
5. When everybody has signed, all get the PDF with the audit page. It carries a digital signature and an independent time stamp.

## What a signature here is worth

This is a **simple electronic signature** under eIDAS, with mail link, IP address, time and an unchanged-document proof. It fits an NDA and
most agreements between companies. It does **not** replace:

* a **notary**: transfer of shares in a German GmbH/UG (§ 15 GmbHG);
* a **qualified** signature where the law asks for written form (§ 126a BGB). That needs a paid trust provider.

Adobe Reader shows "signature valid, identity unknown", because the certificate is our own. Which equity papers may be signed here is a
question for the lawyer, before the first one.

## Data

* Everything is in one database on the test platform. Every night: dump, restored into an empty database, rows counted, encrypted, copied
  to DigitalOcean Spaces (seven days and twelve months). A backup that fails sends a mail.
* The key of the backups is derived on production, so it does not die with this server.
* Addresses of signing pages are not written to any log: whoever has the address may sign.
* A new version: Dependabot opens a pull request for `deploy/sign/compose.yml`. After the merge, `python ship.py --sign` takes a backup first
  and then updates.

## When something is wrong

| You see | Do |
|---|---|
| "is starting" for more than three minutes | `python ship.py --sign status`, then `python ship.py --sign` |
| "The server is busy with a test" | wait, usually under 15 minutes |
| No mail arrives | spam folder first; then `python ship.py --sign`, it tests the mail access |
| Port 80/443 cannot be reached | DigitalOcean, Networking, Firewalls: the test droplet needs HTTP and HTTPS inbound |
