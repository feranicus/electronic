"""archgen.py - the herkos.net estate architecture, MEASURED from the code, in three documents.

    python docs/architecture/archgen.py            regenerate all three
    python docs/architecture/archgen.py --check    exit 1 if the facts in the white paper are stale
    python docs/architecture/archgen.py --summary "text"   the same, with a line for the change log

OUTPUTS (docs/architecture/):
    process.json                 the words of the business steps, renewed when their parts change (archflow.py)
    parts.json                   every part of the estate, found by code, described by DeepSeek (archparts.py)
    herkos_delivery.svg          the road from a change to production, and the security repairs
    herkos_architecture.svg      the diagram: every box names the file or container that implements it
    HERKOS_ARCHITECTURE.md       the white paper. Narrative is written by people; the block between
                                 <!-- FACTS:BEGIN --> and <!-- FACTS:END --> is rewritten from the code
    HERKOS_ARCHITECTURE.docx     the same white paper as Word (needs python-docx; skipped, and SAID,
                                 when it is missing)
    versions/vNNN_<date>/        a frozen copy of the white paper and both diagrams, one folder per version
    CHANGELOG.md                 what changed in each version, newest first, measured by comparing the
                                 two copies: facts before and after, sections and diagram boxes changed

VERSIONS (operator, 30 Dec 2026: "each time new version and updated architecture and separate log what
changed"). The files above stay the CURRENT version under their old names, so every link keeps working;
a new version is cut only when the substance moved (the generation stamp alone is no change).

WHY GENERATED. The estate changes every day (20 Dec 2026 alone added the ship log, the CVE watch,
SBOMs, Report 5 and three retirements). A diagram drawn by hand is wrong a week later and nobody
notices, which is worse than no diagram. Every number and list here is read from the thing it
describes, ONE HOME (class 32): the model chain from enrich._FALLBACKS, the public hosts from
estate.LIVE, the retirements from estate.RETIRED / stackretire.RETIRABLE, the routes from the route
decorators, the timers from the unit definitions, the running containers from the last CVE-watch
scan of production. Anything it cannot measure it prints as "n/a (why)", never as a guess.

ship.py runs this before every commit (facts + SVG + DOCX); the weekly review task re-reads the
decision log and updates the narrative. Stdlib only, except python-docx for the .docx.
"""
import ast
import datetime
import glob
import html
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SVG = os.path.join(HERE, "herkos_architecture.svg")
MD = os.path.join(HERE, "HERKOS_ARCHITECTURE.md")
DOCX = os.path.join(HERE, "HERKOS_ARCHITECTURE.docx")
PNG = os.path.join(HERE, "herkos_architecture.png")
ROAD_SVG = os.path.join(HERE, "herkos_delivery.svg")
ROAD_PNG = os.path.join(HERE, "herkos_delivery.png")
VERSIONS = os.path.join(HERE, "versions")
CHANGELOG = os.path.join(HERE, "CHANGELOG.md")
ENGINE = os.path.join(ROOT, "hermes-skills", "shodan-assessment", "scripts")
APP = os.path.join(ROOT, "webapp", "backend", "app")
FE = os.path.join(ROOT, "webapp", "frontend")


# ====================================================================== measuring

def _read(p):
    # LINE ENDINGS ARE THE PLATFORM'S BUSINESS: a Windows checkout has CRLF, and a regex written with \n
    # then measured nothing (REBUILDS read as empty on the owner's PC, 26 Dec 2026).
    with open(p, "rb") as fh:
        return fh.read().decode("utf-8", "replace").replace("\r\n", "\n")


def _git(*a):
    try:
        r = subprocess.run(["git"] + list(a), cwd=ROOT, capture_output=True, timeout=30)
        return r.stdout.decode("utf-8", "replace").strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _list_literal(path, name):
    """A module-level list/tuple/dict literal, read by AST (never imported: no side effects)."""
    try:
        for node in ast.parse(_read(path)).body:
            if isinstance(node, ast.Assign) and any(getattr(t, "id", "") == name for t in node.targets):
                return ast.literal_eval(node.value)
    except Exception:
        pass
    return None


def _import_root(mod):
    sys.path.insert(0, ROOT)
    try:
        return __import__(mod)
    except Exception:
        return None


def _base(paths):
    return sorted(os.path.basename(p) for p in paths)


