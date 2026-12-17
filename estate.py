#!/usr/bin/env python3
"""estate.py — WHICH SITES EXIST. One home, because this value had nine of them.

WHY THIS FILE EXISTS (19 Nov 2026)
    jev.best and the two klimaanlage domains were retired. Finding every place that still
    believed in them took a derived sweep across 63 tracked files, and the list of live sites
    turned out to be written down independently in: the uptime workflow, caddyguard's probe loop,
    caddyguard's certificate loop, the vhost roster in the caddy agent, authz_audit's route map,
    fleet.py's project table, webapp/backend/app/fleet.py's project table, perseus's rollout
    targets, and perseus/hub.py's log sources.

    Nine homes for one fact. Class 32 says the newer one always loses, and it did: the uptime
    workflow kept alerting on a site nobody runs, while observemove.py refused to start because
    its own copy of the list said jev.best should answer 200. It answers 502, and has for weeks,
    because the project is gone.

    A retired site is not deleted from history here. It moves to RETIRED with the date, so the
    next person reading a 2026-10 incident about jev.best can tell "this was ours and is gone"
    from "this was never ours".

HOW TO RETIRE A SITE
    Move its entry from LIVE to RETIRED, with the date. Then `python observemove.py --apply`
    takes the vhost off the shared proxy, and every list above follows from this file.
"""

# host -> (url to probe, codes that mean healthy). The probe is part of the definition: a site
# nobody checks is a site that can die quietly, which is how klimaanlage sat at 502.
LIVE = {
    # THE CANONICAL HOST since 13 Dec 2026. cybergod.ai was not renewed (GoDaddy asked ~EUR 300
    # for the .ai term) and the platform moved to herkos.net, which is held at Squarespace.
    # Squarespace has no public DNS API, so its records are a console job (THE ONE IRREDUCIBLE
    # HUMAN INPUT): A @ and A www -> the production droplet, Squarespace website defaults deleted.
    "herkos.net":         ("https://herkos.net/", ("200",)),
    "www.herkos.net":     ("https://www.herkos.net/", ("200", "301", "302", "308")),
    # cybergod.ai and www.cybergod.ai were here (a 308 hand-over to herkos.net) until 17 Dec 2026
    # - see RETIRED below.
    # jobhuntwow.com and www.jobhuntwow.com were here until 6 Dec 2026 — see RETIRED below. They
    # were kept during the move to jobhw.org on the assumption that their DNS still pointed at this
    # droplet, which is the only window in which our own visitors can be handed to the new address.
    # MEASURED the same day: that window had already closed.
    # THE SHORT DOMAIN. Served since before the roster existed and absent from it until now,
    # which is exactly why `www.jobhw.org` answered ERR_SSL_PROTOCOL_ERROR for SIX DAYS in
    # October before anyone noticed: nothing probed it, and the vhost_roster check had to report
    # it as an unexpected host on every single run. A warning that fires every time is one the
    # operator learns to read past.
    #
    # These are PROXIED to the app, not redirected by Caddy, and that is deliberate: the app
    # issues the 301 itself (backend/app/hosts.py) so the request is OBSERVED with the host the
    # visitor actually typed. A `redir` here would be one line and would make "who tried to reach
    # jobhw.org" unanswerable. So 200/301 are both healthy answers.
    "jobhw.org":          ("https://jobhw.org/", ("200", "301", "302", "308")),
    "www.jobhw.org":      ("https://www.jobhw.org/", ("200", "301", "302", "308")),
    "s4biz.io":           ("https://s4biz.io/api/health", ("200",)),
    "www.s4biz.io":       ("https://www.s4biz.io/", ("200", "301", "302", "308")),
}

# ------------------------------------------------------------------------------------------
# WHERE A PROBE IS ALLOWED TO LAND
#
# Every LIVE entry above accepts 3xx as healthy, for a good reason: www.* and the departing names
# are SUPPOSED to redirect. But `urlopen` follows redirects, so "healthy" was being decided by the
# status of whatever the last hop answered - and on 6 Dec 2026 the last hop for jobhw.org was
# jobhuntwow.com, a domain the company no longer owns. The deploy printed 10/10 and the operator
# was told the transition was ready.
#
# So a 3xx is healthy only if it lands on a host that is still OURS. The owned set is DERIVED from
# LIVE, never retyped (class 32/35): adding a domain to the roster is the only edit needed.
# NAMES WE SERVE BUT ARE LEAVING. They are legitimate redirect SOURCES and never legitimate
# redirect DESTINATIONS, and that distinction is the whole check: while jobhuntwow.com sits in
# LIVE it is "ours", so a landing-host test against the owned set alone still passes the exact
# redirect that caused this - another guard (the roster) masking the one being added (class 13).
#
# ONE HOME per side of the fence: jobhuntwow-app/backend/app/hosts.py::DEPARTING is the app's copy
# for the project that owns the hostnames; this is the estate's. test_domain_transition.py asserts
# they agree, rather than either of them being retyped prose.
DEPARTING = {
    "cybergod.ai":        ("2026-12-13", "not renewed; canonical host moved to herkos.net"),
    "www.cybergod.ai":    ("2026-12-13", "not renewed; canonical host moved to herkos.net"),
    "jobhuntwow.com":     ("2026-12-06", "canonical host moved to jobhw.org"),
    "www.jobhuntwow.com": ("2026-12-06", "canonical host moved to jobhw.org"),
}


