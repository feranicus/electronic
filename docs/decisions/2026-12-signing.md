# Document signing on the test platform, awake only while it is used (28 Dec 2026)

**Asked:** NDAs and agreements signed online, open source, light; on the test platform, "not all the time but only when needed".

**Off is not possible, asleep is.** A signing link stays in a stranger's mailbox for a week. With a switch he meets a dead page. So a web
front (Caddy) and a waker (`deploy/sign/agent.py serve`) always run, everything else starts on the first visit and stops after an hour.
The page wakes it from JavaScript, because every new certificate is public within minutes and scanners come for it.

**Why Documenso.** One container and Postgres, signs PDFs with a certificate and a time stamp, OpenID Connect without a paid licence. It
signs in through `crmgate`, which now knows two clients; a code and a token belong to the client they were made for.

**Mail.** DigitalOcean closes SMTP. `mail.js` runs on the Node inside Documenso's own image, takes SMTP on the private network and gives the
message unchanged to the Gmail API.

**Not on production:** it had 72 MB of free memory at its lowest point in the week before.

**Tried before the first deploy:** the real Caddy 2.11.9 with the real config and waker (asleep, start, ready, idle stop, no token in the log),
the queries on a real Postgres, the mail part against a small Google, the Spaces signature against botocore. Documenso itself has not run
with it before the first `ship.py --sign`; the install proves health, certificate, mail access and a restored backup before it opens.
`tests/test_sign.py`

**First installation, 30 Dec 2026: "mail: container ... is not running".** The files were put on the server with `umask 077`, so `mail.js`
belonged to root alone. Documenso's image runs as uid 1001 (its Dockerfile, `USER nodejs`), node could not open the file and ended at once.
The certificate had been thought of, the script had not. No test saw it, because each one started node as the owner of the file. Now the two
mounted files are 644 (nothing secret stands in them), a test compares that list with the mounts in `compose.yml` and runs the real script,
and a mail container that ends is quoted with its own log. Production and the release tests were not touched.