def measure():
    f = {}
    f["commit"] = _git("rev-parse", "--short", "HEAD") or "n/a"
    f["commit_date"] = _git("log", "-1", "--format=%cd", "--date=format:%Y-%m-%d") or "n/a"
    f["generated"] = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    f["models"] = _list_literal(os.path.join(ENGINE, "enrich.py"), "_FALLBACKS") or []
    est = _import_root("estate")
    f["live"] = sorted(getattr(est, "LIVE", {}) or {}) if est else []
    f["retired"] = sorted((getattr(est, "RETIRED", {}) or {}).items()) if est else []
    sr = _import_root("stackretire")
    f["retirable"] = sorted((getattr(sr, "RETIRABLE", {}) or {}).items()) if sr else []

    routes = 0
    per_file = {}
    # packages too: the campaign's routes stood in campaign/api.py and were not counted until 30 Dec 2026
    for p in glob.glob(os.path.join(APP, "**", "*.py"), recursive=True):
        n = len(re.findall(r"^\s*@[A-Za-z_]+\.(?:get|post|put|patch|delete)\(", _read(p), re.M))
        if n:
            per_file[os.path.relpath(p, APP).replace(os.sep, "/")] = n
            routes += n
    f["routes"], f["routes_by_file"] = routes, dict(sorted(per_file.items(), key=lambda x: -x[1]))
    f["admin_routes"] = len(re.findall(r'@app\.\w+\(\s*"/api/admin', _read(os.path.join(APP, "main.py"))))
    f["backend_packages"] = sorted(os.path.basename(os.path.dirname(p)) for p in glob.glob(os.path.join(APP, "*", "__init__.py")))
    jv = _read(os.path.join(ENGINE, "jev.py")) if os.path.exists(os.path.join(ENGINE, "jev.py")) else ""
    f["jev"] = (re.findall(r'"JEV_MODEL", "([^"]+)"', jv) or ["n/a"])[0]
    lab = os.path.join(APP, "deep", "runner.py")
    f["deep"] = {k: (re.findall(r'"%s"\) or (\d+)' % k, _read(lab)) or ["n/a"])[0] if os.path.exists(lab) else "n/a"
                 for k in ("DEEP_WALL_S", "DEEP_PER_DAY")}
    f["deep_steps"] = list(_list_literal(os.path.join(APP, "deep", "graph.py"), "STEPS") or [])
    f["backend_modules"] = _base(p for p in glob.glob(os.path.join(APP, "*.py")) if not p.endswith("__init__.py"))
    f["pages"] = [p[:-4] for p in _base(glob.glob(os.path.join(FE, "src", "pages", "*.jsx")))]
    f["ui_langs"] = [p[:-3] for p in _base(glob.glob(os.path.join(FE, "src", "locales", "*.js")))]
    f["fe_gates"] = _base(glob.glob(os.path.join(FE, "tools", "*.mjs")))
    try:                                          # ONE HOME: deck_langs.doc_langs() fails closed
        sys.path.insert(0, ENGINE)
        import deck_langs
        f["doc_langs"] = list(deck_langs.doc_langs())
    except Exception as e:
        f["doc_langs"] = ["n/a (%s)" % type(e).__name__]
    f["engine_modules"] = [p for p in _base(glob.glob(os.path.join(ENGINE, "*.py")) + glob.glob(os.path.join(ENGINE, "*.js")))
                           if not p.startswith("test_")]
    f["engine_selftests"] = [p for p in _base(glob.glob(os.path.join(ENGINE, "test_*.py")))]
    f["deck_builders"] = _base(glob.glob(os.path.join(ENGINE, "build_*.js")))
    f["report5"] = [p for p in _base(glob.glob(os.path.join(ENGINE, "report5", "*.py"))) if p != "__init__.py"]
    f["tests"] = len(glob.glob(os.path.join(ROOT, "tests", "test_*.py")))
    f["workflows"] = {}
    for p in sorted(glob.glob(os.path.join(ROOT, ".github", "workflows", "*.yml"))):
        full = _read(p)
        m_on = re.search(r"^on:\s*\n(.*?)(?=^\S)", full, re.M | re.S)
        t = m_on.group(1) if m_on else ""          # the triggers only, never a comment elsewhere
        crons = re.findall(r'cron:\s*"([^"]+)"', t)
        trig = []
        if re.search(r"^\s*push:", t, re.M):
            trig.append("push")
        if re.search(r"^\s*pull_request", t, re.M):
            trig.append("PR")
        if crons:
            trig.append("cron " + ", ".join(crons))
        if "workflow_dispatch" in t and not trig:
            trig.append("manual")
        f["workflows"][os.path.basename(p)] = " / ".join(trig) or "manual"
    pipe = _read(os.path.join(ROOT, ".github", "workflows", "pipeline.yml")).split("\njobs:", 1)[-1]
    f["road"] = re.findall(r"(?m)^  ([a-z][a-z0-9_-]*):\s*$", pipe)
    agent = _read(os.path.join(ROOT, "deploy", "critfix", "agent.py"))
    num = lambda n: (re.search(r"(?m)^%s = (\d+)" % n, agent) or [0, "n/a"])[1]
    f["lab"] = {"mem": num("LAB_MEM_MB"), "stop": num("DISK_STOP_GB"),
                "paths": list(_list_literal(os.path.join(ROOT, "deploy", "critfix", "agent.py"), "LAB_PATHS") or [])}
    f["go_rebuilds"] = sorted(re.findall(r'(?m)^    "([a-z-]+)": \{\n        "match"', agent))
    f["owned"] = [ln.split()[0] for ln in _read(os.path.join(ROOT, ".github", "CODEOWNERS")).splitlines() if ln.startswith("/")]
    f["root_verbs"] = len(glob.glob(os.path.join(ROOT, "*.py")))
    f["perseus"] = [p for p in _base(glob.glob(os.path.join(ROOT, "perseus", "*.py"))) if p != "__init__.py"]
    f["deploy_agents"] = sorted(d for d in os.listdir(os.path.join(ROOT, "deploy"))
                                if os.path.isdir(os.path.join(ROOT, "deploy", d)) and not d.startswith("__"))

    # host timers, from the unit text each installer writes
    timers = {}
    for p in glob.glob(os.path.join(ROOT, "*.py")) + glob.glob(os.path.join(ROOT, "deploy", "*", "*.timer")) \
            + glob.glob(os.path.join(ROOT, "patchwatch", "*.timer")):
        for m in re.finditer(r"(OnCalendar|OnUnitActiveSec)=([^\"'\n\\]+)", _read(p)):
            name = os.path.splitext(os.path.basename(p))[0]
            timers.setdefault(name, [])
            if m.group(2).strip() not in timers[name]:
                timers[name].append(m.group(2).strip())
    # agents that write their own unit text: named by the .timer they install, never by the file
    for p in glob.glob(os.path.join(ROOT, "deploy", "*", "*.py")):
        txt = _read(p)
        unit = re.search(r"/etc/systemd/system/([a-z0-9-]+)\.timer", txt)
        if not unit:
            continue
        for m in re.finditer(r"(OnCalendar|OnUnitActiveSec)=([^\"'\n\\]+)", txt):
            timers.setdefault(unit.group(1), [])
            if m.group(2).strip() not in timers[unit.group(1)]:
                timers[unit.group(1)].append(m.group(2).strip())
    f["timers"] = dict(sorted(timers.items()))

    def const(path, name):
        m = re.search(r'(?m)^%s\s*=\s*"?([^"\n#]+?)"?\s*(#.*)?$' % name, _read(path)) if os.path.exists(path) else None
        return m.group(1).strip() if m else "n/a"
    jop = os.path.join(ROOT, "deploy", "joplin", "agent.py")
    f["joplin"] = {"image": const(jop, "IMAGE"), "port": const(jop, "PORT"), "machine": const(jop, "MACHINE")}
    ver = os.path.join(ROOT, "deploy", "crm", "VERSION")
    f["crm_release"] = {"tag": const(ver, "SOURCE_TAG"), "patch": const(ver, "PATCH")}
    boards = os.path.join(ROOT, "deploy", "estate", "boards.py")
    f["estate_sites"] = re.findall(r'(?m)^    "([a-z0-9.-]+)": \{"uid"', _read(boards)) if os.path.exists(boards) else []
    f["mom_project"] = const(os.path.join(APP, "mom_tasks.py"), "PROJECT_NAME")

    ship = _read(os.path.join(ROOT, "ship.py"))
    f["engine_files_verified"] = len(_list_literal(os.path.join(ROOT, "ship.py"), "ENGINE_FILES") or [])
    f["ship_flags"] = sorted(set(re.findall(r'add_argument\("(--[a-z-]+)"', ship)))

    # the last measurements the operator's own runs left behind (gitignored, his PC only)
    f["running"] = None
    idx = os.path.join(ROOT, "security-reports", "sbom", "images_latest.json")
    if os.path.exists(idx):
        try:
            d = json.loads(_read(idx))
            f["running"] = {"when": datetime.datetime.fromtimestamp(os.path.getmtime(idx)).strftime("%Y-%m-%d"),
                            "images": len(d),
                            "containers": sorted(c for m in d.values() for c in (m.get("containers") or [])),
                            "components": sum(len(m.get("components") or []) for m in d.values())}
        except ValueError:
            pass
    f["stagegate"] = None
    for p in sorted(glob.glob(os.path.join(ROOT, "release-logs", "*_OK.log")), reverse=True)[:5]:
        m = re.search(r"GATE: GO\s+\((\d+)/(\d+) deterministic checks passed\)", _read(p))
        if m:
            f["stagegate"] = {"passed": int(m.group(1)), "total": int(m.group(2)),
                              "log": os.path.basename(p)}
            break
    f["cve"] = None
    rep = os.path.join(ROOT, "security-reports", "latest.md")
    if os.path.exists(rep):
        first = _read(rep).splitlines()[0]
        f["cve"] = first.replace("# ", "")
    return f


# ====================================================================== the diagram

C = {"ink": "#1d2a3a", "sub": "#4a5d70", "body": "#33475b", "grid": "#eef2f6", "arrow": "#c0392b",
     "people": "#2b4a6f", "gh": "#24292f", "prod": "#0e5e6f", "edge": "#7a3e9d", "app": "#0e5e6f",
     "engine": "#b5651d", "biz": "#2e7d32", "obs": "#5d4037", "host": "#455a64", "stage": "#8e6c00",
     "ext": "#37474f", "retired": "#9e9e9e"}
FONT = "DejaVu Sans, Arial, sans-serif"


def esc(s):
    return html.escape(str(s), quote=True)


def wrap(s, width):
    out, line = [], ""
    for w in str(s).split():
        if len(line) + len(w) + 1 > width and line:
            out.append(line)
            line = "  " + w
        else:
            line = (line + " " + w).strip() if not line.startswith("  ") else line + " " + w
    if line:
        out.append(line)
    return out or [""]


if HERE not in sys.path:
    sys.path.insert(0, HERE)          # archflow.py and archparts.py lie beside this file


class Canvas:
    def __init__(self, w):
        self.w, self.el, self.anchor = w, [], {}
        self.behind, self.flows = [], []

    def text(self, x, y, s, size=11, bold=False, color=None, anchor="start"):
        self.el.append("<text x='%.1f' y='%.1f' font-family='%s' font-size='%d' font-weight='%s' fill='%s' "
                       "text-anchor='%s'>%s</text>" % (x, y, FONT, size, "bold" if bold else "normal",
                                                       color or C["body"], anchor, esc(s)))

    def rect(self, x, y, w, h, fill="#ffffff", stroke="#5b7ea6", sw=1.5, rx=6, dash=None, at=None):
        r = ("<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' rx='%d' fill='%s' stroke='%s' stroke-width='%.1f'%s/>"
             % (x, y, w, h, rx, fill, stroke, sw, " stroke-dasharray='%s'" % dash if dash else ""))
        if at is None:
            self.el.append(r)
        else:
            self.el.insert(at, r)

    def box(self, key, x, y, w, title, lines, color, fill="#f7f9fc", dash=None):
        """A component: bold title, then wrapped lines. Returns the y below it."""
        chars = max(20, int((w - 18) / 6.3))
        body = [ln for raw in lines for ln in wrap(raw, chars)]
        h = 28 + 15 * len(body) + 8
        self.rect(x, y, w, h, fill=fill, stroke=color, dash=dash)
        self.text(x + 9, y + 19, title, 13, True, C["ink"])
        for i, ln in enumerate(body):
            self.text(x + 9, y + 37 + 15 * i, ln, 11, False, C["body"])
        self.anchor[key] = (x, y, w, h)
        return y + h + 10

    def panel(self, key, x, y, w, title, sub, color, fill_boxes):
        """A zone with a coloured header; its height follows its contents."""
        at = len(self.el)
        subl = wrap(sub, int((w - 20) / 6.0)) if sub else []
        head = 26 + 14 * len(subl) + 8
        self.text(x + 10, y + 19, title, 14, True, "#ffffff")
        for i, s in enumerate(subl):
            self.text(x + 10, y + 36 + 14 * i, s, 11, False, "#e3edf5")
        yy = fill_boxes(y + head + 12)
        h = yy - y + 2
        self.el.insert(at, "<rect x='%.1f' y='%.1f' width='%.1f' height='%.1f' rx='6' fill='%s'/>" % (x, y, w, head, color))
        self.rect(x, y, w, h, fill="#ffffff", stroke=color, sw=2.0, at=at)
        self.anchor[key] = (x, y, w, h)
        return y + h + 16

    def arrow(self, a, b, label, side_a="r", side_b="l", dy_a=0.5, dy_b=0.5, color=None):
        ax, ay, aw, ah = self.anchor[a]
        bx, by, bw, bh = self.anchor[b]
        x1 = ax + aw if side_a == "r" else ax
        y1 = ay + ah * dy_a
        x2 = bx if side_b == "l" else bx + bw
        y2 = by + bh * dy_b
        mx = (x1 + x2) / 2
        col = color or C["arrow"]
        # BEHIND the boxes: a flow shows in the gutters and never draws over a word. Its meaning is
        # a numbered badge at each end, explained in the FLOWS legend.
        self.behind.append("<path d='M%.1f,%.1f L%.1f,%.1f L%.1f,%.1f L%.1f,%.1f' fill='none' stroke='%s' "
                           "stroke-width='2' marker-end='url(#ah)' opacity='0.55'/>" % (x1, y1, mx, y1, mx, y2, x2, y2, col))
        n = len(self.flows) + 1
        self.flows.append((n, label, a, b))
        for (bx_, by_) in ((x1, y1), (x2, y2)):
            self.el.append("<circle cx='%.1f' cy='%.1f' r='9' fill='%s'/>" % (bx_, by_, col))
            self.text(bx_, by_ + 4, str(n), 10, True, "#ffffff", "middle")

    def svg(self, h):
        head = ("<svg xmlns='http://www.w3.org/2000/svg' width='%d' height='%d' viewBox='0 0 %d %d'>\n"
                "<defs><marker id='ah' markerWidth='10' markerHeight='8' refX='9' refY='4' orient='auto'>"
                "<path d='M0,0 L10,4 L0,8 z' fill='%s'/></marker>"
                "<pattern id='grid' width='20' height='20' patternUnits='userSpaceOnUse'><path d='M 20 0 L 0 0 0 20' "
                "fill='none' stroke='%s' stroke-width='1'/></pattern></defs>\n"
                "<rect width='%d' height='%d' fill='#ffffff'/><rect width='%d' height='%d' fill='url(#grid)'/>\n"
                % (self.w, h, self.w, h, C["arrow"], C["grid"], self.w, h, self.w, h))
        return head + "\n".join(self.behind + self.el) + "\n</svg>\n"


