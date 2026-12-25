# Cassandra — Colt AE assistant bot (Python, DeepSeek-backed, zero-trust).
# Ships Playwright/Chromium for the JS-render FALLBACK (cheap HTTP is tried first).
# Set ENABLE_BROWSER=0 in .env to disable the browser fallback (lighter, HTTP-only).
#
# UBUNTU 24.04, NOT DEBIAN 13 (22 Dec 2026). Chromium's runtime needs libxml2, and Debian 13's
# libxml2 carries CRITICAL CVE-2026-6653 marked <no-dsa> (no fix will be issued for trixie or
# bookworm). Ubuntu 24.04 fixed it in 2.9.14+dfsg-1.3ubuntu3.8. colttechbot already runs on
# ubuntu:24.04 and scans clean, so this is the base the estate already trusts.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1
# OS_PATCH_LEVEL is the date the OS packages were last refreshed. It is COMMITTED on purpose: an
# unchanged RUN line is served from the layer cache for months, and `apt-get upgrade` inside a cached
# layer upgrades nothing. Changing the date is what makes the fixes arrive.
ARG OS_PATCH_LEVEL=2026-12-25
RUN set -eu; \
    printf 'Acquire::Retries "5";\nAcquire::http::Timeout "30";\nAcquire::https::Timeout "30";\n' \
      > /etc/apt/apt.conf.d/99-retries; \
    apt-get update 2>/tmp/apt.err || { echo "=== apt-get update failed ==="; cat /tmp/apt.err; exit 100; }; \
    echo "OS patch level $OS_PATCH_LEVEL"; \
    apt-get upgrade -y 2>/tmp/apt.err || { echo "=== apt-get upgrade failed ==="; cat /tmp/apt.err; exit 100; }; \
    apt-get install -y --no-install-recommends ca-certificates tzdata python3 python3-pip 2>/tmp/apt.err \
      || { echo "=== apt-get install failed ==="; cat /tmp/apt.err; exit 100; }; \
    rm -f /tmp/apt.err
# Pinned manifest, not package names — see cassandra-bot/requirements.txt for why.
COPY cassandra-bot/requirements.txt /tmp/requirements.txt
# The installer leaves with the build: pip vendors certifi 2026.6.17 (CRITICAL CVE-2026-144304)
# and nothing in this container installs packages at runtime. See webapp/Dockerfile.
# UBUNTU'S pip CANNOT BE UPGRADED IN PLACE (22 Dec 2026, rollout HALTED on all three projects):
# the manifest pins pip==26.2.0, so pip tried to replace python3-pip's 24.0 and died with
# "Cannot uninstall pip 24.0, RECORD file not found. Hint: The package was installed by debian."
# --ignore-installed puts the whole manifest (pip 26.2 included) BESIDE Ubuntu's packages instead
# of replacing them; then pip removes its own copy and apt purges Ubuntu's.
RUN pip3 install --no-cache-dir --break-system-packages --ignore-installed -r /tmp/requirements.txt \
 && playwright install --with-deps chromium \
 && python3 -m pip uninstall -y --break-system-packages pip \
 && apt-get purge -y python3-pip && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/* /tmp/requirements.txt
COPY colt_auth.py /opt/colt_auth.py
COPY user_store.py /opt/user_store.py
COPY cassandra-bot/cassandra_bot.py /opt/cassandra_bot.py
CMD ["python3", "/opt/cassandra_bot.py"]
