"""The Grafana dashboards of the estate, as code. ONE HOME: agent.py --grafana installs what this returns.

RULES THE OLD BOARDS BROKE (measured on the live server, 23 Dec 2026)
  * every traffic panel names its SITE. "Visits" on two boards counted all sites together.
  * site numbers come from the site's own CONTAINER output, not from the events-file copy (job="coltbots").
    On 22 Dec 23:00 UTC the shipper of that file was replaced and re-sent its whole history as "now":
    1,447 MB in one hour, and herkos.net showed 223,918 requests by people in 24 h instead of 843.
  * one visit is one line. The apps and the shield both log every request; only the app's line is counted.
    The server's own health checks and the sign-in gate's sub-requests are nobody's visit.
  * a value is unwrapped from ONE named json field. `| json | unwrap x` makes a new series out of every
    log line, and a stat then shows whichever came last.
  * a panel that must have data says so (must=True) and the ship fails its proof when it has none.
    s4biz.io's events file was never written, for months, and a zero looked like a quiet site.
"""
FOLDER, OLD_FOLDER, HOME = "estate", "estate-archive", "estate-overview"

GREEN, AMBER, RED, BLUE = "green", "orange", "red", "blue"

# site -> its container, the bot field of a person there, and what marks the APP's own access line
SITES = {
    "herkos.net": {"uid": "site-herkos", "container": "colt-web", "person": 'bot="false"', "bot": 'bot="true"',
                   "own": '|= `"browser": `'},
    "jobhw.org": {"uid": "site-jobhw", "container": "jhw-web", "person": 'bot="false"', "bot": 'bot="true"',
                  "own": '|= `"browser": `'},
    # s4biz writes the bot's NAME, empty for a person; its shield's copy of the line carries "hvs".
    "s4biz.io": {"uid": "site-s4biz", "container": "s4biz-web", "person": 'bot=""', "bot": 'bot!=""', "own": '!= `"hvs": `'},
}
NOBODY = ' != `"ip": "127.0.0.1"` != `gate/check"`'


def sel(site, evt, fields=(), human=None, where=""):
    """LogQL for one site's events: only the named json fields become labels."""
    s = SITES[site]
    q = '{container="%s"} |~ `"evt": ?"(%s)"`' % (s["container"], evt)
    if evt == "http":
        q += " " + s["own"] + NOBODY
    names = ["evt"] + (["bot"] if human is not None else []) + list(fields)
    q += " | json " + ", ".join('%s="%s"' % (f, f) for f in names)
    if human is not None:
        q += " | " + s["person" if human else "bot"]
    return q + where


# LOKI REFUSES A QUERY WITH MORE THAN 500 DIFFERENT VALUES (24 Dec 2026, jobhw.org: scanners asked for more than 500
# addresses that do not exist, and the panel failed the whole aftercare). A visitor chooses the address, so it is never
# a label as it came: it becomes one of a few kinds, or the first part of something that can be a page.
KINDS = """ | label_format page=`{{ if count "/[.]" .path }}hidden files (.env, .git)\
{{ else if count "(?i)(/wp-|wordpress|xmlrpc)" .path }}WordPress\
{{ else if count "(?i)[.](php|asp|aspx|jsp|cgi|do)" .path }}scripts we do not run (php, asp)\
{{ else if count "^/api/" .path }}/api/\
{{ else if count "(?i)[.](zip|gz|tar|rar|7z|sql|bak|old|ya?ml|json|env|ini|conf|log|txt|xml|key|pem)" .path }}configs and backups\
{{ else if count "(?i)[.](js|css|map|png|jpe?g|svg|ico|webp|woff2?)" .path }}pictures and styles\
{{ else }}other addresses{{ end }}`""".replace("\\\n", "")
PAGES = (' | path=~`/([a-z][a-z-]{1,23}(/[^.]*)?)?` | path!~`/(api|assets|static)/.*`'
         r' | label_format page=`{{ regexReplaceAll "\\b/.*" .path "" }}`')      # no "${1}": Grafana would read a variable