def owned_hosts():
    """Every hostname this estate currently serves, from LIVE + LIVE_PATHS."""
    out = set(LIVE)
    for url, _codes in LIVE_PATHS.values():
        h = url.split("//", 1)[-1].split("/")[0].split(":")[0].lower()
        if h:
            out.add(h)
    return out


def landing_ok(url, landed):
    """(ok, why) - did this probe end up somewhere we still control?

    `landed` is the post-redirect URL from recover.probe_landing(). A probe that did not move, or
    moved within the estate, is fine. One that left it is a finding and NAMES both ends.
    """
    def _host(u):
        return (str(u or "").split("//", 1)[-1].split("/")[0].split(":")[0]).lower()
    start, end = _host(url), _host(landed)
    if not end:
        return True, "no landing URL recorded - nothing to check"
    if end == start:
        return True, "served by %s itself" % start
    if end in DEPARTING:
        # Checked BEFORE the owned-set test, deliberately: a departing name is still in LIVE, so
        # the owned-set test would pass it. This ordering is what makes the check able to fail.
        when, why = DEPARTING[end]
        return False, ("%s redirects to %s, which this estate is LEAVING (%s: %s). A visitor who "
                       "types the live domain is being sent to the old one"
                       % (start, end, when, why))
    if end in owned_hosts():
        return True, "%s -> %s (both ours)" % (start, end)
    retired = RETIRED.get(end)
    return False, ("%s redirects OFF THE ESTATE to %s%s - visitors who type our domain are being "
                   "handed to a name we do not control"
                   % (start, end, (" (retired %s: %s)" % retired) if retired else ""))


# Routes that are not their own host but must still answer. Grafana moved here from godeyes.ai
# (19 Nov 2026) and from cybergod.ai/observe to herkos.net/observe (13 Dec 2026).
LIVE_PATHS = {
    "herkos.net/api/me":  ("https://herkos.net/api/me", ("401",)),
    "herkos.net/observe": ("https://herkos.net/observe/", ("200", "301", "302")),
}

# name -> (date retired, why). Kept, not deleted: it is the difference between "gone" and
# "never ours", and every diagnostic that reads a stale roster needs to be able to tell them apart.
RETIRED = {
    # MEASURED 17 Dec 2026 at the domain's OWN authoritative server (GoDaddy, 97.74.103.4, asked
    # with checking disabled so no cache answered): cybergod.ai and www.cybergod.ai both return
    # 13.248.213.45 / 76.223.67.189, the registrar's parking front, no longer 64.225.108.200. A
    # cached resolver still said the droplet an hour earlier, which is why the TTL'd answer is not
    # the measurement. The ship log's own DNS check (domainmove.py) said the same that day.
    # The 308 block left deploy/caddy/cybergod.caddy in the same change; both stay in DEPARTING.
    "cybergod.ai":                  ("2026-12-17", "not renewed; resolves to the registrar's "
                                                   "parking since; canonical host is herkos.net"),
    "www.cybergod.ai":              ("2026-12-17", "not renewed; resolves to the registrar's "
                                                   "parking since; canonical host is herkos.net"),
    # MEASURED 6 Dec 2026, from the droplet's own probe and from outside: https://jobhuntwow.com/
    # answers 114 bytes and 301s apex -> www. Our app serves 259898 bytes and the old code did not
    # redirect the apex at all, so the name no longer resolves to this droplet. The domain is gone.
    #
    # Two consequences, which is why they are RETIRED and not merely DEPARTING:
    #   · nothing can be handed over any more - a visitor typing the old name never reaches us;
    #   · Caddy was still serving a vhost for somebody else's domain and would keep failing the
    #     ACME challenge for it until the existing certificate simply expired.
    # They stay in DEPARTING too: that list is "never a redirect DESTINATION", and a domain
    # somebody else now controls is the strongest possible case for that rule.
    "jobhuntwow.com":               ("2026-12-06", "domain no longer ours; canonical host moved "
                                                    "to jobhw.org"),
    "www.jobhuntwow.com":           ("2026-12-06", "domain no longer ours; canonical host moved "
                                                    "to jobhw.org"),
    "godeyes.ai":                   ("2026-11-21", "domain not renewed; Grafana moved to "
                                                   "cybergod.ai/observe"),
    "jev.best":                     ("2026-11-19", "project ended"),
    "www.jev.best":                 ("2026-11-19", "project ended"),
    "klimaanlage-preise.de":        ("2026-11-19", "project ended"),
    "www.klimaanlage-preise.de":    ("2026-11-19", "project ended"),
    "klimaanlage-montieren.de":     ("2026-11-19", "project ended"),
    "www.klimaanlage-montieren.de": ("2026-11-19", "project ended"),
}

