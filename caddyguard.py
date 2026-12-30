#!/usr/bin/env python3
"""
caddyguard.py — ONE COMMAND. Install the shared-proxy guardrails and restore jobhuntwow.

    python caddyguard.py                install everything, restore jhw, verify
    python caddyguard.py --check        read-only: what is installed, is the live config healthy
    python caddyguard.py --no-restore   install the guardrails, leave jobhuntwow alone

WHAT IT DOES (the fix for the 2026-08-07 outage, end to end)
------------------------------------------------------------
RCA, three sentences: a deploy at 16:15:56 UTC on 6 Aug rewrote the SHARED /opt/videodead/Caddyfile
and truncated jobhuntwow's block (directives and closing brace gone). Nothing noticed, because
Caddy reads its config only at start — the running process served from memory for 12 hours.
Patchwatch's kernel upgrade rebooted the box at 04:22:42 on 7 Aug; Caddy re-read the file, rejected
it, and every domain on the host went down together.

This installs the three properties that make that impossible, plus the two that make it visible:

  1. ISOLATION      — the monolith becomes GENERATED. Each project owns exactly one fragment under
                      /opt/caddyguard/blocks/. A project can no longer delete another's bytes
                      because it never touches them. (Fragment+assembler rather than conf.d/import:
                      the container bind-mounts a single FILE, so an import directory would need a
                      new mount, i.e. editing videodead's compose and RECREATING the shared proxy —
                      a deliberate outage of every site in order to fix an outage.)
  2. WRITE-TIME     — nothing reaches the live file until `caddy validate` accepts it, run in the
     VALIDATION      container's OWN image AND environment, plus a brace-balance and marker-pairing
                      check that would have caught this exact defect with no container at all.
  3. RUNTIME        — a systemd timer validates the LIVE file every 10 minutes and 2 minutes after
     DETECTION       boot, alerts to Telegram, and self-heals by rebuilding from the fragments.
  4. REBOOT GATE    — patchwatch now refuses to reboot while the proxy config is invalid. The
                      reboot was the detonator and it was ours.
  5. EXTERNAL EYES  — .github/workflows/uptime.yml probes all four domains from GitHub every 10
                      minutes. Monitoring that lives on the box cannot report the box being down;
                      nothing told the operator for ~6 hours.

RESTORE: jobhuntwow's block survived the repair as an EMPTY site block, because its directives were
genuinely gone from the file. They still exist in /opt/videodead/Caddyfile.bak.1786032956 — the
backup the offending deploy took of the GOOD file, seconds before it wrote the bad one. The agent
picks the newest backup whose jhw block is brace-balanced, so it can never restore rubble.

ONE SSH SESSION. Windows OpenSSH has no ControlMaster and OpenSSH 9.8 enables PerSourcePenalties,
so a burst of short sessions is what sshd refuses. Everything below is a single base64'd script.
"""
import argparse
import base64
import hashlib
import os
import sys

from recover import HOST, SITES, ssh_script, sections, probe

HERE = os.path.dirname(os.path.abspath(__file__))
GUARD = os.path.join(HERE, "deploy", "caddyguard")


def _b64(path):
    return base64.b64encode(open(path, "rb").read()).decode()


# JOBHUNTWOW IS A DIFFERENT PROJECT AND OWNS ITS OWN BLOCK.
# jobhuntwow-app/deploy/caddy/jobhuntwow.caddy is the snippet ITS deploy (`python jhw.py deploy`
# -> deploy_direct.py -> deploy/fix_caddy.py) writes into the shared Caddyfile. If this repo kept
# a second copy and pushed it every ship, the two projects would overwrite each other forever —
# that is the "a value with two homes" defect this file exists to prevent, one level up.
# So: prefer THEIR file when the sibling checkout is present; the local copy is only a fallback
# for a machine that does not have it. Same block either way, one authority.
JHW_APP = os.path.join(HERE, "jobhuntwow-app", "deploy", "caddy", "jobhuntwow.caddy")
JHW_FALLBACK = os.path.join(HERE, "deploy", "caddy", "jobhuntwow.caddy")