def est(evt, field, by="", where="", win="15m"):
    """The latest value of one measured field, one series per `by`."""
    names = [b for b in by.split(",") if b]
    pick = ", ".join(['v="%s"' % field] + ['%s="%s"' % (n, n) for n in names])
    return 'max%s (last_over_time({job="estate",evt="%s"} | json %s%s | unwrap v [%s]))' % (
        " by (%s)" % by if by else "", evt, pick, where, win)


class Board:
    def __init__(self, uid, title, loki, refresh="5m", since="now-24h"):
        self.d = {"uid": uid, "title": title, "tags": ["estate"], "timezone": "browser", "schemaVersion": 39,
                  "refresh": refresh, "time": {"from": since, "to": "now"}, "editable": True, "panels": [],
                  "templating": {"list": []}, "annotations": {"list": []},
                  "links": [{"type": "dashboards", "tags": ["estate"], "title": "Estate", "asDropdown": False,
                             "includeVars": False, "keepTime": True}]}
        self.loki, self.x, self.y, self.h = loki, 0, 0, 0

    def _place(self, w, h):
        if self.x + w > 24:
            self.x, self.y, self.h = 0, self.y + self.h, 0
        pos = {"x": self.x, "y": self.y, "w": w, "h": h}
        self.x, self.h = self.x + w, max(self.h, h)
        return pos

    def row(self, title):
        if self.x:
            self.x, self.y, self.h = 0, self.y + self.h, 0
        self.d["panels"].append({"id": len(self.d["panels"]) + 1, "type": "row", "title": title, "collapsed": False,
                                 "gridPos": {"x": 0, "y": self.y, "w": 24, "h": 1}, "panels": []})
        self.y += 1

    def panel(self, kind, title, exprs, w=6, h=4, unit="short", steps=None, must=False, note="", legend="",
              decimals=None, options=None, maps=None, instant=True, zero=False, top=None, stack=False, soft_max=None):
        exprs = [(e, legend) for e in [exprs]] if isinstance(exprs, str) else exprs
        ds = {"type": "loki", "uid": self.loki}
        targets = [{"refId": chr(65 + i), "expr": e, "legendFormat": lg or "__auto", "datasource": ds, "editorMode": "code",
                    "queryType": "instant" if instant else "range"} for i, (e, lg) in enumerate(exprs)]
        d = {"unit": unit, "color": {"mode": "thresholds" if steps else "palette-classic"},
             "thresholds": {"mode": "absolute", "steps": [{"color": c, "value": v} for v, c in (steps or [(None, BLUE)])]}}
        if decimals is not None:
            d["decimals"] = decimals
        if zero:                                    # a count: no event IS zero. Never set on a measurement.
            d["noValue"] = "0"
        elif must:
            d["noValue"] = "no data"
        if maps:
            d["mappings"] = [{"type": "value", "options": {str(k): {"text": t, "color": c, "index": i}
                                                           for i, (k, (t, c)) in enumerate(sorted(maps.items()))}}]
        if top is not None:
            d["min"], d["max"] = 0, top
        if kind == "timeseries":
            d["custom"] = {"fillOpacity": 12, "lineWidth": 2, "showPoints": "never", "spanNulls": 900000,
                           "thresholdsStyle": {"mode": "line" if steps else "off"},
                           "stacking": {"mode": "normal" if stack else "none", "group": "A"}}
            d["color"] = {"mode": "palette-classic"}
            if soft_max:
                d["custom"].update(axisSoftMin=0, axisSoftMax=soft_max)
        self.d["panels"].append({
            "id": len(self.d["panels"]) + 1, "type": kind, "title": title, "description": note, "datasource": ds,
            "gridPos": self._place(w, h), "targets": targets, "interval": "5m",
            "fieldConfig": {"defaults": d, "overrides": []}, "options": dict(OPTIONS.get(kind, {}), **(options or {})),
            "estate": {"must": must}})

    def stat(self, title, expr, **k):
        self.panel("stat", title, expr, **dict({"w": 4}, **k))

    def grid(self, title, expr, by, **k):
        """One coloured tile per container or site."""
        self.panel("stat", title, expr, legend="{{%s}}" % by, options={
            "colorMode": "background", "textMode": "value_and_name", "graphMode": "none", "justifyMode": "center"}, **k)

    def bars(self, title, expr, by, **k):
        self.panel("bargauge", title, expr, legend="{{%s}}" % by, **dict({"w": 12, "h": 10}, **k))

    def line(self, title, exprs, **k):
        self.panel("timeseries", title, exprs, instant=False, **dict({"w": 12, "h": 8}, **k))

    def logs(self, title, expr, **k):
        self.panel("logs", title, expr, instant=False, **dict({"w": 24, "h": 10}, **k))


