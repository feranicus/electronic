# cybergod.ai to herkos.net: migration runbook and dependency map

Prepared 12 Dec 2026 against `feranicus/electronic` at commit `be9b9c7` (7 Dec 2026), the public GitHub copy.
Anything that lives only on the droplet (the VideoDead stack, `/opt/*/.env`, Grafana's own settings, 138 proxy lines with no committed source) or only on the PC (`jobhuntwow-app/` is gitignored, the s4biz repo) was NOT visible and is listed under "measure on the box" with the exact check.

Decision defaults used throughout (change them before shipping if you disagree):

- D1 brand: the company stays Cybergod LLC. Hostnames, URLs and mailboxes move to herkos.net. Where a string is the product name ("cybergod.ai is an access-restricted tool", "Powered by cybergod.ai") it is a P1 item, not done in Phase A, because it touches six UI languages and the deck layout.
- D2 host layout: the platform takes the apex. `herkos.net` = app, `www.herkos.net` = app, `herkos.net/observe` = Grafana. Same shape as cybergod.ai today, so nothing else in the routing changes. If herkos.net already carries a Squarespace website you want to keep, use `app.herkos.net` instead and rerun the patch with that name; everything below holds with the name swapped.
- D3 continuity: internal identifiers keep the word cybergod (container `colt-web`, block `colt:cybergod`, fragment `colt__cybergod.caddy`, Loki labels, Spaces prefixes `cybergod-db` / `cybergod-logs`, `estate.THIS_PROJECT`). Renaming them buys nothing and breaks history, dashboards and backups.

---

## 0. Tonight, in this order

| # | Where | What | Done when |
|---|---|---|---|
| 1 | Squarespace console | DNS records for herkos.net (section 1) | `herkos.net` and `www.herkos.net` resolve to 64.225.108.200 from outside |
| 2 | PC | `python ship.py` (checks DNS first, deploys, then moves Grafana's root URL itself) | staging gate green, production `https://herkos.net/api/me` answers 401 |
| 3 | nothing to do | Grafana root URL is moved by ship.py (section 3) | ship output shows `OK grafana appUrl is https://herkos.net/observe/` |
| 4 | BotFather | bot descriptions and about texts (section 4) | `/start` card shows herkos.net |
| 5 | nothing to do | herkos.net stays mail-locked; abuse mail uses the security.txt contact (section 1.4) | |
| 6 | GoDaddy | leave cybergod.ai A records pointing at the droplet until the end, auto-renew off | the 308 hand-over keeps working as long as the registry still serves the name |

Order matters: Caddy can only get a Let's Encrypt certificate for herkos.net once the A record answers with the droplet's address. Ship before DNS and the deploy's own verify step (`curl --resolve herkos.net:443:127.0.0.1 ... /api/me`) sees no certificate, reads 000, and restarts the shared proxy for nothing.

---

## 1. Squarespace DNS (console job, no API)

Squarespace exposes no public API for domain management, so this cannot be scripted. It is the one irreducible human input, same as GoDaddy was.

STATUS 12 Dec 2026, from the console screenshot: Custom records `A @ 64.225.108.200` and `A www 64.225.108.200` (TTL 1 hr) are set correctly. Not visible in the screenshot: whether the "Squarespace Defaults" website rows above them are deleted. ship.py's DNS gate measures this on the PC and stops the release if either name still answers with a Squarespace address.

1.1 Check first: the domain must be on Squarespace nameservers. If herkos.net uses custom nameservers, records you add in Squarespace are saved and silently ignored; then add them wherever the nameservers point.

1.2 Remove the website defaults. In Domains, herkos.net, DNS, DNS Settings: delete the records in the "Squarespace Defaults" (website) group for `@` and `www`. While they exist the domain keeps pointing at Squarespace's servers. Do NOT touch MX/TXT records if herkos.net already receives mail.

1.3 Add under Custom Records:

| Host | Type | Value | TTL | Why |
|---|---|---|---|---|
| @ | A | 64.225.108.200 | lowest offered | the production droplet (FRA1) |
| www | A | 64.225.108.200 | lowest offered | same as www.cybergod.ai today; the app serves www itself |
| @ | CAA | `0 issue "letsencrypt.org"` | default | optional. If you add CAA at all, add the next line too |
| @ | CAA | `0 issue "zerossl.com"` | default | Caddy falls back to ZeroSSL; a CAA set without it blocks the fallback |
| _dmarc | TXT | `v=DMARC1; p=quarantine; rua=mailto:security@herkos.net` | default | nobody else can send as herkos.net unchallenged |

No AAAA record unless the droplet has an IPv6 address bound and Caddy listening on it; a wrong AAAA breaks every IPv6 visitor silently.

1.4 Mail. MEASURED 12 Dec 2026 from the Squarespace console: herkos.net carries the no-mail lockdown (`v=spf1 -all`, `_dmarc` `p=reject; sp=reject`, an empty DKIM key) and no MX. Keep it: nobody can send as herkos.net. Because nothing can be received there either, the abuse-report sender (`webapp/backend/app/abuse_report.py`) is the RFC 9116 Contact already in `security.txt`, not a herkos.net mailbox. The `_dmarc` row in 1.3 is already present and stricter; do not add a second one.

1.5 Verify from outside (any machine): `nslookup herkos.net 1.1.1.1` and `nslookup www.herkos.net 8.8.8.8` both return 64.225.108.200.

---

## 2. The code change (Phase A)

37 files in the working tree (no commit made; ship.py commits).

Measured in a clean checkout of `be9b9c7` (Linux, Python 3): `pytest tests` 1650 passed, 23 skipped, 0 failed, including the 13 new tests in `tests/test_domainmove.py`. `test_drift.py` all checks passed. `test_claude_md_size.py` passes (59,947 of 60,000 bytes). NOT run here: `python ship.py --test` (the Windows gate with the node/frontend tools and the 37 gates), the staging droplet, the four-model panel. `ship.py` runs all of those.

What it changes:

| Area | Files | Change |
|---|---|---|
| Roster (one home) | `estate.py` | herkos.net + www in LIVE; LIVE_PATHS on herkos.net; cybergod.ai + www in DEPARTING (13 Dec 2026); herkos.net owned by the cybergod.ai project |
| Proxy | `deploy/caddy/cybergod.caddy` | app + `/observe` block now answers `herkos.net, www.herkos.net`; new block `cybergod.ai, www.cybergod.ai { redir https://herkos.net{uri} 308 }` |
| Proxy guard | `deploy/caddyguard/agent.py`, `caddyguard.py` | fallback roster and local probe loop on herkos.net |
| Staging gate | `stagegate.py` | probes send `Host: herkos.net`; roster expects `herkos.net,cybergod.ai` |
| Deploy + verify | `ship.py`, `ship_web.py`, `deploy_web_direct.py`, `.github/workflows/web-deploy.yml` | `DOMAIN = "herkos.net"`; caddy header normaliser and `--resolve` verify on herkos.net |
| Outside monitoring | `.github/workflows/uptime.yml` | probes herkos.net, www, /observe, jobhw.org; certificate loop on herkos.net + jobhw.org |
| Diagnostics | `recover.py`, `decommission.py`, `authz_audit.py`, `check_bot_gate.py`, `preview.py`, `import_dashboard.py`, `import-dashboards.yml` | defaults and fallbacks on herkos.net |
| Auth + OTP (bots and web share it) | `colt_auth.py` | OTP subject and signature, "sign in at https://herkos.net" |
| AI SOC | `abuse_report.py`, `alerts.py`, `daily_report.py`, `visitors.py`, `main.py` | abuse-report sender is the security.txt contact; Grafana and admin links on herkos.net; herkos.net and jobhw.org exempt from referrer-spam scoring |
| Engine | `hermes-skills/.../group_discovery.py` | recon user agent points at herkos.net |
| Public web | `index.html`, `sitemap.xml`, `robots.txt`, `.well-known/security.txt`, `.well-known/disclosure-policy.txt` | canonical, Open Graph, JSON-LD, sitemap, RFC 9116 Canonical/Policy, CVD scope |
| Orchestrator | `domainmove.py` (new), `ship.py` | DNS gate before the staging gate (stops if herkos.net does not resolve to the droplet), Grafana root URL moved after the web deploy (section 3) |
| Tests | `test_domainmove.py` (new, 13 tests), `test_domain_transition.py` (+2 tests, 2 rewritten with the old reasoning kept; one of them only runs where `jobhuntwow-app/` exists), `test_outside_view.py`, `test_routes.py`, `test_security_headers.py` | follow the host |
| Settled facts | `CLAUDE.md` | the GoDaddy DNS row replaced by the herkos.net row |

Two pre-existing defects fixed on the way, because they sit on the same lines:

- `uptime.yml` was still probing `jobhuntwow.com` (retired 6 Dec 2026, now somebody else's server) and never probed `jobhw.org`.
- `authz_audit.py` was still sending its "must refuse" probes to `jobhuntwow.com`, which since 6 Dec 2026 means probing a third party. It now audits `jobhw.org`.

Apply on a checkout of `be9b9c7` (or later, if `git apply --check` is clean): copy the diff in the appendix of this file into `herkos-net.patch` in the repo root, then:

    git apply herkos-net.patch
    del herkos-net.patch
    python ship.py

Delete the patch file before shipping, otherwise ship.py's `git add -A` commits it.

---

## 3. Droplet-side changes the repo cannot see: `domainmove.py`, called by ship.py

The two halves of the move that no committed file describes are one building block, `domainmove.py`, which `ship.py` calls. Nobody runs it by hand.

3.0 DNS gate, before anything moves. `python domainmove.py` (read-only) checks that every name the project moves TO (derived from `estate.py`: this project's LIVE names that are not DEPARTING) resolves to 64.225.108.200. If one does not, ship.py stops before the staging gate and prints the exact Squarespace records. With no resolver on the machine it says UNKNOWN and continues. It also reports each DEPARTING name: still handing over, or "NO LONGER RESOLVES HERE, retire it now" (the Phase B trigger, section 6).

3.1 Grafana root URL, right after the web deploy. Grafana is `grafana:3000` in the VideoDead stack, served under `/observe`, and builds its login redirects and alert links from its root URL, which almost certainly still says `https://cybergod.ai/observe/`. `domainmove.py --grafana` opens ONE ssh session and:
- finds the Grafana in the same compose project as the shared caddy (service `grafana`); the colt-stack standalone Grafana is never touched
- prints the current `GF_SERVER_ROOT_URL` and the running `appUrl`
- rewrites `cybergod.ai/observe` to `herkos.net/observe` only in the compose, env and ini files under that project's working dir that contain it, with a timestamped `.bak` next to each, in place, after a size floor
- recreates ONLY grafana (`up -d --no-deps --no-build --force-recreate grafana`; env is baked at creation, a restart would keep the old value)
- proves it from Grafana itself: `appUrl` in `/observe/api/frontend/settings`
- lists other `.env` files under /opt that still mention cybergod.ai, by KEY name only (values can be secrets)
- is idempotent: an already-moved Grafana is one read and no change

A failure goes into the release notes as a verify failure; it never rolls back the app. If the root URL is built from a variable (for example `${DOMAIN}` in the stack's `.env`), the step reports FAILED with that `.env` and key listed under OTHERS, because guessing which variable feeds which service is how a neighbour gets broken.

3.2 Containers whose env names cybergod.ai (for example `CORS_ORIGINS`, `SMTP_FROM`): listed by key under OTHERS on every ship until fixed. Each container whose env changes is RECREATED, not restarted.

3.3 Grafana content (P1): dashboard titles "Colt Web (cybergod.ai)", "Visitors, who is hitting cybergod.ai" in `obs/grafana/dashboards/webapp.json`. Change titles only, never the UID (links and alerts point at the UID). `import_dashboard.py` re-imports.

3.4 Sibling projects (P1, not in this checkout): grep `jobhuntwow-app/` and the s4biz repo for `cybergod.ai` (Fleet links, `/observe` links, perseus sidecar notes). Each ships with its own `python ship.py`.

---

## 4. Telegram bots

What does NOT change: both bots (`colt-assessbot`, `colt-cassandra`) long-poll Telegram. There is no webhook, no inbound port and no domain in the transport, so tokens, chats and the poll loop are untouched. No Telegram Login Widget or Mini App is configured (searched: no `setWebhook`, `set_my_description`, `t.me` login code), so there is no BotFather domain to move.

What changes:

| Item | Where | Phase |
|---|---|---|
| OTP mail sent by `/auth` (subject, signature, "sign in at") | `colt_auth.py` | A, done |
| Fleet / attack / spend alerts that carry admin and Grafana links | `main.py`, `alerts.py`, `daily_report.py` | A, done |
| `/start` and `/help` cards in 6 languages ("cybergod.ai Cyber Assessment bot") | `assess-bot/bot.py` lines 180 to 241 | P1, D1 brand decision |
| Cassandra system prompt and help ("senior cybergod.ai pre-sales") | `cassandra-bot/cassandra_bot.py` lines 120, 332, 343; the web twin `webapp/backend/app/assistant.py` line 34 | P1, D1 |
| Bot description, about text, short description | BotFather `/setdescription`, `/setabouttext`; or Bot API `setMyDescription` / `setMyShortDescription` with the token from `assess-bot/.env` and `cassandra-bot/.env` | tonight, console |
| Shield alert headline "UNDER ATTACK, cybergod.ai", notify subjects "[cybergod.ai]" | `shield_console.py`, `shield_panel.py`, `notify.py`, `release_notes.py`, `spend_watch.py`, `attack_digest.py`, `threat_intel.py` | P1, D1 |

Both bot images are rebuilt by `python ship.py` (`--bots` narrows it), so the OTP text reaches them in the same ship.

---

## 5. Assessment, compliance and AI SOC: what is host-bound and what is not

Measured in the code, not assumed:

- Shield / perseus enforcement is host-agnostic. No rule reads the Host header (searched `headers.get("host")`, `.hostname`, host allowlists in `webapp/backend/app` and `perseus/`). Route lists are paths. Nothing to change for detection or blocking.
- Perseus hub and sidecars talk through the shared volume and Loki, not a URL. The hub's source label `"cybergod"` is a name; keep it (D3).
- CSP is `'self'` for scripts and connections, so the SPA follows the host with no header change. HSTS is two years with `includeSubDomains` (`security_headers.py`). On herkos.net that pins EVERY subdomain to HTTPS in every visitor's browser for two years. If any HERKOS service on a herkos.net subdomain is HTTP-only, either fix it first or set the header without `includeSubDomains` for this host. Do not set `HSTS_PRELOAD=1`.
- Sessions are host-only cookies. Every user signs in again once on herkos.net; the 308 does not carry the session. Accounts, passwords (scrypt in `user_store`) and quotas are untouched because they live on the shared volume.
- Installed PWAs are bound to the cybergod.ai origin and stop working with the name. Users reinstall from herkos.net.
- Compliance (`compliance_enrich.JURISDICTIONS`, NIS2 / CRA / EU AI Act, the CA set) has no domain in it. Deck output carries the domain in one place: the white-label line "Powered by cybergod.ai", which has six homes (`proteus.py` line 77 default `BRAND_POWERED_BY`, `brand.js` line 181, `wl.poweredNote` in five UI locales, `test_white_label.py`, `test_white_label_api.py`). Fastest safe fix without touching layout: set `BRAND_POWERED_BY=Powered by herkos.net` in the droplet `.env` of both engine images (`colt-web`, `colt-assessbot`), recreate them, then do the code default plus tests plus locales as P1 and LOOK at a rendered deck (rule 49).
- The geopol and deck i18n packs use `"cybergod.ai"` as a translation KEY. Change the source string and every pack together, never the key alone (rows vanish silently).

---

## 6. Phase B: the day cybergod.ai stops resolving to the droplet

GoDaddy's standard timeline parks an expired domain at +5 days (website and email stop), lists it at auction from +26 days, and releases it at +72 days. .ai is a ccTLD and may follow the registry's own calendar, so measure, never assume:

    nslookup cybergod.ai 1.1.1.1

When it no longer returns 64.225.108.200:

1. `estate.py`: move `cybergod.ai` and `www.cybergod.ai` from LIVE to RETIRED (keep them in DEPARTING: "never a redirect destination").
2. `deploy/caddy/cybergod.caddy`: delete the `cybergod.ai, www.cybergod.ai { redir ... }` block.
3. `stagegate.py`: `CADDY_EXPECT="herkos.net"`.
4. `tests/test_domain_transition.py`: rewrite `test_the_committed_block_serves_herkos_and_only_redirects_cybergod` to assert the block is gone, keep the reasoning.
5. `python ship.py`. caddyguard then takes the vhost off the proxy, which stops Caddy failing ACME for a name we no longer hold.

The guard already forces this: once the name is parked, the cybergod.ai LIVE probe lands on GoDaddy's parking host and `estate.landing_ok` fails the run naming both ends.

---

## 7. Outside the code

- Partners and contracts: `contracts/objectale_byon/common.py` prints `www.cybergod.ai` as the vendor web address. Signed contracts keep the old text; send partners (Objectale and anyone on `PARTNER_EMAILS` / `PARTNER_DOMAINS`) a written notice of the new address before they type the old one into a parked page. Update the generator for new contracts (P2).
- Privacy notice and legal pages: `legal.jsx` and the five `legal-locales` name cybergod.ai as the service. The German text is the binding version. The domain is not the controller (Cybergod LLC stays), but the notice must name the address people use; if the Art. 13 acknowledgement is tied to the notice text, changing it asks everyone to acknowledge again, which is correct.
- Search: add herkos.net in Google Search Console and submit `https://herkos.net/sitemap.xml`. The Change of Address tool needs the old property verified and the 301/308 live, so it only works in the days cybergod.ai still resolves.
- Squatting risk: after +26 days anyone can buy cybergod.ai. Phishing your partners with a look-alike login on the exact name they bookmarked costs an attacker about one renewal. For reference, .ai renewal is about $80 a year at Cloudflare and $82.70 at Porkbun against $159.99 at GoDaddy, with a two-year minimum term, and a transfer must start before expiry. Keeping the name only as a redirect shield is a cost decision, not a technical one.
- Marketing and branding collateral (145 lines in 41 files under `marketing/` and `branding/`): regenerate decks as they are next used (P3). `docs/decisions/` and `docs/forensics/` are history and are NOT rewritten.

---

## 8. Remaining references after Phase A

`cybergod_references_remaining_after_phase_a.csv` lists every remaining line (670 in 189 files) with priority, category, file, line and text. Counts include comments and the intentional DEPARTING entries.

| Priority | Category | Lines | Files |
|---|---|---|---|
| P0 | public web: SEO + legal + RFC 9116 (mostly product-name prose in `legal.jsx`) | 46 | 12 |
| P0 | routing / proxy / TLS (comments + the intentional redirect block) | 30 | 9 |
| P0 | deploy + verify verbs (comments, docstrings, `cloudflare_setup.py` never run) | 31 | 11 |
| P1 | web frontend UI strings (6 locales) | 98 | 14 |
| P1 | AI SOC alert texts | 48 | 14 |
| P1 | web backend notifications | 26 | 11 |
| P1 | Telegram bots | 11 | 2 |
| P1 | assessment + compliance engine output | 9 | 8 |
| P1 | tests pinning the above | 63 | 21 |
| P2 | docs, contracts, other scripts | 87 | 35 |
| P3 | marketing + branding | 145 | 41 |
| P4 | history, do not rewrite | 66 | 7 |

---

## 9. Acceptance checklist

- [ ] `https://herkos.net/api/me` answers 401 from outside; `https://herkos.net/` answers 200 with a browser user agent
- [ ] `https://www.herkos.net/` answers 200/301/308 and lands on herkos.net
- [ ] `https://cybergod.ai/app/admin` answers 308 to `https://herkos.net/app/admin` (while the name lives)
- [ ] `https://herkos.net/observe/login` loads, login works, no `Location:` with cybergod.ai
- [ ] certificate for herkos.net issued (uptime workflow certificate loop green)
- [ ] `/auth` in both bots sends the OTP mail with herkos.net in it; `/verify` works
- [ ] Fleet page (herkos.net/app/admin) shows cybergod.ai, jobhw.org, s4biz.io guarded as before
- [ ] a Telegram fleet or attack alert links to herkos.net
- [ ] `https://herkos.net/.well-known/security.txt` shows `Canonical: https://herkos.net/...`
- [ ] Phase B scheduled: the day cybergod.ai stops resolving here

---

## 10. Status on 12 Dec 2026, after the patch was applied in the working tree

### DNS, measured from outside (Google DNS-over-HTTPS, 12 Dec 2026)

| Query | Answer | Verdict |
|---|---|---|
| `herkos.net A` | 64.225.108.200 only (TTL 3600) | correct: the Squarespace website defaults are gone, or they would also answer |
| `www.herkos.net A` | 64.225.108.200 only | correct |
| `herkos.net NS` | nsd1-4.squarespacedns.com | correct: the records you set are the ones served |
| `herkos.net AAAA` | none | correct: the droplet serves IPv4 only |
| `herkos.net CAA` | none | fine: no CAA means any CA may issue, so Let's Encrypt and the ZeroSSL fallback both work |
| `cybergod.ai A` | 64.225.108.200 (still) | the 308 hand-over works until GoDaddy parks it |

Mail lockdown (`v=spf1 -all`, DMARC `p=reject`, empty DKIM, no MX) is present in the console. Keep it.

### Added on top of the 37-file patch

| Change | Why |
|---|---|
| `deploy_web_direct.py`, `ship_web.py`, `deploy_jobhuntwow_obs.py`, `import_dashboard.py`, `webapp/DEPLOY.md`, `preview/partners_preview.html`: every `https://cybergod.ai` link | printed links and examples would send people to a dead domain |
| `jobhuntwow-app/backend/app/main.py`: `OBS_GRAFANA_HINT` default | JobHW's Grafana link now points at herkos.net/observe (ships with JobHW's own `python ship.py`) |
| S4biz `webapp/frontend/index.html` JSON-LD `sameAs` | search engines were told the group owns cybergod.ai (ships with the S4biz repo's own `python ship.py`) |
| Deck attribution: `proteus.py` default `BRAND_POWERED_BY`, `brand.js` fallback, `wl.poweredNote` in six UI locales, `test_white_label_api.py`, engine `test_white_label.py`, `test_proteus.py` | every white-label deck printed "Powered by cybergod.ai"; it now says "Powered by herkos.net" (one character shorter, no layout change). Engine white-label gate passes with the new string |

Measured: `pytest tests` 1,696 passed, 19 skipped, 0 failed (Linux, with `jobhuntwow-app/` present); `test_drift.py` passed; `test_white_label.py` passed; `i18n_catalogue --check` and `partners_gate` OK.

### Still the product NAME, not an address (decision D1, not done)

`cybergod.ai` remains as the product name in: the unbranded deck wordmark (`brand.js` default `wordmark`), the Telegram `/start` and `/help` cards (6 languages), the Cassandra prompt, shield and alert headlines, `legal.jsx` (German binding), page titles in the UI locales. Renaming the product is one decision for the founder; the mechanics are the same `sed` + tests + locales as the attribution line above.

### Skills for the next move

Two Cowork skills encode this procedure so the next domain move is not reinvented: `estate-domain-move` (the repo side, phases A and B) and `squarespace-dns-to-droplet` (the console records and how to verify them).
