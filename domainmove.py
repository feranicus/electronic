#!/usr/bin/env python3
"""domainmove.py - the canonical host moves, and everything that has to follow it, follows it.

A BUILDING BLOCK. ship.py calls it; the operator never has to (CLAUDE.md principle 7).

    python domainmove.py              DNS: do the names we are moving TO point at the droplet?
                                      Read-only. Also says when a DEPARTING name stops resolving
                                      here, which is the signal to retire it (Phase B).
    python domainmove.py --grafana    Grafana's root URL follows the canonical host. One ssh
                                      session: measure, edit only the files that carry the old
                                      URL, recreate ONLY the grafana service, prove it took.

WHY IT EXISTS (12 Dec 2026). cybergod.ai was not renewed (GoDaddy asked about EUR 300 for the .ai
term) and the platform moved to herkos.net, held at Squarespace. Same droplet, same containers,
same Caddy; only the name changes, exactly as jobhuntwow.com -> jobhw.org did on 6 Dec. Two things
in that move are not in this repo and therefore cannot be fixed by an edit here:

  * DNS. Squarespace has no public DNS API, so the A records are a console job (THE ONE IRREDUCIBLE
    HUMAN INPUT). What we CAN do is refuse to deploy before they exist: Caddy asks Let's Encrypt
    for a certificate the moment a hostname is in its config, the HTTP-01 challenge can only
    succeed once the name points here, and deploy_web_direct.py's own verify
    (`curl --resolve <host>:443:127.0.0.1 .../api/me`) reads "no certificate" as 000 and RESTARTS
    THE SHARED PROXY for every domain on the box. So DNS is checked first, and a name that points
    elsewhere stops the release before anything moves.

  * GRAFANA's root URL. Grafana is `grafana:3000` in the VideoDead stack, served under /observe,
    and it builds its login and post-login redirects and its alert links from root_url. That value
    lives in that stack's compose/env/ini files on the droplet, which no committed file describes.
    Left alone, logging in at herkos.net/observe bounces to cybergod.ai the day the registrar
    parks it.

EVERYTHING IS DERIVED FROM estate.py (class 32): the names we arrive at are this project's LIVE
names that are not DEPARTING; the names we leave are this project's DEPARTING names; Grafana's
target URL is this project's LIVE_PATHS entry for /observe. Retargeting the next move is an edit to
estate.py and nothing here.
"""
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import estate  # noqa: E402

DROPLET = os.environ.get("DROPLET_HOST", "64.225.108.200")

# Exit codes ship.py reads. UNKNOWN is never a pass (class 1) and never a refusal either: a machine
# with no resolver cannot say anything about DNS, and saying "not configured" would send the
# operator to the registrar to fix something that may already be right.
OK, FAILED, UNKNOWN, DNS_NOT_READY = 0, 1, 2, 3


def _mine(host):
    return estate.owner_of(host) == estate.THIS_PROJECT


def arrivals():
    """The names this project is moving TO: its LIVE hosts that are not leaving."""
    return sorted(h for h in estate.LIVE if _mine(h) and h not in estate.DEPARTING)


def departures():
    """The names this project is leaving and still serves (a 308 hand-over)."""
    return sorted(h for h in estate.LIVE if _mine(h) and h in estate.DEPARTING)


def grafana_root():
    """Grafana's root URL, from the ONE place the estate says where /observe lives."""
    for label, (url, _codes) in sorted(estate.LIVE_PATHS.items()):
        if label.endswith("/observe") and _mine(url):
            return url if url.endswith("/") else url + "/"
    return ""


def old_observe_markers():
    """Substrings that identify the OLD root URL in a config file: '<departing apex>/observe'.

    www variants are covered by the apex substring. A departing name with no /observe of its own is
    still listed, because root_url is whatever somebody once typed, not what the roster says.
    """
    # DEPARTING, not departures(): a RETIRED name has left LIVE, but the root_url somebody typed
    # does not leave Grafana's env with it. Deriving from LIVE would stop the migration looking
    # for the old URL on exactly the day it matters most.
    out = []
    for h in sorted(x for x in estate.DEPARTING if _mine(x)):
        apex = h[4:] if h.startswith("www.") else h
        m = apex + "/observe"
        if m not in out:
            out.append(m)
    return out


def resolves_to(host, resolver=None):
    """[IPv4 addresses] or [] when the name does not resolve. Never raises."""
    resolver = resolver or socket.getaddrinfo
    try:
        return sorted({ai[4][0] for ai in resolver(host, None, socket.AF_INET)})
    except Exception:
        return []