REDUCE = {"calcs": ["lastNotNull"], "fields": "", "values": False}
OPTIONS = {
    "stat": {"reduceOptions": REDUCE, "colorMode": "value", "graphMode": "none", "textMode": "auto"},
    "bargauge": {"reduceOptions": REDUCE, "orientation": "horizontal", "displayMode": "basic", "valueMode": "color",
                 "showUnfilled": True},
    "timeseries": {"legend": {"displayMode": "table", "placement": "bottom", "calcs": ["lastNotNull", "max"]},
                   "tooltip": {"mode": "multi", "sort": "desc"}},
    "logs": {"showTime": True, "wrapLogMessage": True, "enableLogDetails": True, "sortOrder": "Descending"},
}
UP = {0: ("DOWN", RED), 1: ("up", GREEN)}
UPS = [(None, RED), (1, GREEN)]
FULL = [(None, GREEN), (80, AMBER), (90, RED)]
LOAD = [(None, GREEN), (70, AMBER), (90, RED)]
BAD1 = [(None, GREEN), (1, RED)]
WARN1 = [(None, GREEN), (1, AMBER)]
FREE = [(None, RED), (4, AMBER), (8, GREEN)]
AGE = [(None, GREEN), (26, AMBER), (50, RED)]
TLS = [(None, RED), (10, AMBER), (21, GREEN)]
ALERTS = "security_alert"
FAILED = "fail|otp_bad|bad_password|bad_code"      # a wrong password or code; otp_sent is a normal step
BLOCKS = "shield_block|perseus_shield_block"


def everywhere(evt, by="", win="$__range"):
    """The same count across the three sites, added up from the two jobs that hold them."""
    out = []
    for site in SITES:
        out.append(("sum(count_over_time(%s [%s]))" % (sel(site, evt), win), site))
    return out


def overview(loki, cfg):
    b = Board("estate-overview", "1 Overview - is everything working?", loki)
    b.row("Right now")
    b.stat("Containers down", 'count(max by (name) (last_over_time({job="estate",evt="container"} | json v="up", name="name" '
           '| unwrap v [15m])) == 0)', steps=BAD1, zero=True, note="Containers that should run and do not, or are unhealthy.")
    b.stat("Sites down", 'count(max by (site) (last_over_time({job="estate",evt="site"} | json v="up", site="site" '
           '| unwrap v [15m])) == 0)', steps=BAD1, zero=True, note="Asked from the server through each public address.")
    b.stat("Disk free", est("host", "disk_free_gb"), unit="decgbytes", steps=FREE, must=True, decimals=1,
           note="Below 8 GB the server cleans up and sends a Telegram message. Below 4 GB nothing is built any more.")
    b.stat("Disk used", est("host", "disk_pct"), unit="percent", steps=FULL, must=True, decimals=0)
    b.stat("Security alerts", everywhere(ALERTS), steps=WARN1, zero=True, w=8, note="Per site, in the chosen time range.")
    b.row("Sites")
    b.grid("Every address we serve", est("site", "up", "site"), "site", w=24, h=5, maps=UP, steps=UPS, must=True)
    b.row("Containers")
    b.grid("Every container that should run", est("container", "up", "name"), "name", w=24, h=9, maps=UP, steps=UPS, must=True)
    b.row("What usually breaks first")
    b.line("Disk used on every droplet", [(est("droplet", "disk_pct", "droplet", win="20m"), "{{droplet}}"),
                                         (est("host", "disk_pct"), "production, measured on the server")],
           unit="percent", steps=FULL, top=100, must=True)
    b.bars("Hours since the last backup", est("backup", "age_h", "what"), "what", unit="h", steps=AGE, must=True, h=8, decimals=1,
           note="A backup is made every night. More than 26 hours means one was missed.")
    b.logs("Sensors that could not measure (empty is good)", '{job="estate",evt="blind"}', h=5)
    return b.d


