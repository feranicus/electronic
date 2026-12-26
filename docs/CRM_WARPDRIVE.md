# The CRM: warpdrive at crm.herkos.net

[warpdrive](https://github.com/sneg55/warpdrive) (MIT, a self-hosted Pipedrive alternative: pipeline
board, deal workspace, contacts and organisations, team permissions) runs on the production droplet
for the team, about 9 people at the start.

## Sign-in: the same as herkos.net and tasks.herkos.net

1. Every request to crm.herkos.net goes through colt-web's gate first (Caddy `forward_auth` to
   `/api/crmgate/check`). With no gate cookie the person sees the herkos.net sign-in: an
   **@s4biz.io** address, the access password, then the 6-digit code emailed to them.
2. After the code the browser goes straight into warpdrive. Caddy skips warpdrive's own "Sign in with
   SSO" page and starts the OIDC flow, which colt-web answers at once because the gate cookie is
   already set.
3. warpdrive verifies a signed (RS256) ID token from colt-web's OpenID Connect provider at
   `https://crm.herkos.net/api/crmgate/oidc`, with discovery, a JWKS endpoint, PKCE S256 and a
   nonce. Google sign-in is off.

Who may enter: @s4biz.io addresses that herkos.net itself admits (`colt_auth`). Disabling someone on
herkos.net ends their CRM access at their next click. The first administrator is the address in
`colt_auth.ADMIN_EMAILS`. Everyone else who signs in becomes a regular user, and roles are managed
inside warpdrive under Settings.

Not gated, on purpose: `/t/open/*` and `/t/click/*` (the open pixel and click redirect in sales
emails, which the recipient opens) and `/api/health`.

## How it runs

| | |
|---|---|
| Compose project | `-p crm` in `/opt/crm` (`deploy/crm/compose.yml`): app, realtime (`ws`), worker, Postgres 16, Garage (files), one-shot migrations and bucket CORS |
| Image | built by `.github/workflows/crm-image.yml` on a GitHub runner from the commit pinned in `deploy/crm/VERSION`, published as a release asset of this repo; the droplet downloads it, checks the sha256 and `docker load`s it. Nothing is built on the droplet. |
| Proxy | `deploy/caddy/crm.caddy` through caddyguard, written only when the gate refuses anonymous requests |
| Files | `s3.crm.herkos.net` -> Garage; the browser uploads with presigned URLs; sandboxed headers |
| Secrets | `/opt/crm/.env`, chmod 600, generated on the box, never replaced. The OIDC client secret is derived inside colt-web. |
| Memory | hard caps on every container; a first start is refused below 1.2 GB available |
| Backups | nightly 03:52 (`crm-backup.timer`): pg_dump and the Garage files, uploaded to Spaces beside the other databases, then a restore proof into a throwaway Postgres with no network |

Everything is done by `python ship.py` (it calls `crm.py` after `tasks.py`). On the first ship the
image may still be building in CI, in which case the step reports WAITING and the next ship installs
it.

## Admin -> CRM (herkos.net/app, administrators only)

The same shape as Admin -> Kaneo. Two files in colt-web's volume, `DATA_DIR/crm/`:

- `roster.json` is the decision: who is a CRM administrator, who is locked out. @s4biz.io only; the
  committed `ADMIN_EMAILS` are always administrators and cannot be locked out.
- `snapshot.json` is the measurement, written every 5 minutes by `crm-sync.timer`
  (`/opt/crm/agent.py sync`) from warpdrive's own Postgres: per person last sign-in, last action,
  open and won deals, open pipeline value, open activities, changes in 7 days; the last 60
  change-log lines; totals for deals, persons and organizations.

The sync applies the roster first: `is_admin` and the Admin/Regular permission set follow it, a
locked-out person gets `is_active = false` and their open sessions revoked. The gate refuses a
locked-out person on their next request without waiting for the sync. An empty or unreadable roster
is never applied. No warpdrive user is ever deleted. A snapshot older than 20 minutes is shown with
a warning naming the timer.

## Email (Gmail, every @s4biz.io mailbox)

Warpdrive syncs Gmail itself and links mail to records the way Pipedrive does: an inbound
message is matched on the sender, an outbound one on the recipient, against the email addresses
on Persons. The thread lands on that person, and on their deal automatically when they have
exactly one open deal; with several, the person gets it and you pick the deal from the thread.
Mail between @s4biz.io people only is never linked. So the one habit that makes it work is:
**put the contact's email address on the Person.**

Setting it up is one console job and one command, once:

1. Google Cloud console, in a project owned by the s4biz.io Workspace: enable the **Gmail API**.
2. Google Auth Platform: audience **Internal** (only s4biz.io accounts, no Google review needed),
   data access scopes `openid`, `email`, `.../auth/gmail.modify`, `.../auth/gmail.send`.
3. Clients -> Create client -> **Web application**, authorised redirect URIs
   `https://crm.herkos.net/api/gmail/oauth/callback` and `https://crm.herkos.net/auth/callback`.
4. `python set_secret.py CRM_GOOGLE_OAUTH` and paste `<client id>:<client secret>`. It checks the
   shape, stores it beside colt-web's other secrets, then re-runs the CRM installer on the droplet
   so warpdrive picks it up. Google sign-in stays OFF: the only way in is still the herkos.net code.

Then each person, once: CRM -> Settings -> Email sync -> Connect, and approve. Personal mailboxes
sync from that moment on; older mail is not imported. For history, an admin can connect a shared
mailbox (e.g. sales@) under Settings -> Team mailboxes with 30, 90 or 180 days imported.

Admin -> CRM shows each person's mailbox (connected, disconnected, not connected, last sync), how
many mailboxes are connected and how many email threads sit on deals. `crm.py` prints
`gmail: ON` or `gmail: OFF` on every ship.

**When mail sync stops** for two hours, colt-web sends one mail and one Telegram message, and one
more when it is back (`crmboard.watch_mail`). Google allows 6,000 units a minute per mailbox and a
full message costs 60, so a big catch-up runs at about 60 messages a minute.

## Our patch on warpdrive

`deploy/crm/patches/gmail-quota.patch`, applied by CI on the pinned commit. Upstream waits only on
HTTP 429; Google answers an exceeded quota with 403, so the sync retried for days. The patch waits on
both, keeps every request under the quota, saves its place every 10 changes, downloads nothing
twice, and always plans the next run even when one is cut off. Still needed in v2.46.0. On an
upgrade: re-apply it, update `PATCH_SHA256`, and set `TAG` to `<SOURCE_TAG>-<first 7 of the sha>`.

## Upgrading warpdrive

Change `SOURCE_TAG`, `COMMIT` and `TAG` in `deploy/crm/VERSION` (read the upstream CHANGELOG first) and ship. CI
builds the new image, and the next ship loads it, runs the migrations and restarts the stack.

## The one console job

Squarespace -> herkos.net -> DNS -> Custom records: `A  crm  64.225.108.200` and
`A  s3.crm  64.225.108.200`. Until both exist the browser shows a certificate error. `crm.py` prints
which hop is missing.

## Not set up yet

- **Gmail inside the CRM** (two-way email) needs a Google OAuth client and the Gmail API enabled in
  the Google Workspace project. It is optional; the CRM works without it.
- The AI-assistant (MCP) endpoint is switched off (`MCP_ENABLED=false`).
