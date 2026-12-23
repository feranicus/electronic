"""The storage report of both droplets. A BUILDING BLOCK: `python ship.py` runs it before everything else, so there
is room for the builds; `python ship.py --storage` runs only this. One ssh session per droplet."""
import base64
import datetime
import html
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "storage-reports")               # gitignored: names our servers' internals
sys.path.insert(0, ROOT)
TIMER = """[Unit]
Description=storage: remove old image versions and build cache every night
[Timer]
OnCalendar=*-*-* 02:20:00
RandomizedDelaySec=600
Persistent=true
[Install]
WantedBy=timers.target
"""
SERVICE = """[Unit]
Description=storage: keep the droplet's disk free of old versions
After=docker.service
[Service]
Type=oneshot
Nice=15
ExecStart=/usr/bin/python3 /opt/estate/storage.py --nightly
TimeoutStartSec=3600
"""
WORDS = {"needed": "needed", "way back": "way back", "junk": "junk", "you decide": "you decide"}


def script():
    with open(os.path.join(HERE, "storage.py"), "rb") as fh:
        files = {"/opt/estate/storage.py": fh.read(), "/etc/systemd/system/estate-storage.service": SERVICE.encode(),
                 "/etc/systemd/system/estate-storage.timer": TIMER.encode()}
    lines = ["set -u", "umask 077", "mkdir -p /opt/estate"]
    lines += ["echo '%s' | base64 -d > %s.new && mv %s.new %s" % (base64.b64encode(d).decode(), p, p, p) for p, d in files.items()]
    return "\n".join(lines + [
        "systemctl daemon-reload && systemctl enable --now estate-storage.timer >/dev/null 2>&1 || echo '[X] nightly cleaning not armed'",
        "python3 /opt/estate/storage.py --clean"]) + "\n"


def ask(host, user, ssh):
    try:
        p = subprocess.run(list(ssh) + ["%s@%s" % (user, host), "bash -s"], input=script().encode(), capture_output=True, timeout=2400)
        out = p.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, type(e).__name__
    for ln in out.splitlines():
        if ln.startswith("[X]"):
            print("  " + ln)
    line = next((ln for ln in out.splitlines() if ln.startswith("STORAGE_JSON ")), "")
    return (json.loads(line[13:]), "") if line else (None, (p.stderr.decode("utf-8", "replace") or out).strip()[-200:])


def totals(res):
    t = {k: 0.0 for k in WORDS}
    for r in res["rows"]:
        t[r["verdict"]] += r["gb"]
    return t


def page(results, now):
    e = html.escape
    css = """body{margin:0;background:#f6f7f9;color:#1a2433;font:16px/1.5 "Segoe UI",system-ui,sans-serif}main{max-width:1040px;margin:auto;padding:28px 18px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:36px 0 8px;border-top:1px solid #dfe4ea;padding-top:18px}p{max-width:78ch;margin:0 0 12px}
.mut{color:#5b6778}.bar{display:flex;height:26px;border:1px solid #cfd6de;background:#fff;margin:10px 0}.bar i{display:block;height:100%}
.key span{display:inline-block;margin-right:18px}.key b{display:inline-block;width:12px;height:12px;margin-right:6px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:#fff;border:1px solid #dfe4ea;font-size:15px}
th,td{text-align:left;padding:7px 11px;border-bottom:1px solid #dfe4ea;vertical-align:top}th{background:#eef1f5}td.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td.w{word-break:break-all}.t{font-weight:700;white-space:nowrap}"""
    col = {"needed": "#1f4e8c", "way back": "#3d8b6d", "junk": "#b3261e", "you decide": "#c07a00"}
    out = ["<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
           "<title>Storage on our droplets</title><style>%s</style><main><h1>What fills our droplets</h1><p class=mut>Measured %s UTC</p>"
           % (css, now.strftime("%d %b %Y, %H:%M")),
           "<p>Only what a container uses, one earlier version of each image and rollback copies stay. Older versions are removed by "
           "every ship and every night. <b>You decide</b> marks what may hold data that exists nowhere else: no script removes it.</p>"]
    for name, res, why in results:
        out.append("<h2>%s</h2>" % e(name))
        if res is None:
            out.append("<p><b>Not measured:</b> %s</p>" % e(why))
            continue
        t = totals(res)
        out.append("<p><b>%s GB free of %s GB</b> (%s%% used). Before cleaning: %s GB free.</p><div class=bar>" % (
            res["free_gb"], res["total_gb"], res["used_pct"], res["before_gb"]))
        out += ["<i style='width:%.1f%%;background:%s' title='%s %.1f GB'></i>" % (100 * v / res["total_gb"], col[k], k, v) for k, v in t.items()]
        out.append("</div><p class=key>%s</p>" % "".join("<span><b style='background:%s'></b>%s %.1f GB</span>" % (col[k], k, v) for k, v in t.items()))
        if not res["images_measured"]:
            out.append("<p><b>Docker did not answer completely, so images are missing here and none was removed.</b></p>")
        out.append("<ul>%s</ul>" % "".join("<li>%s</li>" % e(d) for d in res["done"]))
        out.append("<div class=scroll><table><tr><th>GB</th><th>What</th><th>Kind</th><th>Verdict</th><th>Why</th></tr>")
        out += ["<tr><td class=n>%.2f</td><td class=w>%s</td><td>%s</td><td class=t style='color:%s'>%s</td><td>%s</td></tr>" % (
            r["gb"], e(r["what"]), e(r["kind"]), col[r["verdict"]], r["verdict"], e(r["why"])) for r in res["rows"][:60]]
        out.append("</table></div>")
    out.append("<p class=mut style='margin-top:24px'>Image sizes are what would really come free. Layers shared by several images are one row.</p></main></html>")
    return "".join(out)


def main():
    from recover import HOST, SSH, USER
    from stagegate import STAGING
    results = []
    for name, host in (("Production, " + HOST, HOST), ("Test platform, " + STAGING, STAGING)):
        print("  STORAGE  %s ..." % name, flush=True)
        res, why = ask(host, USER, SSH)
        results.append((name, res, why))
        if res is None:
            print("    [!!] not measured: %s" % why)
            continue
        t = totals(res)
        print("    %.1f GB free before, %.1f GB free now, %d%% used" % (res["before_gb"], res["free_gb"], res["used_pct"]))
        for d in res["done"]:
            print("    " + d)
        print("    needed %.1f GB, way back %.1f GB, junk left %.1f GB, you decide %.1f GB. The largest:" % tuple(t[k] for k in WORDS))
        for r in res["rows"][:12]:
            print("    %7.2f GB  %-10s  %-13s %s" % (r["gb"], r["verdict"], r["kind"], r["what"]))
    now = datetime.datetime.now(datetime.timezone.utc)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, now.strftime("%Y-%m-%d_%H%M%S") + "_storage.html")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page(results, now))
    for old in sorted(f for f in os.listdir(OUT) if f.endswith("_storage.html"))[:-30]:
        os.remove(os.path.join(OUT, old))
    print("  storage report: %s" % path)
    return 0 if all(r is not None for _, r, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main())