def jhw_snippet():
    """(path, authoritative) for jobhuntwow's block, or (None, False) when we cannot see it.

    THE 2026-10-16 OUTAGE, FOUND 2026-10-22. www.jobhw.org answered ERR_SSL_PROTOCOL_ERROR for six
    days because this function silently fell back.

    JHW_APP is the authority and it declares three hosts:
        www.jobhuntwow.com, jobhw.org, www.jobhw.org { reverse_proxy jhw-web:8000 }
    JHW_FALLBACK, the copy in THIS repo, declares only the two jobhuntwow.com names. It is stale,
    and `jobhuntwow-app/` is gitignored here (zero tracked files, measured).

    So on the operator's laptop the authority exists and the right block is pushed. On a GitHub
    runner it does not exist, the fallback was chosen WITHOUT SAYING SO, and the RESTORE step
    below copies the chosen block over the droplet's fragment. The moment production deploys moved
    into CI, the first green run rewrote jobhuntwow's fragment without jobhw.org, no site block
    matched that SNI, and the TLS handshake failed.

    Defect class 37 exactly: a feature guarded by `if <derived thing>` fails silently by
    construction. It is also class 19, a path that behaves differently depending on which machine
    runs it, and class 1: an actor that cannot see its subject must not act on it.

    FAIL CLOSED. If the authority is absent we return None and the caller SKIPS the jhw fragment
    entirely. Not touching a fragment is always safe; overwriting one from a copy we know is stale
    is how a domain disappears.
    """
    if os.path.exists(JHW_APP):
        return JHW_APP, True
    return None, False