# The projects that still stamp events and still get a perseus sidecar. `service` is what the
# project writes on its OWN event lines, never the container name: jev-api was the container and
# it stamped service=jev-web, and looking for the container name is why fleet.py once reported a
# live project as silent.
# WHICH PROJECT OWNS A HOSTNAME, AND THE ONE COMMAND THAT REPAIRS IT.
#
# A finding about a domain is only actionable from the project that deploys it. cybergod.ai's
# pipeline found, correctly, that jobhw.org was redirecting off the estate - and then failed its
# own production run over it, on a CI runner that does not even have jobhuntwow-app checked out
# ("the authoritative file is NOT on this machine"). A guard that fails a release for a fault that
# release cannot repair is not a guard, it is a stuck pipeline: it blocks every unrelated
# cybergod.ai change until somebody ships a different project.
#
# So the finding stays loud and keeps naming the fault; what changes is WHO it blocks. Reported
# against another project it carries that project's own command. Reported against this one it
# fails the run, because here it can actually be fixed.
THIS_PROJECT = "cybergod.ai"
_OWNER_BY_APEX = {"herkos.net": "cybergod.ai", "cybergod.ai": "cybergod.ai",
                  "jobhw.org": "jobhuntwow",
                  "jobhuntwow.com": "jobhuntwow", "s4biz.io": "s4biz.io"}
REPAIR_COMMAND = {
    "cybergod.ai": 'cd "C:\\Python SW\\Linkedin Scraper" && python ship.py',
    "jobhuntwow":  'cd "C:\\Python SW\\Linkedin Scraper\\jobhuntwow-app" && python ship.py',
    "s4biz.io":    'cd "...\\S4biz new website" && python ship.py',
}


def owner_of(url_or_host):
    """The project that deploys this hostname, or None when nothing here claims it."""
    h = (str(url_or_host or "").split("//", 1)[-1].split("/")[0].split(":")[0]).lower()
    while h:
        if h in _OWNER_BY_APEX:
            return _OWNER_BY_APEX[h]
        if "." not in h:
            return None
        h = h.split(".", 1)[1]          # walk up: www.jobhw.org -> jobhw.org
    return None


def repair_command(url_or_host):
    """(owner, command) for whoever can fix a finding about this host. ('', '') if unknown."""
    owner = owner_of(url_or_host)
    return (owner or ""), REPAIR_COMMAND.get(owner or "", "")


PROJECTS = [
    {"key": "colt-web", "name": "herkos.net",     "service": "colt-web"},
    # RENAMED 6 Dec 2026: the project's canonical host is jobhw.org. jobhuntwow.com is retired.
    {"key": "jhw-web",  "name": "jobhw.org",      "service": "jhw-web"},
    {"key": "s4biz-web", "name": "s4biz.io",      "service": "s4biz-web", "own_log": "s4biz_events"},
]


def watch_list():
    """[(label, url, acceptable codes)] for every live host AND path. Used by observemove and by
    anything else that needs a baseline, so a retired site can never block a deploy again."""
    out = [(h, u, c) for h, (u, c) in sorted(LIVE_PATHS.items())]
    out += [(h, u, c) for h, (u, c) in sorted(LIVE.items())]
    return out


def expected_vhosts():
    """The hostnames the shared proxy should be serving. A name here and absent on the box is a
    FAILURE; a name on the box and absent here is a WARNING that names its fragment."""
    return sorted(LIVE)


def retire_headers():
    """The site headers the proxy must stop serving, DERIVED from RETIRED rather than typed.

    godeyes.ai is special and the special case is the point: it was served by the `{$DOMAIN}`
    placeholder in the VideoDead stack's Caddyfile, so its hostname appeared nowhere in the file
    and no name-grep could ever have found it. The placeholder is listed beside the literal names.

    www variants ride on their apex's header (`jev.best, www.jev.best {`), so they are not listed
    separately; the matcher anchors on the first name in the header.
    """
    out = ["{$DOMAIN}"]
    out += [h for h in sorted(RETIRED) if not h.startswith("www.") and h != "godeyes.ai"]
    return out


def is_retired(host):
    return host.lower().lstrip("*.") in RETIRED


if __name__ == "__main__":
    print("LIVE (%d):" % len(LIVE))
    for h in expected_vhosts():
        print("   %-24s %s" % (h, LIVE[h][0]))
    print("\nPATHS (%d):" % len(LIVE_PATHS))
    for k, (u, c) in sorted(LIVE_PATHS.items()):
        print("   %-24s %-34s %s" % (k, u, "|".join(c)))
    print("\nRETIRED (%d):" % len(RETIRED))
    for h, (when, why) in sorted(RETIRED.items()):
        print("   %-30s %s  %s" % (h, when, why))
