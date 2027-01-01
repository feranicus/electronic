"""The storage report of both droplets. A BUILDING BLOCK: `python ship.py` runs it before everything else, so there
is room for the builds, and again at the end (--final), so the report shows what is left AFTER the ship; `python ship.py
--storage` runs only this. One ssh session per droplet. Every run is a new file, and history.jsonl keeps the numbers."""
import base64
import datetime
import html
import json
import os
import shlex
import shutil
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


def script(docker_limits=False):
    with open(os.path.join(HERE, "storage.py"), "rb") as fh:
        files = {"/opt/estate/storage.py": fh.read(), "/etc/systemd/system/estate-storage.service": SERVICE.encode(),
                 "/etc/systemd/system/estate-storage.timer": TIMER.encode()}
    lines = ["set -u", "umask 077", "mkdir -p /opt/estate"]
    lines += ["echo '%s' | base64 -d > %s.new && mv %s.new %s" % (base64.b64encode(d).decode(), p, p, p) for p, d in files.items()]
    return "\n".join(lines + [
        "systemctl daemon-reload && systemctl enable --now estate-storage.timer >/dev/null 2>&1 || echo '[X] nightly cleaning not armed'",
        "python3 /opt/estate/storage.py --clean" + (" --docker-limits" if docker_limits else "")]) + "\n"


def ask(host, user, ssh, docker_limits=False):
    try:
        p = subprocess.run(list(ssh) + ["%s@%s" % (user, host), "bash -s"], input=script(docker_limits).encode(), capture_output=True, timeout=2400)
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