def droplets(loki, cfg):
    b = Board("estate-droplets", "2 Droplets - disk, memory, CPU", loki)
    b.row("Production, measured on the server every 5 minutes")
    b.stat("Disk used", est("host", "disk_pct"), unit="percent", steps=FULL, must=True, decimals=0)
    b.stat("Disk free", est("host", "disk_free_gb"), unit="decgbytes", steps=FREE, must=True, decimals=1)
    b.stat("Memory used", est("host", "mem_pct"), unit="percent", steps=LOAD, must=True, decimals=0)
    b.stat("CPU", est("host", "cpu_pct"), unit="percent", steps=LOAD, must=True, decimals=0)
    b.stat("Files (inodes) used", est("host", "inode_pct"), unit="percent", steps=FULL, must=True, decimals=0)
    b.stat("Running since", est("host", "uptime_days"), unit="d", must=True, decimals=1)
    b.line("Disk used", est("host", "disk_pct"), unit="percent", steps=FULL, top=100, must=True, legend="production")
    b.line("CPU, memory and swap", [(est("host", "cpu_pct"), "CPU"), (est("host", "mem_pct"), "memory"),
                                    (est("host", "swap_pct"), "swap")], unit="percent", top=100, must=True)
    b.row("What fills the disk (measured every hour)")
    b.bars("Largest folders and volumes", "topk(18, %s)" % est("disk_use", "gb", "path", win="130m"), "path",
           unit="decgbytes", w=12, h=14, must=True, decimals=1, note="Folders can contain each other, so do not add them up.")
    b.line("The largest, over time", "topk(8, %s)" % est("disk_use", "gb", "path", win="130m"), unit="decgbytes", h=14,
           legend="{{path}}")
    b.row("Every droplet, as DigitalOcean sees it")
    b.line("Disk used", est("droplet", "disk_pct", "droplet", win="20m"), unit="percent", steps=FULL, top=100,
           legend="{{droplet}}", must=True)
    b.line("Memory used", est("droplet", "mem_pct", "droplet", win="20m"), unit="percent", steps=LOAD, top=100, legend="{{droplet}}")
    b.row("Updates")
    b.stat("Security updates waiting", est("security", "security_pending"), steps=WARN1, must=True, w=6)
    b.stat("All updates waiting", est("security", "packages_pending"), must=True, w=6)
    b.stat("Reboot needed", est("host", "reboot_needed"), maps={0: ("no", GREEN), 1: ("YES", AMBER)}, steps=WARN1, must=True, w=6)
    b.stat("Load (2 CPUs)", est("host", "load1"), steps=[(None, GREEN), (2, AMBER), (4, RED)], must=True, decimals=2, w=6)
    return b.d