def dns_report(resolver=None, droplet=DROPLET):
    """(code, lines). Pure apart from the resolver, so the test can drive every branch."""
    lines = []
    new, old = arrivals(), departures()
    if not new:
        return FAILED, ["[X] estate.py names no host for this project that is not departing - "
                        "there is nothing to move TO"]
    # THE CONTROL. A sibling we know is served here. If even that does not resolve from this
    # machine, DNS cannot be measured here and nothing below would mean anything.
    controls = [h for h in sorted(estate.LIVE) if not _mine(h) and h not in estate.DEPARTING]
    control_ok = any(droplet in resolves_to(h, resolver) for h in controls)
    if not control_ok:
        lines.append("[?] DNS cannot be measured from this machine: no sibling on the roster (%s) "
                     "resolves to %s here. UNKNOWN, not a pass." % (", ".join(controls) or "none",
                                                                     droplet))
        return UNKNOWN, lines

    missing = []
    for h in new:
        ips = resolves_to(h, resolver)
        here = droplet in ips
        lines.append("%s %-22s A -> %s" % ("[ok]" if here else "[X] ", h,
                                            ", ".join(ips) or "(no A record)"))
        if not here:
            missing.append(h)

    for h in old:
        ips = resolves_to(h, resolver)
        when, why = estate.DEPARTING[h]
        if droplet in ips:
            lines.append("[i]  %-22s still resolves here: the 308 hand-over to %s is live "
                         "(departing since %s)" % (h, new[0], when))
        else:
            # PHASE B. Measured, never taken from the registrar's calendar: .ai is a ccTLD and may
            # not follow GoDaddy's standard +5 days. The roster probe will also go red, naming
            # both ends, because the name now lands somewhere that is not ours.
            lines.append("[!]  %-22s NO LONGER RESOLVES HERE (%s). Retire it now: move it from "
                         "estate.LIVE to estate.RETIRED, delete its redir block from "
                         "deploy/caddy/cybergod.caddy, set CADDY_EXPECT in stagegate.py to the "
                         "arrivals only, then ship. Until then Caddy keeps asking for a "
                         "certificate for a name nobody here holds."
                         % (h, ", ".join(ips) or "no A record"))

    if missing:
        lines.append("")
        lines.append("DNS IS NOT READY for %s. Nothing was deployed." % ", ".join(missing))
        lines.append("Set these at the registrar (Squarespace: Domains -> the domain -> DNS ->")
        lines.append("DNS Settings). DELETE the 'Squarespace Defaults' website records for @ and")
        lines.append("www first; they win over anything added underneath.")
        lines.append("")
        lines.append("   TYPE   HOST   DATA")
        apexes = sorted({(h[4:] if h.startswith("www.") else h) for h in missing})
        for apex in apexes:
            lines.append("   A      @      %s      (%s)" % (droplet, apex))
            lines.append("   A      www    %s      (www.%s)" % (droplet, apex))
        lines.append("")
        lines.append("No CNAME, no URL forwarding: Caddy on the droplet serves the name and fetches")
        lines.append("its own certificate. When nslookup shows %s, run the ship again." % droplet)
        return DNS_NOT_READY, lines
    return OK, lines


