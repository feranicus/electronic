# React2Shell / React2Keys: not our door, but our payload — what the check turned up

**1 December 2026.** The operator read SecurityWeek's report on React2Keys — a campaign that
exploited React2Shell (CVE-2025-55182) across 19,000 Next.js hosts, stole 50,000 credentials and
compromised the CI/CD, cloud and AI infrastructure of 400+ organisations — and asked the right
question: *"please analyze if this affecting us somehow because we use React."*

Short answer: **no, and it is not close.** Long answer: looking properly found two things that
*are* ours, neither of which is the CVE, and both are now fixed and guarded.

## The vulnerability, from the vendors rather than the article

| | |
|---|---|
| CVE | CVE-2025-55182, "React2Shell", CVSS 10, unauthenticated RCE |
| Vulnerable packages | `react-server-dom-webpack`, `react-server-dom-parcel`, `react-server-dom-turbopack` |
| Vulnerable versions | React **19.0.0 – 19.2.0** (19.0.0, 19.1.0, 19.1.1, 19.2.0) |
| Fixed in | 19.0.1, 19.1.2, 19.2.1 |
| Downstream exposure | Next.js 15.x/16.x **App Router**, react-router 7 RSC, waku, `@parcel/rsc`, `@vitejs/plugin-rsc`, rwsdk |
| Explicitly NOT affected | Next.js 13.x, Next.js 14.x stable, **Pages Router**, Edge Runtime |
| Related | CVE-2025-66478 rejected and folded in; CVE-2025-55183 / -55184 are not RCE |

The mechanism is React being **executed on a server** — React Server Components deserialising an
untrusted payload inside a live Node process. That is the precondition, and it is the thing to
measure. One source (Zscaler) claims 19.0.2 / 19.1.3 / 19.2.2 remain vulnerable, which contradicts
every other vendor and React's own advisory; treated as an error and not relied on.

## What we actually run — measured, not assumed

Every lockfile in every project:

| Project | React | Framework | RSC packages |
|---|---|---|---|
| cybergod.ai (`webapp/frontend`) | **18.3.1** | Vite 5 + react-router-dom **6.30.4** | none |
| s4biz.io (`webapp/frontend`) | **18.3.1** | Vite 5 + react-router-dom 6.30.4 | none |
| jobhuntwow (`jobhuntwow-app/frontend`) | ^18.3.1 (no lockfile — see below) | Vite 5 | none |
| yantar (`jev-best`) | **18.3.1** | Vite 5 | none |

Plus, across the whole tree excluding `node_modules`: **zero** matches for `react-server-dom`,
`from "next/…"`, `require("next/…")` or a `"use server"` directive.

So we are out of scope three times over, and it is worth being precise about the order, because
only one of these is durable:

1. **Architecturally.** Our React is compiled by Vite into static assets and executed in the
   browser. No Node process renders React on any of our hosts. RSC is the surface; we have none.
2. **By framework.** No Next.js anywhere. `react-router-dom` is 6.x, and the affected react-router
   is 7's RSC support.
3. **By version.** 18.3.1, which is outside the 19.0.0–19.2.0 window — and `^18.3.1` cannot cross a
   major, so no resolution of our manifests can reach it.

Reason 3 is the one that goes stale, which is why `tests/test_js_supply_chain.py` asserts reason 1
as well: a lockfile acquiring `react-server-dom-*`, `next`, `waku`, `@parcel/rsc`,
`@vitejs/plugin-rsc` or `rwsdk` — directly or transitively — now fails the suite, so entering scope
has to be a deliberate, visible decision rather than something a dependency bump does quietly.

**Nothing to patch.** No action on the CVE.

## Finding 1 — the RCE was only the door

What React2Keys actually *did*, once inside, was read `.env` and `.env.*` files, `.git` archives,
Kubernetes service-account tokens, SSH keys, AWS and Azure credentials, and third-party secrets
managers — then rank the loot by estimated monetary value and live-validate it.

**That payload needs no CVE.** It needs one file of that shape to be reachable over HTTP. And
nothing in this repo asserted that it isn't.

Two gaps, both now closed:

**(a) The SPA catch-all serves anything under `dist/`.** `main.py` ends with

```python
candidate = _DIST / full_path
if candidate.is_file() and _DIST in candidate.resolve().parents:
    return FileResponse(str(candidate))
```

which is correct as written — the traversal guard is real — but it means *any* file that lands in
`dist/` is downloadable. Vite copies `public/` into `dist/` **verbatim**, so a `.env` dropped in
`public/` ships and is served. `tools/shipped_shell.mjs`, the gate whose entire job is "what the
world can read", could not see it: it reads the *content* of `.js`/`.css`/`.html`/`.json`/
`.webmanifest` files, and a file named `.env` matches none of those extensions. Existence and name
is a different question from content, and it had never been asked.

Measured today: `public/` holds only icons, `defense.html`/`defense.js`, `manifest.webmanifest`,
`robots.txt`, `sitemap.xml`, `sw.js`, `media/` and `.well-known/`. Clean. The gate now keeps it
that way, and fails with exit 1 — which fails the image build, which fails the deploy.