def containers(loki, cfg):
    b = Board("estate-containers", "3 Docker containers", loki)
    b.grid("State", est("container", "up", "name"), "name", w=24, h=9, maps=UP, steps=UPS, must=True)
    b.bars("Memory, MB", est("container", "mem_mb", "name"), "name", unit="mbytes", h=16, w=8, must=True, decimals=0)
    b.bars("CPU, % of one core", est("container", "cpu_pct", "name"), "name", unit="percent", h=16, w=8, must=True, decimals=1)
    b.bars("Memory, % of its own limit", est("container", "mem_pct", "name"), "name", unit="percent", steps=LOAD, top=100, h=16, w=8,
           must=True, decimals=0, note="Without a limit of its own a container is compared with the whole server.")
    b.line("Memory over time", "topk(12, %s)" % est("container", "mem_mb", "name"), unit="mbytes", legend="{{name}}", h=10)
    b.line("CPU over time", "topk(12, %s)" % est("container", "cpu_pct", "name"), unit="percent", legend="{{name}}", h=10)
    b.bars("Restarts since it was created", "topk(15, %s)" % est("container", "restarts", "name"), "name", h=9, w=12, must=True,
           steps=[(None, GREEN), (1, AMBER), (5, RED)], decimals=0)
    b.bars("Hours since the last start", "bottomk(15, %s)" % est("container", "age_h", "name"), "name", unit="h", h=9, w=12, decimals=1,
           must=True, note="A small number that nobody deployed is a crash.")
    b.logs("Every container that was down or unhealthy", '{job="estate",evt="container"} | json up="up", name="name", state="state", '
           'restarts="restarts", oom="oom", image="image" | up="0" | line_format "{{.name}}   {{.state}}   restarts={{.restarts}}   '
           'killed for memory={{.oom}}   {{.image}}"')
    return b.d


def security(loki, cfg):
    b = Board("estate-security", "4 Security", loki)
    b.row("Attacks on our sites")
    b.stat("Security alerts", everywhere(ALERTS), steps=WARN1, zero=True, w=12)
    b.stat("Attackers blocked", everywhere(BLOCKS), zero=True, w=12)
    b.line("Alerts per hour", [(e.replace("$__range", "1h"), s) for e, s in everywhere(ALERTS)], stack=True)
    b.line("Blocks per hour", [(e.replace("$__range", "1h"), s) for e, s in everywhere(BLOCKS)], stack=True)
    for site in ("herkos.net", "jobhw.org", "s4biz.io"):
        b.logs("Alerts on " + site, sel(site, ALERTS, ("rule", "subject")) + ' | line_format "{{.rule}}   {{.subject}}"', w=8, h=9)
    for site in SITES:
        b.logs("Every decision of the defence, " + site, sel(site, "shield_.*|perseus_shield_.*|perseus_holds_.*", ("ip", "rule", "path"))
               + ' | line_format "{{.evt}}   {{.ip}}   {{.rule}}   {{.path}}"', w=8, h=9)
    b.row("Sign-ins")
    b.stat("Failed sign-ins, herkos.net", "sum(count_over_time(%s [$__range]))" % sel(
        "herkos.net", "auth", ("result",), where=' | result=~"%s"' % FAILED), zero=True, steps=[(None, GREEN), (20, AMBER), (100, RED)], w=6)
    b.stat("Failed sign-ins, jobhw.org", "sum(count_over_time(%s [$__range]))" % sel(
        "jobhw.org", "auth", ("result",), where=' | result=~"%s"' % FAILED), zero=True,
        steps=[(None, GREEN), (20, AMBER), (100, RED)], w=6)
    b.stat("Failed SSH logins, last hour", est("security", "ssh_failed_1h"), must=True, w=6,
           note="Password guessing from the internet is normal background noise. Successful logins are the number to know.")
    b.stat("Successful SSH logins, last hour", est("security", "ssh_ok_1h"), must=True, w=6)
    b.line("SSH logins", [(est("security", "ssh_failed_1h"), "failed"), (est("security", "ssh_failed_ips_1h"), "addresses trying"),
                          (est("security", "ssh_ok_1h"), "successful")], must=True)
    b.logs("Sign-in attempts, herkos.net", sel("herkos.net", "auth", ("result", "email", "ip"))
           + ' | line_format "{{.result}}   {{.email}}   {{.ip}}"', w=12, h=8)
    b.row("Known vulnerabilities in running containers (measured by every ship)")
    b.stat("CRITICAL", "sum(%s)" % est("container", "cve_critical", "name"), steps=BAD1, must=True, w=4, h=5)
    b.stat("HIGH", "sum(%s)" % est("container", "cve_high", "name"), steps=WARN1, must=True, w=4, h=5)
    b.stat("Security updates waiting", est("security", "security_pending"), steps=WARN1, must=True, w=4, h=5)
    b.bars("CRITICAL and HIGH per container", "topk(20, %s + %s)" % (est("container", "cve_critical", "name"),
                                                                    est("container", "cve_high", "name")), "name", h=12, w=12, must=True,
           steps=WARN1, decimals=0, note="colt-web, colttechbot and cassandra are scanned by the GitHub pipeline and are not listed here.")
    b.row("Certificates")
    b.bars("Days until the certificate expires", est("site", "tls_days", "site"), "site", unit="d", steps=TLS, w=24, h=9, must=True, decimals=0)
    return b.d