def render_svg(f):
    W = 3000
    cv = Canvas(W)
    models = " -> ".join(f["models"]) or "n/a"
    run = f.get("running") or {}
    cv.text(W / 2, 44, "HERKOS ESTATE - herkos.net, its engine, its defence, and everything that shares the droplet", 28, True,
            C["ink"], "middle")
    cv.text(W / 2, 70, "As built, generated %s from git %s (%s) by docs/architecture/archgen.py - every box names the file or "
            "container that implements it; numbers are measured, not typed" % (f["generated"], f["commit"], f["commit_date"]),
            13, False, C["sub"], "middle")
    import archflow
    top = archflow.draw(cv, W, 96, f, C, wrap)

    # ---------------- column 1: people, the operator's PC, GitHub
    x1, w1 = 20, 380
    def col1(y):
        y = cv.box("users", x1 + 12, y, w1 - 24, "Users (browser, 6 UI languages)", [
            "Colt AEs, partners, s4biz.io staff -> https://herkos.net (" + ", ".join(f["ui_langs"]) + ")",
            "Sign-in: colt_auth.email_allowed() gate + email OTP via Gmail API; admins in colt_auth.ADMIN_EMAILS",
            "Pages: " + ", ".join(f["pages"])], C["people"])
        y = cv.box("tg", x1 + 12, y, w1 - 24, "Telegram", [
            "@colt assess bot: /auth then /assess <company>, live phase progress (assess-bot/bot.py)",
            "Cassandra: pre-sales assistant + help desk (cassandra-bot/cassandra_bot.py)",
            "Alerts, logins, release notes, ship log, CVE watch arrive here and by email"], C["people"])
        y = cv.box("pc", x1 + 12, y, w1 - 24, "Developers (up to three) - ONE command", [
            "python ship.py = branch -> pull request -> gate -> merge, then it follows GitHub to production "
            "(herkos_delivery.svg). This PC deploys nothing; --direct is the emergency road",
            "flags: " + " ".join(f["ship_flags"]),
            "release-logs/ (every run, mailed) | security-reports/ (CVE plan + SBOMs) | preview.py for UI-only changes",
            "secrets only in gitignored assess-bot/.env + cassandra-bot/.env; set_secret.py writes every home"], C["people"])
        y = cv.box("gh", x1 + 12, y, w1 - 24, "GitHub feranicus/electronic (PUBLIC)", [
            "%s: %s" % (k, v) for k, v in f["workflows"].items()] + [
            "quality-and-secrets = python ship.py --test in Dockerfile.ci, offline, no secrets",
            "GHCR images: colt-web, colttechbot, cassandra, crm-warpdrive"], C["gh"])
        return y
    cv.panel("p_people", x1, top, w1, "PEOPLE, THE OPERATOR, GITHUB", "who starts things, and where the code lives",
             C["people"], col1)

    # ---------------- production droplet: four inner columns
    px, pw = 420, 1980
    iw = (pw - 5 * 12) / 4.0

    def prod(y0):
        cols_y = []
        # a: edge and defence
        xa = px + 12
        y = y0
        y = cv.box("caddy", xa, y, iw, "Shared Caddy :80/:443 (videodead-caddy-1)", [
            "ONE front door for every site: " + ", ".join(f["live"]),
            "Caddyfile is GENERATED: /opt/caddyguard/blocks/<project>.caddy -> validate -> write in place -> admin reload"
            " -> compare (deploy/caddyguard/agent.py)",
            "caddyguard.timer every 10 min: self-heal from fragments; patchwatch refuses to reboot into a bad config"],
            C["edge"])
        y = cv.box("shield", xa, y, iw, "Defence in the app, never the firewall", [
            "bot gate: scanners get 404, browsers 200; /api/me 401 for every caller",
            "shield.py + perseus_client.py: inline, deterministic, fails OPEN; authenticated sessions never blocked",
            "telemetry.py: one JSON event per request -> events.log -> promtail -> Loki; siege.py public live feed (redacted)",
            "authz_audit.py --local in every ship: every non-public route answers 401 to a stranger"], C["edge"])
        y = cv.box("perseus", xa, y, iw, "Perseus - one brain for every project (perseus/)", [
            "modules: " + ", ".join(f["perseus"]),
            "timers: cycle 04:40 UTC, weekly Sun 05:20, watch every 10 min (four-vendor consensus on one live incident)",
            "models propose, code decides: vet.py barriers + ruleset.can_promote() (24h, 3-of-4 quorum, zero clean hits)",
            "thin client copied into herkos, jobhw.org and s4biz.io; fleet.py / Fleet page proves each is wired and beating"],
            C["edge"])
        cols_y.append(y)
        # b: colt-stack
        xb = xa + iw + 12
        y = y0
        y = cv.box("web", xb, y, iw, "colt-web - FastAPI + React 18/Vite (webapp/)", [
            "%d HTTP routes (%s), %d under /api/admin, every one behind _require_admin / _require_perm" % (
                f["routes"], ", ".join("%s %d" % kv for kv in f["routes_by_file"].items()), f["admin_routes"]),
            "%d backend modules: assessment jobs, compliance, assistant, White Label (brand), Pipeline + deal "
            "registration + Gmail sweep, crmgate (OIDC provider for the CRM), taskgate (Kaneo), Fleet, release_notes, "
            "ship_log, spend_watch, notify (Gmail API; SMTP is blocked)" % len(f["backend_modules"]),
            "runs the ENGINE in-process for the web (same /opt/shodan-skill as the bot)",
            "127.0.0.1:8090 only; image built per release, %d engine files hash-verified after every deploy"
            % f["engine_files_verified"]], C["app"])
        y = cv.box("deep", xb, y, iw, "Deep pass - version 2 (app/deep)", [
            "starts by itself after the first result (3 to 7 min), one at a time, at most %s a day, wall %s s" % (
                f["deep"]["DEEP_PER_DAY"], f["deep"]["DEEP_WALL_S"]),
            "LangGraph steps: " + " -> ".join(f["deep_steps"]) + "; the state is on disk, a restart pays no search twice",
            "web search (Exa behind DigitalOcean) by DeepSeek, code proves quote, domain and registry; Jev reads the doubtful ones",
            "delivers version 2 beside version 1, questions with their source, and a mail with a link to who started it"], C["app"])
        y = cv.box("camp", xb, y, iw, "Sales campaign (app/campaign)", [
            "finds partner companies, proves their people, writes, sends from our own mailboxes after a person's yes, hears a no",
            "door.py: its own daily purse and the one way to the web search; jobhw/ = files copied from jobhw.org with a passport"],
            C["app"])
        y = cv.box("bots", xb, y, iw, "colt-assessbot + colt-cassandra (colt-stack)", [
            "assess-bot/Dockerfile carries the SAME engine (two delivery paths, both verified)",
            "cassandra: Playwright + the model chain, MEDDPICC coaching, outreach drafts",
            "colt-promtail ships their events to the shared Loki"], C["app"])
        y = cv.box("data", xb, y, iw, "State (SQLite on named volumes, never in git)", [
            "colt_webdata: colt.sqlite (jobs, deals, deal mail, notes, roles, users)",
            "colt_events: events.log, cost_ledger.sqlite, perseus_*.json, beats",
            "dbbackup 03:17 UTC: gzip + integrity check + restore test + DO Spaces; logship hourly -> Spaces"], C["app"])
        cols_y.append(y)
        # c: the engine
        xc = xb + iw + 12
        y = y0
        y = cv.box("eng1", xc, y, iw, "1. Scope (no scan, no login)", [
            "seedparse.py: 'AS37517, alou.cv' -> --seed + --asn + --domain",
            "clarify.py asks when the target owns address space; psl.py = registrable domain (eTLD+1)",
            "scope_deny.py: shorteners/social/platforms; group_discovery.py: published group structure"], C["engine"])
        y = cv.box("eng2", xc, y, iw, "2. Recon + ownership gates (shodan_recon.py)", [
            "Shodan search + host lookups, crt.sh/CertSpotter CT (paged), DNS probes, RIPEstat/PeeringDB (bgp_resilience.py)",
            "brand tokens must be RARE (anchor_tokens measured), a pivot must PROVE ownership, the hoster is never the target",
            "three answers: confirmed / owner to confirm (asked, never counted) / not theirs (dropped with a reason)",
            "kev.py: CISA's list of exploited flaws, loaded daily; places.py: the country a host name says",
            "bounded: ReconBudget; refusals are recon_denied, never an empty estate"], C["engine"])
        y = cv.box("eng3", xc, y, iw, "3. Classify + passive checks", [
            "classify(): edge appliances, PBX, NAS, secrets managers, SNMP...; email_auth.py (SPF/DMARC/DKIM presence), "
            "cert_intel.py (CAA, revoked, expired), naming.py",
            "Report 5 (" + ", ".join(f["report5"]) + "): TLS/SSH post-quantum readiness, CBOM (CycloneDX 1.6)"],
            C["engine"])
        y = cv.box("eng4", xc, y, iw, "4. Enrich - the ONLY model chokepoint", [
            "chain (enrich._FALLBACKS): " + models,
            "slim_payload() only, grounded() rejects prose that names nothing of its finding, _audit_cves strips invented CVEs",
            "enrich_parallel.py shards sized per model throughput; llm_meter.py prices every call BEFORE it is made",
            "claims.py: code removes sentences the evidence does not carry (a cloud, malware, a CVE nobody saw)",
            "audit_fp.py: every finding is read by a model that did not write it, and by Jev (jev.py, %s), which never "
            "writes. A vote, never a decision; nobody read it = NOT AUDITED on the cover" % f["jev"]], C["engine"])
        y = cv.box("eng5", xc, y, iw, "5. Artifacts (pptxgenjs + HTML)", [
            "builders: " + ", ".join(f["deck_builders"]),
            "document languages: " + ", ".join(f["doc_langs"]) + " (deck_langs.doc_langs() fails closed)",
            "compliance: EU (NIS2/CRA/AI Act) and CA (OSFI, PIPEDA, Law 25...), chosen from the target country",
            "proteus.py: a partner's own PowerPoint becomes the theme (White Label); outputs listed in /api/assess"],
            C["engine"])
        cols_y.append(y)
        # d: business tools, siblings, observability, host
        xd = xc + iw + 12
        y = y0
        y = cv.box("crm", xd, y, iw, "CRM - crm.herkos.net (deploy/crm)", [
            "warpdrive %s + %s (deploy/crm/VERSION): crm-app, crm-ws, crm-worker, crm-postgres, crm-garage (S3)"
            % (f["crm_release"]["tag"], f["crm_release"]["patch"]),
            "sign-in: herkos.net code via crmgate OIDC (RS256 id_token); Gmail sync for @s4biz.io mailboxes",
            "crm-sync every 5 min (roster in, snapshot out to Admin -> CRM), crm-backup 03:52 UTC; crmboard.watch_mail "
            "tells once when a mailbox stops syncing"], C["biz"])
        y = cv.box("tasks", xd, y, iw, "Tasks - tasks.herkos.net (Kaneo, deploy/tasks)", [
            "tasks-kaneo 2.53.0 + tasks-postgres; sign-in through taskgate (herkos.net code)",
            "tasks-sync every 5 min, tasks-backup 03:37 UTC; Admin -> Kaneo tab",
            "momtasks.py (operator's PC, hourly Windows task via pctask.py): MOM deck action items -> app/mom_tasks.py "
            "in colt-web -> Kaneo project %s, each once (no model)" % f["mom_project"],
            "files on a card: own bucket in crm-garage (S3), up to 50 MB",
            "deploy/tasks/backlog.py: every open point of SPRINTS.md and BACKLOG.md -> app/devtasks.py -> project DEV, kept in step"], C["biz"])
        y = cv.box("aidev", xd, y, iw, "AI developers - aidev/ on GitHub Actions (agents.yml, every 3 hours)", [
            "card in DEV with Who: AI -> issue -> LangGraph agent: plan, act, check, review, gate; it sees a red test and corrects itself",
            "gpt-oss plans, DeepSeek writes, Kimi reads, Jev gives a probability; tests run in a container without network",
            "aidev/policy.py decides what may leave; branch -> pull request in the owner's name -> a person merges. Stop: variable AGENTS=off"], C["biz"])
        jt = f["timers"].get("joplin-nightly") or ["n/a"]
        y = cv.box("joplin", xd, y, iw, "Joplin - private notes (deploy/joplin)", [
            "%s on 127.0.0.1:%s only; tailscale serve publishes it inside the operator's Tailscale network as %s, "
            "nothing on the internet" % (f["joplin"]["image"], f["joplin"]["port"], f["joplin"]["machine"]),
            "python ship.py --joplin installs or repairs; joplin-nightly %s: backup, restore test, off-box copy, health, "
            "Tailscale key expiry" % ", ".join(jt)], C["biz"])
        y = cv.box("sibs", xd, y, iw, "Sibling projects on the same droplet (own repos, own ship.py)", [
            "jobhw.org: jhw-web + ever-jobs (job search engine); its 24/7 apply agent runs on the twin",
            "s4biz.io: s4biz-web + s4biz-promtail; holds its own copy of the inference key (import_secrets.py)"],
            C["biz"])
        y = cv.box("obs", xd, y, iw, "Observability (shared, VideoDead's stack kept)", [
            "videodead-loki-1: the ONE Loki every promtail pushes to; Grafana at herkos.net/observe; Prometheus, "
            "cAdvisor, node-exporter",
            "VideoDead app half removed 20 Dec 2026 except api + redis (its caddy declares depends_on api)",
            "deploy/estate/agent.py: --collect measures containers, disk, sites and backups into Loki (job=estate); "
            "--grafana installs the boards of deploy/estate/boards.py (%s) and proves each panel"
            % ", ".join(f["estate_sites"]),
            "deploy/estate/storage.py: needed / way back / junk / you decide; ship.py cleans junk and reports both "
            "droplets (deploy/estate/report.py)"], C["obs"])
        tl = ["%s: %s" % (k, ", ".join(v)) for k, v in f["timers"].items()]
        y = cv.box("host", xd, y, iw, "Host systemd timers (installed by ship.py)", tl + [
            "cvewatch: CycloneDX SBOM per image id in /var/lib/cvewatch/sbom, re-scanned daily by Trivy"], C["host"])
        cols_y.append(y)
        return max(cols_y)

    cv.panel("p_prod", px, top, pw, "PRODUCTION DROPLET 64.225.108.200 - DigitalOcean FRA1, 4 GB / 2 vCPU / 80 GB",
             ("%d running images measured %s (%d SBOM components)" % (run["images"], run["when"], run["components"])
              if run else "running containers: n/a (no CVE-watch scan on this machine yet)")
             + " | compose projects colt-stack, crm, tasks, jhw, s4biz-stack, videodead (kept parts)", C["prod"], prod)

    # ---------------- staging twin
    sx, sw = 2420, 270
    sg = f.get("stagegate")

    def stage(y):
        y = cv.box("gate", sx + 12, y, sw - 24, "Staging gate (stagegate.py)", [
            "the SAME image production gets, synthetic data only",
            ("%d/%d deterministic checks in the last OK ship (%s)" % (sg["passed"], sg["total"], sg["log"]) if sg
             else "deterministic checks: n/a (no release log here)"),
            "then a REAL reboot and every check again",
            "4-model review panel: advisory, never overrides a check",
            "teamlock.py: one deploy lock for all writers"], C["stage"])
        y = cv.box("ap", sx + 12, y, sw - 24, "jobhw.org autopilot twin", [
            "compose jhw-autopilot: browsers + worker + stagehand + bot; released by jobhw.org's ship.py --autopilot"],
            C["stage"])
        y = cv.box("sign", sx + 12, y, sw - 24, "DOCUMENSO - signing", [
            "sign.herkos.net (deploy/sign): NDAs and contracts, steps 4 and 8 above; awake only while somebody signs, asleep during a release test",
            "python ship.py --sign installs or repairs"], C["stage"])
        return y
    cv.panel("p_stage", sx, top, sw, "STAGING TWIN", "165.245.244.174, same size/image/region", C["stage"], stage)

    # ---------------- external services
    ex, ew = 2710, 270

    def ext(y):
        y = cv.box("do_ai", ex + 12, y, ew - 24, "DO Serverless Inference", [
            "https://inference.do-ai.run/v1, one key (OPENAI_API_KEY)"] + ["model: " + m for m in f["models"]] + [
            "web search tool: Exa, for the deep pass and the Sales campaign"], C["ext"])
        y = cv.box("jev", ex + 12, y, ew - 24, "Jev - the judge", [
            "DigitalOcean System One API (jev.py: URL)", "model " + f["jev"],
            "yes / no with a probability, writes no text; own key JEV_API_KEY, shared with jobhw.org"], C["ext"])
        y = cv.box("shodan", ex + 12, y, ew - 24, "Passive sources", [
            "Shodan (plan read from api-info), crt.sh + CertSpotter, RIPEstat, PeeringDB, public DNS",
            "CVE Radar: CISA KEV, ENISA EUVD, FIRST EPSS, NIST NVD, BSI",
            "Leak watch and alarm watch: RansomLook, Have I Been Pwned (breach list), CERT Polska, Phishing.Database, new domains by smet.cz, GDELT news, Wikidata",
            "Flaws: CISA KEV + Vulnrichment, EPSS, NVD, ENISA, BSI; endoflife.date for old versions; dnstwist makes lookalike names"], C["ext"])
        y = cv.box("mail", ex + 12, y, ew - 24, "Google Workspace s4biz.io", [
            "Gmail API: OTP, alerts, release notes, ship log, CVE plan, deal mail sweep, CRM sync"], C["ext"])
        y = cv.box("tgapi", ex + 12, y, ew - 24, "Telegram Bot API", ["bots + operator alerts"], C["ext"])
        y = cv.box("spaces", ex + 12, y, ew - 24, "DO Spaces + DO API", [
            "colt-backups: databases, Kaneo, CRM, security logs", "billing API: cost_report.py --reconcile daily"],
            C["ext"])
        y = cv.box("osv", ex + 12, y, ew - 24, "OSV + Trivy DB", ["advisories for code (OSV) and images (Trivy)"], C["ext"])
        y = cv.box("dns", ex + 12, y, ew - 24, "Squarespace DNS", ["herkos.net records (console only, no API)"], C["ext"])
        return y
    cv.panel("p_ext", ex, top, ew, "EXTERNAL", "everything not on our boxes", C["ext"], ext)

    # ---------------- flows
    cv.arrow("users", "caddy", "HTTPS")
    cv.arrow("pc", "gate", "--direct only (emergency)", dy_a=0.3, dy_b=0.2)
    cv.arrow("gh", "gate", "pipeline.yml", dy_a=0.6, dy_b=0.6)
    cv.arrow("caddy", "web", "reverse_proxy", dy_a=0.3, dy_b=0.2)
    cv.arrow("web", "eng1", "assessment job", dy_a=0.5, dy_b=0.4)
    cv.arrow("eng2", "shodan", "passive queries", dy_a=0.4, dy_b=0.5)
    cv.arrow("eng4", "do_ai", "4-model chain", dy_a=0.3, dy_b=0.5)
    cv.arrow("eng4", "jev", "second reader", dy_a=0.7, dy_b=0.5)
    cv.arrow("deep", "eng1", "long run", dy_a=0.4, dy_b=0.7)
    cv.arrow("deep", "do_ai", "web search", dy_a=0.7, dy_b=0.8)
    cv.arrow("web", "mail", "Gmail API", dy_a=0.85, dy_b=0.5)
    cv.arrow("data", "spaces", "nightly backup", dy_a=0.7, dy_b=0.5)
    cv.arrow("tg", "bots", "bot API", dy_a=0.5, dy_b=0.5)
    cv.arrow("host", "osv", "Trivy / OSV", dy_a=0.85, dy_b=0.5)

    # retired, and the rules
    bottom = max(a[1] + a[3] for a in cv.anchor.values()) + 30
    names = {"users": "users", "caddy": "shared Caddy", "pc": "developers", "gate": "staging gate",
             "gh": "GitHub", "web": "colt-web", "eng1": "engine", "eng2": "recon", "shodan": "passive sources",
             "eng4": "enrich + audit", "deep": "deep pass", "jev": "Jev", "do_ai": "DO inference", "mail": "Gmail API", "data": "state", "spaces": "DO Spaces",
             "tg": "Telegram", "bots": "bots", "host": "host timers", "osv": "OSV / Trivy DB"}
    legend = ["%d  %s: %s -> %s" % (n, lab, names.get(a, a), names.get(b, b)) for n, lab, a, b in cv.flows]
    half = (len(legend) + 1) // 2
    cv.box("flows", 20, bottom, (W - 60) / 2, "Flows (numbered badges on the diagram)", legend[:half], C["arrow"],
           fill="#fffaf9")
    cv.box("flows2", 40 + (W - 60) / 2, bottom, (W - 60) / 2, "Flows (continued)", legend[half:], C["arrow"],
           fill="#fffaf9")
    bottom = max(cv.anchor["flows"][1] + cv.anchor["flows"][3], cv.anchor["flows2"][1] + cv.anchor["flows2"][3]) + 14
    seen, ret = set(), []
    for h, d in f["retired"]:
        if h.startswith("www.") or h in seen:
            continue
        seen.add(h)
        ret.append("%s (%s, %s)" % (h, d[0], d[1]))
    stacks = ["%s: %s" % (k, v.get("said", "")[:12]) for k, v in f["retirable"]]
    cv.box("retired", 20, bottom, W - 40, "Retired (estate.RETIRED; stackretire.RETIRABLE)", [
        "hosts: " + "; ".join(ret), "stacks retired from the droplet: " + ", ".join(k for k, _ in f["retirable"])],
        C["retired"], fill="#fafafa", dash="6,4")
    foot = _parts(cv, W, bottom + cv.anchor["retired"][3] + 24, f.get("parts")) + 34
    cv.text(W / 2, foot, "Rules that hold everywhere: zero false positives (absence of evidence is never a finding) | no "
            "scan, no login, no attack | models advise, code decides every side effect | secrets never in git, "
            "a log or argv - the repo is PUBLIC | one home per value | one command: python ship.py", 12, False,
            C["sub"], "middle")
    return cv.svg(int(foot + 30))