# ------------------------------------------------------------------------------------- grafana
def grafana_script(new_root, markers):
    """The ONE ssh session. Bash, so it runs where the files are. Sections are '#### NAME'.

    Rules it carries, each paid for in this repo:
      * the grafana it touches is the one the SHARED PROXY reaches: same compose project as the
        caddy container, service `grafana`. colt-stack's standalone colt-grafana is never touched.
      * it edits only files under that project's working dir that CONTAIN the old marker, backs
        each up, and writes IN PLACE (`printf > file`) after a size floor - a bind-mounted file
        follows its inode, and an empty substitution must never blank a config (class 54).
      * it recreates ONLY grafana (--no-deps --no-build --force-recreate): env is baked at
        creation, so a restart would keep the old value. Amnezia, VideoDead's app, joplin and
        every other container are left alone (principle 4).
      * it proves the result from Grafana itself (appUrl in /api/frontend/settings), not from the
        file it wrote (class 1: assert the remote state, never deduce it).
    """
    pat = "|".join(m.replace(".", "\\.") for m in markers) or "^$"
    sed_expr = ";".join("s#%s#%s#g" % (m.replace(".", "\\."),
                                       new_root.split("//", 1)[1].rstrip("/"))
                        for m in markers)
    return r"""set -u
NEW='%(new)s'
PAT='%(pat)s'
echo "#### FIND"
CADDY=$(docker ps --format '{{.Names}}' | grep -E '(^|[-_])caddy([-_]|$)' | grep -v staging | head -1)
PROJ=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$CADDY" 2>/dev/null)
CT=$(docker ps --filter "label=com.docker.compose.project=$PROJ" --filter "label=com.docker.compose.service=grafana" --format '{{.Names}}' | head -1)
echo "caddy=$CADDY project=$PROJ grafana=$CT"
if [ -z "$CADDY" ] || [ -z "$PROJ" ] || [ -z "$CT" ]; then echo "#### VERDICT"; echo "UNKNOWN no grafana found beside the shared proxy"; exit 0; fi
WD=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$CT")
CFS=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$CT")
ENVURL=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$CT" | sed -n 's/^GF_SERVER_ROOT_URL=//p')
echo "#### BEFORE"
echo "workdir=$WD"
echo "compose=$CFS"
echo "env_root_url=${ENVURL:-<unset>}"
APP=$(docker exec "$CT" wget -qO- http://127.0.0.1:3000/observe/api/frontend/settings 2>/dev/null | grep -o '"appUrl":"[^"]*"' | head -1)
echo "running_${APP:-appUrl=<unreadable>}"
echo "#### FILES"
FILES=$(grep -rlE "$PAT" "$WD" --include='*.yml' --include='*.yaml' --include='.env' --include='*.env' --include='*.ini' 2>/dev/null | grep -v '\.bak' || true)
echo "${FILES:-<none>}"
CHANGED=0
for f in $FILES; do
  old=$(wc -c < "$f")
  cp -p "$f" "$f.bak.$(date +%%s)"
  NEWTXT=$(sed -E '%(sed)s' "$f")
  new=$(printf '%%s\n' "$NEWTXT" | wc -c)
  if [ "$new" -lt $((old / 2)) ]; then echo "REFUSED $f: $old -> $new bytes, not written"; continue; fi
  printf '%%s\n' "$NEWTXT" > "$f"
  echo "rewrote $f"
  CHANGED=1
done
if [ "$CHANGED" = 1 ]; then
  echo "#### RECREATE"
  ARGS=""
  OLDIFS=$IFS; IFS=','; for c in $CFS; do ARGS="$ARGS -f $c"; done; IFS=$OLDIFS
  (cd "$WD" && docker compose -p "$PROJ" $ARGS up -d --no-deps --no-build --force-recreate grafana) 2>&1 | tail -5
  for i in $(seq 1 30); do
    S=$(docker inspect -f '{{.State.Status}}' "$CT" 2>/dev/null || true)
    [ "$S" = running ] && docker exec "$CT" wget -qO- http://127.0.0.1:3000/api/health >/dev/null 2>&1 && break
    sleep 2
  done
fi
echo "#### AFTER"
ENV2=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$CT" | sed -n 's/^GF_SERVER_ROOT_URL=//p')
APP2=$(docker exec "$CT" wget -qO- http://127.0.0.1:3000/observe/api/frontend/settings 2>/dev/null | grep -o '"appUrl":"[^"]*"' | head -1)
echo "env_root_url=${ENV2:-<unset>}"
echo "running_${APP2:-appUrl=<unreadable>}"
echo "#### OTHERS"
for f in $(grep -rlE "$PAT|$(echo "$PAT" | sed 's#/observe##g')" /opt --include='.env' --include='*.env' 2>/dev/null | grep -v '\.bak' | head -20); do
  echo "$f: $(grep -oE '^[A-Za-z0-9_]+=' "$f" | tr -d '=' | while read k; do grep -qE "^$k=.*($(echo "$PAT" | sed 's#/observe##g'))" "$f" && printf '%%s ' "$k"; done)"
done
echo "#### VERDICT"
case "$APP2" in
  *"$NEW"*|*"${NEW%%/}"*) echo "OK grafana appUrl is $NEW" ;;
  *appUrl*) if echo "$APP2" | grep -qE "$PAT"; then echo "FAILED grafana still answers $APP2"; else echo "FAILED grafana answers $APP2, expected $NEW"; fi ;;
  *) echo "UNKNOWN grafana settings unreadable from inside the container (no wget?)" ;;
esac
""" % {"new": new_root, "pat": pat, "sed": sed_expr}


def grafana(ssh_script=None):
    new_root = grafana_root()
    markers = old_observe_markers()
    if not new_root:
        print("  [X] estate.LIVE_PATHS has no /observe for this project - nothing to point Grafana at")
        return FAILED
    if ssh_script is None:
        import recover
        ssh_script = recover.ssh_script
    print("  grafana root URL -> %s  (replacing: %s)" % (new_root, ", ".join(markers) or "nothing"))
    out, err, rc = ssh_script(grafana_script(new_root, markers), timeout=240)
    if rc != 0 and not out:
        print("  [?] could not reach the droplet (rc %s): %s" % (rc, (err or "").strip()[:300]))
        return UNKNOWN
    for line in (out or "").splitlines():
        print("    " + line)
    verdict = ""
    if "#### VERDICT" in (out or ""):
        tail = out.split("#### VERDICT", 1)[1].strip().splitlines()
        verdict = tail[0] if tail else ""
    if verdict.startswith("OK"):
        return OK
    if verdict.startswith("FAILED"):
        print("  [X] %s" % verdict)
        return FAILED
    print("  [?] %s" % (verdict or "no verdict from the droplet - UNKNOWN, not a pass"))
    return UNKNOWN


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--grafana" in argv:
        return grafana()
    code, lines = dns_report()
    print("  domains: moving to %s  (leaving: %s)  droplet %s"
          % (", ".join(arrivals()), ", ".join(departures()) or "nothing", DROPLET))
    for line in lines:
        print("    " + line)
    return code


if __name__ == "__main__":
    sys.exit(main())