def site_board(loki, site, number):
    s = SITES[site]
    b = Board(s["uid"], "%d %s" % (number, site), loki)
    n = lambda q: "sum(count_over_time(%s [$__range]))" % q
    http = lambda **k: sel(site, "http", **k)
    b.row("Is it working?")
    probe = ' | site="%s"' % site
    b.stat("Site", est("site", "up", "site", probe), maps=UP, steps=UPS, must=True)
    b.stat("Answers in", est("site", "ms", "site", probe), unit="ms", steps=[(None, GREEN), (1000, AMBER), (3000, RED)], must=True)
    b.stat("Certificate", est("site", "tls_days", "site", probe), unit="d", steps=TLS, must=True, decimals=0)
    b.stat("Server errors (5xx)", n(http(fields=("status",), where=' | status=~"5.."')), steps=BAD1, zero=True)
    b.stat("Security alerts", n(sel(site, ALERTS)), steps=WARN1, zero=True)
    b.stat("Attackers blocked", n(sel(site, BLOCKS)), zero=True)
    b.row("Visitors")
    b.stat("Log lines received", 'sum(count_over_time({container="%s"} [$__range]))' % s["container"], must=True, w=4,
           note="If this is empty the site's log does not arrive and every number below is worthless.")
    b.stat("Requests by people", n(http(human=True)), zero=True, w=5, note="Requests whose browser is not a known bot or tool. Our own checks are not counted.")
    b.stat("Different people (addresses)", "count(sum by (ip) (count_over_time(%s [$__range])))" % http(human=True, fields=("ip",)),
           zero=True, w=5)
    b.stat("Requests by bots", n(http(human=False)), zero=True, w=5,
           note="On jobhw.org this includes our own worker, which asks for new work every few seconds.")
    b.stat("Slowest 5% take longer than", "quantile_over_time(0.95, %s | unwrap ms [$__range]) by (container)" % http(human=True, fields=("ms",)),
           unit="ms", w=5, steps=[(None, GREEN), (1500, AMBER), (4000, RED)])
    b.line("Requests per 10 minutes", [("sum(count_over_time(%s [10m]))" % http(human=True), "people"),
                                      ("sum(count_over_time(%s [10m]))" % http(human=False), "bots")])
    b.line("Answers by status, per 10 minutes", "sum by (status) (count_over_time(%s [10m]))" % http(fields=("status",)),
           legend="{{status}}", stack=True)
    b.bars("Most visited pages, by people", "topk(15, sum by (page) (count_over_time(%s [$__range])))" % http(
        human=True, fields=("path", "status"), where=' | status=~"2.."' + PAGES), "page", decimals=0, w=8,
           note="Everything below /docs/ counts as /docs.")
    b.bars("Pages not found (404), what was asked for", "sum by (page) (count_over_time(%s [$__range]))" % http(
        fields=("path", "status"), where=' | status="404"' + KINDS), "page", decimals=0, w=8,
           note="Almost all of it is scanners looking for things we do not have. The exact addresses are beside it.")
    b.logs("Pages not found, the latest", http(human=True, fields=("path", "status", "ip"), where=' | status="404"')
           + ' | line_format "{{.path}}   {{.ip}}"', w=8)
    if site != "s4biz.io":
        b.bars("Countries, people", "topk(12, sum by (country) (count_over_time(%s [$__range])))" % http(
            human=True, fields=("country",)), "country", decimals=0, h=8)
        b.logs("Sign-ins", sel(site, "auth", ("result", "email")) + ' | line_format "{{.result}}   {{.email}}"', w=12, h=8)
    else:
        b.logs("Enquiries from the contact form", sel(site, "enquiry", ("company", "ok")) + ' | line_format "{{.company}}   sent={{.ok}}"', h=8)
    b.row("As it happens")
    b.logs("People on the site", http(human=True, fields=("ip", "path", "status", "ms"))
           + ' | line_format "{{.status}}   {{.ms}} ms   {{.path}}   {{.ip}}"', w=12)
    b.logs("Server errors", http(fields=("path", "status", "ip"), where=' | status=~"5.."')
           + ' | line_format "{{.status}}   {{.path}}   {{.ip}}"', w=12)
    return b.d