**The rule is general, not a list.** The first version enumerated `.env`, `.git`, `.npmrc`,
`.netrc`, `.aws`, `.ssh`, `.docker`. The mutation harness then showed the `.well-known/` exemption
was protecting nothing, because nothing in the enumeration matched `.well-known` — i.e. the
enumeration was the whole control, and it could only ever catch names I had thought of
(`.env.staging`? `.htaccess`? `.DS_Store`? `.terraform`?). So the rule inverted: **no dotfiles in
`dist/` at all**, with `.well-known/` — published on purpose under RFC 9116 — exempted by name.
That makes the exemption load-bearing, and a test asserts that removing it breaks the build.

This is the same lesson as the brand-token rarity fix made the same week, from the opposite
direction: *a word list written by the person who can already think of the words is not a control.*

**(b) The live audit asked for API routes and never for files.** `authz_audit.py` is already the
one home for "what does the internet get when it asks", and already runs inside `ship.py`. Its
`SWEEP` covered LLM passthroughs, config dumps and user lists. It now also sweeps `SECRET_SWEEP`:
`/.env` and variants, `/.git/config`, `/.git/HEAD`, `/.aws/credentials`, `/.npmrc`, `/.netrc`,
`/id_rsa`, `/gmail_sa.json`, `/docker-compose.yml`, `/package-lock.json`, `/server.js`.

`classify()` needed no change and that is the point: a 404 is `not-present`, an SPA shell is
`spa-shell`, and a **non-HTML 200 is `SERVED`** — which for any of those paths means the file
itself came back.

**This half is UNMEASURED against the live sites.** Run from the sandbox, every probe died at the
egress proxy, and the audit said so rather than passing:

```
[!] BLIND, NOT CLEAN: nothing was reachable for cybergod.ai, jobhuntwow.com, s4biz.io.
    Every probe failed at the network, so this run says NOTHING about those hosts.
```

Defect class 1 working as designed. The live answer arrives when the operator runs `ship.py` from
his own machine, or when CI does.

## Finding 2 — CI tested one dependency tree and production shipped another

Five images built the deck renderer with:

```dockerfile
RUN mkdir -p /opt/node && cd /opt/node && npm init -y && npm install pptxgenjs@^4
```

while `Dockerfile.ci` — correctly — pins **pptxgenjs 4.0.1** from the committed lockfile at
`hermes-skills/shodan-assessment/package-lock.json`. So the quality gate rendered every deck with
4.0.1, and the internet-facing image rendered them with whatever `^4` meant on the day its layer
was built, after which the layer cache froze that answer indefinitely. Two images could disagree
with each other and with the gate, from the same commit.

This is **exactly** the class the repo already paid for, in run #12, with pip: *"A PACKAGE NAME ON A
`RUN` LINE IS A VERSION NOBODY WROTE DOWN; THE CACHE FREEZES IT"* — certifi 2026.7.22 in colttechbot
and 2026.10.19 in colt-web from one commit. The rule was written for Python and never applied to
npm. `assess-bot/Dockerfile` carried the sentence *"DEPENDENCIES COME FROM COMMITTED, PINNED
MANIFESTS — never from package names on this line"* **two lines below its own violation**.

The affected set, derived by grep rather than memory:

| Dockerfile | Built by |
|---|---|
| `webapp/Dockerfile` | `docker-compose.web.yml` — **the internet-facing image** |
| `assess-bot/Dockerfile` | `docker-compose.yml`, `docker-compose.reuse.yml`, `assess-bot/docker-compose.yml` |
| `hermes-local/Dockerfile` | `hermes-local/docker-compose.yml` |
| `hermes-droplet/Dockerfile` | nothing — dormant |
| `webapp/backend/Dockerfile` | nothing — dormant |

All five now `COPY` the engine's `package.json` + `package-lock.json` and run `npm ci --omit=dev`,
the identical shape as `Dockerfile.ci`. The two dormant ones were fixed too: every one of them uses
repo-root build context (verified from their own `COPY` lines), and a dormant file is how a
landmine looks.

Separately, `webapp/Dockerfile` built the **frontend** with:

```dockerfile
COPY webapp/frontend/package.json webapp/frontend/package-lock.json* ./
RUN npm install --no-audit --no-fund
```

The `*` makes the lockfile optional and `npm install` re-resolves every caret inside the image
anyway. Now `npm ci` with the lockfile mandatory. Verified in sync first — `npm ci --dry-run` →
113 packages, rc 0 — so this does not hand the operator a broken build.

`.dockerignore` was checked properly before relying on the `COPY`: it is an allow-list opening with
`*`, and a naive pattern match says the engine manifest is excluded. Processing the `!` negations in
docker's own order (last match wins) shows `!hermes-skills` re-includes it. Class 35 names
`.dockerignore` as the wiring point that gets missed; it was nearly missed again, in the direction
of a false alarm.