def read_history():
    """[{ts, name, free_gb, used_pct, rows: {what: gb}}], oldest first. A broken line is skipped, not fatal."""
    res = []
    try:
        with open(os.path.join(OUT, "history.jsonl"), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    res.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return res


def _key(r):
    """One name for one thing across versions: the image without its tag."""
    return r["kind"] + " " + (r["what"].rsplit(":", 1)[0] if r["kind"] == "image" else r["what"])


def grew(res, before):
    """[(GB more than last time, what)] above 0.1 GB."""
    was, now = before.get("rows") or {}, {}
    for r in res["rows"]:
        now[_key(r)] = now.get(_key(r), 0) + r["gb"]
    return sorted(((round(b - was.get(k, 0), 2), k) for k, b in now.items() if b - was.get(k, 0) >= 0.1), reverse=True)


def page(results, now, history=()):
    e = html.escape
    css = """body{margin:0;background:#f6f7f9;color:#1a2433;font:16px/1.5 "Segoe UI",system-ui,sans-serif}main{max-width:1040px;margin:auto;padding:28px 18px 60px}
h1{font-size:26px;margin:0 0 4px}h2{font-size:20px;margin:36px 0 8px;border-top:1px solid #dfe4ea;padding-top:18px}p{max-width:78ch;margin:0 0 12px}
.mut{color:#5b6778}.bar{display:flex;height:26px;border:1px solid #cfd6de;background:#fff;margin:10px 0}.bar i{display:block;height:100%}
.key span{display:inline-block;margin-right:18px}.key b{display:inline-block;width:12px;height:12px;margin-right:6px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;background:#fff;border:1px solid #dfe4ea;font-size:15px}
th,td{text-align:left;padding:7px 11px;border-bottom:1px solid #dfe4ea;vertical-align:top}th{background:#eef1f5}td.n{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}
td.w{word-break:break-all}.t{font-weight:700;white-space:nowrap}
h3{font-size:16px;margin:20px 0 6px}ul{margin:0 0 12px;padding-left:20px}td.g{width:40%}td.g i{display:block;height:12px;background:#1f4e8c}"""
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
        past = [h for h in history if h.get("name") == name]
        if past:
            out.append("<h3>Free space at the last ships</h3><div class=scroll><table><tr><th>When, UTC</th><th>GB free</th><th>Used</th><th></th></tr>")
            for h in past[-12:] + [dict(ts=now.strftime("%Y-%m-%d %H:%M"), free_gb=res["free_gb"], used_pct=res["used_pct"])]:
                out.append("<tr><td>%s</td><td class=n>%.1f</td><td class=n>%d%%</td><td class=g><i style='width:%d%%'></i></td></tr>" % (
                    e(h["ts"]), h["free_gb"], h["used_pct"], h["used_pct"]))
            out.append("</table></div>")
            more = grew(res, past[-1])[:8]
            out.append("<p>Grew since the last report: %s</p>" % (", ".join("%s +%.1f GB" % (e(k), g) for g, k in more) or "nothing"))
        out.append("<h3>What was cleaned</h3><ul>%s</ul>" % "".join("<li>%s</li>" % e(d) for d in res["done"]))
        out.append("<h3>What keeps this server clean every day</h3><ul>%s</ul><h3>What takes the space</h3>" % "".join(
            "<li>%s</li>" % e(d) for d in res.get("tools") or ["not set up"]))
        out.append("<div class=scroll><table><tr><th>GB</th><th>What</th><th>Kind</th><th>Verdict</th><th>Why</th></tr>")
        out += ["<tr><td class=n>%.2f</td><td class=w>%s</td><td>%s</td><td class=t style='color:%s'>%s</td><td>%s</td></tr>" % (
            r["gb"], e(r["what"]), e(r["kind"]), col[r["verdict"]], r["verdict"], e(r["why"])) for r in res["rows"][:60]]
        out.append("</table></div>")
    out.append("<p class=mut style='margin-top:24px'>Image sizes are what would really come free. Layers shared by several images are one row.</p></main></html>")
    return "".join(out)


def beside(path):
    """A copy next to the SBOM reports, where the operator looks."""
    pc = os.environ.get("SBOM_PC_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "SBOM Herkos")
    if os.path.isdir(pc):
        copy = os.path.join(pc, "herkos_storage_" + os.path.basename(path).replace("_storage", ""))
        shutil.copyfile(path, copy)
        for old in sorted(f for f in os.listdir(pc) if f.startswith("herkos_storage_"))[:-120]:
            os.remove(os.path.join(pc, old))
        print("  copy: %s" % copy)


def show(path):
    if hasattr(os, "startfile") and os.environ.get("SHIP_OPEN_REPORT", "1") != "0":
        try:
            os.startfile(path)
        except OSError as e:
            print("  [!] the report could not be opened (%s)" % type(e).__name__)


def deliver(path, note, ssh, target):
    """Beside the SBOM reports on this PC, opened in the browser, kept on the server, and sent by email and Telegram."""
    beside(path)
    show(path)
    try:
        with open(path, "rb") as fh:
            p = subprocess.run(list(ssh) + [target, "mkdir -p /var/lib/estate && tee /var/lib/estate/storage_latest.html | docker exec -i colt-web python3 -m app.ship_log --name %s --title storage-report --note %s" % (
                os.path.basename(path), shlex.quote(note))], input=fh.read(), capture_output=True, timeout=180)
        said = (p.stdout + p.stderr).decode("utf-8", "replace").strip().splitlines()
        print("  " + (said[-1][:200] if said else "email and Telegram: no answer"))
    except (OSError, subprocess.TimeoutExpired) as e:
        print("  [!] storage report NOT sent (%s)" % type(e).__name__)


def pull(ssh, target, runner=subprocess.run):
    """The report the pipeline made after the last ship, into the operator's folders, and opened."""
    p = runner(list(ssh) + [target, "stat -c %Y /var/lib/estate/storage_latest.html && cat /var/lib/estate/storage_latest.html"],
               capture_output=True, timeout=120)
    head, _, body = (p.stdout or b"").partition(b"\n")
    if p.returncode != 0 or not head.strip().isdigit() or b"</html>" not in body:
        print("  [!] no storage report on the server yet")
        return 1
    stamp = datetime.datetime.fromtimestamp(int(head), datetime.timezone.utc).strftime("%Y-%m-%d_%H%M%S")
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, stamp + "_storage.html")
    new = not os.path.exists(path)
    with open(path, "wb") as fh:
        fh.write(body)
    beside(path)
    if new:
        show(path)
    return 0


def pull_cmdb(ssh, target, runner=subprocess.run):
    """The newest list of everything we run (webapp/backend/app/cmdb.py), beside the SBOM reports. One file, always the newest."""
    pc = os.environ.get("SBOM_PC_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "SBOM Herkos")
    if not os.path.isdir(pc):
        return 1
    done = 0
    for name, end in (("cmdb.html", b"</html>"), ("cmdb.cdx.json", b"}")):
        p = runner(list(ssh) + [target, "docker exec colt-web cat /data/cmdb/" + name], capture_output=True, timeout=120)
        if p.returncode == 0 and (p.stdout or b"").rstrip().endswith(end):
            with open(os.path.join(pc, "herkos_" + name), "wb") as fh:
                fh.write(p.stdout)
            done += 1
    print("  CMDB: %s" % ("beside the SBOM reports, herkos_cmdb.html" if done == 2 else "not there yet, the server makes the first one within an hour"))
    return 0 if done == 2 else 1


def main(argv=()):
    from recover import HOST, SSH, USER
    from stagegate import STAGING
    if "--pull" in argv:
        pull_cmdb(SSH, "%s@%s" % (USER, HOST))
        return pull(SSH, "%s@%s" % (USER, HOST))
    results, note, tested = [], [], False
    # The test platform first: it restarts in every ship, so new docker settings are proven there.
    for name, host in (("Test platform, " + STAGING, STAGING), ("Production, " + HOST, HOST)):
        print("  STORAGE  %s ..." % name, flush=True)
        res, why = ask(host, USER, SSH, docker_limits=host == STAGING or tested)
        results.append((name, res, why))
        if res is None:
            print("    [!!] not measured: %s" % why)
            note.append("%s: NOT MEASURED" % name)
            continue
        tested = tested or (host == STAGING and res.get("docker_limits") == "active")
        t = totals(res)
        print("    %.1f GB free before, %.1f GB free now, %d%% used" % (res["before_gb"], res["free_gb"], res["used_pct"]))
        for d in res["done"] + (res.get("tools") or []):
            print("    " + d)
        print("    needed %.1f GB, way back %.1f GB, junk left %.1f GB, you decide %.1f GB. The largest:" % tuple(t[k] for k in WORDS))
        for r in res["rows"][:12]:
            print("    %7.2f GB  %-10s  %-13s %s" % (r["gb"], r["verdict"], r["kind"], r["what"]))
        note.append("%s: %.1f GB free, %d%% used. Largest: %s" % (name, res["free_gb"], res["used_pct"], ", ".join(
            "%s %.1f GB" % (r["what"], r["gb"]) for r in res["rows"][:4])))
    results.reverse()                                        # production is read first
    now = datetime.datetime.now(datetime.timezone.utc)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, now.strftime("%Y-%m-%d_%H%M%S") + "_storage.html")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(page(results, now, read_history()))
    with open(os.path.join(OUT, "history.jsonl"), "a", encoding="utf-8", newline="\n") as fh:
        for name, res, _ in results:
            if res is not None:
                rows = {}
                for r in res["rows"]:
                    rows[_key(r)] = round(rows.get(_key(r), 0) + r["gb"], 2)
                fh.write(json.dumps({"ts": now.strftime("%Y-%m-%d %H:%M"), "name": name, "free_gb": res["free_gb"],
                                     "used_pct": res["used_pct"], "rows": rows}) + "\n")
    for old in sorted(f for f in os.listdir(OUT) if f.endswith("_storage.html"))[:-200]:
        os.remove(os.path.join(OUT, old))
    print("  storage report: %s" % path)
    if "--deliver" in argv:
        deliver(path, "\n".join(reversed(note)), SSH, "%s@%s" % (USER, HOST))
    return 0 if all(r is not None for _, r, _ in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