def build(restore, check_only):
    agent = _b64(os.path.join(GUARD, "agent.py"))
    import estate as _estate          # ONE HOME for which sites exist
    _expect = ",".join(_estate.expected_vhosts())
    # Retired names go with it: the agent converges the proxy onto estate.py on
    # every run, so a site that ended stops being served without a second command.
    _retire = ",".join(_estate.retire_headers())
    # Apexes only: a www variant presents the same certificate as its apex, so probing it
    # adds a line and no information. DERIVED from LIVE (class 35), never typed.
    _certs = " ".join(sorted(h for h in _estate.LIVE if not h.startswith("www.")))
    svc = _b64(os.path.join(GUARD, "caddyguard.service"))
    tmr = _b64(os.path.join(GUARD, "caddyguard.timer"))
    jhw_path, jhw_ok = jhw_snippet()
    # SAY WHICH SOURCE WAS CHOSEN, ALWAYS. The silent fallback cost www.jobhw.org six days.
    if jhw_ok:
        print("  jhw block: %s (authoritative)" % jhw_path)
    elif os.environ.get("GITHUB_ACTIONS") == "true":      # expected there, on every run: a fact, not a warning
        print("  jobhw.org's proxy block belongs to its own repository: left exactly as it is")
    else:
        print("  [!] jhw block: the authoritative file is NOT on this machine\n"
              "      (%s)\n"
              "      jobhuntwow's fragment will be LEFT ALONE rather than overwritten from a\n"
              "      stale copy. This is normal on a CI runner, where jobhuntwow-app/ is not\n"
              "      checked out. Ship jobhuntwow from a machine that has it." % JHW_APP)
    jhw = _b64(jhw_path) if jhw_ok else ""
    colt = _b64(os.path.join(HERE, "deploy", "caddy", "cybergod.caddy"))
    with open(os.path.join(HERE, "patchwatch", "patchwatch.py"), "rb") as fh:
        pw_bytes = fh.read().replace(b"\r\n", b"\n")       # the same bytes from this PC and from GitHub
    pw, pw_sha = base64.b64encode(pw_bytes).decode(), hashlib.sha256(pw_bytes).hexdigest()
    return (r"""
set +e
export LC_ALL=C

echo "#### INSTALL"
mkdir -p /opt/caddyguard/blocks /opt/caddyguard/backups
echo '%s' | base64 -d > /opt/caddyguard/agent.py
chmod 755 /opt/caddyguard/agent.py
# THE ROSTER TRAVELS WITH THE AGENT. estate.py is the one home and it lives in the repo; the
# agent runs on the droplet where no repo exists, so the list is exported here rather than
# duplicated there. Retiring a site is then one edit in estate.py, not two that drift.
export CADDY_EXPECT='%s'
export CADDY_RETIRE='%s'
# THE CERT GATE'S SUBJECT, DERIVED. It read `cybergod.ai jobhuntwow.com s4biz.io` as a
# literal, so the moment jobhuntwow.com was retired the gate printed `no certificate
# presented` and CERT GATE FAILED on every single run - for a domain we do not own and
# Caddy correctly stopped serving. A warning that fires every time is the one that trains
# you to read past the real one, and a lapsed cert here takes every domain down together.
export CERT_HOSTS='%s'
echo '%s' | base64 -d > /etc/systemd/system/caddyguard.service
echo '%s' | base64 -d > /etc/systemd/system/caddyguard.timer
python3 -c "import ast;ast.parse(open('/opt/caddyguard/agent.py').read())" \
  && echo "agent installed + parses" || { echo "AGENT DID NOT PARSE - aborting"; exit 1; }

if [ "%s" = "check" ]; then
  echo "#### STATE"
  python3 /opt/caddyguard/agent.py show
  systemctl list-timers caddyguard.timer --no-pager 2>/dev/null | head -3
  echo "#### CHECK"
  python3 /opt/caddyguard/agent.py check
  exit 0
fi

echo "#### MIGRATE"
# Split the live monolith into per-project fragments. Idempotent: re-running just re-splits
# whatever is live, which is by definition the current truth.
python3 /opt/caddyguard/agent.py migrate

echo "#### RESTORE"
if [ "%s" = "yes" ]; then
  # THE REPO IS THE SOURCE OF TRUTH, NOT THE BACKUPS.
  # Every backup on this droplet was taken AFTER the 6 Aug damage, so "restore from the newest
  # good backup" could never recover jobhuntwow — there was no good backup left. The committed
  # block is authoritative, exactly as it already is for colt:cybergod. Ship it, then let the
  # routing predicate decide whether the live fragment needs replacing.
  echo '%s' | base64 -d > /tmp/jhw.caddy
  # AN EMPTY PAYLOAD MEANS THE AUTHORITY WAS NOT VISIBLE TO THE SENDER, so there is nothing to
  # compare against and nothing safe to install. Leaving the fragment untouched is the correct
  # action: this exact overwrite, from a stale copy, removed jobhw.org and www.jobhw.org on
  # 2026-10-16 and took six days to notice.
  if [ ! -s /tmp/jhw.caddy ]; then
    echo "jhw fragment: SKIPPED, no authoritative block was sent (left exactly as it is)"
  elif ! cmp -s /tmp/jhw.caddy /opt/caddyguard/blocks/jhw__jobhuntwow.caddy 2>/dev/null; then
    echo "jhw fragment differs from the authoritative block — installing the authoritative one"
    diff /opt/caddyguard/blocks/jhw__jobhuntwow.caddy /tmp/jhw.caddy 2>/dev/null | head -12
    cp /tmp/jhw.caddy /opt/caddyguard/blocks/jhw__jobhuntwow.caddy
  else
    echo "jhw fragment already matches the authoritative block"
  fi
  python3 /opt/caddyguard/agent.py restore jhw:jobhuntwow

  # TAMPER CHECK — CONSISTENCY IS NOT AUTHENTICITY.
  # Every fragment with a committed counterpart is compared to it. A difference is reported by
  # NAME and the committed block is reinstalled, so a hand-edit on the droplet cannot survive a
  # ship. This is the only check on this box that asks "is this OUR config", as opposed to
  # "does the running config match the file".
  echo '%s' | base64 -d > /tmp/colt.caddy
  if ! cmp -s /tmp/colt.caddy /opt/caddyguard/blocks/colt__cybergod.caddy 2>/dev/null; then
    echo "TAMPER/DRIFT: colt:cybergod differs from the COMMITTED block - reinstalling it"
    diff /opt/caddyguard/blocks/colt__cybergod.caddy /tmp/colt.caddy 2>/dev/null | head -20
    cp /tmp/colt.caddy /opt/caddyguard/blocks/colt__cybergod.caddy
  else
    echo "colt:cybergod matches the committed block (no host-side edit)"
  fi

  # tasks:kaneo (Kaneo, tasks.herkos.net). Compared ONLY once tasks.py has installed it: tasks.py
  # writes the fragment through `agent.py write` once colt-web answers the herkos.net sign-in gate, and
  # installing it here before that would publish a board whose first visitor becomes its admin.
  echo '__TASKS_B64__' | base64 -d > /tmp/tasks.caddy
  if [ -f /opt/caddyguard/blocks/tasks__kaneo.caddy ]; then
    if ! cmp -s /tmp/tasks.caddy /opt/caddyguard/blocks/tasks__kaneo.caddy 2>/dev/null; then
      echo "TAMPER/DRIFT: tasks:kaneo differs from the COMMITTED block - reinstalling it"
      diff /opt/caddyguard/blocks/tasks__kaneo.caddy /tmp/tasks.caddy 2>/dev/null | head -20
      cp /tmp/tasks.caddy /opt/caddyguard/blocks/tasks__kaneo.caddy
    else
      echo "tasks:kaneo matches the committed block (no host-side edit)"
    fi
  else
    echo "tasks:kaneo not installed yet (tasks.py writes it once the herkos.net sign-in gate answers)"
  fi

  # crm:warpdrive (the CRM, crm.herkos.net). Same rule as tasks: compared only once crm.py has
  # installed it, because crm.py writes it only after colt-web's gate refuses anonymous requests.
  echo '__CRM_B64__' | base64 -d > /tmp/crm.caddy
  if [ -f /opt/caddyguard/blocks/crm__warpdrive.caddy ]; then
    if ! cmp -s /tmp/crm.caddy /opt/caddyguard/blocks/crm__warpdrive.caddy 2>/dev/null; then
      echo "TAMPER/DRIFT: crm:warpdrive differs from the COMMITTED block - reinstalling it"
      diff /opt/caddyguard/blocks/crm__warpdrive.caddy /tmp/crm.caddy 2>/dev/null | head -20
      cp /tmp/crm.caddy /opt/caddyguard/blocks/crm__warpdrive.caddy
    else
      echo "crm:warpdrive matches the committed block (no host-side edit)"
    fi
  else
    echo "crm:warpdrive not installed yet (crm.py writes it once the herkos.net sign-in gate answers)"
  fi

  # THE UPSTREAM CONTRACT (CADDY_ARCHITECTURE.md 2). A perfect Caddyfile in front of a missing or
  # unreachable app container still returns an empty 200 — which is exactly what the operator saw.
  # Check the thing the config points AT, not only the config.
  echo "-- jobhuntwow upstream (jhw-web:8000):"
  if docker ps --format '{{.Names}}' | grep -qx jhw-web; then
    echo "   jhw-web is running"
    NETS=$(docker inspect jhw-web --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}} {{end}}')
    N=$(echo $NETS | wc -w)
    echo "   networks: $NETS(count=$N)"
    case "$NETS" in
      *videodead_appnet*) [ "$N" -eq 1 ] \
          && echo "   OK: on videodead_appnet and on ONE network only" \
          || echo "   [!] on $N networks - Docker DNS can hand caddy an unreachable IP (intermittent 502s)" ;;
      *) echo "   [!] NOT on videodead_appnet - caddy cannot resolve jhw-web at all" ;;
    esac
    CT=$(docker ps --format '{{.Names}}' | grep -i caddy | head -1)
    # MEASURE THE BODY, not the status line. A 200 with an empty body is the whole symptom, and a
    # probe that discards the body cannot tell the two apart. This is decisive: if the upstream
    # itself returns 0 bytes the fault is INSIDE jhw-web (its own project), not in this proxy.
    for path in / /api/health; do
      B=$(docker exec "$CT" wget -qO- "http://jhw-web:8000$path" 2>/dev/null | wc -c)
      H=$(docker exec "$CT" wget -qS -O /dev/null "http://jhw-web:8000$path" 2>&1 | grep -m1 HTTP/ | tr -d '\r')
      printf '   upstream %%-12s %%s  %%s bytes%%s\n' "$path" "${H:-NO ANSWER}" "$B" \
        "$([ "$B" -lt 200 ] && echo '   <- EMPTY: jhw-web itself is serving nothing' || true)"
    done
    echo "   jhw-web health : $(docker inspect jhw-web -f '{{if .State.Health}}{{.State.Health.Status}}{{else}}no healthcheck{{end}}' 2>/dev/null)"
    echo "   jhw-web image  : $(docker inspect jhw-web -f '{{.Config.Image}} started {{.State.StartedAt}}' 2>/dev/null)"
  else
    echo "   [!] jhw-web is NOT running - nothing to reverse_proxy to. Start it from ITS own project."
    docker ps -a --format '{{.Names}}\t{{.Status}}' | grep -i jhw || true
  fi
else
  echo "skipped (--no-restore)"
fi

echo "#### ASSEMBLE"
python3 /opt/caddyguard/agent.py assemble --apply

echo "#### TIMER"
systemctl daemon-reload
systemctl enable --now caddyguard.timer >/dev/null 2>&1 && echo "caddyguard.timer enabled"
systemctl list-timers caddyguard.timer --no-pager 2>/dev/null | head -3
echo "-- first run:"
systemctl start caddyguard.service
journalctl -u caddyguard.service --no-pager -n 8 -o cat 2>/dev/null

echo "#### PATCHWATCH_GATE"
# The gate lives in patchwatch.py in the repo; report whether the droplet's copy already has it so
# the operator knows to run the patchwatch provisioner if it does not.
# THE GATE INSTALLS ITSELF. It used to print "run python patchwatch/provision_patchwatch.py",
# which (a) is a SECOND command, and (b) hard-fails without DO_API_TOKEN. But that token gates
# SNAPSHOTS AND SPACES BACKUPS, not the gate: the gate is pure code, and patchwatch's credentials
# live in /etc/patchwatch/patchwatch.env, which this never touches. So the guardrail against the
# EXACT 6 Aug mechanism sat uninstalled across several ships waiting on a credential it does not
# need. Refreshing the committed file is the whole fix, and caddyguard already has the session.
if [ -f /opt/patchwatch/patchwatch.py ]; then
  # By content, not by one word in it: until 30 Dec 2026 an installed copy was never refreshed again.
  if [ "$(sha256sum < /opt/patchwatch/patchwatch.py | cut -c1-64)" = "%s" ]; then
    echo "reboot gate PRESENT in /opt/patchwatch/patchwatch.py"
  else
    echo "reboot gate: another version is installed — installing the committed patchwatch.py (code only; env untouched)"
    cp -a /opt/patchwatch/patchwatch.py /opt/patchwatch/patchwatch.py.bak.$(date +%%Y%%m%%d-%%H%%M%%S) 2>/dev/null || true
    echo '%s' | base64 -d > /opt/patchwatch/patchwatch.py
    chmod 0755 /opt/patchwatch/patchwatch.py
    if python3 -c "import ast,sys; ast.parse(open('/opt/patchwatch/patchwatch.py').read())" 2>/dev/null \
       && grep -q "reboot_blocked" /opt/patchwatch/patchwatch.py; then
      echo "reboot gate INSTALLED and parses"
    else
      echo "[X] the installed patchwatch.py does not parse — restoring the previous copy"
      cp -a "$(ls -1t /opt/patchwatch/patchwatch.py.bak.* 2>/dev/null | head -1)" /opt/patchwatch/patchwatch.py 2>/dev/null || true
    fi
  fi
else
  # No patchwatch at all: nothing reboots this box unattended, so there is nothing to gate.
  # Installing it here would need cloud credentials for the backup, which is the provisioner's job.
  echo "patchwatch is NOT installed on this droplet — no unattended reboot, so no gate needed"
fi

echo "#### DRIFT"
# THE RUNNING PROCESS vs THE FILE. jobhuntwow stayed blank for hours because the file was right
# and the process was serving something else; `caddy reload` reported success. Compares WHAT IS
# SERVED, not bytes - see agent.py::cmd_drift for why a hash comparison is always a false positive.
python3 /opt/caddyguard/agent.py drift
# THE ROSTER. config_drift compares disk to running - so a deploy that rewrites the file AND
# reloads leaves both sides agreeing on an estate that is missing a customer's domain. Only a
# committed list of expected vhosts catches that, and it is the 6 Aug shape one level up.
python3 /opt/caddyguard/agent.py roster
echo '--- ADMIN API ---'
python3 /opt/caddyguard/agent.py admin
echo "   --- REFUSAL PATH (read-only: temp dir + throwaway container, live file untouched) ---"
python3 /opt/caddyguard/agent.py selftest
if python3 /opt/caddyguard/agent.py drift 2>/dev/null | grep -q '^DRIFT'; then
  echo "-> forcing a full admin-API load so the process matches the file"
  CT=$(docker ps --format '{{.Names}}' | grep -i caddy | head -1)
  # `caddy reload` IS the admin-API load - it adapts the file and POSTs it to /load itself.
  # (busybox wget in caddy:2-alpine has no --post-file, so hand-rolling the POST would fail.)
  docker exec "$CT" caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile && echo FORCED_LOAD_OK \
    || echo "   [!] reload refused - the file is invalid; caddyguard check --heal will rebuild it"
  sleep 3
  python3 /opt/caddyguard/agent.py drift
fi

echo "#### VERIFY"
python3 /opt/caddyguard/agent.py show
echo "-- listeners:"
(ss -lntp 2>/dev/null || netstat -lntp 2>/dev/null) | grep -E ':(80|443)\s' || echo "NOTHING on 80/443"
echo "-- proxy:"
docker ps -a --filter name=caddy --format '{{.Names}}\t{{.Status}}'
echo "-- TLS certificate expiry (a lapsed cert takes EVERY domain down together):"
for d in $CERT_HOSTS; do
  END=$(echo | openssl s_client -connect 127.0.0.1:443 -servername "$d" 2>/dev/null \
        | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
  if [ -n "$END" ]; then
    LEFT=$(( ( $(date -d "$END" +%%s) - $(date +%%s) ) / 86400 ))
    if [ "$LEFT" -lt 7 ]; then printf '   [X] %%-28s %%s days left  <- EXPIRING\n' "$d" "$LEFT"; CERTBAD=1
    elif [ "$LEFT" -lt 21 ]; then printf '   [!] %%-28s %%s days left  <- RENEW SOON\n' "$d" "$LEFT"
    else printf '   %%-32s %%s days left\n' "$d" "$LEFT"; fi
  else
    printf '   [X] %%-28s no certificate presented\n' "$d"; CERTBAD=1
  fi
done
# A LAPSED CERT TAKES EVERY DOMAIN DOWN TOGETHER, and it does it on a schedule nobody is watching.
# Printing "5 days left" into a 400-line deploy log is not a warning, it is a fact nobody reads.
# Caddy renews at 30 days; still under 7 means renewal has been FAILING for three weeks.
if [ -n "$CERTBAD" ]; then echo "   [X] CERT GATE FAILED — renewal is not working, this is days from an outage"; fi
echo "-- local probes (code + BYTES: an empty 200 is what 'the site is dead' looks like):"
for u in https://herkos.net/api/me https://herkos.net/observe/ https://www.jobhw.org/ https://jobhw.org/ https://s4biz.io/api/health; do
  R=$(curl -sk -o /tmp/body -w '%%{http_code} %%{size_download}' --max-time 12 "$u")
  CODE=${R%% *}; BYTES=${R##* }
  FLAG=""
  # ZERO bytes is the definitive symptom and the one that produced this check: jobhuntwow answered
  # `200 OK` with `Content-Length: 0` for weeks while every status-code probe called it healthy.
  #
  # `< 200 bytes` was too blunt and false-positived on its first real encounter: s4biz.io/api/health
  # legitimately returns 47 bytes of JSON and was labelled "the upstream is not answering" on a
  # working upstream. A health endpoint is SUPPOSED to be small, so size alone cannot judge it -
  # and a warning that is wrong every single run is how the operator learns to skip this section,
  # which costs far more than the check ever buys.
  # So: 0 bytes always fails. A small body on a PAGE path is suspicious and says so in weaker words.
  # A small body under /api/ is normal and is reported as a plain number, which is the actual signal.
  case "$CODE" in
    2*)
      if [ "$BYTES" -eq 0 ]; then
        FLAG="   <- EMPTY BODY, the upstream is not answering"
      elif [ "$BYTES" -lt 200 ] && ! printf '%%s' "$u" | grep -q '/api/'; then
        FLAG="   <- suspiciously small for a page - check it renders"
      fi
      ;;
    3*|401)  : ;;   # a redirect legitimately has no body; 401 is the healthy answer for /api/me
    *)       FLAG="   <- FAILED" ;;
  esac
  printf '   %%-42s %%s  %%s bytes%%s\n' "$u" "$CODE" "$BYTES" "$FLAG"
done
echo "END"
""" % (agent, _expect, _retire, _certs, svc, tmr, "check" if check_only else "install",
       "yes" if restore else "no", jhw, colt, pw_sha, pw)).replace(
        "__TASKS_B64__", _b64(os.path.join(HERE, "deploy", "caddy", "tasks.caddy"))).replace(
        "__CRM_B64__", _b64(os.path.join(HERE, "deploy", "caddy", "crm.caddy")))