## Finding 3 — a stub in the test suite was lying to every test after it

Found only because the new test was the first to ask `shutil.which("node")`.

`tests/test_ci_key.py` stubs `ci_key.shutil.which` to return `/usr/bin/gh`, and restored it with:

```python
import shutil as _sh
ci_key.shutil.which = _sh.which
```

`ci_key.shutil` **is** the one global `shutil` module object, so by the time that line ran,
`_sh.which` was already the lambda. The restore assigned the stub back to itself. It looked like
care and did nothing — and since the stub answers `/usr/bin/gh` to *every* query, every later test
in the process that called `shutil.which()` got the wrong tool.

The new test failed with `FileNotFoundError: '/usr/bin/gh'` — a defect in one file reported as a
defect in another, which is class 1 occurring inside the test suite itself. Fixed by capturing the
original before clobbering. Derived check for siblings: this was the only site in `tests/`.

Worth noting how close this came to being misdiagnosed: the test passed in isolation and failed in
the suite, which reads exactly like flakiness, and the cheap response would have been to add a
defensive `shutil.which` call or skip the test.

## Mutation proof

Baseline green first, then five mutations, each restored byte-for-byte with hashes compared and a
sweep for leftover markers:

| Mutation | Result |
|---|---|
| frontend reverts to bare `npm install` | caught |
| an image installs `pptxgenjs@^4` by name again | caught |
| the secret-shape loop stops failing the build | caught |
| the `.well-known/` exemption is removed (a PASS must stay possible) | caught |
| `SECRET_SWEEP` defined but never added to the probe loop | caught |

The `.well-known` mutation was MISSED on the first run, which is what exposed the enumeration
problem described in Finding 1(a) and drove the rule's inversion. The shipped-shell gate is also
proved by execution rather than grep: a throwaway `dist/` is built, the baseline asserted to pass
first (class 12/14), then six file shapes planted one at a time — including
`.env.production.local` and `.htaccess`, which no enumeration named — each required to produce
**exit 1**, not merely a message.

An earlier version of that test asserted the literal string `_sa.json` against an implementation
that spells it `_sa\.json$`, and failed on the correct code. Class 4, which is why it now runs the
gate instead of reading it.

1538 unit tests + 412 engine checks green.

## Not done

- **The live secret-path sweep has not run against production.** Sandbox egress blocks our own
  domains. It is wired into `ship.py`, so it measures on the next ship from the operator's PC.
- **`jobhuntwow-app/frontend` has no `package-lock.json`**, so its tree floats on every build
  (`Dockerfile.web` says so deliberately). It cannot reach React 19 through `^18.3.1`, so this is
  not React2Shell exposure — but it is the same unpinned-supply-chain shape, and that project is
  gitignored here and ships from its own `ship.py`. Class 33: a fix in one project's repo is not
  applied to the sibling until somebody applies it. Not applied.
- `jobhuntwow.com/docker-jobhuntwow/` holds an older express + sqlite backend with a bare
  `npm install` and no lockfile. Not referenced by any live build path found here; left alone
  rather than fixed blind.
- The `/.well-known/sbom.cdx.json` we publish is a deliberate transparency artifact, not a leak,
  and is exempt. Worth a periodic look at whether it should stay public.

## Sources

The vendor and advisory material this was checked against is listed in the reply that produced this
document; the CVE facts above come from Rapid7, Qualys, Datadog Security Labs, Microsoft, Sophos
and SonicWall write-ups, cross-checked against each other, with the one outlier noted.

## 20 Dec 2026 - the three HIGHs trivy reported on colt-web

- **react-router 6.30.6, CVE-2026-139998** (ReDoS in route matching; trivy: fixed 7.18.3 / 8.3.1,
  no 6.x fix). Our routing runs in the visitor's browser, so the realistic impact was a frozen tab
  from a crafted link, but it was the only fix on offer: `react-router-dom` pinned to **7.18.8**
  (exact, not a range). Our surface is BrowserRouter/MemoryRouter/Routes/Route/Link/NavLink/
  useNavigate/useLocation, all unchanged in v7. Same upgrade applied to the two siblings (class 33):
  jobhuntwow-app/frontend and S4biz new website/webapp/frontend; the S4biz render gate imported
  `react-router-dom/server`, which v7 removed, and now imports StaticRouter from the main entry.
- **image-size 1.2.1, CVE-2025-71329 / -71330** (fixed 2.0.3). Pulled in only by pptxgenjs 4.0.1,
  which is the latest release and whose code never require()s it (it asks for `sizeof`). Unreachable,
  removed anyway: npm `overrides` forces **2.0.4** in hermes-skills/shodan-assessment, the one
  lockfile both engine images install from.
- `npm audit --omit=dev`: 0 vulnerabilities in all three frontends and the engine. Guard:
  `tests/test_js_vuln_floors.py` fails if any committed lockfile resolves below the fixed versions
  (the deploy scan only REPORTS a HIGH, it does not stop it).
