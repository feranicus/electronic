# ---- stage 1: build the React cabinet ----
FROM node:20-slim AS fe
WORKDIR /fe
COPY webapp/frontend/package.json webapp/frontend/package-lock.json ./
# `npm ci`, NOT `npm install`, and the lockfile is NOT optional (it used to be copied with a `*`,
# which means a missing one is silently fine and `npm install` is then free to resolve every caret
# afresh and rewrite the lock inside the image). This is the frontend that the internet downloads,
# so the tree it is built from has to be the tree we committed and the gate tested. `npm ci` also
# FAILS when package.json and the lockfile disagree, which is the whole point: a dependency added
# without updating the lock should break the build here rather than ship an untested tree.
# MEASURED in sync before this was switched: `npm ci --dry-run` -> 113 packages, rc 0.
RUN npm ci --no-audit --no-fund
COPY webapp/frontend/ ./
# i18n GATE — it lives HERE, not in ship.py, and that is deliberate.
#
# The SSR audit needs esbuild, whose binary is a PER-PLATFORM optional dependency. The operator's
# node_modules is Linux-native (it is a shared folder), so on Windows the build fails with
# "@esbuild/win32-x64 could not be found" — a gate that cannot run on the machine that invokes it.
# This stage does a fresh `npm install` inside linux/amd64, so the toolchain is correct by
# construction and no operator setup exists to drift. A failure here fails the image, which fails
# the deploy: nothing broken can ship, and there is still exactly ONE command.
#
# `--check` fails if any of the six locales is incomplete; run_i18n_audit.mjs renders 13 pages x 6
# languages and fails on a raw dotted key in the DOM, a leaked undefined, an over-length tab label,
# or English function-word residue above 6% (i.e. sentences silently falling back).
# partners_gate.mjs compares all six /partners locales against the English reference (a translator
# can drop a column without breaking the build) and enforces the content rules, including the
# standing NO PRICES ON A PUBLIC PAGE rule, in every language.
RUN node tools/canvas_smoke.mjs public/defense.html 900 \
 && node tools/api_contract.mjs && node tools/header_layout.mjs \
    && node tools/contrast_gate.mjs && node tools/partners_gate.mjs \
    && node tools/i18n_catalogue.mjs --check && node tools/run_i18n_audit.mjs
RUN npm run build
# WHAT THE WORLD CAN READ. View-source cannot be disabled - it shows bytes the browser already
# has, and curl or DevTools give the same thing - so the only question that matters is what is in
# those bytes. This runs AFTER the build because it measures dist/, not the source: no source maps
# (a shipped .map hands over the entire original source), no secrets or droplet IPs in the bundle,
# no HTML comments in the shell (ours named the bot-gate mechanism and its file), and the JSON-LD
# must survive. Inside the image, so it runs on a toolchain that is correct by construction.
RUN node tools/shipped_shell.mjs

# ---- stage 1b: the deck builders' Node runtime and modules ----
# NODE COMES FROM THE OFFICIAL NODE IMAGE, NOT FROM DEBIAN (22 Dec 2026). `apt-get install nodejs
# npm` pulled Debian's node-undici and node-postcss into the internet-facing image, and those carry
# CRITICAL CVEs Debian has not fixed (CVE-2026-109383, CVE-2026-45623 ... status "affected"), so no
# rebuild could ever clear them. The deck builders need exactly one thing: a `node` binary that can
# require pptxgenjs. That binary and the lockfile's node_modules are copied over; npm itself and
# every Debian node-* package stay out of the runtime image.
FROM node:22-slim AS deck
COPY hermes-skills/shodan-assessment/package.json \
     hermes-skills/shodan-assessment/package-lock.json \
     /opt/node/
RUN cd /opt/node && npm ci --omit=dev --no-audit --no-fund