def ai(loki, cfg):
    b = Board("estate-ai", "8 AI, assessments and bots", loki)
    # Assessments write to the events file only. A range that covers 22 Dec 22:00 to 23 Dec 01:00 UTC counts
    # the re-sent history described at the top; lines shipped since carry their own time.
    ev = lambda e, f="", w="": '{job="coltbots",evt="%s"} | json%s%s' % (
        e, " " + ", ".join('%s="%s"' % (x, x) for x in f.split(",")) if f else "", w)
    n = lambda q: "sum(count_over_time(%s [$__range]))" % q
    b.stat("Assessments finished", n(ev("assess_done", "company")), zero=True)
    b.stat("Assessments failed", n(ev("assess_error", "company")), zero=True, steps=BAD1)
    b.stat("Lifetime assessments", 'max(last_over_time({job="coltbots",evt="cost_snapshot"} | json v="assessments_total" | unwrap v [7d]))',
           decimals=0)
    b.stat("Lifetime AI cost", 'max(last_over_time({job="coltbots",evt="cost_snapshot"} | json v="lifetime_usd" | unwrap v [7d]))',
           unit="currencyUSD", decimals=2)
    b.stat("Model fell over to the next one", n(ev("qwen_attempt", "status", ' | status="failover"')), zero=True, steps=WARN1)
    b.stat("Invented CVE numbers removed", n(ev("hallucination_guard", "company")), zero=True)
    b.line("AI calls per hour, assessments", "sum by (model) (count_over_time(%s [1h]))" % ev("qwen", "model"), legend="{{model}}", stack=True)
    b.line("AI calls per hour, jobhw.org", "sum by (model) (count_over_time(%s [1h]))" % sel("jobhw.org", "llm_call", ("model",)), legend="{{model}}", stack=True)
    b.bars("Who ordered assessments", "topk(15, sum by (user) (count_over_time(%s [$__range])))" % sel("herkos.net", "assess_request", ("user",)), "user",
           decimals=0, h=8)
    b.bars("Cassandra answers", "sum by (result) (count_over_time(%s [$__range]))" % ev("chat", "result"), "result", decimals=0, h=8)
    b.logs("Why assessments failed", ev("assess_error", "company,error,message") + ' | line_format "{{.company}}   {{.error}}   {{.message}}"',
           w=12)
    b.logs("Why a model was skipped", ev("qwen_attempt", "company,model,status,reason")
           + ' | line_format "{{.company}}   {{.model}}   {{.status}}   {{.reason}}"', w=12)
    return b.d


def build(loki, cfg=None):
    cfg = cfg or {}
    out = [overview(loki, cfg), droplets(loki, cfg), containers(loki, cfg), security(loki, cfg)]
    out += [site_board(loki, s, 5 + i) for i, s in enumerate(SITES)]
    return out + [ai(loki, cfg)]


def for_grafana(board):
    """The board without our own mark on each panel: a strict Grafana refuses fields it does not know."""
    return dict(board, id=None, panels=[{k: v for k, v in p.items() if k != "estate"} for p in board["panels"]])


def queries(board):
    """[(panel title, LogQL, must have data)] - what agent.py proves on the droplet and the tests parse here."""
    return [(p["title"], t["expr"], bool(p.get("estate", {}).get("must"))) for p in board["panels"] for t in p.get("targets", [])]
