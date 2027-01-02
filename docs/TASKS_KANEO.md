# Team task board: Kaneo at https://tasks.herkos.net

Added 17 Dec 2026. Kaneo (MIT, self-hosted, no paid edition) gives the team Board, List, Calendar and
Gantt views, a backlog, roles, custom fields and time tracking.

## How it runs

| Piece | Where |
|---|---|
| Compose project | `-p tasks` from `deploy/tasks/compose.yml`, copied to `/opt/tasks/compose.yml` |
| Containers | `tasks-kaneo` (ghcr.io/usekaneo/kaneo:2.53.0, 768 MB limit), `tasks-postgres` (postgres:16.16-alpine3.25, 512 MB limit) |
| Networks | Postgres on an `internal` network with no route out; Kaneo on that plus `videodead_appnet`, so the shared Caddy reaches it by name. No port is published on the host |
| Secrets | `/opt/tasks/.env`, chmod 600, generated on the droplet, never replaced, never in git |
| Proxy | `deploy/caddy/tasks.caddy`, fragment `tasks:kaneo`, written through `caddyguard write` (validated, rolled back on failure) and checked for tampering on every ship like the other committed blocks. `/api/gate/*` goes to colt-web; everything else passes Caddy `forward_auth` to colt-web first |
| Sign-in | **herkos.net's own**: an @s4biz.io address, the access password, then a 6-digit code mailed to that address (Gmail API, as on herkos.net). `webapp/backend/app/taskgate.py` is the gate in front of every request and the OIDC provider Kaneo signs in through, so one code is the whole sign-in. Kaneo's own login form, password sign-up and guests are off |
| Backup | `tasks-backup.timer`, daily 03:37 UTC: `pg_dump --format=custom`, read back with `pg_restore --list`, uploaded to Spaces under `<DBBACKUP_PREFIX>/<host>/tasks/`, then restored into a throwaway Postgres with **no network** and every table's row count compared |

Nobody runs anything by hand. `python ship.py` calls `tasks.py` after the web deploy: install or
converge, health (including "can the shared proxy reach it"), route, backup, restore proof, timer,
then an outside check that `/` redirects to the sign-in page and `/api/health` answers 401. Failures go into the release notes;
the app is never rolled back for them.

## Zero trust, measured

- No gate cookie, no Kaneo: not its pages, not its API, not its first-run setup screen. A page
  request goes to the sign-in page, an API call gets 401.
- The gate cookie is host-only on tasks.herkos.net, `Secure`, `HttpOnly`, signed with colt-web's
  `SESSION_SECRET` under its own salt, valid 12 hours, and the address is re-checked on every
  request: taking someone off the allow-list (or disabling their account) ends access at the next
  click.
- Only @s4biz.io (`TASKS_DOMAINS`), and only addresses `colt_auth.email_allowed` accepts.
- The OIDC side: a code goes only to the one registered redirect URI, works once, expires in 60
  seconds, needs the client secret and the PKCE verifier; the bearer lasts 5 minutes.
- The client secret is derived from colt-web's `SESSION_SECRET`; tasks.py reads it from the running
  container into `/opt/tasks/.env`. Nothing to mint, nothing to copy.
- `tasks.py` publishes the route only when colt-web's gate refuses an anonymous request (fail
  closed), and after publishing it checks from outside that `/` redirects to the sign-in page and
  `/api/health` answers 401.
- The first person to sign in completes Kaneo's instance setup. Whoever it is, the roster decides
  admin: every sync (5 min) sets Kaneo's `admin` role from Admin -> Kaneo, and the committed
  `colt_auth.ADMIN_EMAILS` floor (feranicus@s4biz.io) is always an administrator.

## Admin -> Kaneo (herkos.net/admin, third tab)

- **Roster** (the decision): `colt-web:/data/tasks/roster.json`, seeded from `taskboard.SEED`
  (feranicus admin; assad, dima, evgeny, nick, valeryl members). Add a person, make admin or
  member, lock out / let back in. Adding authorises; the Kaneo account appears at their first
  sign-in. An address outside @s4biz.io must already be admitted by herkos.net (Users tab).
- **Lock out** is immediate at the gate and the next sync deletes their Kaneo sessions.
- **Snapshot** (the measurement): `agent.py sync` reads Kaneo's Postgres every 5 minutes
  (`tasks-sync.timer`): per person last seen, last action, open/done tasks, actions in 7 days, plus
  the 60 latest activity lines. Older than 20 minutes is shown as STALE, naming the timer.
- A role set inside Kaneo's own UI is overwritten by the roster at the next sync, for people on
  the roster. People who came in through the @s4biz.io rule without a roster line are listed as
  such and keep whatever role Kaneo gave them.
- Image pulls are ANONYMOUS (empty DOCKER_CONFIG): the droplet's stale ghcr.io login answered
  `denied` for this public package on the first install.

## The one console job

**Squarespace** -> herkos.net -> DNS -> Custom records: `A  tasks  64.225.108.200`. Not a
precondition: the board is gated, so the route is published anyway and starts answering when the
record exists. Until then the ship shows "INSTALLED AND GATED, WAITING FOR DNS".

## Measured limits

- Kaneo's own guidance for a small install is 2 GB of memory. The containers are capped at
  768 MB + 512 MB, and the agent refuses a first start when the droplet has under 700 MB available.
- Files on a card: since 2 Jan 2027, up to 50 MB each. They lie in the CRM's file store (Garage, `s3.crm.herkos.net`) in an own bucket with an own key. Each install proves the way
  of an upload: the browser may ask, a file goes up through the public address and comes back the same. The nightly backup of the CRM holds these files. When the CRM's store does not run, the board works without files.
- SMTP is blocked outbound on this droplet, so Kaneo itself sends no email (no invitations, no
  notifications by mail). The sign-in code is sent by colt-web through the Gmail API.
- The board is not behind Perseus's shield (it is not our app). colt-web's gate (herkos.net sign-in) and closed
  registration are its protection.
- The staging twin does not run Kaneo; the staging gate validates colt-web only.

## MOM decks feed the board

Every action item in every MOM deck becomes a task in project MOM, once (`momtasks.py` on the PC,
`app.mom_tasks` in colt-web, ledger `DATA_DIR/tasks/mom_ledger.json`). Kaneo is called inside the
docker network with `KANEO_API_KEY`. See `docs/decisions/2026-12-mom-to-tasks.md`.

## Files

`tasks.py` (PC side, one ssh session) · `deploy/tasks/agent.py` (droplet side) ·
`webapp/backend/app/taskgate.py` (the gate and the OIDC provider) · `tests/test_taskgate.py` ·
`webapp/backend/app/taskboard.py` + `webapp/frontend/src/pages/Tasks.jsx` (Admin -> Kaneo) ·
`tests/test_taskboard.py` ·
`deploy/tasks/compose.yml` · `deploy/caddy/tasks.caddy` · `tests/test_tasks.py`