# ---- stage 2: FastAPI backend + the deck engine, serving the built SPA ----
# UBUNTU 24.04, NOT DEBIAN 13 (22 Dec 2026). python:3.12-slim sits on Debian 13, where 65 HIGH
# findings (util-linux, krb5, sqlite3, curl, glibc, perl, ncurses ...) have status "affected": no
# fixed package exists, so no rebuild could clear them. Ubuntu 24.04 ships the same CPython 3.12,
# patches these packages, and colttechbot on it had 2 HIGH, both fixed by the upgrade below.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 LANG=C.UTF-8
# OS_PATCH_LEVEL is the date the OS packages were last refreshed. It is COMMITTED on purpose: an
# unchanged RUN line is served from the layer cache for months, and `apt-get upgrade` inside a cached
# layer upgrades nothing. Changing the date is what makes the fixes arrive.
ARG OS_PATCH_LEVEL=2026-12-22
# tzdata and the `python` name come with python:3.12-slim and not with ubuntu:24.04.
RUN echo "OS patch level $OS_PATCH_LEVEL" && apt-get update && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends ca-certificates curl libstdc++6 tzdata python3 python3-pip \
 && ln -s /usr/bin/python3 /usr/local/bin/python \
 && rm -rf /var/lib/apt/lists/*
COPY --from=deck /usr/local/bin/node /usr/local/bin/node
# THE DECK BUILDERS' NODE DEPENDENCIES COME FROM A COMMITTED LOCKFILE, NEVER FROM A PACKAGE NAME
# ON THIS LINE. This used to read `npm install pptxgenjs@^4`, which is a version nobody wrote down:
# the caret resolves to whatever the registry serves on the day the layer is built, and the layer
# cache then freezes that answer for months. The repo already paid for this exact class with Python
# ("A PACKAGE NAME ON A `RUN` LINE IS A VERSION NOBODY WROTE DOWN; THE CACHE FREEZES IT", run #12,
# certifi 2026.7.22 in one image and 2026.10.19 in another from the SAME commit) and the rule was
# applied to pip and not to npm. Dockerfile.ci already does it right, so the QUALITY GATE rendered
# every deck with pptxgenjs 4.0.1 while this internet-facing image rendered them with whatever
# `^4` meant that day — CI testing one tree and production shipping another.
# ONE HOME is the engine's own manifest, the same two files the gate copies.
COPY --from=deck /opt/node /opt/node
RUN node -e "require('/opt/node/node_modules/pptxgenjs'); console.log('node', process.version, 'pptxgenjs ok')"
ENV NODE_PATH=/opt/node/node_modules
WORKDIR /app
COPY webapp/backend/requirements.txt ./requirements.txt
# The engine's dependencies have ONE home and it is not this line. Installing them by name here
# (and in three other Dockerfiles) is what let a build cache freeze certifi at 2026.7.22 in
# colttechbot while this image happened to resolve 2026.10.19.
COPY hermes-skills/shodan-assessment/requirements.txt ./engine-requirements.txt
# THE INSTALLER LEAVES WITH THE BUILD (22 Dec 2026, pipeline run #81). pip vendors its own copies
# of certifi, urllib3, msgpack and setuptools (pip 26.2 _vendor/vendor.txt: certifi==2026.6.17,
# urllib3==2.7.0, msgpack==1.1.2, setuptools==70.3.0). Upgrading pip could only ever trade one
# vendored set for another, and certifi 2026.6.17 is CRITICAL (CVE-2026-144304, fixed 2026.10.18).
# Nothing in this container installs packages at runtime, so pip is removed once it has done its
# job, together with Ubuntu's own python3-pip package and what only it needed.
# UBUNTU'S pip CANNOT BE UPGRADED IN PLACE (22 Dec 2026, rollout HALTED on all three projects):
# the manifest pins pip==26.2.0, so pip tried to replace python3-pip's 24.0 and died with
# "Cannot uninstall pip 24.0, RECORD file not found. Hint: The package was installed by debian."
# --ignore-installed puts the whole manifest (pip 26.2 included) BESIDE Ubuntu's packages instead
# of replacing them; then pip removes its own copy and apt purges Ubuntu's.
RUN pip3 install --no-cache-dir --break-system-packages --ignore-installed -r requirements.txt -r engine-requirements.txt \
 && python3 -m pip uninstall -y --break-system-packages pip \
 && apt-get purge -y python3-pip && apt-get autoremove -y \
 && python3 -c "import fastapi, uvicorn, ssl, sqlite3"
COPY hermes-skills/shodan-assessment /opt/shodan-skill
# THE BRAIN HAS TO BE IN THE CONTAINER THAT RUNS IT.
# perseus.py installs the package to /opt/perseus ON THE HOST, and then writes a systemd unit whose
# ExecStart is `docker exec colt-web python3 /opt/perseus/perseus/hub.py --cycle`. colt-web mounts
# only colt_webdata:/data and colt_events:/var/log/colt, so that path does not exist inside it and
# the daily cycle has failed with "No such file or directory" EVERY NIGHT since it was installed.
# That is why every project reports `enforcing cycle 0`: hub.cycle() increments to 1 on its first
# successful run, so cycle 0 means no cycle has ever completed, so publish() has never written a
# blocklist, so check() iterates an empty pattern list and allows everything on all five sites.
# The 4-model consensus, the promotion gate and the abuse reporting were all built and none of them
# has ever executed in production.
# Shipped in the IMAGE, like the engine above, so the artifact carries its own code and there is no
# host path to drift.
COPY perseus /opt/perseus/perseus
COPY colt_auth.py /opt/colt_auth.py
COPY user_store.py /opt/user_store.py
COPY roles.py /opt/roles.py
COPY webapp/backend/app ./app
COPY --from=fe /fe/dist ./frontend_dist
ENV ENGINE=/opt/shodan-skill/scripts/run_assessment.py FRONTEND_DIST=/app/frontend_dist DATA_DIR=/data JOBS_DIR=/data/jobs
RUN mkdir -p /data/jobs
EXPOSE 8000
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