def _selftest():
    """RENDER THE SCRIPT BEFORE SHIPPING IT.

    This function exists because I broke it exactly this way: a `printf '%-28s'` added to a
    %-FORMATTED string, so Python consumed the spec and build() raised — and the failure was
    invisible because the caller only echoed stdout. CLAUDE.md has carried the "a literal % must
    be %%" rule since the `[100%%]` progress line; a rule that is not enforced is a rule that gets
    broken. Rendering both variants costs microseconds and makes the class impossible to ship.
    """
    for restore in (True, False):
        for check in (True, False):
            try:
                out = build(restore, check)
            except (TypeError, ValueError) as e:
                sys.exit("[X] caddyguard script does not render (%s: %s)\n"
                         "    Almost certainly a bare %% inside the %%-formatted template — it must "
                         "be %%%%.\n    Nothing was sent to the droplet." % (type(e).__name__, e))
            # NOTE: the RENDERED script legitimately contains shell format specs — `printf '%s'`
            # is ordinary shell. Asserting their absence confuses the shell's specs with Python's
            # and fails on correct output. The only thing worth asserting here is that Python's
            # own substitution completed without raising; a bare % in the template is exactly
            # what makes it raise.
            # The script's final line is  echo "END"  — quote included, so endswith("END") is
            # off by one character. Match the line, not a suffix.
            if 'echo "END"' not in out:
                sys.exit("[X] caddyguard script rendered truncated — refusing to send it.")
    return True