def _parts(cv, W, y, data):
    """Every part the code found at this release (archparts.py). A part nobody drew by hand is HERE, so the
    picture can not miss one; what came in the last 30 days is green. -> the y below it."""
    import archparts as AP
    if not data or not data["parts"]:
        return y
    cols, cw, last = 5, (W - 40 - 4 * 12) / 5.0, AP.newest(data)
    lines = []
    for kind, title in AP.KINDS:
        rows = [(k.split(":", 1)[1], p) for k, p in sorted(data["parts"].items()) if p["kind"] == kind]
        if rows:
            lines.append((title + ": %d" % len(rows), None))
            lines += [(n, p) for n, p in rows]
    new = sum(1 for _, p in lines if p and AP.is_new(p, last))
    per = -(-len(lines) // cols)
    h = 62 + per * 17
    cv.rect(20, y, W - 40, h, fill="#ffffff", stroke=C["gh"], sw=2.0)
    cv.text(32, y + 22, "EVERY PART, FOUND BY CODE AT THIS RELEASE - %d parts, %d came in the last 30 days before the newest one (green). What each one does: "
            "HERKOS_ARCHITECTURE.md, chapter 19" % (len(lines) - sum(1 for _, p in lines if p is None), new), 14, True, C["ink"])
    for i, (n, p) in enumerate(lines):
        x, yy = 32 + (i // per) * (cw + 12), y + 50 + (i % per) * 17
        if p is None:
            cv.text(x, yy, n, 12, True, C["edge"])
            continue
        if AP.is_new(p, last):
            cv.rect(x - 4, yy - 12, cw - 8, 16, fill="#dcfce7", stroke="#2e7d32", sw=0.8, rx=3)
        cv.text(x, yy, n, 11, True, C["ink"])
        room = int((cw - 20 - len(n) * 7.2) / 5.9)
        t = p["text"] if len(p["text"]) <= room else p["text"][:max(0, room - 3)].rsplit(" ", 1)[0] + " ..."
        cv.text(x + len(n) * 7.2 + 10, yy, t, 10, False, C["sub"])
    return y + h


def render_road(f):
    """One picture for one question: how does a change, or a security fix, reach production, and what stops it?"""
    W = 2440
    cv = Canvas(W)
    cv.text(W / 2, 42, "HERKOS - HOW A CHANGE AND A SECURITY FIX REACH PRODUCTION", 26, True, C["ink"], "middle")
    cv.text(W / 2, 66, "One road for every developer. Generated %s from git %s (%s) by docs/architecture/archgen.py" % (
        f["generated"], f["commit"], f["commit_date"]), 13, False, C["sub"], "middle")
    gap, x0, n = 28, 20, 6
    w = (W - 2 * x0 - (n - 1) * gap) / n
    X = [x0 + i * (w + gap) for i in range(n)]

    def panel(i, key, title, sub, color, boxes, top):
        def fill(y):
            for k, t, lines in boxes:
                y = cv.box(k, X[i] + 10, y, w - 20, t, lines, color)
            return y
        return cv.panel(key, X[i], top, w, title, sub, color, fill)
    top = 92
    ends = [
        panel(0, "p1", "1  DEVELOPERS", "the same command for all", C["people"], [
            ("dev", "python ship.py", ["own branch ship/<name>-<time>", "pull request on GitHub", "no server key, no secrets on the PC",
                                       "run it again at any time: it continues where it stopped"]),
            ("own", "Owner, the same command", ["his run says yes to production after the test platform said GO",
                                                "applies the repository's rules (shipflow.governance)", "--add-developer NAME invites the next one"])], top),
        panel(1, "p2", "2  GATE", "quality-and-secrets, about 2 minutes", C["gh"], [
            ("gate", "ship.py --test, sealed", ["no network, no secrets, read-only checkout", "secret scan, engine gates, every test"]),
            ("rev", "Review", ["from the second developer on: one review", "owner's review for %d critical paths (CODEOWNERS)" % len(f["owned"]),
                               "main takes no push without a green gate"])], top),
        panel(2, "p3", "3  BUILD ONCE", "GitHub, beside the second gate", C["gh"], [
            ("build", "Three images, one commit", ["colt-web, colttechbot, cassandra", "signed: who built it, from what"]),
            ("scan", "Scan and check the signature", ["Trivy, pinned by checksum. A fixable CRITICAL stops here", "an image this workflow did not build stops here"])], top),
        panel(3, "p4", "4  TEST PLATFORM", "165.245.244.174, twin of production", C["stage"], [
            ("twin", "The same bytes", ["deploy, all checks", "a REAL reboot, all checks again", "four AI models read the evidence. They advise, code decides"]),
            ("yes", "The owner's yes", ["a job of its own: nothing queues behind a question", "a newer version cancels older questions"])], top),
        panel(4, "p5", "5  PRODUCTION", "64.225.108.200, one deploy at a time", C["prod"], [
            ("pre", "Before", ["only the newest commit of main may start", "room on the disk, databases up, models and DNS checked", "the running images are kept"]),
            ("live", "Deploy and check", ["pulls the tested images, builds nothing", "engine hashes, sign-in, headers, proxy",
                                          "ANYTHING WRONG: the kept images start again by themselves"])], top),
        panel(5, "p6", "6  AFTERCARE", "also on GitHub", C["obs"], [
            ("after", "ship.py --aftercare", ["backups restored and counted, CRM and Tasks pages opened", "security repairs (below), Grafana, release notes",
                                              "storage report of both servers", "safe-point tag"]),
            ("mail", "Public log, private details", ["the log on GitHub shows the verdict only", "everything else goes to the owner: mail, Telegram, his folder"])], top)]
    def steps(y):
        for i in range(n - 1):
            cv.el.append("<path d='M%.1f,%.1f L%.1f,%.1f' stroke='%s' stroke-width='3' marker-end='url(#ah)'/>" % (
                X[i] + w + 3, y, X[i + 1] - 4, y, C["arrow"]))
    steps(top + 24)
    y = max(ends) + 18
    cv.text(x0, y + 8, "SECURITY REPAIRS - every morning 05:40 UTC on GitHub (cve-daily.yml), and after every release", 18, True, C["ink"])
    top2 = y + 26
    lab = f["lab"]
    ends = [
        panel(0, "s1", "A  MEASURE", "SBOM of every running image", C["host"], [
            ("sbom", "Trivy + CycloneDX", ["every running container, the server itself, 3 code bases", "one report per run, kept as history"])], top2),
        panel(1, "s2", "B  FIND A FIX", "the smallest change that removes it", C["host"], [
            ("fix", "In this order", ["newer image of the same version", "patched image: only what the scan named, with its own dependencies inside",
                                      "Go programs rebuilt from pinned source: " + ", ".join(f["go_rebuilds"])])], top2),
        panel(2, "s3", "C  PROVE IT LOADS", "while the image is built", C["host"], [
            ("load", "Before and after", ["every replaced library, and every library that uses it, must still load", "if not, that one patch is left out"])], top2),
        panel(3, "s4", "D  REHEARSE", "a closed copy, nothing live is touched", C["stage"], [
            ("labb", "Lab on a sealed network", ["database restored from a dump of this minute", "today's image and the new one, page by page: " + " ".join(lab["paths"]),
                                                 "no way out: no mail, no sync, no customer contact", "under %s MB of free memory: no rehearsal, so no change" % lab["mem"]]),
            ("labd", "A database", ["its dump is restored INTO THE NEW IMAGE, every table counted. No proof, no change"])], top2),
        panel(4, "s5", "E  GO LIVE", "one service at a time", C["prod"], [
            ("swap", "Swap and look", ["healthy, and the real page answers as before", "every table still readable", "worse in any way: back to the image before",
                                       "one failure the rehearsal missed stops the whole run"])], top2),
        panel(5, "s6", "F  WATCH", "every hour", C["obs"], [
            ("watch", "Pages and databases", ["a page our patch broke returns to its own image, ours is banned", "Telegram on every change of state",
                                              "work stops under %s GB of free disk" % lab["stop"], "every change is recorded: from, to, outcome"])], top2)]
    steps(top2 + 24)
    y = max(ends) + 14
    h = (W - 2 * x0 - gap) / 2
    cv.box("was", x0, y, h, "What this ends (measured 22 and 23 Dec 2026)", [
        "every release was built and tested twice: by the PC, which compiled the web app ON production, and once more by GitHub",
        "a yes from the day before was still open and would have put the older version over the newer one",
        "a patched library broke every page of the CRM for a day while its health address said healthy",
        "a test gate that crashed did not stop a release"], C["arrow"], fill="#fffaf9")
    cv.box("keys", x0 + h + gap, y, h, "Who can touch what", [
        "server key: only jobs of main (environment 'droplets'). A developer's branch cannot read it",
        "production: only after the owner's yes (environment 'production')",
        "every foreign GitHub action is pinned to a commit",
        "emergency road, owner only: python ship.py --direct. GitHub sees the mark and does not deploy it again"], C["gh"])
    foot = max(cv.anchor[k][1] + cv.anchor[k][3] for k in ("was", "keys")) + 28
    return cv.svg(int(foot))


# ====================================================================== the white paper

BEGIN, END = "<!-- FACTS:BEGIN -->", "<!-- FACTS:END -->"


def facts_md(f):
    run = f.get("running")
    sg = f.get("stagegate")
    L = [BEGIN, "",
         "*Generated %s from git `%s` (%s) by `docs/architecture/archgen.py`.%s Do not edit by hand.*" % (
             f["generated"], f["commit"], f["commit_date"],
             " Version v%03d: what changed is in `CHANGELOG.md`, every version in `versions/`." % f["version"]
             if f.get("version") else ""), "",
         "| Fact | Value | Measured from |", "|---|---|---|",
         "| Model chain | %s | `enrich._FALLBACKS` |" % " -> ".join("`%s`" % m for m in f["models"]),
         "| Public hosts | %s | `estate.LIVE` |" % ", ".join(f["live"]),
         "| HTTP routes | %d (%s) | route decorators in `webapp/backend/app` |" % (
             f["routes"], ", ".join("%s %d" % kv for kv in f["routes_by_file"].items())),
         "| Admin routes | %d | `/api/admin/*` in `main.py` |" % f["admin_routes"],
         "| Backend modules | %d, and the packages %s | `webapp/backend/app` |" % (len(f["backend_modules"]), ", ".join(f["backend_packages"])),
         "| The judge | `%s` | `jev.py` |" % f["jev"],
         "| Deep pass | %s; at most %s a day | `app/deep` |" % (" -> ".join(f["deep_steps"]), f["deep"]["DEEP_PER_DAY"]),
         "| UI pages | %d: %s | `webapp/frontend/src/pages` |" % (len(f["pages"]), ", ".join(f["pages"])),
         "| UI languages | %s | `src/locales` |" % ", ".join(f["ui_langs"]),
         "| Frontend gates | %s | `webapp/frontend/tools` |" % ", ".join(f["fe_gates"]),
         "| Document languages | %s | `scripts/i18n/*.json` |" % ", ".join(f["doc_langs"]),
         "| Engine modules | %d (+%d self-tests) | `hermes-skills/shodan-assessment/scripts` |" % (
             len(f["engine_modules"]), len(f["engine_selftests"])),
         "| Deck / HTML builders | %s | `scripts/build_*.js` |" % ", ".join(f["deck_builders"]),
         "| Engine files hash-verified per deploy | %d | `ship.ENGINE_FILES` |" % f["engine_files_verified"],
         "| Test files | %d | `tests/test_*.py` |" % f["tests"],
         "| Root verbs (scripts) | %d | `*.py` at the repo root |" % f["root_verbs"],
         "| Perseus modules | %s | `perseus/` |" % ", ".join(f["perseus"]),
         "| Droplet agents | %s | `deploy/` |" % ", ".join(f["deploy_agents"]),
         "| GitHub workflows | %s | `.github/workflows` |" % "; ".join("%s (%s)" % kv for kv in f["workflows"].items()),
         "| The road to production | %s | jobs of `pipeline.yml` |" % " -> ".join(f["road"]),
         "| Paths that need the owner's review | %d | `.github/CODEOWNERS` |" % len(f["owned"]),
         "| Go programs rebuilt by us | %s | `deploy/critfix/agent.py` `REBUILDS` |" % ", ".join(f["go_rebuilds"]),
         "| Host timers | %s | unit text in the installers |" % "; ".join(
             "%s %s" % (k, ", ".join(v)) for k, v in f["timers"].items()),
         "| ship.py flags | %s | `ship.py` argparse |" % " ".join(f["ship_flags"]),
         "| Running on production | %s | last CVE-watch scan |" % (
             "%d images, %d SBOM components, measured %s: %s" % (run["images"], run["components"], run["when"],
                                                                ", ".join(run["containers"])) if run else "n/a (no scan on this machine)"),
         "| Staging gate | %s | last OK release log |" % (
             "%d/%d deterministic checks (%s)" % (sg["passed"], sg["total"], sg["log"]) if sg else "n/a"),
         "| CVE watch | %s | `security-reports/latest.md` |" % (f["cve"] or "n/a"),
         "| Retired hosts | %s | `estate.RETIRED` |" % "; ".join("%s (%s)" % (h, d[0]) for h, d in f["retired"]),
         "| Retirable stacks | %s | `stackretire.RETIRABLE` |" % ", ".join(k for k, _ in f["retirable"]),
         "", END]
    return "\n".join(L)


def update_md(f, check=False):
    text = _read(MD)
    if BEGIN not in text or END not in text:
        raise SystemExit("[X] %s has no %s ... %s block" % (MD, BEGIN, END))
    new_block = facts_md(f)
    pre, rest = text.split(BEGIN, 1)
    post = rest.split(END, 1)[1]
    new = pre + new_block + post
    import archflow
    if archflow.B1 in new and archflow.E1 in new:
        a, tail = new.split(archflow.B1, 1)
        new = a + archflow.md(f) + tail.split(archflow.E1, 1)[1]
    if f.get("parts"):
        import archparts as AP
        if AP.B1 in new and AP.E1 in new:
            a, tail = new.split(AP.B1, 1)
            new = a + AP.md(f["parts"], a.split(BEGIN)[0]) + tail.split(AP.E1, 1)[1]

    def strip(t):  # the timestamp alone is not staleness; a new version number is
        return re.sub(r"\*Generated .*? by ", "", t)
    stale = strip(new) != strip(text)
    if not check and stale:
        with open(MD + ".tmp", "wb") as fh:
            fh.write(new.encode("utf-8"))
        os.replace(MD + ".tmp", MD)
    return stale, new


# ====================================================================== Word

def render_png():
    """A raster copy for Word (which cannot embed SVG). Needs cairosvg; skipped, and SAID, without it."""
    try:
        import cairosvg
    except Exception:
        return False
    for src, dst in ((SVG, PNG), (ROAD_SVG, ROAD_PNG)):
        if os.path.exists(src):
            cairosvg.svg2png(url=src, write_to=dst + ".tmp.png", output_width=3000)
            os.replace(dst + ".tmp.png", dst)
    return True


def write_docx(md_text, png=False):
    try:
        import docx
        from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: F401
        from docx.shared import Pt, RGBColor, Cm
    except ImportError:
        return "skipped: python-docx is not installed here (pip install python-docx); the .md and .svg are current"
    d = docx.Document()
    st = d.styles["Normal"]
    st.font.name, st.font.size = "Calibri", Pt(10.5)
    for s in d.sections:
        s.left_margin = s.right_margin = Cm(2.0)

    def runs(par, text):
        for i, part in enumerate(re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text)):
            if part.startswith("**") and part.endswith("**"):
                par.add_run(part[2:-2]).bold = True
            elif part.startswith("`") and part.endswith("`"):
                r = par.add_run(part[1:-1])
                r.font.name = "Consolas"
                r.font.color.rgb = RGBColor(0x0E, 0x5E, 0x6F)
            elif part:
                par.add_run(re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", part.replace("*", "")))

    # Markdown wraps a paragraph over several lines; Word must not turn each line into a paragraph.
    merged = []
    special = re.compile(r"^(#{1,4}\s|\||```|<!--|!\[|>|\s*[-*]\s+|\s*\d+\.\s+|---\s*$)")
    in_code = False
    for ln in md_text.splitlines():
        if ln.startswith("```"):
            in_code = not in_code
            merged.append(ln)
            continue
        if in_code:
            merged.append(ln)
            continue
        if (ln.strip() and not special.match(ln) and merged and merged[-1].strip()
                and not re.match(r"^(#{1,4}\s|\||```|<!--|!\[|---\s*$)", merged[-1])):
            merged[-1] = merged[-1].rstrip() + " " + ln.strip()
        else:
            merged.append(ln)
    lines = merged
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("<!--") or not ln.strip() or re.match(r"^---\s*$", ln):
            i += 1
            continue
        if ln.startswith("```"):
            j = i + 1
            block = []
            while j < len(lines) and not lines[j].startswith("```"):
                block.append(lines[j])
                j += 1
            p = d.add_paragraph()
            r = p.add_run("\n".join(block))
            r.font.name, r.font.size = "Consolas", Pt(8.5)
            i = j + 1
            continue
        m = re.match(r"^(#{1,4})\s+(.*)", ln)
        if m:
            d.add_heading(m.group(2).replace("`", ""), level=min(len(m.group(1)), 3) if len(m.group(1)) > 1 else 0)
            i += 1
            continue
        if ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            if rows:
                ncol = max(len(r) for r in rows)
                t = d.add_table(rows=len(rows), cols=ncol)
                t.style = "Light Grid Accent 1"
                for ri, row in enumerate(rows):
                    for ci in range(ncol):
                        cell = t.cell(ri, ci)
                        cell.text = ""
                        runs(cell.paragraphs[0], row[ci] if ci < len(row) else "")
                        for r in cell.paragraphs[0].runs:
                            r.font.size = Pt(8.5)
                            if ri == 0:
                                r.bold = True
            continue
        if re.match(r"^\s*[-*]\s+", ln):
            p = d.add_paragraph(style="List Bullet")
            runs(p, re.sub(r"^\s*[-*]\s+", "", ln))
            i += 1
            continue
        if re.match(r"^\s*\d+\.\s+", ln):
            # The number as written: Word's own numbering runs on through the whole document (10.2 began at 4).
            p = d.add_paragraph()
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Cm(0.9), Cm(-0.6)
            runs(p, ln.strip())
            i += 1
            continue
        if ln.startswith(">"):
            p = d.add_paragraph()
            runs(p, ln.lstrip("> "))
            p.paragraph_format.left_indent = Cm(1)
            i += 1
            continue
        if ln.startswith("!["):
            pic = ROAD_PNG if "delivery" in ln else PNG
            if png and os.path.exists(pic):
                d.add_picture(pic, width=Cm(17))
            else:
                p = d.add_paragraph()
                runs(p, "Diagram: `docs/architecture/%s` (vector, opens in any browser)." % (
                    "herkos_delivery.svg" if "delivery" in ln else "herkos_architecture.svg"))
            i += 1
            continue
        p = d.add_paragraph()
        runs(p, ln)
        i += 1
    d.save(DOCX + ".tmp.docx")
    os.replace(DOCX + ".tmp.docx", DOCX)
    return "written"


# ====================================================================== main


# ====================================================================== versions and the change log

SNAP = ("HERKOS_ARCHITECTURE.md", "herkos_architecture.svg", "herkos_delivery.svg")
_STAMPS = (r"\*Generated .*?\*", r"(?i)generated \d{4}-\d\d-\d\d \d\d:\d\d UTC from git \w+ \([\d-]+\)")


def _norm(t):
    """The substance of a document: the generation stamp (time, commit, version) is not a change."""
    for rx in _STAMPS:
        t = re.sub(rx, "", t or "")
    return t


def versions():
    """[(number, folder)] oldest first."""
    out = []
    for d in glob.glob(os.path.join(VERSIONS, "v*_*")):
        m = re.match(r"v(\d{3,})_", os.path.basename(d))
        if m and os.path.isdir(d):
            out.append((int(m.group(1)), d))
    return sorted(out)


def _committed(new):
    """Baseline of the very first version: the newest committed copy whose substance differs from `new`
    (HEAD alone may already carry today's text). -> ({name: text}, commit) or ({}, "")."""
    rel = os.path.relpath(HERE, ROOT).replace(os.sep, "/")
    for c in _git("log", "-30", "--format=%h", "--", "%s/%s" % (rel, SNAP[0])).split():
        old = {n: _git("show", "%s:%s/%s" % (c, rel, n)).replace("\r\n", "\n") for n in SNAP}
        old = {n: v for n, v in old.items() if v}
        if old and any(_norm(old.get(n)).strip() != _norm(new.get(n)).strip() for n in SNAP):  # _git strips
            return old, c
    return {}, ""


def _facts(md):
    block = md.split(BEGIN, 1)[1].split(END, 1)[0] if BEGIN in md and END in md else ""
    rows = {}
    for ln in block.splitlines():
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", ln)[1:-1]]
        if len(cells) == 3 and cells[0] not in ("Fact", "---"):
            rows[cells[0]] = cells[1]
    return rows


def _sections(md):
    """{heading: [non-empty lines]} of the narrative (the FACTS block is compared as facts)."""
    if BEGIN in md and END in md:
        md = md.split(BEGIN, 1)[0] + md.split(END, 1)[1]
    secs, cur = {}, "(top of the document)"
    for ln in md.splitlines():
        if re.match(r"#{2,3} ", ln):
            cur = ln.lstrip("#").strip()
        elif ln.strip() and ln.strip() != "---":
            secs.setdefault(cur, []).append(ln.strip())
    return secs


def _boxes(svg):
    return re.findall(r"font-size='13' font-weight='bold'[^>]*>([^<]+)<", svg or "")


def _cut(s, n=220):
    s = html.unescape(s)
    return s if len(s) <= n else s[:n - 3] + "..."


def _minus(a, b):
    """Lines of a that b does not have, in a's order."""
    seen = set(b)
    return [x for x in a if x not in seen]


def change_lines(old, new):
    """What changed between two copies ({name: text}), as Markdown lines. Measured, never written by hand."""
    L, cap = [], 12
    fo, fn = _facts(old.get(SNAP[0], "")), _facts(new.get(SNAP[0], ""))
    rows = [(k, fo.get(k, "(none)"), fn.get(k, "(removed)")) for k in list(fn) + [k for k in fo if k not in fn]
            if fo.get(k) != fn.get(k)]
    if rows:
        L += ["**Facts** (measured from the code)", "", "| Fact | Before | After |", "|---|---|---|"]
        L += ["| %s | %s | %s |" % (k, _cut(a, 300), _cut(b, 300)) for k, a, b in rows] + [""]
    so, sn = _sections(old.get(SNAP[0], "")), _sections(new.get(SNAP[0], ""))
    sec = []
    for h in list(sn) + [h for h in so if h not in sn]:
        if h not in so:
            sec.append("- **%s**: new section" % h)
        elif h not in sn:
            sec.append("- **%s**: section removed" % h)
        else:
            add, gone = _minus(sn[h], so[h]), _minus(so[h], sn[h])
            if not (add or gone):
                continue
            sec.append("- **%s**: %d lines added, %d removed" % (h, len(add), len(gone)))
            sec += ["  - added: %s" % _cut(x) for x in add[:cap]]
            sec += ["  - removed: %s" % _cut(x) for x in gone[:cap]]
            more = max(0, len(add) - cap) + max(0, len(gone) - cap)
            if more:
                sec.append("  - and %d more lines (git diff shows all)" % more)
    if sec:
        L += ["**White paper**", ""] + sec + [""]
    dia = []
    for name, label in ((SNAP[1], "architecture"), (SNAP[2], "delivery")):
        bo, bn = _boxes(old.get(name, "")), _boxes(new.get(name, ""))
        to = re.findall(r">([^<>]+)</text>", _norm(old.get(name, "")))
        tn = re.findall(r">([^<>]+)</text>", _norm(new.get(name, "")))
        add, gone = _minus(bn, bo), _minus(bo, bn)
        dt = len(_minus(tn, to)) + len(_minus(to, tn))
        if add or gone or dt:
            dia.append("- **%s diagram**: %s%s%d text lines changed" % (
                label, "".join("new box '%s'; " % _cut(b, 90) for b in add),
                "".join("box removed '%s'; " % _cut(b, 90) for b in gone), dt))
    if dia:
        L += ["**Diagrams**", ""] + dia + [""]
    return L or ["Only layout changed.", ""]


def cut_version(f, new, summary=""):
    """Freeze the current documents as a new version and log what changed. -> 'vNNN_date' or None (no change)."""
    vs = versions()
    if vs:
        base = {n: _read(os.path.join(vs[-1][1], n)) for n in SNAP if os.path.exists(os.path.join(vs[-1][1], n))}
        if all(_norm(base.get(n)) == _norm(new.get(n)) for n in SNAP):
            return None
        intro = ["Compared with %s." % os.path.basename(vs[-1][1])]
    else:
        base, commit = _committed(new)
        dates = _git("log", "--format=%cd", "--date=short", "--", os.path.relpath(MD, ROOT)).split()
        intro = ["First versioned copy, compared with the newest committed one that differs (git `%s`). Before it: %d commits "
                 "changed the white paper since %s; `git log -- docs/architecture/` holds them."
                 % (commit or "n/a", len(dates), dates[-1] if dates else "n/a")]
    n = f.get("version") or (vs[-1][0] + 1 if vs else 1)
    name = "v%03d_%s" % (n, f["generated"][:10])
    d = os.path.join(VERSIONS, name)
    os.makedirs(d, exist_ok=True)
    for fname in SNAP:
        with open(os.path.join(d, fname + ".tmp"), "wb") as fh:
            fh.write(new[fname].encode("utf-8"))
        os.replace(os.path.join(d, fname + ".tmp"), os.path.join(d, fname))
    entry = ["## v%03d - %s (git `%s`)" % (n, f["generated"], f["commit"]), "",
             "Files: [`versions/%s/`](versions/%s/HERKOS_ARCHITECTURE.md)" % (name, name), ""]
    if summary:
        entry += ["**Summary:** " + summary.strip(), ""]
    entry += intro + [""] + (change_lines(base, new) if base else ["No earlier copy to compare with.", ""])
    head = ("# Architecture change log\n\nOne entry per version of `HERKOS_ARCHITECTURE.md` and its diagrams, newest "
            "first. Written by `archgen.py` from the two copies, so it lists only what was measured. Every version "
            "is kept in `versions/`.\n\n")
    old = _read(CHANGELOG) if os.path.exists(CHANGELOG) else head
    body = old[len(head):] if old.startswith(head) else old
    if re.search(r"(?m)^## v%03d " % n, body):       # a repeated run never logs the same version twice
        return name
    with open(CHANGELOG + ".tmp", "wb") as fh:
        fh.write((head + "\n".join(entry) + "\n" + body).encode("utf-8"))
    os.replace(CHANGELOG + ".tmp", CHANGELOG)
    return name


def next_version(new):
    """The number the current documents carry: the last one, or the next when the substance moved."""
    vs = versions()
    if not vs:
        return 1
    last = vs[-1][1]
    same = all(os.path.exists(os.path.join(last, n)) and _norm(_read(os.path.join(last, n))) == _norm(new[n])
               for n in SNAP)
    return vs[-1][0] if same else vs[-1][0] + 1


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    f = measure()
    import archparts as AP
    if "--check" in argv:
        f["parts"] = AP.load()
        stale, _ = update_md(f, check=True)
        print("  architecture facts: %s" % ("STALE - run python docs/architecture/archgen.py" if stale else "current"))
        return 1 if stale else 0
    ask = None if "--no-model" in argv else AP.deepseek()
    f["parts"], got = AP.refresh(ask, commit=f["commit"])
    print("  architecture parts: %d new, %d changed, %d gone; described by %s: %d, own words: %d" % (
        len(got["new"]), len(got["changed"]), len(got["gone"]), getattr(ask, "model", "no model"), got["model"], got["own"]))
    for k in (got["new"] + got["changed"])[:12]:
        print("    %-28s %s" % (k, f["parts"]["parts"][k]["text"][:110]))
    for x in got["refused"][:5]:
        print("    [i] a sentence of the model was refused - %s" % x)
    import archflow
    for k in archflow.renew(f["parts"]["parts"], ask, AP.sound):
        print("    [i] business process renewed: %s" % k)
    svg, road = render_svg(f), render_road(f)
    summary = argv[argv.index("--summary") + 1] if "--summary" in argv[:-1] else " ".join(got["lines"])
    # the version number goes INTO the white paper, so measure it first, without writing
    f["version"] = next_version({SNAP[0]: update_md(f, check=True)[1], SNAP[1]: svg, SNAP[2]: road})
    # NO CHURN: the generation stamp alone is not a change. Rewriting three files on every ship
    # would bury the real diffs in noise, so a file is written only when its substance moved.
    def _same(old, new_):
        norm = lambda t: re.sub(r"(?i)generated \d{4}-\d\d-\d\d \d\d:\d\d UTC from git \w+ \([\d-]+\)", "", t)
        return norm(old) == norm(new_)
    svg_changed = False
    for path, text in ((SVG, svg), (ROAD_SVG, road)):
        if not (os.path.exists(path) and _same(_read(path), text)):
            svg_changed = True
            with open(path + ".tmp", "wb") as fh:
                fh.write(text.encode("utf-8"))
            os.replace(path + ".tmp", path)
    stale, new = update_md(f)
    cut = cut_version(f, {SNAP[0]: new, SNAP[1]: svg, SNAP[2]: road}, summary)
    png, res = False, "unchanged"
    if svg_changed or stale or not os.path.exists(DOCX) or "--force" in argv:
        png = render_png()
        res = write_docx(new, png)
    print("  architecture: svg %s | md facts %s | docx %s%s | %s  (git %s)"
          % ("refreshed" if svg_changed else "unchanged", "refreshed" if stale else "unchanged", res,
             " with the diagram embedded" if png and res == "written" else "",
             "new version %s, logged in CHANGELOG.md" % cut if cut else "version v%03d unchanged" % f["version"],
             f["commit"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