def main():
    _selftest()
    ap = argparse.ArgumentParser(description="Install shared-proxy guardrails; restore jobhuntwow.")
    ap.add_argument("--check", action="store_true", help="read-only status, change nothing")
    ap.add_argument("--no-restore", action="store_true", help="do not restore the jhw block")
    a = ap.parse_args()

    print("=" * 78)
    print("CADDY GUARD  ·  %s" % HOST)
    print("isolation · write-time validation · runtime watchdog · reboot gate · external eyes")
    print("=" * 78)

    out, err, rc = ssh_script(build(not a.no_restore, a.check), timeout=600)
    if not out:
        print("ssh failed (rc=%s): %s" % (rc, (err or "").strip()[:400]))
        return 2

    # Print EVERY section the remote script emitted, in the order it emitted them. A hardcoded
    # list here silently swallowed the DRIFT section on its first run: the check executed on the
    # droplet and nobody ever saw the answer. A second home for "which sections exist" is exactly
    # the drift this file exists to prevent.
    for k, sec in sections(out).items():
        if sec.strip():
            print("\n--- %s ---" % k)
            print("   " + sec.replace("\n", "\n   "))
    if (err or "").strip():
        print("\n[stderr] " + err.strip()[:500])

    print("\n--- OUTSIDE VIEW ---")
    import estate as _est
    from recover import probe_landing as _probe_landing
    good, off_estate = 0, []
    for u in SITES:
        # WHERE IT LANDED, NOT JUST WHAT ANSWERED. urlopen follows redirects, so a 200 here can be
        # a different domain's 200. See estate.landing_ok and recover.probe_landing: this is the
        # check that printed 10/10 while jobhw.org handed every visitor to jobhuntwow.com.
        st, note, landed = _probe_landing(u)
        land_ok, land_why = _est.landing_ok(u, landed)
        # REACHABILITY ONLY in this count. A host that answers but redirects off the estate IS
        # answering, and folding the two together made one number mean two things - so "7/10
        # endpoints answering" claimed three dead endpoints when every one of them replied.
        # 401 from /api/me is the HEALTHY answer for the authenticated endpoint.
        ok = bool(st and st < 500)
        good += 1 if ok else 0
        extra = ""
        if st and landed and landed.rstrip("/") != u.rstrip("/"):
            extra = "  -> %s" % landed          # always SHOW the hop, healthy or not (class 5)
        print("   %-42s %s%s" % (u, ("HTTP %d" % st) if st else note, extra))
        if not land_ok:
            off_estate.append((u, land_why))
            print("      [!] %s" % land_why)

    # THE REMOTE SCRIPT'S OWN VERDICTS, SURFACED. A line printed into a 400-line deploy log is
    # not a warning; it is a fact nobody reads. Both of these were only ever printed:
    #   · the cert gate — a lapsed certificate takes EVERY domain down together, on a schedule;
    #   · the reboot gate — the literal 6 Aug mechanism, and it stayed MISSING across ships.
    # Neither is fatal to a deploy that already verified, so they are reported loudly and folded
    # into the exit code rather than aborting a good release.
    body = out or ""
    warn = []
    if "CERT GATE FAILED" in body:
        warn.append("TLS: a certificate is under 7 days from expiry or absent. Caddy renews at 30 "
                    "days, so this means renewal has been FAILING for three weeks.")
    if "reboot gate MISSING" in body and "reboot gate INSTALLED" not in body:
        warn.append("PATCHWATCH: the reboot gate is still absent — an unattended kernel reboot "
                    "could detonate a damaged proxy config, exactly as on 6 Aug 2026.")
    # A REDIRECT OFF THE ESTATE IS A WARNING, NOT A FOOTNOTE. It was invisible for the whole
    # transition because the probe followed it and graded the destination instead.
    #
    # WHO IT BLOCKS IS NOT WHO IT CONCERNS. The first version appended every one of these to
    # `warn`, which fails this run - and the first thing it did was fail cybergod.ai's production
    # pipeline over jobhw.org, on a runner with no jobhuntwow-app checked out. Nothing in that
    # release could have fixed it, so it would have stayed red until somebody shipped a different
    # project, blocking unrelated work. Reported against another project it names that project's
    # own command; against this one it still fails, because here it is repairable.
    other = []
    for u, why in off_estate:
        owner, cmd = _est.repair_command(u)
        if owner == _est.THIS_PROJECT or not owner:
            warn.append("DOMAIN: " + why)
        else:
            other.append((owner, cmd, why))
    if other:
        print("\n" + "-" * 78)
        for owner, cmd, why in other:
            print("[!] DOMAIN (%s, not this project): %s" % (owner, why))
        cmds = sorted({c for _o, c, _w in other if c})
        for c in cmds:
            print("    Fix it where it lives:  %s" % c)
        print("    Not failing this run: nothing in a %s release can repair it."
              % _est.THIS_PROJECT)

    print("\n" + "=" * 78)
    if warn:
        for w in warn:
            print("[X] " + w)
        print("-" * 78)
    print("%d/%d endpoints answering." % (good, len(SITES)))
    print("From now on: no project writes the shared file. Each writes its own fragment via")
    print("`caddyguard write <name> <file>` and the guard assembles, validates and reloads.")
    print("=" * 78)
    if warn:
        return 1
    return 0 if good == len(SITES) else 1


if __name__ == "__main__":
    sys.exit(main())
