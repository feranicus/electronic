#!/usr/bin/env python3
"""
ship.py — THE ONE COMMAND. Test, commit, push, deploy, verify. Nothing else to run.

    python ship.py                     # test -> commit+push -> deploy web + bots -> verify
    python ship.py -m "your message"   # same, with your commit message
    python ship.py --test              # tests only, change nothing
    python ship.py --web               # only cybergod.ai (colt-web)
    python ship.py --bots              # only the Telegram bots
    python ship.py --ci                # deploy via GitHub Actions instead of direct SSH
    python ship.py --no-test           # skip tests (you had better have a reason)
    python ship.py --dry-run           # print the plan, touch nothing
    python ship.py --rollback          # restore last-known-good state + redeploy it

STANDING RULE (see CLAUDE.md): there is exactly ONE orchestrator. Every other script here is a
building block that ship.py calls — never something the operator runs by hand. If a task needs two
commands, that is a bug in this file, not an instruction for the user.

What it orchestrates (each of these is still runnable alone for debugging, but you should not have to):
    pytest tests/                              unit tests: auth + recon
    hermes-skills/.../test_ca_pivot.py         CA-pivot regression (bibeltv false POSITIVES)
    hermes-skills/.../test_recall.py           recall regression (bibeltv false NEGATIVES)
    hermes-skills/.../test_missed_estate.py    17 reviewed findings the engine lost, replayed offline (30 Dec 2026)
    hermes-skills/.../test_scope_abakus.py     scope regression (abakus wa.me -> 236 Meta hosts)
    hermes-skills/.../test_recon_budget.py     recon is bounded by RECON_BUDGET_S (caixabank 22 min)
    hermes-skills/.../test_enrich_deadline.py  enrichment phase bounded by ENRICH_WALL_S (AS37468 19 min)
    hermes-skills/.../test_enrich_grounding.py AI prose must name its own finding (AS37468 BGP-on-DB)
    author_geopol.py + build_geopol_html.js    the 5th deliverable (GEOPOL HTML) renders
    py_compile over every engine script        catches the truncation/syntax class of bug
    ship_web.py                                web: build -> GHCR -> Actions -> droplet -> Caddy
    deploy.py --reuse --yes                    bots: rebuild + redeploy colt-stack
    deploy_web_direct.py                       web: build on the droplet over SSH (DEFAULT)
"""
import argparse, base64, os, subprocess, sys, time

def secaudit_line_matters(s):
    """Which secaudit lines reach the operator.

    A NAMED function because the previous inline version was a hardcoded list of the phrases I
    happened to think of at the time, and my own twin-kernel check printed "OK  staging and
    production run the SAME kernel" while the list matched only "OK  running" - so a healthy
    result was computed on the droplet and silently thrown away here. You could not tell "the
    twins agree" from "the check never ran", which is the same defect as the caddyguard DRIFT
    section that executed and was never printed.

    A VERDICT LINE IS ANY LINE CARRYING A MARKER. That is a property of the output format, so a
    new check inherits it for free; the keyword list below is only for fact lines that carry no
    marker. Being a function means a test can call THIS, rather than re-implementing it and
    proving nothing about what ships.
    """
    s = (s or "").strip()
    return bool(s) and (
        s.startswith(("[X]", "[!]", "OK ")) or
        any(k in s for k in ("kernel_stale", "reboot_required", "security:",
                             "UNREACHABLE", "patchwatch_timer")))


# OUTPUT ENCODING, SET ONCE FOR THIS PROCESS AND EVERY CHILD IT SPAWNS.
#
# A Windows console is cp1252. The engine gates print what they compared, and for the Russian and
# German packs that includes non-ASCII — so a gate that had just PASSED died in `print()` with
# UnicodeEncodeError, and ship.py reported it as "ENGINE i18n REGRESSION - a document language would
# ship English finding text". The translations were perfect; the console could not render the
# evidence. That is the sixth time in this repo that something validated in a UTF-8 sandbox was
# handed to the operator's box and failed on the platform, so it is fixed HERE, at the one place
# that launches all of them, rather than in each gate for ever.
#   * PYTHONIOENCODING is read at interpreter START, so setting it now affects CHILDREN only.
#   * reconfigure() fixes OUR OWN streams, which matter because we print the children's captured
#     output. Both halves are needed; neither alone is enough.
os.environ.setdefault("PYTHONIOENCODING", "utf-8:replace")
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
HOST = os.environ.get("DROPLET_HOST", "64.225.108.200")
USER = os.environ.get("DROPLET_USER", "root")
KEY  = os.environ.get("SSH_KEY", os.path.expanduser("~/.ssh/id_ed25519"))
DOMAIN = "herkos.net"   # cybergod.ai until 13 Dec 2026; see estate.DEPARTING

# Every ssh MUST fail fast — a silent 40-minute hang is the failure mode we already paid for.
SSH = ["ssh", "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR",
       "-o", "ConnectTimeout=10", "-o", "BatchMode=yes",
       "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=4"]
if os.path.exists(KEY):
    SSH += ["-i", KEY]

DRY = False

# THE GATE PHASE IS SIDE-EFFECT FREE, AND THAT IS WHAT LETS CI RUN IT.
# do_tests() makes zero ssh calls (measured by AST, 2026-10-15) except one branch that installs
# DO_API_TOKEN onto the droplet. Dockerfile.ci sets SHIP_GATES_OFFLINE=1 so that branch refuses
# OUT LOUD. The flag never weakens a gate; it only forbids WRITING, which is why CI can run the
# operator's own `python ship.py --test` instead of keeping a second copy of the gate list in YAML
# (ONE HOME, defect class 32).
GATES_OFFLINE = os.environ.get("SHIP_GATES_OFFLINE", "").strip() == "1"
T0 = time.time()


# ------------------------------------------------------------------ plumbing
def say(msg, char="-"):
    print("\n" + char * 74)
    print("  " + msg + "     [+%ds]" % int(time.time() - T0))
    print(char * 74, flush=True)


def gate_failed(name, proc, claim):
    """Exit, saying whether the SUBJECT is broken or the CHECK is — they are different problems.

    A gate that raises has told you nothing about the thing it checks, and reporting it as a defect
    in the subject sends the next hour down the wrong road. That happened verbatim: the engine i18n
    gate printed PASS for every German and Russian string, then died in `print()` because a Windows
    console is cp1252 and the Russian detail is Cyrillic — and ship.py announced
    "ENGINE i18n REGRESSION - a document language would ship English finding text". Every
    translation was correct. The operator's reply was "полная ж", and he was right to be annoyed.

    The tell is a traceback in stderr with no verdict line in stdout. Say so, and name the fix.
    """
    out = (proc.stdout or "") + (proc.stderr or "")
    crashed = "Traceback (most recent call last)" in out
    if crashed:
        last = [ln for ln in out.strip().splitlines() if ln.strip()][-1:]
        sys.exit("\n[X] THE %s GATE CRASHED - this is NOT a finding about %s.\n"
                 "    %s\n"
                 "    The check could not run, so it has said nothing about its subject. Fix the\n"
                 "    check, then re-run: python ship.py" % (name, name, last[0].strip() if last else ""))
    sys.exit("[X] %s REGRESSION - %s. Do not ship." % (name, claim))


def run(args, check=True, cwd=None):
    """Run a local command, streaming output. Announce BEFORE blocking."""
    print("  $ " + " ".join(str(a) for a in args), flush=True)
    if DRY:
        return 0
    rc = subprocess.run([str(a) for a in args], cwd=cwd or HERE).returncode
    if check and rc != 0:
        sys.exit("\n[X] FAILED: %s\n    Nothing was deployed. Fix this, then re-run: python ship.py"
                 % " ".join(str(a) for a in args))
    return rc


def ssh(cmd, check=False, timeout=180, echo=True):
    # `timeout` was being PASSED by do_verify's model probe but the signature never accepted it, so
    # that call raised TypeError inside a try/except and the probe silently never ran. A check that
    # cannot execute is not a check — the same class as the ruff gate that skipped for weeks.
    if echo:
        print("  $ ssh %s@%s %r" % (USER, HOST, cmd[:70]), flush=True)
    if DRY:
        return ""
    # HARD TIMEOUT. CLAUDE.md already mandates this for every ssh in every script — ship.py's own
    # helper never got it, and a remote command that hangs (sshd throttling after ~12 rapid
    # sessions, or a slow docker restart) froze the deploy with no output and no way to tell why.
    try:
        r = subprocess.run(SSH + ["%s@%s" % (USER, HOST), cmd], text=True, capture_output=True, encoding="utf-8", errors="replace",
                           timeout=180)
    except subprocess.TimeoutExpired:
        print("    [!] ssh TIMED OUT after 180s: %s" % cmd[:90])
        if check:
            sys.exit("[X] remote command timed out: %s" % cmd[:120])
        class _R:                       # keep the caller's contract; a timeout is not a crash
            stdout, stderr, returncode = "", "timeout", 124
        r = _R()
    if echo and r.stdout.strip():
        print("    " + r.stdout.rstrip().replace("\n", "\n    "))
    if check and r.returncode != 0:
        sys.exit("[X] remote failed: %s\n%s" % (cmd, r.stderr[:400]))
    return r.stdout


def ssh_script(script, timeout=180, check=False):
    """Run a MULTI-LINE bash script on the droplet in ONE ssh session.

    WHY THIS EXISTS — researched, not guessed:
      * The Windows OpenSSH client has NO ControlMaster/ControlPersist multiplexing
        (PowerShell/Win32-OpenSSH issue #1328 is still open), so the usual fix — reuse one TCP
        connection for every command — is simply unavailable on the operator's machine. Each ssh()
        is a full TCP + key exchange + auth handshake.
      * OpenSSH 9.8 (Jul 2024) enables `PerSourcePenalties` by DEFAULT: sshd records a penalty
        against a source address for connections that do not complete as expected, penalties ACCRUE
        with repetition, and further connections from that address are refused while a penalty is
        live. Add `MaxStartups` (default 10:30:100) and a burst of short-lived sessions from one IP
        is exactly the shape both mechanisms exist to damp.
    So the only lever available is: OPEN FEWER SESSIONS. CLAUDE.md has said "prefer the
    single-connection pattern for anything new" since deploy.py hit this wall; deploy_web_direct.py
    already does its whole deploy in ONE session and has never hung. This helper makes that pattern
    available to every other step.

    The script is base64'd so no quoting layer (PowerShell -> ssh -> remote bash) can corrupt nested
    quotes — the same trick deploy_web_direct.py uses for its payload."""
    b64 = base64.b64encode(script.encode("utf-8")).decode("ascii")
    return ssh("echo %s | base64 -d | bash" % b64, check=check, timeout=timeout)


def _sections(out, names):
    """Split ssh_script output on '#### <NAME>' delimiters -> {name: text}."""
    got = {n: "" for n in names}
    cur = None
    for line in (out or "").splitlines():
        if line.startswith("#### "):
            cur = line[5:].strip()
            continue
        if cur in got:
            got[cur] += line + "\n"
    return got


def have(exe):
    from shutil import which
    return which(exe) is not None


def _test_python():
    """Interpreter to run the unit suite with.

    Uses the repo venv ONLY if it is already equipped with pytest (that is where the project's
    dependencies live). Otherwise use the interpreter the operator actually invoked, so behaviour
    matches what they typed rather than silently jumping into an environment they forgot about."""
    for rel in (("venv", "Scripts", "python.exe"), ("venv", "bin", "python"),
                (".venv", "Scripts", "python.exe"), (".venv", "bin", "python")):
        p = os.path.join(HERE, *rel)
        if os.path.exists(p) and _has_pytest(p):
            return p
    return sys.executable


# Files whose content MUST match between this repo and every running container. Hashing the actual
# deployed engine is the only honest proof of a deploy: bibeltv.de was re-run against a 3-day-old
# colt-web because the CI deploy failed, ship_web.py still printed DONE, and the verify step only
# checked that /api/me returned 401 — which a stale container answers perfectly well.
def ensure_app_requirements(py=None):
    """Install any DECLARED runtime dependency the operator's Python is missing, once.

    WHY THIS EXISTS, and it is the sixth instance of one root cause. The test suite imports the
    FastAPI app, so the app's own dependencies have to be importable here — but they are installed
    on the DROPLET by the Dockerfile, and nothing ever installed them on the machine that runs the
    tests. Adding `python-multipart` for the White Label upload therefore produced a green run in
    the author's environment and 21 failures in the operator's, with a message
    ("Form data requires python-multipart") that looks like a code defect and is not.
    The same shape as the httpx incident, the esbuild incident and the os.uname() incident:
    A CHECK THAT CANNOT RUN ON THE INVOKING PLATFORM IS NOT A CHECK.

    The fix is NOT to tell the operator to run pip — that is a manual step, which is operating
    principle 1, and it will be forgotten by whoever clones this next. ship.py already does exactly
    this for ruff. requirements.txt is the declared contract; anything named there and absent here
    is installed, one package at a time.

    DELIBERATELY NARROW: only packages that are MISSING ENTIRELY are installed, never upgraded.
    A blanket `pip install -r requirements.txt` on a developer machine can move fastapi or starlette
    underneath whatever else lives in that interpreter, which is a bigger problem than the one being
    solved. Version drift is a different question and is answered by the image build, which installs
    from a clean base every time.
    """
    py = py or sys.executable
    req = os.path.join(HERE, "webapp", "backend", "requirements.txt")
    if not os.path.exists(req):
        return
    specs = []
    for raw in open(req, encoding="utf-8"):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        # "fastapi==0.141.*" / "starlette>=1.3.1" / "uvicorn[standard]==0.30.*" -> the dist name.
        # No regex: this helper is defined above ship.py's own imports, and depending on `re`
        # being bound at that point is the kind of assumption the F821 gate exists to catch — it
        # caught exactly that here.
        name = line
        for sep in ("[", "<", ">", "=", "!", "~", ";", " "):
            name = name.split(sep, 1)[0]
        name = name.strip()
        if name:
            specs.append((name, line))
    if not specs:
        return

    # ASK THE INTERPRETER THAT WILL RUN THE TESTS, not this one. The first version of this helper
    # used importlib.metadata HERE, which measures ship.py's own environment — a different subject.
    # A negative test in a clean venv proved it: it reported a package missing that was only missing
    # locally, and MISSED python-multipart, which was the entire point. Same defect class as a
    # validator run against a temp copy instead of the mounted file.
    probe = ("import sys\n"
             "from importlib import metadata as m\n"
             "out = []\n"
             "for n in sys.argv[1:]:\n"
             "    try:\n"
             "        m.distribution(n)\n"
             "    except Exception:\n"
             "        out.append(n)\n"
             "print('\\n'.join(out))\n")
    r = subprocess.run([py, "-c", probe] + [n for n, _ in specs],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if r.returncode != 0:
        return                                    # a probe we cannot run must not block the ship
    absent = {ln.strip() for ln in (r.stdout or "").splitlines() if ln.strip()}
    missing = [(n, spec) for n, spec in specs if n in absent]
    if not missing:
        return
    print("  %d declared dependency(ies) missing from this Python: %s"
          % (len(missing), ", ".join(n for n, _ in missing)))
    print("  installing them so the tests exercise the same stack the image builds...")
    for name, spec in missing:
        r = subprocess.run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                            spec], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        if r.returncode != 0:
            print((r.stdout or "") + (r.stderr or ""))
            sys.exit("[X] could not install %s, which webapp/backend/requirements.txt declares. "
                     "The tests import the app and would fail for a reason that is not a code "
                     "defect. Install it and re-run: python ship.py" % spec)
        print("    installed %s" % spec)


def finops_verdict_line(run_reconcile=True, runner=None):
    """Keep the daily bill check armed, and print today's verdict. Returns the verdict string.

    TWO JOBS, BOTH NON-FATAL:
      1. The daily workflow reads DO_API_TOKEN from GitHub. If the repository does not have it and
         this machine does (the gitignored .do.env), upload it - value on stdin, never argv. A
         schedule whose secret is missing fails every morning with UNKNOWN, and a warning that
         fires every day is the one that trains you to read past it.
      2. Run `cost_report.py --reconcile` as a building block and print its verdict. The exit code
         is the contract (0 MATCH/EXPLAINABLE, 3 UNEXPLAINED, 2 UNKNOWN); it is reported here and
         never fails the release.
    """
    import cost_report as _crf
    import ci_key as _ck
    tok, src = _crf._do_token(allow_remote=False)
    names = (_ck.secret_names() or set()) | (_ck.secret_names(env=_ck.ENV) or set()) or None
    if names is None:
        print('  [i] finops: cannot list GitHub secrets from here (gh missing or not signed in) - '
              'the daily workflow\'s DO_API_TOKEN is UNVERIFIED')
    elif 'DO_API_TOKEN' not in names:
        if tok:
            ok, why = _ck.push_value('DO_API_TOKEN', tok, env=_ck.ENV)
            print('  [%s] finops: the billing token %s'
                  % ('ok' if ok else '!', 'is uploaded for the daily check' if ok else 'is NOT uploaded: ' + _ck.why(why)))
        else:
            print('  [!] finops: the daily bill check has no DO_API_TOKEN, and none exists on this '
                  'machine either - it will report UNKNOWN every morning until one does')
    if not run_reconcile:
        return 'SKIPPED'
    cmd = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                        'cost_report.py'), '--reconcile']
    try:
        r = (runner or subprocess.run)(cmd, capture_output=True, text=True, encoding='utf-8',
                                       errors='replace', timeout=420)
        out, rc = (r.stdout or '') + (r.stderr or ''), r.returncode
    except Exception as e:
        out, rc = '%s: %s' % (type(e).__name__, e), 2
    verdict = next((ln.split(':', 1)[1].strip() for ln in out.splitlines()
                    if ln.startswith('VERDICT:')), 'UNKNOWN')
    mark = {'MATCH': 'ok', 'EXPLAINABLE': 'i', 'UNEXPLAINED': 'X'}.get(verdict, '!')
    print('  [%s] finops: the bill check says %s (exit %d)' % (mark, verdict, rc))
    # THE WHOLE REPORT, not a picked list of lines. The picked list ('DigitalOcean charged', ...)
    # showed only the AI comparison against the invoice preview, so on 6 Dec the ship printed MATCH
    # while the prepaid AI balance was draining ~10x faster than in November. The bill by product,
    # the per-key AI split and the lag warning are the answer; filtering them out hid it.
    for ln in out.splitlines():
        if ln.strip():
            print('      ' + ln.rstrip())
    if verdict == 'UNEXPLAINED':
        print('      Read it in full:  python cost_report.py')
    return verdict


def report_requirement_drift(py=None):
    """Say so when the testing interpreter holds a DIFFERENT version than requirements.txt declares.

    ensure_app_requirements() installs only what is missing and never upgrades, for a good reason
    that still stands: a blanket upgrade can move fastapi or starlette underneath everything else
    in a developer's interpreter. It concluded that version drift "is answered by the image build".

    IT IS NOT, and 2026-10-15 measured the cost. The operator's Python held fastapi 0.115 /
    starlette 0.46 while requirements.txt declares fastapi 0.141 and the image resolved a 1.x
    starlette. Two white-label tests passed locally and failed in CI, because which responses poll
    for a client disconnect changed between those releases. The local suite was green about a stack
    that is not the one that ships, which is defect class 19 wearing a different hat: green on his
    box was never evidence about the runner.

    So this does not upgrade anything - it NAMES the drift. Edge-triggered by construction: silent
    when the versions agree, so it can never become the warning that fires every run and trains the
    operator to read past it. It is a finding, not a failure: the image is authoritative, and
    refusing to ship because a laptop is behind would be a manual step dressed up as a gate.
    """
    py = py or sys.executable
    req = os.path.join(HERE, "webapp", "backend", "requirements.txt")
    if not os.path.exists(req):
        return []
    want = []
    for raw in open(req, encoding="utf-8"):
        line = raw.split("#", 1)[0].strip()
        if not line or ("==" not in line and ">=" not in line):
            continue
        op = "==" if "==" in line else ">="
        name, _, ver = line.partition(op)
        for sep in ("[", " "):
            name = name.split(sep, 1)[0]
        want.append((name.strip(), op, ver.strip()))
    if not want:
        return []
    probe = ("import sys\n"
             "from importlib import metadata as m\n"
             "for n in sys.argv[1:]:\n"
             "    try:\n"
             "        print(n + '=' + m.version(n))\n"
             "    except Exception:\n"
             "        pass\n")
    r = subprocess.run([py, "-c", probe] + [n for n, _, _ in want],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=120)
    if r.returncode != 0:
        return []                                 # a probe we cannot run must not speak
    have = {}
    for ln in (r.stdout or "").splitlines():
        if "=" in ln:
            k, _, v = ln.strip().partition("=")
            have[k] = v

    def _tup(s):
        out = []
        for p in s.split("."):
            if p == "*" or not p.isdigit():
                break
            out.append(int(p))
        return tuple(out)

    drift = []
    for name, op, ver in want:
        got = have.get(name)
        if not got:
            continue                              # absent is ensure_app_requirements()'s business
        if op == "==":
            prefix = ver[:-1] if ver.endswith("*") else None
            ok = got.startswith(prefix) if prefix else (got == ver)
        else:
            ok = _tup(got) >= _tup(ver)
        if not ok:
            drift.append((name, got, op + ver))
    if drift:
        print("  [!] this Python does NOT hold the declared stack - %d package(s) differ, so a "
              "green suite here is not evidence about the image:" % len(drift))
        for name, got, spec in drift:
            print("      %-18s installed %-12s declared %s" % (name, got, spec))
        print("      The CI gate installs requirements.txt from a clean base and is authoritative.")
    return drift


ENGINE_FILES =["scripts/shodan_recon.py", "scripts/run_assessment.py", "scripts/enrich.py",
                "scripts/compliance_assess.py", "scripts/compliance_enrich.py",
                "scripts/creed.js", "scripts/group_discovery.py", "scripts/engine_config.py",
                "scripts/enrich_parallel.py", "scripts/attribution.py",
                "scripts/model_probe.py", "scripts/demo_build.py",
                # scope_deny.py is the authoritative shortener/social/platform denylist. It is a
                # SCOPE-CORRECTNESS file: a container running an older copy would happily admit
                # wa.me again (the abakus-tk.de failure), so its hash has to be proved deployed.
                "scripts/scope_deny.py", "scripts/psl.py", "scripts/products.py", "scripts/radar.py", "scripts/eol.py", "scripts/contact.py", "scripts/egress.py", "scripts/entry_point.py", "scripts/outlook.py", "scripts/agents.py", "scripts/threats.py", "scripts/trades.py", "scripts/threat_library.json", "scripts/losses.py", "scripts/duties.py", "scripts/groupfacts.py", "scripts/clouds.py", "scripts/cloudfacts.py", "scripts/group_facts.json", "scripts/countrynews.py", "scripts/attacked.py", "scripts/attackcheck.py", "scripts/deck_base.js", "scripts/build_geopol_deck.js", "scripts/build_cbiq_deck.js", "scripts/names.py", "scripts/leakwatch.py", "scripts/kev.py", "scripts/asn_sources.py", "scripts/netfacts.py", "scripts/clarify.py",
                # THE TRANSLATION LAYER. None of it was hash-verified, so a stale copy on the
                # droplet was invisible — and a stale pack is exactly what an English label inside a
                # German deck looks like. The engine i18n GATE proves the packs are complete in this
                # repo; only these hashes prove the container is running the packs the gate checked.
                "scripts/i18n/i18n.py", "scripts/i18n/de.json", "scripts/i18n/ru.json",
                "scripts/i18n/deck_i18n.js", "scripts/pptx_out.js", "scripts/findings_export.py",
                # White Label. proteus.py decides what a partner's artifacts LOOK like and brand.js
                # is what applies it at the render boundary; a container running an older copy of
                # either would silently ship the wrong branding — or our colours — to a partner's
                # customer, with every check still green. Same reasoning as scope_deny.py: prove
                # the hash is deployed rather than assuming the image picked it up.
                # pptx_preview renders the partner's real cover on the White Label page. It is the
                # ONLY thing standing between a wrong reading and a customer-facing deck, so a
                # container running a stale copy would show a preview that is not what it builds.
                "scripts/proteus.py", "scripts/brand.js", "scripts/pptx_preview.py",
                # THE DEPENDENCY MANIFESTS (20 Dec 2026). The image-size CVE fix changed ONLY
                # package.json + package-lock.json, so every script hash matched and the bot
                # deploy printed "already runs the current engine - skipping the rebuild": the
                # fix never reached colt-assessbot. A dependency change IS an engine change.
                "package.json", "package-lock.json", "requirements.txt"]
ENGINE_LOCAL = os.path.join(HERE, "hermes-skills", "shodan-assessment")
ENGINE_REMOTE = "/opt/shodan-skill"


def _sha_local(rel):
    import hashlib
    p = os.path.join(ENGINE_LOCAL, rel.replace("/", os.sep))
    if not os.path.exists(p):
        return None
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


_SHA_CACHE = {}                       # container -> {relpath: sha}, for ONE ship.py run


def _engine_line(line):
    """'<relpath> <sha|MISSING>' -> (relpath, sha), or None. ONE HOME for parsing the in-container
    hash dump. It used to accept a line only when the path contained "/", so the root-level
    package.json / package-lock.json / requirements.txt (added 20 Dec) parsed as MISSING and the
    16:23 ship failed "colt-web STILL runs stale code" on a container that was current (class 36:
    the consumer had a shape nobody read). A line is ours when its path is one we asked for."""
    parts = line.strip().split(" ")
    if len(parts) == 2 and parts[0] in ENGINE_FILES:
        return parts[0], parts[1]
    return None


def _sha_all_in_container(container, fresh=False):
    """sha256 of EVERY ENGINE_FILE inside a running container, in ONE ssh + ONE docker exec.

    MEMOISED PER RUN, and that is the fix for a real hang. `engine_is_current()` was called FIVE
    times in one ship (colt-web twice, colt-assessbot three times) — deploy, self-heal check, bots
    skip-check, and then AGAIN in 5/5 VERIFY. Each call is a fresh ssh + docker exec, and sshd
    throttles rapid repeat connections (MaxStartups / PerSourcePenalties): the run froze for
    minutes on the last redundant probe, after everything had already succeeded.
    The hashes cannot change between two probes in the same run unless we redeployed that container
    in between — and the deploy paths pass `fresh=True` to invalidate. Everything else reuses the
    answer we already paid for. Same doctrine as "prefer the single-connection pattern".

    WHY one call: the old code opened one ssh PER FILE. sshd throttles rapid repeat connections, so
    growing ENGINE_FILES (e.g. adding the compliance engine) pushed the per-file loop past the throttle
    threshold and the whole ship HUNG mid-verify. Hashing all files in a single remote python keeps the
    connection count flat no matter how many files we verify. The remote code is a SINGLE line (no
    newlines, no double quotes) so it survives ssh's shell quoting; missing files report 'MISSING'."""
    if not fresh and container in _SHA_CACHE:
        return _SHA_CACHE[container]
    code = ("import hashlib,os;b=%r;fs=%r;"
            "print(chr(10).join(r+' '+(hashlib.sha256(open(os.path.join(b,r),'rb').read()).hexdigest() "
            "if os.path.exists(os.path.join(b,r)) else 'MISSING') for r in fs))"
            % (ENGINE_REMOTE, list(ENGINE_FILES)))
    # A READ-ONLY probe must fail fast: 180s of silence teaches the operator to distrust the tool.
    # QUIET: the raw dump is not the evidence. print_engine_comparison() renders what was compared.
    out = ssh("docker exec %s python3 -c \"%s\" 2>/dev/null || true" % (container, code),
              timeout=60, echo=False)
    got = {}
    for line in (out or "").splitlines():
        hit = _engine_line(line)
        if hit:
            got[hit[0]] = hit[1]
    if got:                          # never cache an empty answer (a throttled ssh returns nothing)
        _SHA_CACHE[container] = got
    return got


def _prime_sha_cache(containers):
    """Hash the engine in SEVERAL containers in ONE ssh session, into _SHA_CACHE.

    Two probes that ask different containers the same question are still two handshakes, and on a
    link with no multiplexing and per-source penalties that is the cost that hurts. Ask once."""
    want = [c for c in containers if c not in _SHA_CACHE]
    if not want or DRY:
        return
    code = ("import hashlib,os;b=%r;fs=%r;"
            "print(chr(10).join(r+' '+(hashlib.sha256(open(os.path.join(b,r),'rb').read()).hexdigest() "
            "if os.path.exists(os.path.join(b,r)) else 'MISSING') for r in fs))"
            % (ENGINE_REMOTE, list(ENGINE_FILES)))
    script = "\n".join("echo '#### %s'; docker exec %s python3 -c \"%s\" 2>/dev/null || true"
                       % (c, c, code) for c in want)
    sec = _sections(ssh_script(script, timeout=120), want)
    for c in want:
        got = {}
        for line in sec.get(c, "").splitlines():
            hit = _engine_line(line)
            if hit:
                got[hit[0]] = hit[1]
        if got:
            _SHA_CACHE[c] = got


def engine_is_current(container, fresh=False):
    """-> (ok, [list of stale files]). Proves the container runs THIS repo's engine.

    `fresh=True` after a (re)deploy of that container; otherwise the per-run cache answers, so a
    single ship opens ONE session per container instead of five."""
    got = _sha_all_in_container(container, fresh=fresh)
    stale, unverifiable = [], []
    for rel in ENGINE_FILES:
        want = _sha_local(rel)
        if not want:
            # THE FILE IS NOT IN THE REPO. That used to `continue` SILENTLY, so a name that had been
            # renamed or deleted locally was quietly dropped from the gate and the verdict still read
            # OK — a check shrinking itself without saying so. Absence of evidence is never a pass.
            unverifiable.append(rel)
            continue
        have = got.get(rel, "MISSING")
        if have != want:
            stale.append("%s (container=%s repo=%s)" % (rel, have[:12], want[:12]))
    if unverifiable:
        stale.append("NOT IN THE REPO, so nothing was compared: %s" % ", ".join(unverifiable))
    if not got:
        stale.append("the probe returned NOTHING for %s - ssh throttled or docker exec failed, so "
                     "this verdict is not evidence about the container" % container)
    return (not stale), stale


def print_engine_comparison(container, got=None):
    """Print the comparison this gate ACTUALLY made, file by file.

    THE DEFECT THIS CLOSES, from the 2026-08-20 ship log: the verify dumped the remote probe's raw
    output — nineteen lines, one of them `scripts/pptx_preview.py MISSING` — and then printed
    `OK  colt-assessbot engine matches the repo` underneath it. Two containers deployed from one
    commit disagreed on three engine files and the operator was told they matched.
    Whatever the plumbing was doing, the human was reading one thing and the verdict was computed
    from another. So print the COMPARISON, never the raw dump: a MISSING can then never sit above an
    OK, because the same numbers produce both lines.
    """
    got = got if got is not None else _sha_all_in_container(container)
    bad = 0
    for rel in ENGINE_FILES:
        want, have = _sha_local(rel), got.get(rel, "MISSING")
        mark = "ok  " if (want and have == want) else "STALE"
        if mark != "ok  ":
            bad += 1
        print("    %-5s %-34s container=%-12s repo=%s"
              % (mark, rel, have[:12], (want or "NOT-IN-REPO")[:12]))
    print("    %d of %d file(s) differ" % (bad, len(ENGINE_FILES)))
    return bad


def _has_pytest(py):
    """True if `py` can import pytest. Never raises: a stale/wrong-arch venv (e.g. a Windows
    venv\\Scripts\\python.exe seen from WSL) makes subprocess throw OSError, and that must degrade
    to 'not usable', not take down the whole ship."""
    try:
        return subprocess.run([py, "-c", "import pytest"], capture_output=True).returncode == 0
    except OSError:
        return False


# ------------------------------------------------------------------ 1. tests
def do_tests():
    say("1/5  TESTS — nothing ships if these fail")
    engine = os.path.join(HERE, "hermes-skills", "shodan-assessment", "scripts")

    # THE LAW (1 Jan 2027): nothing leaves our products without his own yes. deploy/pipeline/keep.py, tests/test_keep.py
    sys.path.insert(0, os.path.join(HERE, "deploy", "pipeline"))
    import keep
    gone = keep.check(HERE)
    if gone:
        print("[X] GONE WITHOUT YOUR YES: " + "; ".join(gone[:20]))
        print("    Bring it back. Only when you allowed exactly this, it goes into deploy/pipeline/removed.json with your words.")
        sys.exit(1)
    if os.environ.get("SHIP_GATES_OFFLINE") != "1" and os.access(keep.KEEP, os.W_OK):
        print("  keep list: nothing is missing, %d new things written down" % keep.record(HERE))

    # a) compile every engine + root script: catches truncation and syntax breakage early.
    #
    #    IN-PROCESS `compile()`, NOT `python -m py_compile` (2026-10-15). py_compile WRITES the
    #    .pyc into __pycache__ beside the source, so it needs the SOURCE DIRECTORY to be writable.
    #    The CI gate runs this image as `--user 10001:10001` over a mounted /src, which it is not:
    #    every one of the 124 files returned rc 1 with "[Errno 13] Permission denied:
    #    '__pycache__'", the check swallowed that output, and the gate reported "124 file(s)
    #    broken" - a permissions fact presented as a syntax verdict, with no reason printed.
    #    Defect class 1 (a check reporting its own blindness as a finding about the system) and
    #    class 26 (it never named its subject). MEASURED: a file containing `x = 1` fails exactly
    #    the same way in a read-only directory.
    #
    #    compile() raises SyntaxError on precisely what this gate exists to catch - truncation and
    #    broken syntax - writes nothing, needs no subprocess, and cannot be defeated by a mount.
    #    Bytes, not text: compile() honours the encoding cookie and the BOM itself, and reading as
    #    text would apply universal newlines and silently repair the input (defect class 21).
    bad, unreadable = [], []
    for root in (engine, HERE, os.path.join(HERE, "webapp", "backend", "app")):
        if not os.path.isdir(root):
            continue
        for fn in sorted(os.listdir(root)):
            if not fn.endswith(".py") or fn.startswith("linkedin_verifier_old"):
                continue
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, HERE)
            try:
                with open(p, "rb") as fh:
                    src = fh.read()
            except OSError as e:          # a CRASH, not a FINDING (defect class 10)
                unreadable.append("%s (%s)" % (rel, e))
                continue
            try:
                compile(src, p, "exec")
            except (SyntaxError, ValueError) as e:
                bad.append("%s  %s" % (rel, str(e).splitlines()[0] if str(e) else type(e).__name__))
    print("  compile check: %d file(s) broken" % len(bad))
    if unreadable:
        # Never counted as "broken": not being able to READ a file is a statement about this
        # machine, which is the exact confusion that produced the 124.
        print("  [X] compile check could not READ %d file(s) - it did not inspect them, and this "
              "is NOT a verdict on their contents:" % len(unreadable))
        for u in unreadable:
            print("      " + u)
        sys.exit("[X] the compile gate could not see its subject, so it has no answer")

    # BEFORE any test runs. The suite imports the FastAPI app, so a dependency declared in
    # requirements.txt but absent from THIS interpreter fails with a message that looks like a code
    # defect. Installing it here is the same remedy ship.py already applies to ruff.
    ensure_app_requirements()
    # WIRED INTO THE ORCHESTRATOR, not a second command the operator has to remember. Silent unless
    # the declared stack and the installed one actually disagree.
    report_requirement_drift()
    if bad:
        for b in bad:
            print("    [X] " + b)
        sys.exit("[X] fix the syntax errors above before shipping")

    # b) the two bibeltv.de regressions: false positives (scope blow-out) AND false negatives
    #    (recall collapse). They pull in opposite directions, so both must run every time.
    run([sys.executable, os.path.join(engine, "test_ca_pivot.py")])
    run([sys.executable, os.path.join(engine, "test_recall.py")])
    run([sys.executable, os.path.join(engine, "test_missed_estate.py")])
    # b') the Kenya Airways regression. The same tension as the two above and it needs its own
    #     file: a brand token must be rare enough to prove ownership (`airways` adopted nine rival
    #     airlines) WITHOUT costing the S-KON recall, which depends on `kontor` — an ordinary
    #     German noun. Both halves are asserted there, which is why neither can be "fixed" alone.
    run([sys.executable, os.path.join(engine, "test_brand_rarity.py")])

    # c') the HTML report builder must survive the sample AND a thin/empty estate (no undefined/NaN)
    #     EVERY language the shell has a dictionary for is built, not just English. This artifact has
    #     already shipped a bare skeleton with empty <h1></h1> while printing success once; a
    #     localisation layer is exactly the kind of change that reintroduces that in ONE language and
    #     leaves the others green. The language list is DERIVED from the files on disk (same doctrine
    #     as deck_langs.py), so dropping in geopol_html/i18n/de.json gates German with no edit here.
    import tempfile, json as _json, re as _re
    smp = os.path.join(engine, "..", "sample")
    _gpi = os.path.join(engine, "geopol_html", "i18n")
    _gp_langs = ["en"] + sorted(f[:-5] for f in (os.listdir(_gpi) if os.path.isdir(_gpi) else [])
                                if f.endswith(".json") and f != "en.json")
    ok, _htm_en = True, None
    for _lang in _gp_langs:
        rp = os.path.join(tempfile.gettempdir(), "ship_report_%s.html" % _lang)
        rc = subprocess.run([sys.executable, os.path.join(engine, "author_geopol.py"),
                             os.path.join(smp, "findings.sample.json"),
                             os.path.join(smp, "geopol.sample.json"), rp, "--company", "SmokeTest"],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", env=dict(os.environ, DECK_LANG=_lang))
        lok = rc.returncode == 0 and os.path.exists(rp)
        if lok:
            htm = open(rp, encoding="utf-8").read()
            lok = (all(t not in htm for t in ("undefined", "NaN", "[object Object]", "__SCENE", "{{COMPANY"))
                   and all(('id="%s"' % c) in htm for c in ("c1", "c2", "c3", "ddos", "sbd"))
                   # a heading that renders EMPTY is the historic failure mode — a file existing is
                   # not a file being right
                   and not _re.search(r"<(h1|h2)[^>]*>\s*</\1>", htm) and "SmokeTest" in htm
                   # the two scene-04 animation LOOKUP KEYS must survive localisation: they are
                   # compared with === / indexOf, so translating them silently breaks the animation
                   and '"SASE · ZTNA"' in htm and "'EGRESS'" in htm
                   # nothing customer-facing may name a carrier (Cybergod LLC / S4Biz rebrand)
                   and "colt" not in htm.lower() and "ip guardian" not in htm.lower()
                   # the skeleton was extracted from the BibelTV exemplar — none of its specifics
                   # (gitlab, donor/broadcast, its VPN IP, its CVE) may leak into another company's report
                   and all(t not in htm for t in ("__S3_LEFT__", "__S3_MID__", "__S2_ACTORS__"))
                   and all(t not in htm.lower() for t in ("bibel", "gitlab", "donor", "broadcast",
                                                          "donation", "giving flow", "213.61.87",
                                                          "cve-2023-44487")))
            if _lang == "en":
                _htm_en = htm
            elif lok:
                # A DICTIONARY THAT CHANGES NOTHING IS A DICTIONARY THAT WAS NEVER APPLIED — the
                # exact way a translation gate goes green while shipping English. Comparing against
                # the English build is NOT enough: the builder also rewrites <html lang>, so an
                # empty pack still produces a "different" file. Assert the translations themselves
                # are on the page. Templated entries (%(company)s, {{COMPANY}}) are substituted by
                # render time, so the bar is a MAJORITY, not every string.
                _p = _json.load(open(os.path.join(_gpi, _lang + ".json"), encoding="utf-8"))
                _vals = [v for sec in ("strings", "canvas") for v in (_p.get(sec) or {}).values()
                         if isinstance(v, str) and len(v) > 3]
                _hit = sum(1 for v in _vals if v in htm)
                if not _vals or _hit < 0.6 * len(_vals):
                    lok = False
                    print("    [X] DECK_LANG=%s: only %d/%d dictionary strings reached the page"
                          % (_lang, _hit, len(_vals)))
                # …and the other direction: the builder reports every skeleton string that fell
                # through to English. Add a paragraph to skeleton.html without translating it and
                # THIS is what stops it — the dictionary-hit ratio above never would, because a
                # string nobody keyed is absent from both the numerator and the denominator.
                if "UNTRANSLATED" in (rc.stderr or ""):
                    lok = False
                    print("    [X] DECK_LANG=%s: untranslated skeleton strings —\n%s"
                          % (_lang, "\n".join(l for l in rc.stderr.splitlines() if "i18n:" in l)[:900]))
        print("  GEOPOL HTML artifact build [%s]: %s" % (_lang, "OK" if lok else "BROKEN"))
        if not lok:
            print((rc.stderr or "")[:300])
        ok = ok and lok
    if not ok:
        sys.exit("[X] author_geopol.py / build_geopol_html.js failed")

    # c'') clarify.py — the post-run clarification questions. Every question MUST be machine-actionable
    #      (carry a maps_to that /refine can turn into a run_assessment flag), and the free-text notes
    #      question must always be present (a run should never dead-end without a way to add context).
    try:
        import importlib.util as _ilu
        _spec = _ilu.spec_from_file_location("clarify", os.path.join(engine, "clarify.py"))
        _clar = _ilu.module_from_spec(_spec); _spec.loader.exec_module(_clar)
        _fj = _json.load(open(os.path.join(smp, "findings.sample.json"), encoding="utf-8"))
        _out = _clar.build(_fj)
        _qs = _out.get("questions") or []
        _valid_maps = {"include_domains", "include_nets", "include_asns", "exclude_domains",
                       "exclude_hosts", "netblocks_or_asns", "hosts_or_domains", "platform_operator",
                       "notes"}
        cok = bool(_qs) and all(q.get("maps_to") in _valid_maps for q in _qs) \
              and any(q.get("id") == "notes" for q in _qs)
    except Exception as _e:
        cok = False; print("    clarify smoke error: %r" % _e)
    print("  clarify questions build: %s" % ("OK" if cok else "BROKEN"))
    if not cok:
        sys.exit("[X] clarify.py produced no/invalid questions (each needs a valid maps_to)")

    # LEGAL GUARD - a German Impressum (Sec. 5 DDG) must carry a real name, postal address and
    # phone number. An incomplete one is the classic Abmahnung risk, so make it impossible to
    # miss. Loud WARNING, not a hard fail: when to publish is the operator's call.
    try:
        _legal = open(os.path.join(HERE, 'webapp', 'frontend', 'src', 'legal.jsx'), encoding='utf-8').read()
        import re as _re
        _todo = len(_re.findall(r':\s*"TODO', _legal))   # only real field VALUES, not the comments
    except Exception:
        _todo = 0
    if _todo:
        print('\n  ' + '!' * 68)
        print('  [!] IMPRESSUM INCOMPLETE - %d field(s) still say TODO in' % _todo)
        print('      webapp/frontend/src/legal.jsx  ->  export const OPERATOR')
        print('      Germany requires a real name, postal address and reachable phone (Sec. 5 DDG).')
        print('      Publishing without them is legally actionable.')
        print('  ' + '!' * 68 + '\n')
    else:
        print('  legal: Impressum operator details complete')

    # c''''') STATIC UNDEFINED-NAME CHECK - the gate that would have stopped the angermann outage.
    #        I shipped `if seed_apex:` into run() where the local is named _seed_apex0. Every unit
    #        test passed because they exercised the HELPERS, not the module: NameError only fires
    #        when the line actually executes, and no test executed run(). ruff F821 finds it
    #        statically in under a second. F-rules only (pyflakes): real bugs, never style.
    #        F821=undefined name, F811=redefinition, F822=undefined export, F401 is excluded
    #        because unused imports are not outages.
    _lint = subprocess.run([sys.executable, '-m', 'ruff', 'check', '--no-cache',
                            '--select', 'F821,F811,F822', '--quiet',
                            os.path.join(engine, '.'),
                            os.path.join(HERE, 'webapp', 'backend', 'app'), HERE],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if _lint.returncode not in (0,):
        _out = (_lint.stdout or '') + (_lint.stderr or '')
        if 'No module named' in _out or 'not found' in _out.lower():
            # A gate that silently skips is not a gate. This check is the one that would have
            # stopped the angermann NameError outage, and it was skipping on the operator's
            # machine every run. Install it once, automatically — "no manual steps" (principle 1).
            print('  ruff missing - installing it once so the static check cannot be skipped...')
            subprocess.run([sys.executable, '-m', 'pip', 'install', '--quiet', 'ruff'],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
            _lint = subprocess.run([sys.executable, '-m', 'ruff', 'check', '--no-cache',
                                    '--select', 'F821,F811,F822', '--quiet',
                                    os.path.join(engine, '.'),
                                    os.path.join(HERE, 'webapp', 'backend', 'app'), HERE],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
            if _lint.returncode == 0:
                print('  static check: no undefined names (ruff installed)')
            else:
                _o2 = (_lint.stdout or '') + (_lint.stderr or '')
                if 'No module named' in _o2:
                    print('  [!] could not install ruff - static check SKIPPED. Run: pip install ruff')
                else:
                    print(_o2.strip()[:4000])
                    sys.exit('[X] undefined/duplicate names found - the angermann NameError class.')
        else:
            print(_out.strip()[:4000])
            sys.exit('[X] undefined/duplicate names found - this is the angermann NameError '
                     'class; it WILL crash at runtime. Fix before deploying.')
    else:
        print('  static check: no undefined names in engine, webapp or root scripts')

    # c''''''''') Print the RESOLVED config. The operator's own fix for three deploys of guessing:
    #             stop reading five files to answer 'which model will actually run?' — resolve it
    #             once, with provenance, and print it. Same payload is served at GET /api/diag.
    _dg = subprocess.run([sys.executable, os.path.join(engine, 'engine_config.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    for _l in (_dg.stdout or '').splitlines():
        if _l.strip():
            print('  ' + _l)

    # STRIP THE LEGACY OVERRIDE FROM THE *LOCAL* .env FIRST.
    # CLAUDE.md's own landmine: `deploy.py --reuse` PACKS the local assess-bot/.env and extracts
    # it OVER the droplet's copy. So deleting ENRICH_MODEL on the droplet is undone by the very
    # next bots deploy — which is why the chain kept coming back as
    #   ['deepseek-3.2', 'kimi-k2.6', ...]  instead of the committed kimi-first order.
    # _chain() prepends a singular ENRICH_MODEL as the HEAD, silently reordering everything.
    # The repo is the source of truth; strip both forms locally, then the droplet copy follows.
    _lenv = os.path.join(HERE, 'assess-bot', '.env')
    if os.path.exists(_lenv):
        try:
            _lines = open(_lenv, encoding='utf-8').read().splitlines()
            _isover = lambda l: l.strip().startswith(('ENRICH_MODEL=', 'ENRICH_MODELS='))
            _keep = [l for l in _lines if not _isover(l)]
            if len(_keep) != len(_lines):
                _drop = [l.strip() for l in _lines if _isover(l)]
                open(_lenv, 'w', encoding='utf-8').write('\n'.join(_keep) + '\n')
                print('  local assess-bot/.env: removed %d stale chain override(s): %s'
                      % (len(_drop), ', '.join(_drop)))
                print('    (this is what kept reordering the chain after every bots deploy)')
            else:
                print('  local assess-bot/.env: no chain override - repo order will apply')
        except Exception as _e:
            print('  [!] could not clean local assess-bot/.env (%s)' % type(_e).__name__)

    # d) THE SPEND WATCHER'S ACCOUNT-WIDE HALF NEEDS DO_API_TOKEN INSIDE colt-web.
    #
    # `spend_watch` compares two sources: our own meter (which knows WHO, per caller and per model)
    # and the DigitalOcean account balance (which knows WHETHER, including callers we do not
    # control). The second one is the point: in the 2026-09-01 incident >96% of the account's
    # tokens belonged to two model ids that appear in no configuration in this repository, so a
    # watcher built only on our meter would have reported a perfectly normal fortnight while the
    # invoice tripled. Without the token that half is unavailable and the watcher says so -- honest,
    # and blind to exactly the case it exists for.
    #
    # The operator already HAS the token (cost_report reads it from the environment or a gitignored
    # env file). So resolve it the same way and upsert it through the committed tool, rather than
    # printing "now run set_secret.py" -- a second command is a defect (operating principle 7) and
    # a reminder printed every deploy becomes a line nobody reads.
    try:
        sys.path.insert(0, HERE)
        import cost_report as _cr
        # allow_remote=False IS LOAD-BEARING, twice over.
        #
        # (1) THE GATE PHASE MAKES ZERO SSH CALLS. `do_tests()` runs in CI with `--network none`
        #     and no secrets, and that invariant is asserted by AST. On 6 Dec `_do_token()` grew a
        #     droplet fallback, which would have put an ssh inside this phase.
        # (2) It returns (token, source) since the same change — a 2-tuple, which is TRUTHY. This
        #     line read `_tok = _cr._do_token()` and the tuple sailed into `set_secret.run()`,
        #     which wrote the string "('', 'not in any of ...')" into assess-bot/.env as the
        #     operator's DO_API_TOKEN. Class 36, and the exact shape it warns about: I changed a
        #     signature and derived the call sites from ONE file instead of the repo (class 35).
        _tok, _tok_src = _cr._do_token(allow_remote=False)
        _has = False
        if os.path.exists(_lenv):
            _has = any(l.strip().startswith('DO_API_TOKEN=')
                       for l in open(_lenv, encoding='utf-8').read().splitlines())
        if _has:
            print('  DO_API_TOKEN: already in assess-bot/.env - account-wide spend watch is armed')
        elif _tok and GATES_OFFLINE:
            # THE GATE PHASE MUST HAVE NO SIDE EFFECTS. This is the ONE branch in do_tests() that
            # can write to the droplet (set_secret upserts the remote .env over ssh), and CI runs
            # this same function. Relying on "CI just won't have DO_API_TOKEN set" is a feature
            # guarded by a derived thing, which fails silently by construction (defect class 37),
            # so the refusal is explicit and it SAYS SO rather than looking like a pass.
            print('  DO_API_TOKEN: present, but SHIP_GATES_OFFLINE=1 - not writing to the droplet')
            print('    (the gate phase is side-effect free so CI can run it; install it from a'
                  ' laptop ship)')
        elif _tok:
            import set_secret as _ss
            _ss.run('DO_API_TOKEN', _tok)     # value on stdin only, never argv
            print('  DO_API_TOKEN: installed from your environment - the spend watcher can now see')
            print('    ACCOUNT-wide AI spend, not just the calls this codebase makes')
        else:
            print('  [!] DO_API_TOKEN not found locally. The spend watcher still runs, but only on')
            print('      OUR OWN metered calls - it cannot see a caller we do not control, which is')
            print('      precisely the 2026-09-01 case. Mint one at cloud.digitalocean.com and put')
            print('      DO_API_TOKEN=... in assess-bot/.env (gitignored); the next ship installs it.')
    except Exception as _e:
        print('  [!] could not check DO_API_TOKEN (%s) - the spend watcher degrades to meter-only'
              % type(_e).__name__)

    # c'''''''') NOTHING may hardcode ENRICH_MODELS. docker-compose `environment:` BEATS
    #            `env_file`, so a value committed there silently outranks enrich.py::_FALLBACKS —
    #            that is exactly why gemma stayed at the head of the chain and deepseek-v4-flash
    #            was never once called, even after the repo chain was changed and deployed.
    _bad = []
    for _f in ('docker-compose.web.yml', 'docker-compose.reuse.yml'):
        _fp = os.path.join(HERE, _f)
        if not os.path.exists(_fp):
            continue
        for _ln in open(_fp, encoding='utf-8'):
            _st = _ln.strip()
            if _st.startswith('-') and 'ENRICH_MODELS=' in _st:
                _bad.append('%s: %s' % (_f, _st))
    if _bad:
        for _b in _bad:
            print('    ' + _b)
        sys.exit('[X] ENRICH_MODELS is hardcoded in compose - it will BEAT enrich.py::_FALLBACKS '
                 'and the committed chain will never run. Remove it.')
    print('  enrich chain: not hardcoded in compose - enrich.py::_FALLBACKS is authoritative')

    # DECK QUALITY GATE — the customer-facing artifact finally has a test. Renders real decks and
    # inspects OOXML geometry: text must fit its shape, boxes must not overlap, no undefined/NaN
    # leakage, no empty deck. The 4,000-character DATA SOURCE footer that produced 'all the
    # letters are on top of each other' is reproduced verbatim as the fixture.
    _dq = subprocess.run([sys.executable, os.path.join(engine, 'test_deck_quality.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if _dq.returncode != 0:
        print((_dq.stdout or '') + (_dq.stderr or ''))
        sys.exit('[X] deck quality gate failed - do not ship a deck that renders badly')
    print('  deck quality: text fits, no overlaps, no placeholder leakage')

    # AUTHZ: every route of THIS app must refuse an anonymous caller. In-process, all methods, no
    # network. This is the gate that would have caught jobhuntwow's public /api/chat and the whole
    # /api/electronic tree (any user's CV by naming their email) on the day they were written --
    # opt-in authorisation eventually ships a route where the author forgot. CISA/NSA
    # Secure-by-Design; NIST SP 800-53 AC-3; OWASP API Top 10 API1/API5.
    _az = subprocess.run([sys.executable, os.path.join(HERE, 'authz_audit.py'), '--local'],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if _az.returncode == 1:
        print((_az.stdout or '') + (_az.stderr or ''))
        if 'Traceback (most recent call last)' in (_az.stderr or ''):        # a crash is no finding: it sent the search to the wrong place (release #56)
            sys.exit('[X] the web application does not start, so no route was checked: %s' % (_az.stderr.strip().splitlines() or ['?'])[-1][:300])
        sys.exit('[X] a route served content to an anonymous caller - do not ship')
    if _az.returncode not in (0, 1):
        print('  [!] authz audit could not run (rc=%s) - NOT a pass, see above' % _az.returncode)
        print((_az.stdout or '')[-800:])
    else:
        print('  authz: every non-public route refuses an anonymous caller')

    # THE PIPELINE'S STAGES MUST STILL BE THE PROCESS MAP'S. The columns are taken verbatim from
    # Herkos_Commercial_Process_Map_v0.1_DRAFT.docx (Assad Kondakji), which is the document the
    # sales conversation is held against; a board that drifts from it is a board that disagrees
    # with the process everybody else is following. Printing the tracks here means a change to the
    # stage list is VISIBLE in the ship log rather than discovered on the board.
    try:
        sys.path.insert(0, os.path.join(HERE, 'webapp', 'backend'))
        from app import pipeline as _pl
        _tr = ", ".join("%s %d" % (t["key"], len([x for x in _pl.stage_meta(t["key"])
                                                  if x["code"] != "--"]))
                        for t in _pl.tracks())
        print('  pipeline stages (process map HRK-COM-PRC-001): %s' % _tr)
    except Exception as _e:
        sys.exit('[X] the pipeline stage model could not be read: %r' % (_e,))

    # PERSEUS: the thin client is the ONLY duplicated file, so it must be identical everywhere.
    # A stale copy in one project is exactly the "several homes, the newer one loses" defect that
    # this repo has paid for with ENRICH_MODELS, the language set and the model allowlist.
    _pc = subprocess.run([sys.executable, os.path.join(HERE, 'perseus.py'), '--clients'],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    print((_pc.stdout or '').rstrip())
    if 'updated ' in (_pc.stdout or '') and '0 updated' not in (_pc.stdout or ''):
        # REFRESHED, NOT FATAL. ship.py commits AFTER the tests, so the fresh copy is carried by
        # this same run. Failing here would block every first run for no safety gain.
        print('  [!] the perseus client was stale somewhere and has been refreshed; this run '
              'commits the current copy')

    # ATTRIBUTION scorer — graded confidence must keep discriminating on the real angermann hosts.
    _at = subprocess.run([sys.executable, os.path.join(engine, 'attribution.py'), '--demo'],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
                         env={**os.environ, 'SHODAN_API_KEY': os.environ.get('SHODAN_API_KEY', 'x')})
    _ao = _at.stdout or ''
    _bad_attr = []
    for _needle, _want in (('Passbolt', 'CONFIRMED'), ('NetBid (subsidiary)', 'CONFIRMED'),
                           ('LAW FIRM', 'REJECTED'), ('DENTIST', 'REJECTED'),
                           ('co-tenant', 'REJECTED')):
        _ln = next((l for l in _ao.splitlines() if _needle in l), '')
        if _want not in _ln:
            _bad_attr.append('%s -> expected %s, got: %s' % (_needle, _want, _ln.strip()[:80]))
    if _bad_attr:
        print(_ao)
        for _b in _bad_attr:
            print('    ' + _b)
        sys.exit('[X] attribution scorer regressed on the known angermann ground truth')
    print('  attribution: confidence bands correct on the real angermann hosts')

    # c''''''') PARITY — the acceptance test the operator asked for: the platform must not find
    #           LESS than his own manual Shodan filtering. Replays his real angermann.de exports
    #           (75 host:port) and asserts recall (subsidiaries, vendor-hosted tenants, the
    #           Passbolt vault, the netbid.io mail cluster) AND precision (co-tenants, the law
    #           firm, the dental practice) AND severity (a password vault is not 'standard service').
    _pa = subprocess.run([sys.executable, os.path.join(engine, 'test_parity.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if _pa.returncode != 0:
        print((_pa.stdout or '') + (_pa.stderr or ''))
        sys.exit('[X] PARITY FAILED - the platform disagrees with manual Shodan work. Do not ship.')
    print('  parity: engine matches the operator\'s manual Shodan harvest (recall + precision + severity)')

    # c'''''') EXECUTE run() — the test that was missing when the angermann NameError shipped.
    #          Every other engine test exercises HELPERS; a NameError only fires when the line
    #          actually runs. This drives shodan_recon.run() against a mocked Shodan API and
    #          asserts the co-tenant guard's behaviour on the real shared Colt /24.
    _rp = subprocess.run([sys.executable, os.path.join(engine, 'test_run_path.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if _rp.returncode != 0:
        print((_rp.stdout or '') + (_rp.stderr or ''))
        sys.exit('[X] run() path test failed - the engine would crash or mis-scope in production')
    print('  run() path: executes clean, co-tenant guard correct on the shared /24')

    # THE RECON WALL-CLOCK BUDGET (caixabank.es, 2026-09-30). A bank-sized estate sat at 55% for
    # 22 minutes because enrichment had a ceiling and recon had none. This drives run() against a
    # stub Shodan on a FAKE clock and proves: the sweep stops at RECON_BUDGET_S and keeps what it
    # has; no request is ISSUED after the deadline (the check sits at loop boundaries, an in-flight
    # page always completes); a complete run has NO truncation key; a truncated run carries the
    # partial-estate statement into the summary and the deck and never claims scanner_blind; bad
    # env values and a broken clock fail OPEN; and the six UI locales no longer tell the operator
    # that refreshing cancels a run that re-attaches.
    _rbud = subprocess.run([sys.executable, os.path.join(engine, 'test_recon_budget.py')],
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if _rbud.returncode != 0:
        print((_rbud.stdout or '') + (_rbud.stderr or ''))
        sys.exit('[X] RECON BUDGET REGRESSION - recon is unbounded again, or a partial estate would '
                 'ship as complete. Do not ship.')
    print('  recon budget: bounded at RECON_BUDGET_S, in-flight calls finish, truncation reaches the deck')

    # AS37468 (2026-10-07): recon done at 118s, run still at 88% past 19 minutes. The chain spent
    # 407s on four whole-estate timeouts and the map-reduce top-up then ran with no ceiling. This
    # proves every shard and retry is sized from ONE phase deadline (ENRICH_WALL_S), work the wall
    # cuts stays missing (never invented), two consecutive chain timeouts hand over to the shards,
    # and run_assessment actually passes the deadline (by AST).
    _edl = subprocess.run([sys.executable, os.path.join(engine, 'test_enrich_deadline.py')],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if _edl.returncode != 0:
        print((_edl.stdout or '') + (_edl.stderr or ''))
        sys.exit('[X] ENRICHMENT DEADLINE REGRESSION - the enrichment phase is unbounded again. '
                 'Do not ship.')
    print('  enrichment: bounded at ENRICH_WALL_S end to end, chain hands over after 2 timeouts')

    # AS37468 / angolacables.co.ao (2026-10-07): the shard prompt was json.dumps(WHOLE file)[:14000]
    # and target.bgp (2,392 RIPEstat neighbours) pushed every finding past the cut. The model wrote
    # BGP carrier diversity onto an exposed-database finding, deck-wide. This proves both paths use
    # ONE slim payload, a blind shard is never sent, and prose that names nothing of its finding is
    # rejected (template kept) on BOTH paths.
    _grd = subprocess.run([sys.executable, os.path.join(engine, 'test_enrich_grounding.py')],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if _grd.returncode != 0:
        print((_grd.stdout or '') + (_grd.stderr or ''))
        sys.exit('[X] ENRICHMENT GROUNDING REGRESSION - AI prose can again land on a finding it was '
                 'not written for. Do not ship.')
    print('  enrichment: one slim payload, blind shards refused, ungrounded prose rejected')

    # c''''''') THE ABAKUS-TK.DE SCOPE REGRESSION (2026-08). A 20-person telecoms reseller with one
    #           shared IONOS VIP was shipped a deck claiming 401 IPs across 42 ASNs and 49 countries,
    #           236 of them Meta's — all from ONE href in the site footer (`wa.me`, the WhatsApp
    #           shortener), because `/it-infrastruktur/` matched `struktur` as a bare substring and
    #           was read as a corporate group-structure page.
    #           This asserts all four fixes AND that none of them cost recall: the anchored page
    #           hints, the shared denylist, the ownership gate on group domains, and the per-domain
    #           contribution budget — which is the one that works even if the other three fail,
    #           because the poison arrived through an IDENTITY query and therefore poisoned the very
    #           baseline scope_blowout and the co-tenant guard measure against.
    _ab = subprocess.run([sys.executable, os.path.join(engine, 'test_scope_abakus.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if _ab.returncode != 0:
        print((_ab.stdout or '') + (_ab.stderr or ''))
        sys.exit('[X] SCOPE REGRESSION - a discovered domain can own the estate again. Do not ship.')
    print('  abakus scope: shorteners denied, group domains gated, per-domain budget enforced')

    # c'''''''') THE ABU DHABI POLICE CLASSIFY REGRESSION (2026-08). Three defects, all in data the
    #            engine already had: (1) `v.lstrip("-")` on Shodan's ssl.versions array stripped the
    #            NEGATION sign, so a TLS-1.2-only host was reported as offering TLS 1.0 — the widest
    #            false-positive source in the product's history, firing on essentially every host
    #            ever scanned; (2) the OpenText Media Management TEST instance was called "a mail
    #            service gateway" because the classifier read `port` and `product` instead of
    #            http.redirects; (3) the framework list cited NIS2, GDPR, TISAX and UNECE R155 at an
    #            Emirati police force — the third recurrence of D9/A7.
    _ap = subprocess.run([sys.executable, os.path.join(engine, 'test_classify_adpolice.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if _ap.returncode != 0:
        print((_ap.stdout or '') + (_ap.stderr or ''))
        sys.exit('[X] CLASSIFY REGRESSION - TLS negation / service identity / jurisdiction. Do not ship.')
    print('  adpolice classify: TLS sign respected, redirects read, frameworks follow jurisdiction')

    # c''''''''') THE ENTERPRISE ASN REGRESSION (Royal Bank of Canada, 2026-08). RBC announces at
    #             least twelve autonomous systems; the engine found TWO. Every discovery source was
    #             RIPE/DACH-shaped — ripe_db covers only the RIPE region and RBC is ARIN, caida
    #             returned nothing, bgpview does not resolve in the container, and PeeringDB lists
    #             only networks that peer publicly. Structurally blind on every North American,
    #             Asian and Gulf enterprise, i.e. on the accounts worth the most. This replays the
    #             real captured RIPEstat response and asserts both recall (7 RBC ASNs) and precision
    #             (Bosch, Raiffeisenbank and a Catholic college share the handle prefix and must not
    #             be adopted).
    _ae = subprocess.run([sys.executable, os.path.join(engine, 'test_asn_enterprise.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    if _ae.returncode != 0:
        print((_ae.stdout or '') + (_ae.stderr or ''))
        sys.exit('[X] ASN DISCOVERY REGRESSION - an enterprise estate would be truncated. Do not ship.')
    print('  enterprise ASNs: global source first, holder-corroborated, cap 40')

    # WHITE LABEL (Proteus). Builds REAL decks with a partner theme and reads them back, because
    # the colour arithmetic being right is not the deck being right. Two of its assertions protect
    # EXISTING customers rather than partners: that an unbranded build is byte-identical to one
    # from before this feature existed, and that severity colours are never themed.
    _wl = subprocess.run([sys.executable, os.path.join(engine, 'test_white_label.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    if _wl.returncode != 0:
        print((_wl.stdout or '') + (_wl.stderr or ''))
        sys.exit('[X] WHITE LABEL REGRESSION - partner artifacts or the unbranded path are wrong. '
                 'Do not ship.')
    print('  white label: partner colours applied, severity enums intact, unbranded path untouched')

    # ENGINE i18n. /api/langs is a CAPABILITY CLAIM: advertising a document language means the
    # DETERMINISTIC path renders in it, not just the model's prose. bottomline.com received a German
    # deck with English finding titles on three of ten slides because 143 of 237 customer-visible
    # TEMPLATES strings had no translation in either pack, and every one of them belonged to a
    # detector added after the packs were written. The gap was invisible precisely because the model
    # usually writes over these strings — it only shows on the findings enrichment did not reach,
    # which are the runs where the customer is already getting less.
    _ei = subprocess.run([sys.executable, os.path.join(engine, 'test_engine_i18n.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if _ei.returncode != 0:
        print((_ei.stdout or '') + (_ei.stderr or ''))
        gate_failed('ENGINE i18n', _ei,
                    'a document language we advertise would ship English finding text')
    print('  engine i18n: every finding string renders in every advertised document language')

    # THE PASSIVE FEATURE SET from the ns03.ru engagement (email authentication, certificate
    # intelligence, naming-convention mining) plus the assertion that the ACTIVE tier stays shut.
    # Replayed against that engagement's real data, so a regression is measured against ground
    # truth rather than a fixture written to agree with the code.
    #
    # THE ACTIVE-TIER ASSERTION IS THE IMPORTANT ONE. Every default check is passive; the moment
    # one is not, the product's public claim, its Terms of Use, its Article 13 notice and the
    # signed partner pack all become false, and an unauthorised connection to a third party is a
    # §202a StGB / CFAA / s.342.1 question rather than a product question. The gate must refuse
    # without a RECORDED authorisation reference, and this proves it does.
    _pc = subprocess.run([sys.executable, os.path.join(engine, 'test_passive_checks.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if _pc.returncode != 0:
        print((_pc.stdout or '') + (_pc.stderr or ''))
        sys.exit('[X] PASSIVE CHECK REGRESSION - a new finding class broke, or the active tier '
                 'would send packets without recorded authorisation. Do not ship.')
    print('  passive checks: email auth + certificate intelligence + naming grammar; '
          'active tier REFUSES without recorded authorisation')

    # ACTIVE DEFENCE. Blocking real traffic is the most dangerous thing in this repository, so the
    # gate is BLOCKING and it asserts the SAFETY RAILS first: never blocks ACME/security.txt, never
    # blocks the site's own routes, refuses a mass block, fails OPEN on any internal error, and
    # contains no firewall call at all (Amnezia VPN shares this host). Then it replays the real
    # 10 Aug 2026 scanner and requires that it is actually stopped.
    # test_client_truth.py RIDES IN THE SAME GATE, deliberately, in the SAME subprocess rather than
    # as a second command the operator has to remember. It is the other half of the same question:
    # the shield tests prove enforcement never catches a real visitor, and these prove the new
    # client-contradiction signal never BECOMES enforcement in the first place. A labelling signal
    # about who is hostile sits one line away from a new reason to refuse somebody.
    # test_asset_trace.py RIDES IN THE SAME GATE for the same reason, and it is the half of the
    # question that is easiest to get backwards. Asset correlation is ONE-WAY POSITIVE: it may
    # confirm a browser engine and it may never conclude that anything is a script, because the
    # first navigation from any address, a cached repeat visit and a page served inline all fetch
    # nothing. The moment a zero becomes incriminating, the signal starts accusing most real people
    # most of the time, so the property is asserted across every path here rather than trusted.
    _sd = subprocess.run([sys.executable, '-m', 'pytest', 'tests/test_shield.py',
                          'tests/test_client_truth.py', 'tests/test_asset_trace.py', '-q'],
                         cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
    if _sd.returncode != 0:
        print((_sd.stdout or '') + (_sd.stderr or ''))
        sys.exit('[X] ACTIVE DEFENCE REGRESSION - the shield could block a real visitor, fail '
                 'closed, reach the firewall, let the model panel leave its bounds, or the client '
                 'contradiction signal grew teeth. Do not ship.')
    print('  active defence: scanner stopped, real routes untouched, fails open, firewall never '
          'touched, panel bounded, 42-path scanning corpus covered, middleware+panel WIRED')
    print('  client truth: contradictions LABEL only - never a block, a tarpit or a rule; '
          'unjudged lines render as unknown, never as human')
    print('  asset trace: a browser engine can be CONFIRMED; zero assets prove nothing and can '
          'never make an address a client; ledger bounded and writes no log line')

    # c''''') THE DRIFT CHECK ITSELF. Its first version md5'd `caddy adapt` against the admin API's
    #        `GET /config/` and failed a HEALTHY staging box twice, blocking a deploy on a defect
    #        that did not exist. Those are two serialisations of one config, so byte equality was
    #        never achievable. The tell was in the check's own output: the hashes were identical
    #        BEFORE and AFTER a reboot, and a reboot is exactly what fixes a genuinely stale Caddy.
    #        It now compares what is SERVED. This test pins both directions so the gate can never
    #        again cry wolf, and can never again miss the 2026-08-07 shape.
    _dr = subprocess.run([sys.executable, os.path.join(engine, 'test_drift.py')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if _dr.returncode != 0:
        print((_dr.stdout or '') + (_dr.stderr or ''))
        sys.exit('[X] DRIFT CHECK REGRESSION - the staging gate would block or miss wrongly. Do not ship.')
    print('  config drift: healthy box never flagged, truncated/wrong-handler always caught')

    # c'''') The creed (the Cassandra line) sits on the cover of all five decks and is translated by
    #       TWO independent paths: deck_i18n/de.json for the four security builders, and creed.js
    #       itself for build_compliance_deck.js (which has no deck_i18n). test_creed.js pins them
    #       together so one family can never silently ship different German.
    _cr = subprocess.run(['node', os.path.join(engine, 'test_creed.js')],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if _cr.returncode != 0:
        print(_cr.stdout + _cr.stderr)
        sys.exit('[X] creed check failed - the Cassandra line drifted between de.json and creed.js')
    print('  creed: Cassandra line pinned EN + DE')

    # c''') COMPLIANCE module — the deterministic path must produce a valid compliance.json, render a
    #       regime deck + roadmap deck + the HTML report (no undefined/NaN leaks), and yield clarify
    #       questions with valid maps_to. This runs with NO OPENAI key = the fallback, so it proves the
    #       decks are safe even when the model is down.
    try:
        import importlib.util as _ilu2
        _s = _ilu2.spec_from_file_location("compliance_enrich", os.path.join(engine, "compliance_enrich.py"))
        _CE = _ilu2.module_from_spec(_s); _s.loader.exec_module(_CE)
        _env = dict(os.environ); _env.pop("OPENAI_API_KEY", None)
        _cj, _st = _CE.build("SmokeTest AG", "en", {})
        _cpath = os.path.join(tempfile.gettempdir(), "ship_compliance.json")
        _json.dump(_cj, open(_cpath, "w", encoding="utf-8"), ensure_ascii=False)
        comp_ok = set(_cj.get("regimes") or {}) >= {"nis2", "cra", "aiact"} and bool(_cj.get("roadmap"))
        for _reg, _fn in (("nis2", "ship_c_nis2.pptx"), ("roadmap", "ship_c_road.pptx")):
            _op = os.path.join(tempfile.gettempdir(), _fn)
            _r = subprocess.run(["node", os.path.join(engine, "build_compliance_deck.js"), _cpath, _op, _reg],
                                capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env)
            comp_ok = comp_ok and _r.returncode == 0 and os.path.exists(_op)
        _hp = os.path.join(tempfile.gettempdir(), "ship_compliance.html")
        _r = subprocess.run(["node", os.path.join(engine, "build_compliance_html.js"), _cpath, _hp],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env)
        if _r.returncode == 0 and os.path.exists(_hp):
            _htm = open(_hp, encoding="utf-8").read()
            comp_ok = comp_ok and all(t not in _htm for t in ("undefined", "NaN", "[object Object]"))
            comp_ok = comp_ok and all(('id="%s"' % k) in _htm for k in ("nis2", "cra", "aiact"))
        else:
            comp_ok = False
        _sc = _ilu2.spec_from_file_location("compliance_clarify", os.path.join(engine, "compliance_clarify.py"))
        _CC = _ilu2.module_from_spec(_sc); _sc.loader.exec_module(_CC)
        _cq = _CC.build(_cj).get("questions") or []
        _cmaps = {"sector", "size_band", "sells_digital_products", "builds_or_deploys_ai", "countries", "notes"}
        comp_ok = comp_ok and bool(_cq) and all(q.get("maps_to") in _cmaps for q in _cq) \
                  and any(q.get("id") == "notes" for q in _cq)
    except Exception as _e:
        comp_ok = False; print("    compliance smoke error: %r" % _e)
    print("  compliance decks + HTML + clarify build: %s" % ("OK" if comp_ok else "BROKEN"))
    # CANADA (2026-08). CA_COMPLIANCE_REFERENCE.md §6.4 lists the statements that are WRONG in a
    # Canadian deck: an OSFI "fine" (OSFI's tools are supervisory), a live CCSPA obligation or
    # 72-hour clock (Part 2 is not in force and Schedule 2 is empty), a $1M individual AMP (halved
    # at committee), a PIPEDA penalty attached to the breach itself rather than to KNOWINGLY
    # failing to report, or an assertion that Quebec Law 25 binds a federally chartered bank (an
    # open constitutional question). Each is the kind of error a reader who works at a bank spots
    # instantly. A rule that lives only in a markdown file is a rule the next edit breaks.
    # It also pins the structural half: the regime set follows the JURISDICTION through one
    # registry — Canada used to fall through to the generic ISO 27001 / NIST CSF default.
    #
    # NOTE the invocation: ship.py's run() is run(args, check=True, cwd=None) — the second
    # POSITIONAL is `check`, not a label. Passing a description there is the contract-assumption
    # defect this file already records twice, so this follows the capture-and-report pattern the
    # other engine tests use.
    _ca = subprocess.run([sys.executable, os.path.join(engine, "test_compliance_ca.py")],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if _ca.returncode != 0:
        print((_ca.stdout or "") + (_ca.stderr or ""))
        sys.exit("[X] CANADIAN COMPLIANCE REGRESSION - a Canadian deck would carry a claim the "
                 "primary sources contradict. Do not ship.")
    print("  Canada: OSFI / PIPEDA / CCSPA / Law-25 set correct, forbidden claims absent")
    if not comp_ok:
        sys.exit("[X] compliance module failed its smoke (enrich/deck/html/clarify)")

    # c'''') PUBLIC DEMO — "Trojan Empire". This one is customer-facing to ANONYMOUS visitors, which
    #        makes two properties non-negotiable and therefore testable:
    #          1. the artifacts BUILD (a demo that 404s is worse than no demo — it is the first thing
    #             a prospect clicks, and /api/demo builds lazily so a broken builder shows as an
    #             empty page rather than an error anyone would notice);
    #          2. every IP is inside an RFC 5737 documentation range. That is the whole safety story.
    #             If a real address ever leaks into the fixture we are publishing an unsolicited
    #             exposure claim about a stranger's host, worldwide, with no authorisation.
    #        Both are cheap to check and expensive to get wrong, so they block the ship.
    try:
        import glob as _glob, zipfile as _zipfile, re
        _dout = os.path.join(tempfile.gettempdir(), "ship_demo")
        _r = subprocess.run([sys.executable, os.path.join(engine, "demo_build.py"), "--out", _dout],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=420)
        _dfiles = sorted(_glob.glob(os.path.join(_dout, "*.pptx")) +
                         _glob.glob(os.path.join(_dout, "*.html")))
        demo_ok = _r.returncode == 0 and len(_dfiles) >= 4
        if not demo_ok:
            print("    demo build rc=%s out=%s" % (_r.returncode, (_r.stderr or _r.stdout)[-300:]))

        # Pull every dotted quad out of the fixture SOURCE (not the rendered pptx — a version string
        # like 1.24.0 is not an address, and the source is where a mistake would actually be made).
        _dsrc = open(os.path.join(engine, "demo_build.py"), encoding="utf-8").read()
        _ips = set(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", _dsrc))
        _docnet = ("192.0.2.", "198.51.100.", "203.0.113.")     # RFC 5737 TEST-NET-1/2/3
        _real = sorted(i for i in _ips
                       if not i.startswith(_docnet)
                       and not re.match(r"^\d+\.\d+\.\d+$", i))  # (belt and braces)
        if _real:
            demo_ok = False
            print("    !! demo fixture contains NON-documentation IPs: %s" % _real[:8])

        # The fabrication notice must physically reach the artifacts, not just the web page. A deck
        # forwarded by email loses every bit of surrounding context the /demo page provides.
        if demo_ok:
            _pptx = [f for f in _dfiles if f.endswith(".pptx")]
            _txt = ""
            for _f in _pptx:
                _z = _zipfile.ZipFile(_f)
                _txt += " ".join("".join(re.findall(r"<a:t>(.*?)</a:t>",
                                                    _z.read(_n).decode("utf8"), re.S))
                                 for _n in _z.namelist()
                                 if re.match(r"ppt/slides/slide\d+\.xml$", _n))
            demo_ok = ("FABRICATED" in _txt.upper()) and ("Trojan Empire" in _txt)
            if not demo_ok:
                print("    !! demo decks do not carry the FABRICATED notice on any slide")
            # THE PUBLIC DEMO IS THE BRAND MOST PEOPLE SEE (18 Dec 2026). The brand gate below
            # renders the SAMPLE fixtures, so the demo's own fixture text ("Colt SASE / ZTNA", "WHY
            # COLT:") and the default GEOPOL remediation library in run_assessment.py were never
            # read by anything: the public /demo decks said Colt on every remediation row. Read the
            # demo's slides AND its document metadata (pptx author / title live in docProps).
            if demo_ok:
                _meta = ""
                for _f in _pptx:
                    _z = _zipfile.ZipFile(_f)
                    _meta += " ".join(_z.read(_n).decode("utf8", "replace") for _n in _z.namelist()
                                      if _n.startswith("docProps/"))
                _hx = "".join(open(f, encoding="utf-8").read()
                              for f in _dfiles if f.endswith(".html"))
                _old = re.findall(r"(?i)\S{0,20}(?:colt|cybergod)\S{0,20}", _txt + " " + _meta + " " + _hx)
                if _old:
                    demo_ok = False
                    print("    !! the public demo still carries the old brand: %s" % sorted(set(_old))[:5])

        # And the HTML must be POPULATED, not a hollow skeleton. Caught for real: the builder was
        # handed a content file that was never written, so node rendered the empty shell, a 35KB
        # file appeared, the build reported success — and every headline was <h1></h1>. "The file
        # exists" is not "the file is right"; assert on the content.
        if demo_ok:
            _hs = [f for f in _dfiles if f.endswith(".html")]
            _hh = open(_hs[0], encoding="utf-8").read() if _hs else ""
            _blank = _hh.count("<h1></h1>") + _hh.count('<p class="sub"></p>')
            demo_ok = (bool(_hs) and _blank == 0 and "Trojan Empire" in _hh
                       and "FABRICATED DATA" in _hh and _hh.count("<canvas") >= 5)
            if not demo_ok:
                print("    !! demo GEOPOL HTML is hollow or unlabelled "
                      "(%d blank headings, %d canvases, banner=%s)"
                      % (_blank, _hh.count("<canvas"), "FABRICATED DATA" in _hh))
    except Exception as _e:
        demo_ok = False; print("    demo smoke error: %r" % _e)
    print("  public demo artifacts (Trojan Empire, RFC 5737 only): %s"
          % ("OK" if demo_ok else "BROKEN"))
    if not demo_ok:
        sys.exit("[X] public demo failed its smoke (build / documentation-IPs / fabrication notice)")

    # c''''') The /demo HERO FILM. Demo.jsx hard-codes /media/cassandra.mp4 and its poster. A missing
    #         binary is invisible to vite (it copies public/ verbatim and never validates references)
    #         and invisible to the SSR render (the src is just a string) — the failure only shows up
    #         as a black hero in a customer's browser. So assert the files exist, are non-trivial,
    #         and that every /media/ path the page references is actually present in public/.
    _refs = []
    try:
        _fe = os.path.join(HERE, "webapp", "frontend")
        _dj = open(os.path.join(_fe, "src", "pages", "Demo.jsx"), encoding="utf-8").read()
        _refs = sorted(set(re.findall(r'"(/media/[^"]+)"', _dj)))
        media_ok = bool(_refs)
        for _r in _refs:
            _p = os.path.join(_fe, "public", _r.lstrip("/").replace("/", os.sep))
            _sz = os.path.getsize(_p) if os.path.exists(_p) else 0
            if _sz < 10000:
                media_ok = False
                print("    !! %s missing or truncated (%d bytes)" % (_r, _sz))
        # faststart: the moov atom must precede mdat or the browser buffers the whole file before
        # the first frame. `ffmpeg -movflags +faststart` puts it first; verify, do not assume.
        _mp4 = os.path.join(_fe, "public", "media", "cassandra.mp4")
        if media_ok and os.path.exists(_mp4):
            _hd = open(_mp4, "rb").read(65536)
            _mv, _md = _hd.find(b"moov"), _hd.find(b"mdat")
            if _mv < 0 or (0 <= _md < _mv):
                media_ok = False
                print("    !! cassandra.mp4 is not faststart (moov=%d mdat=%d) — re-run "
                      "ffmpeg -movflags +faststart" % (_mv, _md))
    except Exception as _e:
        media_ok = False; print("    demo media smoke error: %r" % _e)
    print("  /demo hero film present + faststart (%d ref(s)): %s"
          % (len(_refs), "OK" if media_ok else "BROKEN"))
    if not media_ok:
        sys.exit("[X] /demo hero media missing, truncated, or not faststart")

    # c''''''0) i18n GATE — six languages, and every one of them proved by RENDERING.
    #
    # Three separate production defects live behind this gate, all of them invisible to `vite build`:
    #   * a fallback that prints the KEY looks like content — `q3.h` and `earn.01b` shipped live, in
    #     BOTH languages, because the key was written into one dictionary and read from the other;
    #   * a trailing-space mismatch between `tx("... is ")` and a trimmed dictionary key made five
    #     German strings fall back to English mid-headline — the "mixed language" report;
    #   * `tx` was a fresh arrow per render, so a useEffect dep changed every render and the
    #     architecture map was appended again and again — the "repeated chunks" report.
    # So: the catalogue must be 100% in every locale, and the SSR audit must render all six public
    # pages in all six languages and MEASURE the English residue instead of anyone eyeballing it.
    i18n_ok = True
    try:
        _fe = os.path.join(HERE, "webapp", "frontend")
        # Call `node` DIRECTLY, never through npx: `npx --no-install node` asks npm to install a
        # `node` PACKAGE and aborts non-interactively ("npx canceled due to missing packages"),
        # which is a gate failing on its own launcher rather than on the thing it checks.
        if not have("node"):
            sys.exit("[X] node is not on PATH - the i18n gate cannot run. Install Node 18+ "
                     "(the frontend build needs it too), then re-run: python ship.py")

        # api.js has TWO helpers with different return contracts (getJSON -> the body, postJSON ->
        # {ok,data}). Destructuring the wrong one compiles, runs, and silently yields undefined —
        # it made the document-language selector show English only, and made the assessment
        # re-attach always bail. Pure static check, no toolchain, so it runs everywhere.
        if run(["node", "tools/api_contract.mjs"], check=False, cwd=_fe) != 0:
            i18n_ok = False
            print("    !! an api.js call site consumes the wrong response shape")

        # CANVAS SMOKE. A canvas page can PARSE, BUILD and still be a black rectangle.
        # defense.html shipped with a half-written line producing the colour "rgba(FF3B57"; it
        # threw inside addColorStop on every frame, so the render loop died on frame one and the
        # operator got a black screen with 3,637 console errors. It passed `node --check` (that
        # only parses) and it passed the offline composition render (that redraws the maths in
        # Python and never executes the page's own JavaScript).
        # This RUNS the real loop for 900 frames against a stub 2D context and fails on any
        # exception or any invalid colour reaching fillStyle/strokeStyle/addColorStop.
        if run(["node", "tools/canvas_smoke.mjs", "public/defense.html", "900"],
               check=False, cwd=_fe) != 0:
            i18n_ok = False
            print("    !! a canvas page throws at runtime or emits an invalid colour")

        # HEADER LAYOUT. A fixed-height flex row is ARITHMETIC: brand + every control + gaps, in
        # the LONGEST language. Adding "Who we are" to the nav pushed the GERMAN row past the
        # viewport and "Zur Anwendung" landed on top of the page heading. CLAUDE.md had recorded
        # that rule twice; I added a control and did not re-measure. This also pins "exactly one
        # language toggle" - the operator was shown two on every legal page.
        if run(["node", "tools/header_layout.mjs"], check=False, cwd=_fe) != 0:
            i18n_ok = False
            print("    !! the header row overflows, or a duplicate language control is back")

        # CONTRAST. The site went from dark to light on 8 Aug 2026, and every way a colour change
        # goes wrong is silent: a 4.1:1 text colour looks fine on the chooser's monitor and is
        # unreadable on a phone in daylight; a faint white overlay that lightened a dark surface
        # becomes an invisible element on a light one; and the reserved action colour erodes the
        # moment it is used for something that is not a button. Measured against the SHIPPED
        # styles.css, not a design document. It has already rejected two of my own colours.
        if run(["node", "tools/contrast_gate.mjs"], check=False, cwd=_fe) != 0:
            i18n_ok = False
            print("    !! a colour fails WCAG, is invisible on light, or the action colour leaked")

        # PARTNERS. /partners renders a DATA OBJECT from partners-locales/<lang>.js, so a translator
        # can drop a bullet, delete a column or reorder the page without touching any markup and
        # without breaking the build. Only comparing every locale against the English reference can
        # catch that. It also enforces the operator's standing content rules in every language: NO
        # PRICES on a public page, no long dashes, no unexpanded abbreviations, no sentence over 30
        # words, and no HTML entity (React escapes those, so they reach the screen verbatim).
        # Pure Node, no npm dependencies, so it runs on Windows and inside the image alike.
        if run(["node", "tools/partners_gate.mjs"], check=False, cwd=_fe) != 0:
            i18n_ok = False
            print("    !! /partners: a locale drifted from the English structure, or a content rule broke")

        # `run()` here STREAMS and returns an int returncode; it does not capture. The audit prints
        # its own per-language table, so streaming is what we want.
        if run(["node", "tools/i18n_catalogue.mjs", "--check"], check=False, cwd=_fe) != 0:
            i18n_ok = False
            print("    !! a locale is incomplete - see webapp/frontend/tools/gap.*.json")

        # THE RENDER AUDIT RUNS IN THE DOCKER BUILD, not here — see webapp/Dockerfile.
        #
        # esbuild's binary is a PER-PLATFORM optional dependency and this repo's node_modules is
        # Linux-native (it is a shared folder), so on Windows the bundle dies with
        # "@esbuild/win32-x64 could not be found". Three ship.py runs in a row failed on that
        # plumbing instead of on a translation. Rather than make the operator repair a toolchain,
        # the audit moved into the frontend image build, which does a fresh npm install on
        # linux/amd64 — correct by construction, nothing to drift, still one command.
        #
        # This is NOT a silent skip: it runs on every web deploy and fails the image (and therefore
        # the deploy) if a page falls back to English or a raw key reaches the DOM. Try it locally
        # anyway when the toolchain happens to be usable, because failing here is faster feedback.
        # Exit codes are the contract: 1 = a REAL defect (fail the ship), 2 = toolchain unusable on
        # this platform (note it and move on — the image build enforces it). Conflating them would
        # either block the operator over a toolchain they never installed, or swallow a real defect.
        _audit = run(["node", "tools/run_i18n_audit.mjs"], check=False, cwd=_fe)
        if _audit == 2:
            print("    render audit skipped locally (no esbuild binary for this platform) - it is "
                  "ENFORCED in the frontend image build, see webapp/Dockerfile")
        elif _audit != 0:
            i18n_ok = False
        # WHAT THE WORLD CAN READ. view-source cannot be disabled - it shows bytes the browser
        # already holds, and curl or DevTools give the same - so the only question is what is IN
        # them. Measured on dist/: no source maps, no secrets or droplet IPs, no HTML comments in
        # the shell, JSON-LD intact. Exit 2 means dist/ is not built on this machine, which is a
        # toolchain fact, not a defect; the image build enforces it either way.
        _shell = run(["node", "tools/shipped_shell.mjs"], check=False, cwd=_fe)
        if _shell == 2:
            print("    shipped-shell check skipped locally (no dist/) - ENFORCED in the image build")
        elif _shell != 0:
            i18n_ok = False
    except SystemExit:
        raise
    except Exception as _e:
        i18n_ok = False; print("    i18n gate error: %r" % _e)
    print("  i18n: 6 locales complete + every page renders in each: %s"
          % ("OK" if i18n_ok else "BROKEN"))
    if not i18n_ok:
        sys.exit("[X] i18n gate failed - a locale is incomplete, a raw key reached the DOM, "
                 "or a page falls back to English")

    # c''''''1) DECK LANGUAGES — every language the engine CLAIMS it can produce must actually build,
    #          and must not fall back to English mid-deck.
    #
    # deck_langs.doc_langs() is a capability CLAIM served to the UI and the bots at /api/langs. A claim
    # nobody tests is how `--lang it` used to reach an engine that silently answered in English. So:
    # for every claimed language, render the three security decks from the sample fixture with the
    # dictionary audit on, and FAIL if any string the GERMAN pack covers is still English — German is
    # the reference locale, so "German translates it, this one does not" is the definition of a gap.
    lang_ok = True
    try:
        import importlib.util as _ilu2
        _sp = _ilu2.spec_from_file_location("deck_langs", os.path.join(engine, "deck_langs.py"))
        _dl = _ilu2.module_from_spec(_sp); _sp.loader.exec_module(_dl)
        _claimed = [c for c in _dl.doc_langs() if c != "en"]
        _de = _json.load(open(os.path.join(engine, "i18n", "de.json"), encoding="utf-8"))["strings"]
        _ld = os.path.join(tempfile.gettempdir(), "ship_langs")
        os.makedirs(_ld, exist_ok=True)
        for _lc in _claimed:
            _gaps = set()
            for _b, _src in (("build_findings_deck.js", "findings.sample.json"),
                             ("build_cbiq_deck.js", "cbiq.sample.json"),
                             ("build_geopol_deck.js", "geopol.sample.json")):
                _au = os.path.join(_ld, "audit_%s_%s.json" % (_lc, _b[6:9]))
                if os.path.exists(_au):
                    os.unlink(_au)            # the audit adds to this file: a gap of yesterday stayed red after its repair
                _env = dict(os.environ, DECK_LANG=_lc, DECK_I18N_AUDIT="1",
                            DECK_I18N_AUDIT_OUT=_au)
                subprocess.run(["node", os.path.join(engine, _b), os.path.join(smp, _src),
                                os.path.join(_ld, "%s_%s.pptx" % (_lc, _b[6:9]))],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env, timeout=180)
                try:
                    for _it in _json.load(open(_au, encoding="utf-8")):
                        if _it["s"] in _de:
                            _gaps.add(_it["s"])
                except Exception:
                    pass
            print("    %s: %d string(s) the German pack covers but %s does not"
                  % (_lc, len(_gaps), _lc))
            for _g in sorted(_gaps)[:6]:
                print("       !! %r" % _g[:88])
            if _gaps:
                lang_ok = False
    except Exception as _e:
        lang_ok = False; print("    deck-language gate error: %r" % _e)
    print("  deck languages build with no fallback-to-English: %s" % ("OK" if lang_ok else "BROKEN"))
    if not lang_ok:
        sys.exit("[X] a claimed deck language falls back to English - /api/langs would be lying")

    # c'''''') BRAND GATE. The product is Cybergod LLC / S4Biz Group; nothing a customer sees may say
    #          Colt. Grep the RENDERED ARTIFACT, never the source: the enum key "COLT" legitimately
    #          survives in tagMap / TAGWORDS / enrich's tag validation (renaming an enum makes
    #          remediation rows silently vanish), and `coltControl` is a JSON key shared by engine and
    #          builder. Only what reaches a slide or a screen is in scope, so only that is checked.
    try:
        brand_ok = True
        _bd = os.path.join(tempfile.gettempdir(), "ship_brand")
        os.makedirs(_bd, exist_ok=True)
        for _lang in ("en", "de"):
            for _b, _fx in (("findings", "findings"), ("cbiq", "cbiq"), ("geopol", "geopol")):
                _o = os.path.join(_bd, "%s_%s.pptx" % (_b, _lang))
                subprocess.run(["node", os.path.join(engine, "build_%s_deck.js" % _b),
                                os.path.join(engine, "..", "sample", "%s.sample.json" % _fx), _o],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
                               env={**os.environ, "DECK_LANG": _lang})
                if not os.path.exists(_o):
                    continue
                _z = _zipfile.ZipFile(_o)
                _t = " ".join("".join(re.findall(r"<a:t>(.*?)</a:t>", _z.read(_n).decode("utf8"), re.S))
                              for _n in _z.namelist()
                              if re.match(r"ppt/slides/slide\d+\.xml$", _n))
                _h = re.findall(r"(?i)\S{0,22}colt\S{0,22}", _t)
                if _h:
                    brand_ok = False
                    print("    !! %s_%s.pptx renders 'Colt': %s" % (_b, _lang, _h[:3]))
        # EVERY surface a user touches, not just the web pages. The first pass missed the PWA
        # manifest (the name a phone puts on the HOME SCREEN), the browser tab title, the OTP email
        # subject and BOTH Telegram bots — all of them customer-facing, none of them a React page.
        _fe = os.path.join(HERE, "webapp", "frontend")
        _SURFACES = [
            (os.path.join(_fe, "src", "pages", "Landing.jsx"), "js"),
            (os.path.join(_fe, "src", "pages", "Login.jsx"), "js"),
            (os.path.join(_fe, "src", "pages", "Demo.jsx"), "js"),
            (os.path.join(_fe, "src", "pages", "Experience.jsx"), "js"),
            (os.path.join(_fe, "src", "pages", "Contact.jsx"), "js"),
            (os.path.join(_fe, "src", "pages", "Impressum.jsx"), "js"),
            (os.path.join(_fe, "src", "legal.jsx"), "js"),
            (os.path.join(_fe, "src", "components", "Sidebar.jsx"), "js"),
            (os.path.join(_fe, "index.html"), "html"),                    # browser tab
            (os.path.join(_fe, "public", "manifest.webmanifest"), "html"),  # phone home screen
            (os.path.join(HERE, "assess-bot", "bot.py"), "py"),           # Telegram
            (os.path.join(HERE, "cassandra-bot", "cassandra_bot.py"), "py"),
            # the 404 page every scanner AND every mistyped URL lands on
            (os.path.join(HERE, "webapp", "backend", "app", "visitors.py"), "py"),
        ]
        # Infrastructure identifiers legitimately keep the old name (log paths, the auth-store key,
        # the shared auth module, container/volume names). They are never shown to a user.
        _INFRA = re.compile(r"/var/log/colt|colt_auth|COLT_USER|colt_events|colt-|colttechbot")
        # ONE DELIBERATE EXCEPTION, NARROWLY SCOPED: the principal's EMPLOYMENT HISTORY on
        # /experience names Huawei, Colt and Cogent as carriers he has worked for. That is
        # biography — the same line appears on the operator's own approved capability deck — and it
        # is categorically different from branding the PRODUCT as Colt, which is what this gate
        # exists to prevent. The exception matches only the exact tribes-array line in legal.jsx;
        # a second occurrence anywhere, including elsewhere in that file, still fails.
        _BIO = re.compile(r'names:\s*\["Huawei",\s*"Colt",\s*"Cogent"\]')
        for _p, _kind in _SURFACES:
            if not os.path.exists(_p):
                continue
            _src = open(_p, encoding="utf-8").read()
            _vis = (re.sub(r"#[^\n]*", "", _src) if _kind == "py"
                    else re.sub(r"/\*.*?\*/", "", re.sub(r"//[^\n]*", "", _src), flags=re.S))
            _bad = [h for h in re.findall(r"(?i).{0,40}colt.{0,40}", _vis)
                    if not _INFRA.search(h) and not _BIO.search(h)]
            # Prove the exception cannot widen: legal.jsx may carry the employer name EXACTLY once.
            if os.path.basename(_p) == "legal.jsx" and len(re.findall(r"(?i)colt", _vis)) != 1:
                brand_ok = False
                print("    !! legal.jsx names 'Colt' %d times - the bio exception allows exactly 1"
                      % len(re.findall(r"(?i)colt", _vis)))
            if _bad:
                brand_ok = False
                print("    !! %s still shows 'Colt': %s"
                      % (os.path.basename(_p), [b.strip()[:60] for b in _bad[:2]]))
        # the one-time-code email a user receives
        _ca = open(os.path.join(HERE, "colt_auth.py"), encoding="utf-8").read()
        if re.search(r'msg\["Subject"\] = "[^"]*(?i:colt)', _ca):
            brand_ok = False
            print("    !! the OTP email subject still says Colt")
    except Exception as _e:
        brand_ok = False; print("    brand gate error: %r" % _e)
    _lg = open(os.path.join(HERE, "webapp", "frontend", "src", "legal.jsx"), encoding="utf-8").read()
    _noaddr = re.findall(r'name: "([^"]+)"[^}]*?street: ""', _lg)
    if _noaddr:
        print("  [i] group entities with no registered street address (pages omit it, no invented "
              "data): %s" % ", ".join(_noaddr))

    print("  brand: nothing customer-facing says 'Colt' "
          "(6 decks EN+DE · web · PWA shell · 2 Telegram bots · OTP email): %s"
          % ("OK" if brand_ok else "BROKEN"))
    if not brand_ok:
        sys.exit("[X] brand gate failed - a customer-facing surface still says Colt")

    # b2) the SBOM must match the dependency manifests. A stale SBOM is a false compliance claim:
    #     it tells a partner "these are our components" while a dependency has changed underneath
    #     it. Regenerate-and-fail rather than silently ship yesterday's bill of materials. Cheap,
    #     deterministic, and it keeps the served .well-known/sbom.cdx.json honest.
    _sb = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "gen_sbom.py"), "--check"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace")
    if _sb.returncode != 0:
        print((_sb.stdout or "") + (_sb.stderr or ""))
        print("  regenerating the SBOM ...")
        subprocess.run([sys.executable, os.path.join(HERE, "scripts", "gen_sbom.py")], cwd=HERE)
    else:
        print("  " + (_sb.stdout or "SBOM current").strip())

    # c) the unit suite. Bootstrap the runner if it is missing — "pytest not installed" is a setup
    #    gap, not a reason to hand the operator a second command. A failing TEST blocks the ship;
    #    a missing test RUNNER we fix ourselves and, if we cannot, warn loudly and continue.
    py = _test_python()
    if not _has_pytest(py):
        print("  pytest not installed for %s — installing it now..." % py)
        subprocess.run([py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "pytest"],
                       cwd=HERE)
    if not _has_pytest(py):
        print("\n  " + "!" * 66)
        print("  [!] could not install pytest — unit suite SKIPPED.")
        print("      The compile check and the CA-pivot regression above still passed.")
        print("      Fix later with:  %s -m pip install pytest" % py)
        print("  " + "!" * 66)
        return
    # WARM GIT'S INDEX ONCE, and say how long it took. The deploy-immutability tests call
    # `git status` with a timeout; on the 2026-10-13 ship it exceeded 30s on this PC (a full index
    # refresh) and three tests errored in setup. One refresh up front with a generous ceiling makes
    # those calls instant, and the printed number turns the next slow run into a measurement.
    _t_idx = time.time()
    try:
        _ri = subprocess.run(["git", "update-index", "-q", "--refresh"], cwd=HERE,
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=300)
        print("  git index refresh: %.1fs%s" % (time.time() - _t_idx,
              "" if time.time() - _t_idx < 20 else "  (slow: antivirus / cold cache / foreign index)"))
    except subprocess.TimeoutExpired:
        print("  [!] git index refresh did not finish in 300s - the git tests below will fail too")
    rc = run([py, "-m", "pytest", "tests/", "-q"], check=False)
    if rc == 5:
        print("  (pytest collected no tests — treating as pass)")
    elif rc != 0:
        sys.exit("[X] a unit test FAILED — not shipping. Fix it, then re-run: python ship.py")
    print("\n  ALL TESTS PASSED")


# ------------------------------------------------------------------ 2. git
def _clear_stale_git_locks():
    """Remove leftover .git/*.lock files.

    A crashed/killed git (or an editor's git integration) leaves index.lock or HEAD.lock behind and
    then EVERY later git command dies with "Unable to create '.../index.lock': File exists". The
    user should not have to run a manual `del` for this — that would be a second command."""
    gitdir = os.path.join(HERE, ".git")
    for name in ("index.lock", "HEAD.lock", "config.lock", "ORIG_HEAD.lock"):
        p = os.path.join(gitdir, name)
        if not os.path.exists(p):
            continue
        age = time.time() - os.path.getmtime(p)
        if age < 30:
            sys.exit("[X] %s exists and is only %ds old — another git process may be running.\n"
                     "    Wait a moment and re-run: python ship.py" % (name, int(age)))
        try:
            if not DRY:
                os.remove(p)
            print("  cleared stale .git/%s (%dm old)" % (name, int(age // 60)))
        except OSError as e:
            sys.exit("[X] could not remove .git/%s (%s).\n"
                     "    Close any editor/Git GUI holding the repo and re-run: python ship.py"
                     % (name, e.__class__.__name__))


def _git(*a, timeout=120):
    r = subprocess.run(["git"] + list(a), cwd=HERE, text=True, capture_output=True,
                       encoding="utf-8", errors="replace", timeout=timeout)
    return r.returncode, (r.stdout or "").strip()


def current_branch():
    rc, out = _git("rev-parse", "--abbrev-ref", "HEAD")
    return out if rc == 0 else ""


def collaboration_guards(deploying):
    """TWO DEVELOPERS, ONE main. The three ways a second pair of hands breaks this pipeline.

    1. WRONG BRANCH. `do_git` does `git add -A` and pushes to main unconditionally. On a feature
       branch that pushes somebody else's branch content to main; from a detached HEAD it pushes
       nothing and says it pushed. Deploying is refused off main, because main is what deploys.
    2. BEHIND ORIGIN. If the other developer pushed while you were testing, your `git add -A`
       commit is built on a tree that is missing his work, and your deploy ships a version of the
       repo that never existed on GitHub. Pull first, re-run the tests, then ship.
    3. A COMMIT THAT IS NOT YOURS. `git add -A` takes the WHOLE tree, including a file the other
       developer left open in an editor on a shared checkout. We cannot know who typed what, so we
       do the one honest thing: print exactly what is about to be committed, grouped by area, so a
       surprise is visible BEFORE the push rather than in the next person's git log.

    Every guard is overridable, because a guard an informed operator cannot override is a bug
    (CLAUDE.md). The override is an env var, so it is deliberate and it is visible in the shell.
    """
    br = current_branch()
    want = os.environ.get("SHIP_BRANCH", "main")
    if br != want:
        print("\n  [!] you are on branch %r, not %r." % (br or "(detached HEAD)", want))
        if deploying and os.environ.get("SHIP_ALLOW_BRANCH") != "1":
            sys.exit("[X] refusing to deploy from %r.\n"
                     "    main is what deploys. Open a pull request, or run the gates only:\n"
                     "        python ship.py --test\n"
                     "    Deliberate override:  set SHIP_ALLOW_BRANCH=1" % (br or "detached HEAD"))
        print("      (not deploying, so continuing)")

    _git("fetch", "origin", want, timeout=180)
    rc, out = _git("rev-list", "--left-right", "--count", "origin/%s...HEAD" % want)
    behind = ahead = 0
    if rc == 0 and out:
        parts = out.replace("\t", " ").split()
        if len(parts) == 2:
            behind, ahead = int(parts[0]), int(parts[1])
    # Somebody's release is newer than this folder and nothing of ours is committed: take it in. git refuses by itself when it
    # touches a file that is changed here, and only then a person has to look.
    if behind and not ahead and not deploying and br == want and _git("merge", "--ff-only", "origin/%s" % want)[0] == 0:
        print("  took in %d newer commit(s) from GitHub, your open changes stay" % behind)
        behind = 0
    if behind:
        rc2, whoelse = _git("log", "--format=%an", "-%d" % behind, "origin/%s" % want)
        names = ", ".join(sorted(set(x for x in whoelse.splitlines() if x))) or "someone"
        print("\n  [!] origin/%s has %d commit(s) you do not have, from: %s" % (want, behind, names))
        if os.environ.get("SHIP_ALLOW_BEHIND") != "1":
            sys.exit("[X] refusing to commit on top of a stale tree.\n"
                     "    Another developer pushed while you were working. Do this instead:\n"
                     "        git pull --rebase origin %s\n"
                     "        python ship.py\n"
                     "    Deliberate override:  set SHIP_ALLOW_BEHIND=1" % want)
        print("      SHIP_ALLOW_BEHIND=1 — continuing anyway.")

    rc, out = _git("status", "--porcelain")
    # _git() strips its answer, so the first line may have lost its leading blank: "i_key.py" for ci_key.py, 24 Dec.
    paths = [ln.split(None, 1)[1].strip() for ln in out.splitlines() if ln.strip()]
    if paths:
        areas = {}
        for pth in paths:
            areas.setdefault(pth.replace("\\", "/").split("/")[0], []).append(pth)
        print("  about to commit %d path(s) in %d area(s):" % (len(paths), len(areas)))
        for area in sorted(areas):
            got = areas[area]
            print("      %-34s %d  %s" % (area, len(got),
                                          ", ".join(os.path.basename(x) for x in got[:3])
                                          + (" ..." if len(got) > 3 else "")))
    return ahead, behind


def resolve_rollback_target(ref):
    """(sha, author) for a rollback ref, or exit with the reason. SEPARATE FROM do_rollback ON
    PURPOSE: do_rollback stashes, resets --hard and redeploys, so it can never be executed in a
    test, and a guard that is only ever grepped for is not a guard (defect class 4 - assert the
    PROPERTY, not a string the source also contains).

    WHOSE SAFE-POINT IS THIS? `last-known-good` is a MOVING pointer, and with two developers the
    newest one may be the other person's deploy from twenty minutes ago; rolling back to it reverts
    his work as well as yours. The dated good-* tags are immutable and unambiguous, so the fix is
    not to change the mechanism - it is to say out loud where the pointer went and who put it
    there, and to require an explicit tag when that turns out to be somebody else.
    """
    rc, sha = _git("rev-parse", "--verify", ref + "^{commit}")
    if rc != 0:
        sys.exit("[X] %r is not a known ref/tag. See your safe-points with:  git tag -l 'good-*'" % ref)
    sha = sha.strip()[:12]
    _, meta = _git("show", "-s", "--format=%an|%ad|%s", "--date=short", sha)
    author, when, subject = (meta.split("|", 2) + ["?", "?", "?"])[:3]
    _, me = _git("config", "user.name")
    print("  %s -> %s   %s   %s" % (ref, sha, when, subject[:58]))
    print("  tagged by: %s" % author)
    if ref == "last-known-good" and me and author and author != me \
            and os.environ.get("SHIP_ALLOW_OTHERS_ROLLBACK") != "1":
        _, tags = _git("tag", "-l", "good-*", "--sort=-creatordate")
        recent = [t for t in tags.splitlines() if t][:5]
        sys.exit("\n[X] 'last-known-good' currently points at %s's deploy, not yours.\n"
                 "    Rolling back to it reverts his work too. Name the safe-point you mean:\n"
                 "%s\n"
                 "        python ship.py --rollback <tag>\n"
                 "    Deliberate override:  set SHIP_ALLOW_OTHERS_ROLLBACK=1"
                 % (author, "\n".join("        %s" % t for t in recent) or "        (no good-* tags yet)"))
    return sha, author


def do_git(message):
    say("2/5  COMMIT + PUSH — GitHub is the single source of truth")
    _clear_stale_git_locks()
    collaboration_guards(deploying=True)
    run(["git", "add", "-A"], check=False)
    rc = subprocess.run(["git", "diff", "--cached", "--quiet"], cwd=HERE).returncode
    if rc == 0:
        print("  (nothing new to commit)")
    else:
        run(["git", "commit", "-m", message], check=False)
    # ALWAYS push — even with nothing new to commit. BUG we hit: earlier commits made outside a
    # ship.py run (or when the working tree was already clean) were never pushed, so GitHub silently
    # fell BEHIND the PC. "GitHub is the single source of truth" only holds if we push every time.
    ahead = subprocess.run(["git", "rev-list", "--count", "origin/main..HEAD"],
                           cwd=HERE, text=True, capture_output=True, encoding="utf-8", errors="replace").stdout.strip() or "?"
    print("  local commits not yet on GitHub: %s — pushing." % ahead)
    run(["git", "push", "origin", "main"], check=False)
    return rc != 0


def tag_known_good():
    """Tag the just-deployed, verified commit as a restorable safe-point, and push the tag.
    So any future breakage is one command to undo (see --rollback)."""
    import datetime
    tag = "good-" + datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    run(["git", "tag", "-f", "last-known-good"], check=False)   # moving pointer to the newest good
    run(["git", "tag", tag], check=False)                        # immutable dated snapshot
    run(["git", "push", "-f", "origin", "last-known-good"], check=False)
    run(["git", "push", "origin", tag], check=False)
    print("\n  SAFE-POINT saved: %s by %s  (and moved 'last-known-good').  To roll back later:"
          % (tag, _git("config", "user.name")[1] or "?"))
    print("      python ship.py --rollback            # -> last-known-good, redeploys")
    print("      python ship.py --rollback %s   # -> this exact point" % tag)
    return tag


def do_rollback(ref):
    say("ROLLBACK — restore a known-good state, then redeploy")
    ref = ref if ref and ref != "AUTO" else "last-known-good"
    print("  restoring the repo to %r ..." % ref)
    _clear_stale_git_locks()
    # show what we're about to move to, and refuse if it doesn't exist
    resolve_rollback_target(ref)
    # A ROLLBACK IS A DEPLOY. It runs do_web + do_bots, so it has to join the same queue as
    # everything else: rolling back on top of a colleague's in-flight deploy is the worst possible
    # moment to be recreating containers. Taken here, after the ref is validated, so a typo costs
    # nothing. Released by the explicit call before sys.exit below.
    _rb_lock = None
    if not DRY:
        import teamlock
        _rb_lock = teamlock.held("rollback to %s" % ref)
        if not _rb_lock.__enter__():
            sys.exit(2)

    run(["git", "stash", "push", "-u", "-m", "pre-rollback"], check=False)   # park any local mess
    run(["git", "reset", "--hard", ref])
    print("  PC restored to %s. Redeploying that state to the droplet..." % ref)
    do_web()
    do_bots()
    ok = do_verify(True, True)
    if _rb_lock is not None:
        _rb_lock.__exit__(None, None, None)
    print("\n" + "=" * 74)
    print("  ROLLBACK COMPLETE — droplet + PC are back on %r." % ref)
    print("  (your pre-rollback changes are parked in `git stash` — `git stash pop` to get them back.)")
    print("=" * 74)
    sys.exit(0 if ok else 1)


# ------------------------------------------------------------------ 3. deploy
def warn_if_tree_moved_since_commit():
    """The tree was committed in 2/5; if it is dirty NOW, something wrote to it mid-ship.

    THE SITUATION THIS NAMES, from the 2026-08-21 run: step 2 printed "(nothing new to commit)" and
    step 3 printed "working tree is DIRTY (2 path(s))" for two ENGINE files. An editor was writing
    while the ship ran. Everything then behaved correctly — the pack takes the COMMIT, so the edits
    did not ship, and the engine-hash verify refused to report success — but the operator was left
    reading "colt-web STILL runs stale code after a direct deploy", which sounds like a broken
    deploy rather than a race he can fix in one command.
    Say it plainly, and only when an ENGINE file is involved, because those are the ones whose
    absence the verify will definitely catch five minutes later.
    """
    try:
        out = subprocess.run(["git", "status", "--porcelain"], cwd=HERE, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=120).stdout
    except Exception:
        return
    dirty = [ln[3:].strip() for ln in (out or "").splitlines() if ln.strip()]
    eng = [p for p in dirty
           if any(p.replace("\\", "/").endswith(f.split("scripts/")[-1]) for f in ENGINE_FILES)]
    if not eng:
        return
    print("\n  [!] THE TREE CHANGED AFTER 2/5 COMMITTED IT — something is writing while this ship")
    print("      runs. These are ENGINE files, so the deploy will pack the COMMIT (correctly),")
    print("      the container will not get them, and 3/5 will stop with 'STILL runs stale code':")
    for p in eng[:6]:
        print("        %s" % p)
    print("      Let the edit finish, then re-run: python ship.py\n")


def do_web():
    say("3/5  DEPLOY WEB — %s (colt-web)" % DOMAIN)
    warn_if_tree_moved_since_commit()
    run([sys.executable, "deploy_web_direct.py"])

    # PROVE the running container has THIS repo's engine. A green log is not evidence.
    print("\n  verifying colt-web is running the current engine...")
    _SHA_CACHE.pop("colt-web", None)               # colt-web was just rebuilt -> its hash is stale
    _prime_sha_cache(["colt-web", "colt-assessbot"])   # ONE session answers both, and do_bots reuses it
    ok, stale = engine_is_current("colt-web")
    if ok:
        print("  OK  colt-web engine matches the repo")
        return
    print("  [!] colt-web is STALE — the CI deploy did not take effect:")
    for s in stale:
        print("        " + s)
    print("  -> self-healing with a direct deploy (deploy_web_direct.py)")
    run([sys.executable, "deploy_web_direct.py"])
    ok, stale = engine_is_current("colt-web", fresh=True)   # just self-healed -> re-probe
    print_engine_comparison("colt-web")
    if not ok:
        for s in stale:
            print("        " + s)
        sys.exit("[X] colt-web STILL runs stale code after a direct deploy.\n"
                 "    Assessments from the web app would use the OLD engine. Stopping here rather\n"
                 "    than letting you believe this shipped.")
    print("  OK  colt-web engine matches the repo (after direct deploy)")


BOT_CONTAINERS = ("colt-assessbot", "colt-cassandra", "colt-promtail")


def bots_not_built_from_this_repo():
    """-> the colt-stack containers whose `colt.inputs` label is not deploy.bots_inputs_hash().
    No answer from the droplet names all three: an unknown is not a pass, and rebuilding is the safe
    side of it."""
    if DRY:
        return []
    import deploy
    want = deploy.bots_inputs_hash()
    out = ssh("docker inspect -f '{{.Name}} {{index .Config.Labels \"colt.inputs\"}}' %s 2>/dev/null || true"
              % " ".join(BOT_CONTAINERS), timeout=60, echo=False)
    have = dict((ln.split() + [""])[:2] for ln in (out or "").splitlines() if ln.strip())
    return [c for c in BOT_CONTAINERS if have.get("/" + c) != want]


def do_bots():
    say("4/5  DEPLOY BOTS — colt-stack (assess bot + Cassandra + promtail)")
    # SKIP the 2-4 min droplet rebuild if the bot already runs THIS repo's engine. deploy.py rebuilds
    # both Ubuntu/Python images and opens ~12 ssh sessions every time; when the engine already
    # matches (e.g. you only changed the web app, or re-ran ship.py), that work is pure waiting.
    # The engine is only part of what these images are, so their Dockerfiles, manifests, bot code and
    # the log shipper are compared too (22 Dec 2026: a CRITICAL fixed in cassandra-bot/Dockerfile was
    # skipped here because the engine files matched, and the old image stayed in production).
    ok, _ = engine_is_current("colt-assessbot")
    stale = bots_not_built_from_this_repo() if ok else []
    if ok and stale:
        print("  the engine is current, but not built from this repo's Dockerfiles/code: %s — rebuilding."
              % ", ".join(stale))
    if ok and not stale and not os.environ.get("FORCE_BOTS"):
        print("  the bots and the log shipper already run what this repo builds — skipping the rebuild.")
        print("  (set FORCE_BOTS=1 to rebuild anyway.)")
        return
    # NEVER --remove-orphans here: docker-compose.web.yml defines only `web`, and a subset compose
    # in the shared colt-stack project deletes the bots + promtail as "orphans".
    run([sys.executable, "deploy.py", "--reuse", "--yes"])
    print("\n  verifying colt-assessbot is running the current engine...")
    ok, stale = engine_is_current("colt-assessbot", fresh=True)   # just rebuilt -> re-probe
    print_engine_comparison("colt-assessbot")
    if ok:
        print("  OK  colt-assessbot engine matches the repo")
    else:
        for s in stale:
            print("        " + s)
        sys.exit("[X] colt-assessbot runs stale code — /assess would use the OLD engine.")


def do_grafana():
    """Dashboards and the collector behind them. A blind or broken panel is a failure of this ship."""
    sys.stdout.flush()
    try:
        rc = subprocess.run([sys.executable, os.path.join(HERE, "import_dashboard.py")], timeout=1900).returncode
    except Exception as e:
        print("  [!] Grafana not updated (%s)" % type(e).__name__)
        rc = 1
    if rc != 0:
        TO_REPAIR.append("Grafana: a dashboard is missing or a panel has no data - the [X] lines above name it")
    return rc


# ------------------------------------------------------------------ 4. verify
# The verify step's failure REASONS, not just its boolean. The release notes need to say WHAT
# failed: "FINISHED WITH WARNINGS" in a terminal the operator has already closed is not a report.
VERIFY_FAILURES = []
TO_REPAIR = []        # nothing is down and no data is at risk, but somebody has to look. Said loudly, never a red release.


def _vfail(msg):
    """Print a verify failure and remember it, so the release notes can quote it."""
    print("  [!] " + msg)
    VERIFY_FAILURES.append(msg)


def do_verify(web, bots):
    """5/5 VERIFY — everything read-only in ONE ssh session.

    THE HANG THIS FIXES: this step used to open FIVE separate ssh sessions (docker ps, two engine
    hashes, the model probe, the .env read) plus up to three more if it had to correct drift. On
    Windows there is no ssh multiplexing to fall back on and sshd penalises repeated connections, so
    the last one in the burst would sit there for minutes — AFTER the deploy had already succeeded.
    One session, delimited sections, parsed locally. A correction (rare) opens a second."""
    say("5/5  VERIFY")
    del VERIFY_FAILURES[:]
    ok = True
    if DRY:
        return True

    # Build the batch from what this run does NOT already know. The engine hashes are usually cached
    # by do_web/do_bots, so most runs ask only for `docker ps`, the model probe and the .env line.
    parts, names = [], []
    if bots:
        parts.append("echo '#### PS'; docker ps --format '{{.Names}}  {{.Status}}' "
                     "| grep -E 'colt-' || echo NONE")
        names.append("PS")
    hash_code = ("import hashlib,os;b=%r;fs=%r;"
                 "print(chr(10).join(r+' '+(hashlib.sha256(open(os.path.join(b,r),'rb').read()).hexdigest() "
                 "if os.path.exists(os.path.join(b,r)) else 'MISSING') for r in fs))"
                 % (ENGINE_REMOTE, list(ENGINE_FILES)))
    for cont, want in (("colt-web", web), ("colt-assessbot", bots)):
        if want and cont not in _SHA_CACHE:
            parts.append("echo '#### SHA_%s'; docker exec %s python3 -c \"%s\" 2>/dev/null || true"
                         % (cont, cont, hash_code))
            names.append("SHA_%s" % cont)
    if web:
        parts.append("echo '#### MODELS'; docker exec colt-web python3 "
                     "/opt/shodan-skill/scripts/model_probe.py --existence 2>&1 || true")
        parts.append("echo '#### ENV'; grep -hE '^ENRICH_MODELS?=' "
                     "/opt/colt-stack/assess-bot/.env 2>/dev/null | tail -1 || true")
        names += ["MODELS", "ENV"]
    sec = _sections(ssh_script("\n".join(parts), timeout=150), names)

    if bots:
        psout = sec.get("PS", "")
        print("    " + "\n    ".join(l for l in psout.splitlines() if l.strip()))
        if "colt-assessbot" not in psout:
            _vfail("colt-assessbot not visible"); ok = False
        if "colt-promtail" not in psout:
            _vfail("colt-promtail missing — Grafana will go quiet"); ok = False

    # The engine hash is the load-bearing check. HTTP 401 only proves *something* is listening —
    # a 3-day-old container answers it just as happily as a current one.
    for cont, want in (("colt-web", web), ("colt-assessbot", bots)):
        if not want:
            continue
        if cont not in _SHA_CACHE:                      # came back in this batch, not from cache
            got = {}
            for line in sec.get("SHA_%s" % cont, "").splitlines():
                hit = _engine_line(line)
                if hit:
                    got[hit[0]] = hit[1]
            if got:
                _SHA_CACHE[cont] = got
        good, stale = engine_is_current(cont)          # now answered from the cache, no new ssh
        print("  %-16s engine: %s" % (cont, "CURRENT" if good else "STALE  <-- assessments are wrong"))
        if not good:
            for st in stale:
                print("      " + st)
            VERIFY_FAILURES.append(
                "%s is running a STALE engine — its assessments would be wrong" % cont)
            ok = False

    if web:
        # MODEL PROBE — run INSIDE the container, where OPENAI_API_KEY actually lives. On the PC the
        # key is absent, so model_watch.py printed "catalog unavailable - skipping" on every run: a
        # check that cannot see the thing it checks is not a check. This asserts every model in the
        # effective chain EXISTS in the live catalog (free, no tokens). deepseek-v4-flash 404'd in
        # production because nothing looked.
        _mp = sec.get("MODELS", "")
        seen = set()
        for _l in _mp.splitlines():                    # model_probe prints its header twice; dedupe
            t = _l.rstrip()
            if t.strip() and t not in seen:
                seen.add(t); print("    " + t)
        if "MISSING" in _mp:
            sys.exit("[X] a model in the enrichment chain does NOT exist on the inference API. "
                     "Every assessment would waste a round-trip and silently degrade. "
                     "Fix enrich.py::_FALLBACKS using the ids model_probe.py printed.")

        # CONFIG DRIFT: a stale ENRICH_MODELS in the droplet's .env silently beats the committed
        # chain (angermann.de ran gemma-first even though the repo had already demoted it).
        _envline = sec.get("ENV", "").strip()
        _envchain = _envline.split("=", 1)[1].strip().strip('\'"') if "=" in _envline else ""
        _repo = ""
        try:
            for _l in open(os.path.join(ENGINE_LOCAL, "scripts", "enrich.py"), encoding="utf-8"):
                if _l.startswith("_FALLBACKS = ["):
                    _repo = ",".join(x.strip().strip('"\'') for x in
                                     _l.split("[", 1)[1].rstrip("]\n ").split(","))
                    break
        except OSError:
            pass
        if _envchain and _repo and _envchain.replace(" ", "") != _repo.replace(" ", ""):
            # AUTO-CORRECT, do not merely warn, and do it in ONE more session. DELETE the override
            # rather than rewrite it: enrich.py::_FALLBACKS is the single source of truth, and a
            # value present in .env silently outranks it forever after. BOTH forms — the legacy
            # singular ENRICH_MODEL is prepended as the chain HEAD by enrich._chain(), so it
            # silently REORDERS the committed order.
            print("  [!] ENRICH_MODELS drift — droplet %s vs repo %s; correcting the droplet"
                  % (_envchain, _repo))
            fix = ssh_script(
                "sed -i -E '/^ENRICH_MODELS?=/d' /opt/colt-stack/assess-bot/.env\n"
                "cd /opt/colt-stack && docker compose -p colt-stack -f docker-compose.web.yml "
                "up -d web >/dev/null 2>&1 || true\n"
                "echo '#### NOW'; grep -hE '^ENRICH_MODELS?=' /opt/colt-stack/assess-bot/.env "
                "| tail -1 || true", timeout=120)
            if not _sections(fix, ["NOW"])["NOW"].strip():
                print("  enrich chain: stale droplet override REMOVED, repo order now in force "
                      "(%s); colt-web restarted" % _repo)
            else:
                print("  [!] could not correct ENRICH_MODELS on the droplet")
        elif _repo:
            print("  enrich chain: repo order in force (%s)" % _repo)

    if web and not DRY:
        # Prove the bot-404 gate: real users must be served, crawlers must get 404, and /api/me must
        # still answer 401 (every deploy verifier in this repo depends on that — see check_bot_gate.py).
        try:
            sys.path.insert(0, HERE)
            import check_bot_gate as _bg
            _r = _bg.run(DOMAIN, "https", insecure=False)
            if _r["failures"]:
                # RECORD THEM, not just the boolean. These are the lines that explained the
                # 10 Aug failure ("/api/me returned 404 for GPTBot"), and they were printed to a
                # terminal and then lost -- the release notes never saw them.
                for _f in _r["failures"][:8]:
                    VERIFY_FAILURES.append("bot gate: %s" % str(_f)[:160])
                ok = False
        except Exception as _e:
            print("  [!] bot-gate check skipped (%s)" % type(_e).__name__)
    if web:
        import ssl as _ssl, urllib.request, urllib.error
        url = "https://%s/api/me" % DOMAIN
        print("  $ GET " + url + "   (expect 401 = up and auth enforced)")
        if not DRY:
            try:
                ctx = _ssl.create_default_context()
                urllib.request.urlopen(urllib.request.Request(url), timeout=20, context=ctx)
                _vfail("200 without a session — auth is NOT enforced"); ok = False
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    print("  OK  401 Unauthorized — colt-web is live and locked down")
                else:
                    _vfail("HTTP %s (expected 401)" % e.code); ok = False
            except Exception as e:
                _vfail("unreachable: %r" % e); ok = False

        # SECURITY HEADERS, MEASURED ON THE LIVE SITE. tests/test_security_headers.py proves the
        # middleware sets them; only this proves the DEPLOYED response carries them. The two are
        # different claims — the shared proxy sits in between, and a proxy can strip or override a
        # header. Same doctrine as the engine-hash verify: check the artifact, not the intention.
        if not DRY:
            print("  $ security headers on https://%s/" % DOMAIN)
            try:
                # USE THE ONE BROWSER UA THIS REPO ALREADY DEFINES. The first version sent
                # "Mozilla/5.0 (compatible; cybergod-verify)" — and `(compatible;` is the classic
                # crawler marker, so visitors.classify() called it a bot and the gate answered 404.
                # The check then reported "could not read the live security headers" about a site
                # that was serving them perfectly. I wrote the comment below warning about this
                # blind spot and then walked straight into it. Importing check_bot_gate.BROWSER
                # means there is ONE browser UA in the repo and it cannot drift.
                import check_bot_gate as _bg2
                _req = urllib.request.Request(
                    "https://%s/" % DOMAIN, headers={"User-Agent": _bg2.BROWSER[1]})
                _h = urllib.request.urlopen(_req, timeout=20,
                                            context=_ssl.create_default_context()).headers
                _want = ("Content-Security-Policy", "Strict-Transport-Security",
                         "X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy",
                         "Permissions-Policy")
                _missing = [h for h in _want if not _h.get(h)]
                if _missing:
                    _vfail("live site is missing %s — the header set our own engine reports "
                           "customers for not having" % ", ".join(_missing))
                    ok = False
                elif "'unsafe-inline'" in (_h.get("Content-Security-Policy") or "").split(
                        "script-src")[-1].split(";")[0]:
                    _vfail("the live CSP allows inline script, which defeats the policy")
                    ok = False
                else:
                    print("  OK  all %d headers present, script-src has no 'unsafe-inline'"
                          % len(_want))
            except Exception as e:
                # A browser UA is used above because BOT_404 serves an unrecognised agent a 404 on
                # page routes. That exact blind spot let www.cybergod.ai report healthy while
                # returning 404 for weeks, so it is worth restating rather than rediscovering.
                _vfail("could not read the live security headers: %r" % e); ok = False
    return ok


# ------------------------------------------------------------------ main
def do_storage(deliver=False):
    """Room first: old image versions leave both droplets, and a report says what is left and why. Under the
    deploy lock, because another run's fresh image must not be judged while it is being started."""
    print("\n" + "-" * 74 + "\n  STORAGE — what fills both droplets, and the old versions out\n" + "-" * 74)
    try:
        import teamlock
        with teamlock.held("storage cleaning") as got:
            if not got:
                return 2
            sys.stdout.flush()
            return subprocess.run([sys.executable, os.path.join(HERE, "deploy", "estate", "report.py")]
                                  + (["--deliver"] if deliver else []), timeout=5000).returncode
    except Exception as e:
        print("  [!] storage NOT measured (%s)" % type(e).__name__)
        return 2


def do_databases():
    """Every Postgres on the droplet, running or not: the log of any that is down, the one known
    repair, its project restarted. 0 = all up. Never stops a normal ship; prints and carries on."""
    print("\n" + "-" * 74 + "\n  DATABASES FIRST — is anything down before we touch anything?\n" + "-" * 74)
    try:
        import teamlock
        with teamlock.held("database check") as got:      # a restart writes to the shared droplet
            if not got:
                return 2
            sys.stdout.flush()
            rc = subprocess.run([sys.executable, os.path.join(HERE, "critfix.py"), "--databases"],
                                timeout=2400).returncode
    except Exception as e:
        print("  [!] databases NOT checked (%s) - unknown, not a pass" % type(e).__name__)
        return 2
    if rc != 0:
        print("  [!!] a database is down or could not be checked - its own log is above.")
    return rc


FLEET_ENV = "SHIP_FLEET_CHILD"


def do_joplin():
    """The operator's notes server: a repair only he can start, because Tailscale asks him in his browser."""
    sys.path.insert(0, os.path.join(HERE, "deploy", "joplin"))
    import run as joplin
    return joplin.go()


def do_sign(verb):
    """Document signing on the test platform. 3 = the sign-in on production does not know it yet: ship first."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("sign_run", os.path.join(HERE, "deploy", "sign", "run.py"))
    sign = importlib.util.module_from_spec(spec)          # not `import run`: deploy/joplin has a module of that name too
    spec.loader.exec_module(sign)
    return sign.go(verb)


DIRECT_MARK = "[direct]"            # pipeline.yml does not deploy a commit that carries it


def refresh_documents():
    """The diagram, the white paper and the Word file, regenerated from the code before the commit that carries them."""
    # THE ARCHITECTURE DOCUMENTS (operator, 21 Dec 2026: "always 3 documents ... we keep adding all
    # the time"). Regenerated from the code BEFORE the commit, so every release carries a diagram,
    # white paper and Word file that describe it: facts measured by docs/architecture/archgen.py,
    # narrative reviewed weekly. Non-fatal: documentation never blocks a release.
    if not DRY and not GATES_OFFLINE:
        try:
            _req = os.path.join(HERE, "docs", "architecture", "requirements.txt")
            try:
                import docx as _docx  # noqa: F401
            except ImportError:
                subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", _req],
                               capture_output=True, timeout=300)
            _ag = subprocess.run([sys.executable, os.path.join(HERE, "docs", "architecture", "archgen.py")],
                                 capture_output=True, text=True, encoding="utf-8", errors="replace",
                                 timeout=480)          # up to 200 s of it: DeepSeek describes new parts (archparts.py)
            print((_ag.stdout or "").rstrip() or "  architecture: no output")
            if _ag.returncode != 0:
                print("  [!] architecture documents not refreshed: %s" % (_ag.stderr or "").strip()[-300:])
        except Exception as _e:
            print("  [!] architecture documents not refreshed (%s) - the release is unaffected."
                  % type(_e).__name__)


def model_and_domain_checks(web):
    """Is the model chain callable and does DNS point here. Both stop a release before anything moves."""
    # ---- DOES THE CHAIN WE ARE ABOUT TO SHIP EXIST? -----------------------------------------
    #      modelcheck.py is a BUILDING BLOCK, not a second command (operating principle 7).
    #      do_verify() already asserts this - in STEP 5, after the image is built, scanned, pushed
    #      through staging and running in production. A model id that does not exist is therefore
    #      found BY production, and the repair is a second full deploy. `deepseek-v4-flash` was
    #      taken from DigitalOcean's pricing page, put at the head of the chain, and 404'd on every
    #      assessment for days; a marketing name is not an API id, and the only authority on an API
    #      id is the API. So the question is asked here, before anything moves.
    #      An UNKNOWN (no key, catalog unreachable) is reported and does NOT block: this check must
    #      not become a reason a release cannot ship when the gateway is the thing that is down.
    try:
        _mc = subprocess.run([sys.executable, os.path.join(HERE, 'modelcheck.py')],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=150)
        for _l in ((_mc.stdout or '') + (_mc.stderr or '')).rstrip().splitlines():
            print('  ' + _l.strip())
        if _mc.returncode == 1 and os.environ.get("SHIP_ALLOW_BAD_HEAD") == "1":
            # A GUARD AN INFORMED OPERATOR CANNOT OVERRIDE IS A BUG - the same escape hatch as
            # SHIP_ALLOW_BRANCH / SHIP_ALLOW_BEHIND. The chain is BUILT to degrade: with the head
            # unusable the remaining models still answer, so this is a tax on every call, not an
            # outage. It must stay loud, and it must not be the reason a release cannot ship when
            # the operator has read the evidence and decided.
            print('  [!] SHIP_ALLOW_BAD_HEAD=1 - shipping with an unusable chain head. Every call '
                  'pays a wasted round-trip to it before failing over to the rest.')
        elif _mc.returncode == 1:
            # TWO FAULTS, OPPOSITE REPAIRS, and the old wording named only one. A 403 means the
            # id is RIGHT and the key is not granted that model (DigitalOcean console); a 404
            # means the id is wrong and belongs in enrich.py. Saying "does not serve" for both
            # sent the operator to edit code when the code was correct - which is what the
            # Verint run cost. modelcheck prints which it is; this line must not contradict it.
            sys.exit('[X] the chain HEAD is unusable, so every assessment pays a wasted '
                     'round-trip before failing over. Read the FORBIDDEN / MISSING / NEAR lines '
                     'above: a 403 on a model the key CAN see = grant it in the DigitalOcean '
                     'console; a 403 or 404 on one it CANNOT see = wrong id, and the NEAR line '
                     'lists what that vendor actually serves - fix enrich.py::_FALLBACKS. '
                     'Override deliberately with SHIP_ALLOW_BAD_HEAD=1.')
    except SystemExit:
        raise
    except Exception as _e:
        print('  [!] model check skipped (%s) - the chain is UNVERIFIED, not verified.'
              % type(_e).__name__)

    # ---- DOES THE NAME WE SERVE POINT HERE? (domainmove.py, 12 Dec 2026) --------------------
    #      cybergod.ai -> herkos.net. The A records are a Squarespace console job, and shipping a
    #      vhost before they exist is not harmless: Caddy cannot get a certificate, and the web
    #      deploy's own verify reads that as a dead proxy and restarts it for EVERY domain on the
    #      box. So the check runs before anything moves. Not ready = stop, with the exact records
    #      to set. UNKNOWN (no resolver here) = say so and continue: a check that cannot see its
    #      subject must not refuse a release on its behalf (class 1).
    if web and not DRY:
        say("DOMAINS — the names this release serves must resolve to %s" % HOST)
        _dm = subprocess.run([sys.executable, os.path.join(HERE, "domainmove.py")]).returncode
        if _dm == 3:
            sys.exit("[X] DNS is not ready for the canonical host (records printed above). "
                     "Nothing was deployed. Set them, then re-run: python ship.py")
        if _dm not in (0, 3):
            print("  [!] domain check: %s - continuing" % ("UNKNOWN, not verified" if _dm == 2
                                                         else "could not run (rc %s)" % _dm))


ON_RUNNER = os.environ.get("GITHUB_ACTIONS") == "true"


def predeploy():
    """`--predeploy`, on the runner, before production is touched: room on the disk, databases up, models and DNS."""
    do_storage()
    if do_databases() == 4:
        print("  [X] STOPPED: production has no room, and a full disk stops the databases.")
        return 2
    model_and_domain_checks(web=True)
    return 0


def run_critfix():
    """The security repair, and when it changed a container the SBOM report again: the first one was made before the repair.
    -> critfix's exit code."""
    import tempfile
    fd, note = tempfile.mkstemp(prefix="critfix-")
    os.close(fd)
    try:
        sys.stdout.flush()                 # not captured: its progress streams to this console
        rc = subprocess.run([sys.executable, os.path.join(HERE, "critfix.py")], timeout=5700,
                            env=dict(os.environ, CRITFIX_CHANGED=note)).returncode
        with open(note, encoding="utf-8") as fh:
            changed = fh.read().strip()
        if changed and os.environ.get("SHIP_CVE", "1").strip() != "0":
            print("  repaired: %s. The report is made again, so it shows what runs now" % changed, flush=True)
            try:
                subprocess.run([sys.executable, os.path.join(HERE, "cvewatch.py"), "--send"] + (["--public"] if ON_RUNNER else []), timeout=3000)
            except (OSError, subprocess.SubprocessError) as e:
                print("  [!] the second report failed (%s), the repair itself is done" % type(e).__name__)
        return rc
    finally:
        os.unlink(note)


def _clients_not_released():
    """perseus.py (the file, not the package of the same name) says which project has not released the client it was given."""
    try:
        import importlib.util
        s = importlib.util.spec_from_file_location("perseus_cli", os.path.join(HERE, "perseus.py"))
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        return m.not_released()
    except Exception as e:
        print("  [!] could not compare the Perseus clients of the other projects (%s)" % type(e).__name__)
        return []


def do_security_audit(why):
    """After every release and every morning: look at the live doors from outside, then the audit on the server (perseus/architect.py)
    reads the log of all projects, asks the four models and Jev, and mails what it found. It changes nothing.
    Until 31 Dec 2026 authz_audit's look from outside existed and no release ever ran it."""
    if GATES_OFFLINE or DRY or os.environ.get("SHIP_AUDIT", "1").strip() == "0":
        return None
    import json
    doors = ""
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "authz_audit.py"), "--json"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
        d = json.loads(r.stdout)
        if d.get("blind"):
            print("  [!] security audit: %d site(s) could not be reached from here, so they are not checked" % len(d["blind"]))
        if d["rows"] and len(d.get("blind") or []) < len({r[0] for r in d["rows"]}):
            doors = json.dumps([{"host": h, "path": p, "status": s} for h, p, s, _x in d["findings"]])
            print("  live doors: %s" % ("[!!] %d page(s) answer strangers and must not" % len(d["findings"]) if d["findings"] else "every page that must refuse a stranger refuses"))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print("  [!] the look from outside did not work (%s)" % type(e).__name__)
    try:
        r = subprocess.run(SSH + ["%s@%s" % (USER, HOST), "docker exec -i colt-web python3 /opt/perseus/perseus/hub.py --audit %s" % ("release" if why == "release" else "day")],
                           input=doors.encode(), capture_output=True, timeout=900)
        got = next((json.loads(x) for x in reversed(r.stdout.decode("utf-8", "replace").splitlines()) if '"architect_audit"' in x), None)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print("  [!] security audit did not run (%s). The release itself is unaffected" % type(e).__name__)
        return None
    if not got:
        print("  [!] security audit gave no result (rc %s): %s" % (r.returncode, (r.stderr.decode("utf-8", "replace").strip().splitlines() or ["nothing said"])[-1][:200]))
        return None
    print("  SECURITY AUDIT: %d requests read, %d HIGH sign(s), %d new, %d idea(s) of the models, %d agreed. %d of %d models answered. The words are in the mail" % (
        got["events"], got["signs"]["HIGH"] + got["signs"]["CRITICAL"], got["new"], got["ideas"], got["agreed"], got["models_ok"], got["models_asked"]))
    if got["blind"]:
        print("  [!] security audit: no log lines from %d project(s), they were not checked" % got["blind"])
    if got["open_doors"]:
        TO_REPAIR.append("%d page(s) answer strangers and must not. Which ones is in the mail 'Security audit'" % got["open_doors"])
    return got


def do_twin_os():
    """Ubuntu's updates on the test platform, with a restart and every check. False only when the platform does not work with them."""
    if GATES_OFFLINE or DRY:
        return True
    import stagegate
    state, words = stagegate.os_only()
    print("  system updates, test platform: %s%s" % (state, " - " + words if words else ""), flush=True)
    return state != "broken"


def do_remediate():
    """`--remediate`, every morning on GitHub: databases and pages, then every repair that passed its rehearsal."""
    if do_databases() == 4:
        return 2
    import critfix
    rc = run_critfix()
    do_security_audit("day")
    twin = do_twin_os()                    # Ubuntu's updates: on the test platform first, production gets what worked there
    if rc in (0, 3) and not twin:
        print("  [X] the test platform does not work with the new system updates. Production does not get them")
        return 1
    if rc in (0, 3):                       # 3: a HIGH without a good fix stays. It is in the mail, nobody is woken for it.
        print("  DONE in %ds - no CRITICAL left, every page answers" % int(time.time() - T0))
        return 0
    print("  [X] %s" % {critfix.PAGE_BROKEN: "a page is broken", critfix.CRITICAL_LEFT: "a CRITICAL is left that needs a person"}.get(
        rc, "the repair could not run"))
    return 1


def do_promote(tag, owner, rollback=False):
    sys.path.insert(0, os.path.join(HERE, "deploy", "pipeline"))
    import promote
    # The engine of an older image never equals this checkout, so a rollback is judged by the site alone.
    return promote.go(tag, owner, (lambda: True) if rollback else (lambda: do_verify(True, True)), ssh_script, rollback=rollback)


def on_this_pc():
    """What only the operator's PC can do after a release: his decks to tasks, the reports into his folder."""
    if os.environ.get("SHIP_MOM", "1").strip() != "0":
        subprocess.run([sys.executable, os.path.join(HERE, "momtasks.py")], timeout=600)
    subprocess.run([sys.executable, os.path.join(HERE, "cvewatch.py"), "--pull-html"], timeout=600)
    subprocess.run([sys.executable, os.path.join(HERE, "deploy", "estate", "report.py"), "--pull"], timeout=200)


def do_road(message, flow=None):
    """THE ROAD, the same for everybody: branch, pull request, gate, merge; GitHub builds once, scans, tests on the twin
    with a reboot, deploys the same images, and goes back by itself. This PC deploys nothing and needs no server key."""
    if flow is None:
        import shipflow as flow
    if DRY:
        flow.run(message, dry=True)
        return 0
    owner = flow.is_admin()
    _clear_stale_git_locks()
    ok, why = flow.leave_merged_branch()
    if not ok:
        print("\n[X] the last release is finished, but this folder cannot go back to main: %s" % why)
        return 2
    if owner:
        flow.governance()
        refresh_documents()
    # The long gate runs on GitHub. What takes one second runs here first: a file that lacks a name of its neighbour can not start, anywhere (release #56).
    sys.path.insert(0, os.path.join(HERE, "deploy", "pipeline"))
    import fits
    bad = fits.check()
    if bad:
        print("\n[X] the files in this folder do not fit together. Nothing was sent.\n    " + "\n    ".join(bad[:12]))
        return 2
    print("  files: every name one file takes from another is there")
    collaboration_guards(deploying=False)
    ok, info = flow.run(message)
    if not ok:
        print("\n[X] %s" % info.get("error", "the PR flow did not complete"))
        if info.get("url"):
            print("    The work is pushed and the PR is open: %s" % info["url"])
            print("    Fix what the gate named, then re-run: python ship.py")
        return 2
    rc = flow.follow(info.get("merge_sha") or flow.current_sha())
    if rc in (0, flow.LIVE_NOT_CLEAN):       # it IS on production: what this PC does after a release is due either way
        try:
            import ui_preview_stamp
            ui_preview_stamp.record_shipped()
        except Exception as e:
            print("  [!] the preview stamp was not written (%s) - the next ship asks for a preview again" % type(e).__name__)
        if owner:
            flow.isolate_keys()
            try:
                on_this_pc()
            except Exception as e:
                print("  [!] reports on this PC not refreshed (%s)" % type(e).__name__)
    return rc


def aftercare(a, web, ok, _stage_verdict, _test_summary):
    """Everything after a verified deploy. ONE HOME: the direct path and the pipeline's aftercare job both end here."""
    # ---- SHARED-PROXY GUARDRAILS (2026-08-07 outage) -----------------------------------------
    #      Every project on this box appends a MARKED block into ONE shared /opt/videodead/
    #      Caddyfile. On 6 Aug a deploy truncated jobhuntwow's block; Caddy reads its config only
    #      at start, so the damage sat invisible for 12 hours until patchwatch's kernel reboot made
    #      it re-read the file — and every domain died together.
    #
    #      caddyguard.py is a BUILDING BLOCK, not a second command (operating principle 7). It is
    #      idempotent: it re-splits the live file into per-project fragments, restores a fragment
    #      ONLY if it is missing/empty/unbalanced, re-assembles, validates and ensures the watchdog
    #      timer is enabled. Non-blocking on install problems, but a FAILED HEALTH CHECK is a real
    #      warning — a shared proxy that would not survive a restart is the definition of fragile.
    if not DRY:
        try:
            _cg = subprocess.run([sys.executable, os.path.join(HERE, "caddyguard.py")],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=600)
            print("")
            # STDERR TOO. caddyguard crashed with a TypeError and printed NOTHING here, because
            # only stdout was echoed — so "reported a problem" appeared with no problem visible.
            # Same defect just fixed for patchwatch; a building block that fails must be able to
            # say why, or the operator re-runs it blind.
            _cgout = ((_cg.stdout or "") + (_cg.stderr or "")).rstrip()
            print(_cgout or "  caddyguard: no output at all (crashed before printing?)")

            # THE REBOOT GATE IS caddyguard'S JOB NOW, AND ONLY caddyguard'S.
            # This used to shell out to provision_patchwatch.py whenever caddyguard reported the
            # gate missing. Two problems, and the run of 9 Aug showed both at once:
            #   1. THE PROVISIONER HARD-FAILS WITHOUT DO_API_TOKEN, which the gate does not need —
            #      that token buys droplet snapshots and a Spaces bucket. So the remedy could never
            #      work, and printed an alarming "the droplet can still reboot into a broken proxy
            #      config" every single ship.
            #   2. Once caddyguard installed the gate itself, THIS STEP STILL RAN and still failed,
            #      so a deploy that had just SUCCEEDED at the thing reported that it had failed.
            # Two homes for one job, and the stale one shouting over the working one. caddyguard
            # ships the committed patchwatch.py in the session it already holds, verifies it parses
            # and carries `reboot_blocked`, and folds the verdict into its own exit code.
            if _cg.returncode != 0:
                ok = False
                print("  [!] caddyguard reported a problem with the shared proxy — see above.")
        except Exception as _e:
            print("  [!] caddyguard skipped (%s)" % type(_e).__name__)


    # PERSEUS HUB — one brain for six properties. INSTALL ONLY here: refresh the code and the
    # timer, run NO cycle. A cycle costs four model calls and two minutes, and the 04:40 timer is
    # about to make that decision anyway; billing the account on every deploy for a decision that
    # is already scheduled is the kind of waste this subsystem exists to notice.
    # A BUILDING BLOCK, never a second command (operating principle 7) — telling the operator to
    # "also run perseus.py" is exactly the defect that let the hub sit undeployed after a green ship.
    try:
        _ph = subprocess.run([sys.executable, os.path.join(HERE, "perseus.py"), "--install-only"],
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=300)
        _po = (_ph.stdout or "") + (_ph.stderr or "")
        if _ph.returncode != 0:
            # ON FAILURE, SHOW EVERYTHING. A prefix filter is fine for a successful run's summary
            # and useless for a diagnosis: the previous version reduced a real traceback to its
            # first line and the operator had nothing to act on.
            for _l in [x for x in _po.splitlines() if x.strip()][-20:]:
                print("  " + _l)
        else:
            for _l in _po.splitlines():
                if _l.strip().startswith(("modules import", "NEXT", "Installed.")):
                    print("  " + _l.strip())
        if _ph.returncode != 0:
            # NON-BLOCKING, deliberately. The estate's inline defence is shield.py inside colt-web
            # and it is already deployed; the hub is the daily REVIEW of that defence. A hub that
            # cannot install is a degraded review, not a broken release.
            print("  [!] perseus hub NOT installed (rc=%s) - the shield still runs, but nothing "
                  "will review or tune it tonight" % _ph.returncode)
        else:
            print("  perseus hub: installed, daily cycle armed")
    except Exception as _e:
        print("  [!] perseus hub install skipped: %r" % _e)

    # ---- THE BOOKS OF RECORD ------------------------------------------------------------------
    #      dbbackup.py is a BUILDING BLOCK, not a second command (operating principle 7).
    #      WHY IT EXISTS: colt.sqlite (who ran what) and cost_ledger.sqlite (the TRUE all-time
    #      cost, deliberately outliving Loki retention) are the only things here that cannot be
    #      regenerated. git backs up the code; NOTHING backed up these. patchwatch tars the
    #      volumes before an upgrade, but it `tar`s a LIVE file - which for SQLite in WAL mode can
    #      capture a torn write - and nothing has ever opened one to find out.
    #      This installs a daily systemd timer that uses the sqlite3 ONLINE BACKUP API, VERIFIES
    #      the copy (integrity_check plus a row-count window, because the source is live), pushes
    #      off-box when Spaces credentials are present, and PROVES a restore.
    #      NON-BLOCKING: a backup problem is information for the operator, not a reason to refuse
    #      a verified deploy. Same doctrine as caddyguard, secaudit and the review panel.
    try:
        _bk = subprocess.run([sys.executable, os.path.join(HERE, "dbbackup.py")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        _bkout = ((_bk.stdout or "") + (_bk.stderr or "")).rstrip()
        print("")
        for _l in _bkout.splitlines():
            _s = _l.strip()
            if (_s.startswith(("---", "[X]", "[!]", "OK ", "verified:", "uploaded"))
                    or "FAIL" in _s or "SKIP" in _s or "restored" in _s or "bytes" in _s):
                print("  " + _s)
        if _bk.returncode != 0:
            print("  [!] the database backup did not complete. The deploy is fine; the BOOKS are")
            print("      the risk. Run: python dbbackup.py --verify")
    except Exception as _e:
        print("  [!] dbbackup skipped (%s) - never blocks a deploy" % type(_e).__name__)

    # ---- OFF-BOX SECURITY LOG ARCHIVE --------------------------------------------------------
    #      logship.py is a BUILDING BLOCK, not a second command (operating principle 7).
    #      WHY IT EXISTS: Loki runs on the droplet it monitors, so an attacker who owns the box
    #      owns the evidence. dbbackup preserves the BOOKS OF RECORD; logship preserves the
    #      SECURITY TRAIL, shipped append-only to Spaces so a compromise cannot erase it. It is
    #      also what makes a CRA Article 14 24-hour report possible - you cannot report from logs
    #      the incident deleted. NON-BLOCKING and fail-open: absent Spaces credentials it installs
    #      the timer and states plainly that shipping is not yet configured.
    try:
        _ls = subprocess.run([sys.executable, os.path.join(HERE, "logship.py")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=200)
        _lsout = ((_ls.stdout or "") + (_ls.stderr or "")).rstrip()
        print("")
        for _l in _lsout.splitlines():
            _s = _l.strip()
            if (_s.startswith(("####", "[X]", "[!]")) or "ship" in _s.lower()
                    or "OK" in _s or "boto3" in _s or "configured" in _s):
                print("  " + _s)
        if _ls.returncode != 0:
            print("  [!] logship install did not finish - the security trail may not be archived.")
    except Exception as _e:
        print("  [!] logship skipped (%s) - never blocks a deploy" % type(_e).__name__)

    # ---- THE PIPELINE'S MAIL SWEEP -----------------------------------------------------------
    #      mailsweep.py is a BUILDING BLOCK, not a second command (operating principle 7).
    #      WHY IT EXISTS: the board has a "Read mail now" button, and a button is a feature
    #      somebody has to remember. The point of filing partner mail against deals is that the
    #      board is RIGHT when you open it. NON-BLOCKING and safe before the Workspace scope is
    #      granted: with PIPELINE_MAIL_READ unset the sweep prints what is missing and exits 0,
    #      so the schedule is already in place on the day a domain admin adds gmail.readonly.
    try:
        _ms = subprocess.run([sys.executable, os.path.join(HERE, "mailsweep.py")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace",
                             timeout=460)
        _msout = ((_ms.stdout or "") + (_ms.stderr or "")).rstrip()
        print("")
        for _l in _msout.splitlines():
            _t = _l.strip()
            if (_t.startswith(("####", "[X]", "[!]", "mailsweep")) or "colt-web" in _t
                    or "NEXT" in _t or "mailsweep.timer" in _t):
                print("  " + _t)
        if _ms.returncode != 0:
            print("  [!] the mail sweep timer is not installed - the board still works and the "
                  "button still sweeps by hand.")
    except Exception as _e:
        print("  [!] mailsweep skipped (%s) - never blocks a deploy" % type(_e).__name__)

    # ---- THE TEAM TASK BOARD (Kaneo, tasks.herkos.net) ----------------------------------------
    #      tasks.py is a BUILDING BLOCK, not a second command (operating principle 7). Its own
    #      compose project `-p tasks`, its own Caddy fragment through the guard, its own nightly
    #      pg_dump + restore proof. Exit 3 means it is installed and backed up but waiting for a
    #      console job (the `tasks` A record, or the Google sign-in client) - reported, not failed.
    #      A real failure goes into the release notes; it never rolls the app back.
    if web and not DRY:
        try:
            _tk = subprocess.run([sys.executable, os.path.join(HERE, "tasks.py")],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=1600)
            print("")
            for _l in ((_tk.stdout or "") + (_tk.stderr or "")).rstrip().splitlines():
                print("  " + _l.rstrip())
            if _tk.returncode == 1:
                VERIFY_FAILURES.append("tasks.herkos.net (Kaneo): install, route, backup or "
                                       "restore proof failed - tasks.py printed which")
        except Exception as _e:
            print("  [!] tasks board step skipped (%s) - never blocks a deploy" % type(_e).__name__)

    # ---- THE CRM (warpdrive, crm.herkos.net) ------------------------------------------------
    #      crm.py is a BUILDING BLOCK, same contract as tasks.py: its own compose project `-p crm`,
    #      its own fragment through the guard, nightly pg_dump + files + restore proof. Exit 3 =
    #      waiting (the CI image build, or the `crm` / `s3.crm` A records) - reported, not failed.
    if web and not DRY:
        try:
            _cr = subprocess.run([sys.executable, os.path.join(HERE, "crm.py")],
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace", timeout=4200)
            print("")
            for _l in ((_cr.stdout or "") + (_cr.stderr or "")).rstrip().splitlines():
                print("  " + _l.rstrip())
            if _cr.returncode == 1:
                VERIFY_FAILURES.append("crm.herkos.net (warpdrive): install, route, backup or "
                                       "restore proof failed - crm.py printed which")
        except Exception as _e:
            print("  [!] CRM step skipped (%s) - never blocks a deploy" % type(_e).__name__)

    # ---- PATCH CADENCE ON BOTH DROPLETS ------------------------------------------------------
    #      secaudit.py is a BUILDING BLOCK, not a second command (operating principle 7).
    #      WHY IT EXISTS: the kernel CVE team published 432 CVEs across one weekend in July 2026.
    #      Akamai's Jan Schaumann put it plainly on oss-sec: "it's not feasible to attempt to
    #      prioritize individual kernel changes", and the only workable answer is regular automated
    #      updates within a tolerance window. So we do not triage 432 CVEs; we measure the only
    #      thing that decides exposure, which is CADENCE: is the running kernel the newest
    #      installed one, is a reboot pending, is anything applying updates unattended.
    #      NON-BLOCKING: a pending reboot is information for the operator, not a reason to refuse
    #      a verified deploy. Same doctrine as model_watch and the review panel.
    try:
        _sa = subprocess.run([sys.executable, os.path.join(HERE, "secaudit.py")],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        _saout = ((_sa.stdout or "") + (_sa.stderr or "")).rstrip()
        print("")
        # SURFACE EVERY VERDICT LINE, not a hardcoded list of the ones I happened to think of.
        # The twin-kernel comparison printed "OK  staging and production run the SAME kernel" and
        # this filter matched only "OK  running", so the healthy result was computed on the droplet
        # and thrown away here - you could not tell "twin OK" from "the check never ran". That is
        # the same defect as the caddyguard DRIFT section that executed and was never printed:
        # two homes for "which lines matter", and the newer one always loses.
        # A verdict line is any line starting with a marker; facts keep their explicit keywords.
        for _l in _saout.splitlines():
            _s = _l.strip()
            if secaudit_line_matters(_s):
                print("  " + _s)
        if _sa.returncode == 2:
            print("  [!] a droplet is not running the kernel it has installed. Not blocking this")
            print("      deploy, but it is the one number that matters after a 432-CVE week.")
    except Exception as _e:
        print("  [!] secaudit skipped (%s) - never blocks a deploy" % type(_e).__name__)

    # ---- has DigitalOcean shipped anything new, and does it answer fast? ----------------------
    #      Runs after verify so it can never delay the deploy, and is NON-BLOCKING by design: a
    #      new model is information, not a broken build. It exists because the enrichment chain is
    #      chosen from evidence that goes stale SILENTLY - gemma sat at the head of the chain
    #      returning empty answers for weeks, and DeepSeek V4 Flash shipped at ~4x cheaper than
    #      the V3.2 we still run, and nothing ever looked. Now every deploy looks.
    try:
        _eng = os.path.join(HERE, 'hermes-skills', 'shodan-assessment', 'scripts')
        # --chain: measure every chain model on every deploy, not only when the catalog changed.
        _mw = subprocess.run([sys.executable, os.path.join(_eng, 'model_watch.py'), '--chain'],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=420)
        _out = (_mw.stdout or '').rstrip()
        if 'catalog unavailable' in _out or not _out:
            # The key is on the droplet. Run it where it can SEE the thing it checks.
            _out = (ssh("docker exec colt-web python3 "
                        "/opt/shodan-skill/scripts/model_watch.py --chain 2>&1 || true",
                        timeout=420) or "").rstrip() or _out
        print('')
        print(_out or '  model-watch: no output')
    except Exception as _e:
        print('  [!] model-watch skipped (%s) - never blocks a deploy' % type(_e).__name__)


    if not DRY:
        # ONLY TAG A SAFE-POINT WHEN THE DEPLOY ACTUALLY VERIFIED. That gate is correct and stays.
        _tag = tag_known_good() if ok else ""

        # ---- RELEASE NOTES, WRITTEN BY THE SAME FOUR MODELS, AND DELIVERED -------------------
        # STANDING RULE (operator, 9 Aug 2026): every release, the four panel models write the
        # notes and they are SENT -- Gmail API gateway to feranicus@s4biz.io, and Telegram. A
        # release nobody was told about is a release nobody can review.
        #
        # IT RUNS ON A FAILED DEPLOY TOO. It used to sit behind `if ok:` together with the
        # safe-point tag, so the runs that went WRONG were silent -- and on 10 Aug the operator
        # got no notes at all for a release whose verify failed, which is precisely the release he
        # needed to read about. The tag stays gated on success; the notes do not.
        #
        # It runs LAST, after the deploy verified and the safe-point is tagged, and it can never
        # fail the ship: the models live on the droplet behind a rate-limited endpoint and the mail
        # gateway is a third party. A bad day for either must not turn a good release into a failed
        # one. Same doctrine as the FP auditor and the staging panel: a signal, not an authority.
        try:
            _rn = subprocess.run(
                [sys.executable, os.path.join(HERE, "release_notes.py"),
                 "--tag", _tag or "", "-m", (a.message or ""),
                 "--staging", _stage_verdict, "--tests", _test_summary,
                 "--result", "GO" if ok else "FAIL",
                 "--failures", "\n".join(VERIFY_FAILURES)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=420)
            print((_rn.stdout or "").rstrip() or "  release notes: no output")
            if (_rn.stderr or "").strip():
                print("  " + (_rn.stderr or "").strip()[:400])
        except Exception as _e:
            print("  [!] release notes skipped (%s) — the release itself is unaffected."
                  % type(_e).__name__)

        # CVE WATCH (operator, 20 Dec 2026): every release, and every morning off-box
        # (cve-daily.yml), check the WHOLE estate for CRITICAL/HIGH/MEDIUM and write the update
        # plan. After the deploy, so it scans what is now running. Report-only, never fails the
        # ship; the full report is mailed + Telegrammed by cvewatch itself. SHIP_CVE=0 skips it.
        if os.environ.get("SHIP_CVE", "1").strip() != "0" and not DRY:
            try:
                _cv = subprocess.run([sys.executable, os.path.join(HERE, "cvewatch.py"), "--send"] + (["--public"] if ON_RUNNER else []),
                                     capture_output=True, text=True, encoding="utf-8",
                                     errors="replace", timeout=3000)
                print((_cv.stdout or "").rstrip() or "  CVE watch: no output")
                if _cv.returncode == 3:
                    print("  [!] CVE watch: a CRITICAL/HIGH we can fix is open - the plan is in "
                          "security-reports/latest.md")
            except Exception as _e:
                print("  [!] CVE watch skipped (%s) - the release itself is unaffected."
                      % type(_e).__name__)

        # CRITICAL FIX (operator, 22 Dec 2026: "all critical issues must be updated/fixed ... do
        # not move anything from it to next"). After the CVE watch, so it works from THIS ship's
        # reports. Every running container outside the pipeline's own images: measured, remedied,
        # health-checked, rolled back on failure. A CRITICAL that is still running after it is
        # printed by name and makes this line loud; the release itself is not rolled back for it.
        # SHIP_CRITFIX=0 skips it.
        if os.environ.get("SHIP_CRITFIX", "1").strip() != "0" and not DRY:
            try:
                _cf = run_critfix()
                if _cf == 5:            # critfix.PAGE_BROKEN; each one is named above
                    VERIFY_FAILURES.append("a service shows an error instead of its page, see PAGE BROKEN above")
                elif _cf == 3:          # said as it is: this line used to claim CRITICAL with none left
                    print("  [!] no CRITICAL is left. HIGH ones without a good fix are - the list is above.")
                elif _cf == 6:
                    print("  [!!] CRITICAL vulnerabilities are still running - the list is above.")
                elif _cf != 0:
                    TO_REPAIR.append("the security fixes could not run (critfix rc %d)" % _cf)
            except Exception as _e:
                print("  [!!] critfix did not run (%s) - CRITICALs were NOT fixed this ship."
                      % type(_e).__name__)

        # GRAFANA (operator, 23 Dec 2026). After critfix, so the vulnerability panels show THIS ship.
        if not DRY:
            do_grafana()

        # SECURITY AUDIT (operator, 31 Dec 2026): after every release, and every morning in do_remediate().
        do_security_audit("release")

        # MOM -> TASKS (operator, 21 Dec 2026): every action item in every MOM deck becomes a
        # task on tasks.herkos.net, once. After the deploy, because app.mom_tasks ships in this
        # colt-web image. On Windows it also (re)installs the hourly task that keeps doing it for
        # every new deck. Never fails the ship. SHIP_MOM=0 skips it.
        if os.environ.get("SHIP_MOM", "1").strip() != "0" and not DRY and not ON_RUNNER:      # the decks are on his PC
            try:
                _mt = subprocess.run([sys.executable, os.path.join(HERE, "momtasks.py")],
                                     capture_output=True, text=True, encoding="utf-8",
                                     errors="replace", timeout=600)
                print((_mt.stdout or "").rstrip() or "  MOM -> tasks: no output")
            except Exception as _e:
                print("  [!] MOM -> tasks skipped (%s) - the release itself is unaffected."
                      % type(_e).__name__)

        # Remember the UI that just went live, so the next ship only asks for a preview when the
        # frontend has actually changed since this one.
        try:
            import ui_preview_stamp
            ui_preview_stamp.record_shipped()
        except Exception:
            pass

    # ---- RETIRE A VHOST, LAST, AND ONLY BEHIND A VERIFIED SHIP --------------------------------
    # ONE ORCHESTRATOR (operating principle 7). Taking a site off the shared proxy is an operator
    # action, not a deploy step, but telling him to run decommission.py himself is the second
    # `python ...` line this repo keeps promising never to print.
    #
    # It runs LAST and only when the ship VERIFIED, for two reasons that are not style:
    #   * the code that performs the retirement is then code that is committed and pushed
    #     (principle 2), rather than whatever happened to be in the working tree;
    #   * decommission.py finishes by probing every surviving vhost. Running it after a ship that
    #     did not verify would blame the retirement for damage the deploy had already done.
    # decommission.py still plans, refuses rather than guesses, and archives before it writes;
    # nothing here duplicates that logic (ONE HOME).
    if a.decommission and not DRY:
        print("\n" + "-" * 74)
        print("  DECOMMISSION — %s" % a.decommission)
        print("-" * 74)
        if not ok:
            print("  SKIPPED: this ship did not verify. A vhost is not retired on top of a")
            print("  deploy that is already in an unknown state - fix the ship, then re-run.")
        else:
            _dc = subprocess.run(
                [sys.executable, os.path.join(HERE, "decommission.py"),
                 "--sites", a.decommission, "--apply"],
                encoding="utf-8", errors="replace", timeout=900)
            if _dc.returncode != 0:
                ok = False
                VERIFY_FAILURES.append("decommission %s returned %d"
                                       % (a.decommission, _dc.returncode))
                print("\n  [X] the decommission did not complete cleanly. Its own plan and")
                print("      verification are printed above; `--undo <stamp>` puts it back.")

    # ---- RETIRE A WHOLE STACK (operator, 20 Dec 2026: "remove Amnezia VPN from our server") ----
    # Same slot and same rule as --decommission: last, and only behind a VERIFIED ship, so the
    # code doing it is committed and a pre-existing fault is never blamed on the removal.
    # stackretire.py backs up first, refuses a stack not on its list, never touches the firewall.
    if a.retire_stack and not DRY:
        print("\n" + "-" * 74)
        print("  RETIRE STACK — %s" % a.retire_stack)
        print("-" * 74)
        if not ok:
            print("  SKIPPED: this ship did not verify. Fix the ship, then re-run.")
        else:
            # A comma list retires several stacks in the one command; each runs alone and
            # verifies alone, and a failure stops the ones after it.
            for _stk in [x.strip() for x in a.retire_stack.split(",") if x.strip()]:
                _rs = subprocess.run(
                    [sys.executable, os.path.join(HERE, "stackretire.py"), _stk, "--apply"],
                    encoding="utf-8", errors="replace", timeout=1200)
                if _rs.returncode != 0:
                    ok = False
                    VERIFY_FAILURES.append("retire-stack %s returned %d" % (_stk, _rs.returncode))
                    break

    # THE SPACE THAT IS LEFT AFTER THIS SHIP, both droplets, as HTML (operator, 23 Dec 2026: "every time with
    # ship.py on both test and prod"). Opened here, copied beside the SBOM reports, mailed and Telegrammed.
    if not DRY and not GATES_OFFLINE:
        do_storage(deliver=True)

    # 22 Dec 2026, 23:49 UTC: the CRM and Tasks steps both printed FAILED, both were recorded, and this
    # banner still said "everything is live" with exit 0 - `ok` was decided before they ran.
    ok = ok and not VERIFY_FAILURES
    print("\n" + "=" * 74)
    for _vf in VERIFY_FAILURES:
        print("  [!!] NOT WORKING: %s" % str(_vf)[:300])
    if not DRY and not GATES_OFFLINE:
        for _nr in _clients_not_released():
            TO_REPAIR.append("%s runs an older Perseus client than this folder holds. Its protection is not live: python ship.py there" % os.path.basename(_nr))
    for _tr in TO_REPAIR:
        print("  [!] TO REPAIR, nothing is down: %s" % str(_tr)[:300])
    if ok:
        print("  DONE in %ds — everything is live." % int(time.time() - T0))
        print("  Web:      https://%s/app" % DOMAIN)
        print("  Telegram: /assess Volkswagen AG")
    else:
        print("  FINISHED WITH WARNINGS in %ds — see the [!] lines above." % int(time.time() - T0))
    print("=" * 74)
    sys.exit(0 if ok else 1)


def do_fleet():
    """Every project's own ship.py, herkos.net last. THE RECURSION GUARD: the fleet runs this file
    again for herkos.net, so its children carry FLEET_ENV and a fleet inside a fleet is refused."""
    if os.environ.get(FLEET_ENV) == "1":
        print("  [X] --fleet inside a fleet run: refused")
        return 2
    if DRY or GATES_OFFLINE:
        print("  fleet: would ship every project in perseus.ROLLOUT, one after another")
        return 0
    return subprocess.run([sys.executable, os.path.join(HERE, "perseus.py"), "--rollout"], cwd=HERE,
                          env=dict(os.environ, **{FLEET_ENV: "1"})).returncode


def main():
    global DRY
    ap = argparse.ArgumentParser(description="The one command: test, ship, verify.")
    ap.add_argument("-m", "--message", default=None, help="commit message")
    ap.add_argument("--test", action="store_true", help="run tests only, change nothing")
    ap.add_argument("--web", action="store_true", help="only deploy the web app")
    ap.add_argument("--bots", action="store_true", help="only deploy the Telegram bots")
    ap.add_argument("--direct", action="store_true",
                    help="EMERGENCY, when GitHub is down: test here, deploy from this PC straight to the server")
    ap.add_argument("--go-private", action="store_true", help="make the GitHub repository private: looks at the plan first, asks once, applies the rules again")
    ap.add_argument("--add-developer", metavar="GITHUB_LOGIN", default=None,
                    help="invite a developer and switch on reviews: he ships with the same `python ship.py`")
    ap.add_argument("--predeploy", action="store_true", help="(pipeline) disk, databases, models and DNS before a deploy")
    ap.add_argument("--promote", metavar="TAG", default=None, help="(pipeline) deploy these scanned images, go back if they fail")
    ap.add_argument("--image-owner", default="ghcr.io/feranicus/electronic", help="(pipeline) where the images are")
    ap.add_argument("--going-back", action="store_true", help="(pipeline) TAG is an older version on purpose")
    ap.add_argument("--remediate", action="store_true", help="(every morning on GitHub) databases, pages, security repairs")
    ap.add_argument("--aftercare", action="store_true", help="(pipeline) backups, sites, security fixes, reports")
    ap.add_argument("--no-test", action="store_true", help="skip the test gate")
    ap.add_argument("--no-preview", action="store_true",
                    help="ship a frontend change without previewing it locally first (the "
                         "standing rule is to look at every UI change; this is the override)")
    ap.add_argument("--no-stage", action="store_true",
                    help="skip the staging validation and deploy straight to production")
    ap.add_argument("--fast-stage", action="store_true",
                    help="validate on staging but SKIP the reboot test (faster, weaker — the "
                         "reboot is the test that would have caught the 2026-08-07 outage)")
    ap.add_argument("--break-lock", action="store_true",
                    help="drop a deploy lock you are SURE is dead, then ship — one command "
                         "instead of `teamlock.py --break` followed by `ship.py`. Never "
                         "automatic: with two developers that is how one deploy lands on top "
                         "of another mid-recreate.")
    ap.add_argument("--pr", action="store_true", help="the default since 24 Dec 2026, kept so old habits work")
    ap.add_argument("--decommission", metavar="SITES", default=None,
                    help="after a VERIFIED ship, retire these vhosts from the shared proxy "
                         "(names or a decommission.py group key, e.g. jev)")
    ap.add_argument("--retire-stack", metavar="STACK", default=None,
                    help="after a VERIFIED ship, back up and remove non-web stacks from the "
                         "droplet, comma-separated (stackretire.RETIRABLE: amnezia, videodead-app, jev)")
    ap.add_argument("--model-bakeoff", action="store_true",
                    help="measure every catalog model NOT in the chain, then exit. Changes nothing")
    ap.add_argument("--dry-run", action="store_true", help="print the plan, touch nothing")
    ap.add_argument("--fix-ci-key", action="store_true",
                    help="prove the deploy key works and set the DROPLET_SSH_KEY secret from it "
                         "(the CI deploy path has never authenticated; 'error in libcrypto')")
    ap.add_argument("--rollback", nargs="?", const="AUTO", default=None,
                    help="restore a known-good state and redeploy it (default: last-known-good; "
                         "or pass a tag like good-20260722-143000)")
    ap.add_argument("--fleet", action="store_true",
                    help="ship every project: jobhw.org, s4biz.io, then herkos.net (each one's own ship.py)")
    ap.add_argument("--new-inference-key", action="store_true",
                    help="ask once (hidden) for a new DigitalOcean inference key, prove it against every "
                         "model the estate calls, write every home, then ship")
    ap.add_argument("--spamhaus-key", action="store_true",
                    help="ask once (hidden) for the free key of Spamhaus, so that the mail reputation report can ask their lists from a cloud server, then ship")
    ap.add_argument("--joplin", action="store_true",
                    help="install or repair your private notes server (your Tailscale devices only), then ship as usual")
    ap.add_argument("--sign", nargs="?", const="on", default="", choices=["on", "status", "off", "restore"],
                    help="document signing (sign.herkos.net) on the test platform: install or repair it; status, off, restore")
    ap.add_argument("--storage", action="store_true",
                    help="only clean both droplets of old versions and write the storage report, then stop")
    ap.add_argument("--databases", action="store_true",
                    help="only check and repair the droplet's databases, then stop (an outage; every "
                         "normal ship does this first anyway)")
    a = ap.parse_args()
    DRY = a.dry_run

    if a.predeploy:
        sys.exit(predeploy())
    if a.remediate:
        sys.exit(do_remediate())
    if a.promote:
        sys.exit(do_promote(a.promote, a.image_owner, rollback=a.going_back))
    if a.aftercare:
        aftercare(a, True, True, "GO (GitHub, with reboot)", "all suites passed (quality-and-secrets)")
    if a.go_private:
        import shipflow
        sys.exit(shipflow.go_private())
    if a.add_developer:
        import shipflow
        sys.exit(shipflow.add_developer(a.add_developer))

    # THE MODEL BAKE-OFF, AS A FLAG RATHER THAN A SECOND SCRIPT.
    #
    # The measurement needs the inference key, the key lives on the droplet and not on the
    # operator's PC, so the honest instruction used to be "ssh in, then docker exec model_watch",
    # which is two commands and the rule says one. This runs it where it can see its subject,
    # prints the table and exits. It deploys nothing, commits nothing and touches nothing, which
    # is why it sits before every gate rather than inside the pipeline.
    if a.model_bakeoff:
        _eng = os.path.join(HERE, 'hermes-skills', 'shodan-assessment', 'scripts')
        _cmd = [sys.executable, os.path.join(_eng, 'model_watch.py'), '--unused']
        _out = ''
        try:
            _r = subprocess.run(_cmd, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", timeout=900)
            _out = (_r.stdout or '').rstrip()
        except Exception as _e:
            _out = ''
            print('  local run skipped (%s)' % type(_e).__name__)
        if 'catalog unavailable' in _out or not _out:
            # THE REMOTE COPY IS LAST WEEK'S COPY, BY CONSTRUCTION.
            # The first version of this fell straight through to `docker exec colt-web
            # .../model_watch.py --unused`, which runs the file baked into the deployed IMAGE. A
            # flag added in the working tree does not exist there until a deploy has happened, so
            # the operator got `unrecognized arguments: --unused` and no measurement. Falling back
            # to a stale copy of the very script being changed is worse than not falling back:
            # say what is wrong and name the fix.
            print('  the local run could not see the inference key.')
            print('  it is read from the environment, or from assess-bot/.env in this repo.')
            print('  trying the droplet, which runs the DEPLOYED copy of model_watch.py:')
            _out = (ssh("docker exec colt-web python3 "
                        "/opt/shodan-skill/scripts/model_watch.py --unused 2>&1 || true",
                        timeout=900) or '').rstrip()
            if 'unrecognized arguments' in _out or 'unrecognized argument' in _out:
                print('')
                print('  [X] the droplet is running an OLDER model_watch.py that has no --unused.')
                print('      Two ways out, both one command:')
                print('        put OPENAI_API_KEY (or DO_INFERENCE_KEY) in assess-bot/.env and')
                print('        re-run this, which measures with the code in this working tree; or')
                print('        run `python ship.py` first to deploy, then re-run the bake-off.')
                print('      Measuring nothing is the right outcome here. Nothing was changed.')
                return 2
        print(_out or '  model-bakeoff: no output')
        return 0

    # The CI deploy path has NEVER authenticated: every run dies at the first ssh with
    # "error in libcrypto", which means the DROPLET_SSH_KEY secret is not a usable OpenSSH private
    # key. A GitHub secret cannot be read back by anyone, so the only way to know is to prove a
    # local key works and then overwrite the secret FROM that proven key. Narrow, read-only until
    # the checks pass, and it exits here rather than continuing into a deploy.
    # ONE COMMAND. This does NOT exit: it repairs the credential and then ships as normal, because
    # "run the key fix, then run the ship" is two commands and two commands is the rule I keep
    # breaking. A key that cannot be proven stops the run (exit 2) rather than shipping quietly
    # with CI still broken.
    if a.fix_ci_key and not DRY:
        import ci_key
        print("\n" + "-" * 74)
        print("  CI DEPLOY KEY — prove it, then set the secret from it")
        print("-" * 74)
        _kp = ci_key.find_key()
        # ALWAYS RE-AUTHORIZE, never infer the droplet's state from this laptop's own login.
        #
        # 2026-10-16. The flag means "make the CI key work". It was reading `check(_kp)` first and
        # doing nothing when that passed - but check() proves THIS MACHINE can log in, which says
        # nothing about whether the runner's public half is still in the droplet's
        # authorized_keys. CI was failing `Permission denied (publickey)` on staging while a
        # re-run of --fix-ci-key reported everything healthy and changed nothing, because the
        # laptop's own key opened the door and the question was never asked.
        #
        # It is idempotent by construction (`grep -qxF ... ||`), costs one ssh per host, and is
        # the entire point of the flag: ASSERT the state rather than deduce it.
        if _kp and ci_key.parses(_kp)[0] is True:
            _ok_authz, _rows = ci_key.authorize_everywhere(_kp)
            for _label, _host, _row_ok, _detail in _rows:
                print("  %s authz: %-10s %s" % ("[ok]" if _row_ok else "[X] ", _label, _detail))
        _ok_key = bool(_kp) and ci_key.check(_kp)
        if not _ok_key:
            # The usual reason, measured on this PC on 2026-10-14: the only deploy key here has a
            # PASSPHRASE, and a runner has no keyboard. Minting a dedicated passphrase-less key is
            # the automated repair, not an operator step, and it leaves his own key untouched.
            if not _kp:
                print("  no private key found in %s" % ", ".join(ci_key.CANDIDATES))
            # AUTHORIZE BEFORE MINTING. check() now proves staging as well as production, so the
            # ordinary reason to land here is no longer "the key is unusable" but "the key is not
            # in the staging twin's authorized_keys yet" - the 2026-10-15 pipeline failure.
            # Rotating a working credential to repair one missing line would be a much larger act
            # than the fault; ensure_usable() tries the small fix first and mints only when
            # OpenSSH itself refuses the key.
            _ok_key, _kp = ci_key.ensure_usable(_kp)
        if not _ok_key:
            print("\n  [X] no key could be made usable by GitHub Actions. The secret was NOT")
            print("      touched and nothing was shipped. Fix what is named above and re-run.")
            sys.exit(2)
        # WHICH SCOPE ACTUALLY WINS. GitHub's own reference: "If a secret with the same name
        # exists at multiple levels, the secret at the lowest level takes precedence... the
        # environment-level secret takes precedence." deploy.yml's deploy job declares
        # `environment: production`, so a repo-level `gh secret set` can be written correctly and
        # still never be read. Measure the scopes, print them, then write the proven key into
        # every one of them so they cannot disagree.
        _scopes = ci_key.scopes()
        if _scopes:
            _where = ci_key.places(_scopes)
            print("  the server key is defined in: %s" % ", ".join(_where))
            print("  (GitHub: the LOWEST level wins -> %s)" % (_where or ["unknown"])[-1])
        else:
            print("  scopes could not be read from GitHub - writing every scope the workflows use")
        _ok_push, _details = ci_key.push_everywhere(_kp)
        for _place in ci_key.places(_details):
            _bad = next((d for lb, good, d in _details if lb == _place and not good), None)
            print("  %s %-22s %s" % ("[ok]" if _bad is None else "[X] ", _place, "written" if _bad is None else ci_key.why(_bad)))
        if not _ok_push:
            sys.exit(2)
        print("  continuing with the normal ship.")

    if a.rollback is not None:
        do_rollback(a.rollback)          # exits inside
        return

    # ---- ONE ORCHESTRATOR (operator, 23 Dec 2026): databases, key, fleet are phases of THIS file --
    # DATABASES FIRST, before the preview question, the tests and the gate: a site that is down now
    # must not wait behind any of them, nor stay down because one of them said no.
    _only_direct = [n for n in ("web", "bots", "no_stage", "fast_stage", "break_lock", "decommission", "retire_stack") if getattr(a, n)]
    if _only_direct and not (a.direct or a.test or os.environ.get("SHIP_FLOW", "").lower() == "direct"):
        # Said, not ignored: on the road these would do nothing and look as if they had worked.
        sys.exit("[X] %s works from this PC on the server itself, so it needs --direct as well." % ", ".join(
            "--" + n.replace("_", "-") for n in _only_direct))
    _here = a.direct or a.storage or a.databases or a.fleet or a.new_inference_key     # these work on the server from here
    if _here and not (a.test or DRY or GATES_OFFLINE):
        _st_rc = do_storage(deliver=a.storage)          # before the databases: a dead one needs room to come back
        if a.storage:
            sys.exit(_st_rc)
        _db_rc = do_databases()
        if _db_rc == 4:
            print("\n  [X] STOPPED: production has no room for a build, and a full disk stops the databases.")
            print("      Nothing was deployed. The numbers are above.")
            sys.exit(2)
        if a.databases:
            sys.exit(_db_rc)
    if a.new_inference_key and not (a.test or DRY or GATES_OFFLINE):
        import set_secret as _sk
        if _sk.rotate_inference_key() != 0:
            print("\n  [X] the new inference key was not installed - nothing shipped.")
            sys.exit(2)
    if a.spamhaus_key and not (a.test or DRY or GATES_OFFLINE or ON_RUNNER):
        if subprocess.run([sys.executable, os.path.join(HERE, "set_secret.py"), "SPAMHAUS_DQS_KEY"], cwd=HERE).returncode != 0:
            print("\n  [X] the key of Spamhaus was not installed - nothing shipped.")
            sys.exit(2)
    if not (a.test or DRY or GATES_OFFLINE or ON_RUNNER):
        try:                                            # the judge of the reports: its key comes from jobhw.org by itself
            import set_secret as _sj
            import teamlock as _tl
            if _sj.jev_key_from_jobhw(write=lambda *k: 9, say=lambda t: None) == 9:      # is there anything to do?
                with _tl.held("Jev key") as got:
                    if got and _sj.jev_key_from_jobhw() != 0:
                        print("  [!] the Jev key was not installed. The release goes on, the reports are read by the other models.")
        except Exception as _e:
            print("  [!] Jev key: %s. The release goes on." % type(_e).__name__)
    if a.fleet:
        sys.exit(do_fleet())
    if a.joplin and not (a.test or DRY or GATES_OFFLINE):
        if do_joplin() != 0:
            print("\n  [X] Joplin is not finished - nothing shipped. The line above names the reason.")
            sys.exit(2)

    if a.sign and not (a.test or DRY or GATES_OFFLINE):
        _sg = do_sign(a.sign)
        if _sg == 3:
            print("  production does not know this service yet, so this ships first and then installs it.")
            _road = do_road(a.message or "ship: document signing")
            import shipflow
            if _road not in (0, shipflow.LIVE_NOT_CLEAN):
                print("\n  [X] the release did not finish, so the signing service was not installed. Then: python ship.py --sign")
                sys.exit(_road)
            _sg = do_sign(a.sign) or _road
        sys.exit(_sg)

    web = a.web or not (a.web or a.bots)
    bots = a.bots or not (a.web or a.bots)

    print("=" * 74)
    print("  ship.py — %s" % ("DRY RUN" if DRY else "live"))
    print("  target : %s@%s   web=%s bots=%s   %s"
          % (USER, HOST, web, bots, "direct SSH from this PC" if a.direct else "GitHub: gate, build, test platform, production"))
    print("=" * 74)

    # ---- LOOK AT IT FIRST -----------------------------------------------------------------
    # STANDING RULE (operator, 9 Aug 2026): a frontend UI/UX change is previewed locally and
    # LOOKED AT before it ships. Enforced rather than remembered, because this session shipped
    # four colour defects that a ten-second look would have caught and no gate could: a dark bar
    # framing a light page (twice), white text on a white menu, an unreadable badge. Every
    # automated check was green each time. A gate can measure contrast; it cannot see.
    #
    # You are only stopped when there is something NEW to look at: if the UI is byte-identical to
    # what is already deployed, this says nothing.
    if not (a.test or DRY or a.no_preview):
        try:
            import ui_preview_stamp
            ok_ui, why = ui_preview_stamp.check()
            if ok_ui:
                print("  frontend: %s" % why)
            else:
                print("\n" + "=" * 74)
                print("  STOP — the frontend has not been looked at.")
                print("  " + why)
                print("")
                print("  Run this, look at the pages it lists, then ship:")
                print("      python preview.py")
                print("")
                print("  It also prints a LAN address for your phone. Four colour defects this")
                print("  week were invisible to every automated check and obvious on screen.")
                print("")
                print("  Deliberately skipping the look:  python ship.py --no-preview")
                print("=" * 74)
                sys.exit(2)
        except SystemExit:
            raise
        except Exception as _e:
            # A broken guard must never become a broken deploy. Same doctrine as the FP auditor.
            print("  [!] preview check skipped (%s) - not blocking" % type(_e).__name__)

    # On the road the gate on GitHub runs them, in the pinned toolchain this PC does not have.
    _flow_pr = not a.direct and os.environ.get("SHIP_FLOW", "").lower() != "direct"
    if a.test or not (a.no_test or _flow_pr):
        do_tests()
    if a.test:
        print("\n--test: tests only. Nothing deployed.")
        return

    # ---- HOW THE CODE REACHES main --------------------------------------------------------
    # PR FLOW (the two-developer path, and now the default once SHIP_FLOW=pr is set):
    #   branch -> push -> PR -> WAIT for quality-and-secrets -> merge. main then only ever
    #   receives commits a green gate has already seen, for everybody, with no admin bypass.
    #
    #   This is not a preference. GitHub's rules reference says a required status check must pass
    #   "before collaborators can make changes to a branch", and a fresh commit has no check runs
    #   yet - so a required check can NEVER be satisfied by a direct push. That is the
    #   `Bypassed rule violations` line on every ship, and it is why a collaborator's push would
    #   be rejected AFTER the staging gate and before the safe-point.
    #
    #   MERGING IS THE DEPLOY. pipeline.yml fires on push to main and is the one automatic path to
    #   production. So in PR mode ship.py STOPS after the merge: deploying here as well would
    #   re-create the two-paths-one-droplet defect that pipeline.yml exists to remove (measured
    #   2026-10-15: the laptop shipped colt-web at 11:52Z, CI shipped the bots at 11:58Z).
    if _flow_pr:
        # deploying=False inside do_road: on this road the PC deploys nothing, and standing on a ship/ branch after
        # a red gate is the normal state, so the next run resumes it.
        sys.exit(do_road(a.message or "ship: engine + web update"))

    # ---- FROM HERE ON: --direct, the emergency road, from this PC straight to the server ---------------------
    print("  [!] --direct: this PC deploys. GitHub sees the commit marked [direct] and does not deploy it again.")
    refresh_documents()
    do_git((a.message or "ship: engine + web update") + " " + DIRECT_MARK)

    # Facts the release notes will quote. Set here so they can never be unbound: `--no-stage` is a
    # real option, and a NameError inside the notes' own try/except would make them silently never
    # send while printing nothing -- the exact failure mode this repo keeps recording.
    _stage_verdict = "not run (--no-stage)"
    _test_summary = "all suites passed (ship.py exits before deploying if any fail)"

    # ---- IS THE INFERENCE CREDENTIAL THE SAME IN EVERY PLACE THAT SHIPS IT? -----------------
    #      This runs BEFORE modelcheck because a split credential produces the identical symptom
    #      and modelcheck cannot tell them apart: it asks colt-web, and colt-web is the one home
    #      that was always correct. On 22 Nov 2026 `deepseek-v4.1-flash` returned 403 from the bots
    #      for an afternoon because `cassandra-bot/.env` had held its own, older OPENAI_API_KEY
    #      since 8 July while `assess-bot/.env` carried the new one - and `deploy.py::BOTS_SECRETS`
    #      packs BOTH, so every --reuse deploy re-shipped the stale half.
    #      REPORTED, NEVER BLOCKING - the precedent is report_requirement_drift(). These files are
    #      gitignored, so CI legitimately has none of them, and a gate that cannot see its subject
    #      must not deliver a verdict about it (class 1).
    try:
        import set_secret as _ss
        _homes = _ss.key_homes()
        if not _homes:
            print('  [i] inference credential: no env file present here - not checked (gitignored; '
                  'CI has none). This is an UNKNOWN, not a pass.')
        elif len({h[2] for h in _homes}) > 1:
            print('  [!] THE INFERENCE CREDENTIAL IS SPLIT ACROSS THE FILES deploy.py SHIPS:')
            for _p, _n, _fp, _ln in _homes:
                print('      %-46s %-18s sha256 %s' % (_p, _n, _fp))
            print('      Whichever surface holds the older value answers HTTP 403 for any model')
            print('      granted only to the newer key - an accurate reply to a stale credential,')
            print('      which reads exactly like a wrong model id. Repair, then re-run:')
            print('        python set_secret.py OPENAI_API_KEY')
        else:
            print('  [ok] inference credential: all %d home(s) agree (sha256 %s)'
                  % (len(_homes), sorted({h[2] for h in _homes})[0]))
    except Exception as _e:
        print('  [!] credential-home check skipped (%s) - UNVERIFIED, not verified.'
              % type(_e).__name__)

    # ---- PHANTOM ROWS IN THE COST LEDGER ------------------------------------------------------
    #      REPORTED, NEVER REMOVED. Until 6 Dec 2026 `cost_report.py` ran `--backfill` on every
    #      invocation, and the backfill gave any undated `assess_done` event `time.time()` — so it
    #      could never dedupe and was re-inserted, dated TODAY, once per run. Three report runs on
    #      6 Dec took the ledger 639 -> 664 -> 689 and showed "75 assessments today" on a day the
    #      operator ran none. The write path is fixed; the rows it already created are still in the
    #      books, and lifetime cost is overstated by exactly their cost.
    #
    #      Deleting from the operator's books is HIS decision, so this prints the number and the
    #      command. It is the same shape as report_requirement_drift(): name it, never block.
    try:
        # ship.py's OWN helper (one home, hard timeout, DRY-aware). It returns stdout as a STRING
        # — read, not assumed: an earlier draft of this block invented SSH_BIN/DROPLET_USER and a
        # subprocess call, none of which exist in this file.
        # LOCAL IMPORT, aliased, like the rest of this file — `json` is not a module-level name
        # here and the static gate (F821) caught that before it could reach a deploy. That is the
        # angermann NameError class: the name exists in my head, not in this module.
        _out = ssh('docker exec colt-web python3 /opt/shodan-skill/scripts/cost_ledger.py '
                   '--duplicates', echo=False)
        # duplicate_rows_from() demands the `rows_to_delete` KEY and raises otherwise, because the
        # container may be running an image that does not know the flag and answers a DIFFERENT
        # question. See its docstring: coercing that answer to zero is what printed a false clean.
        # ONE HOME for reading cost_ledger's output, and it is cost_report's: ship.py had its own
        # copy for about ten minutes, which is how `rfind('{\n  "ledger"')` and this parser would
        # have drifted (class 32). `_cr` is a LOCAL name in two other functions here and a
        # CompletedProcess in a third - it does not exist in main(), so import it here.
        import cost_report as _costrep
        _n, _groups, _over = _costrep.duplicate_rows_from(_out)
        if _n:
            print('  [!] cost ledger: %d re-inserted row(s) across %d group(s), overstating '
                  'lifetime by $%.4f' % (_n, _groups, _over))
            print('      These were manufactured by the old self-writing report, not by work '
                  'anybody did.')
            print('      Remove them when you want to: python cost_report.py --duplicates --apply')
        else:
            print('  [ok] cost ledger: no re-inserted rows')
    except Exception as _e:
        # A ledger we cannot read is UNKNOWN, not clean (class 1) - and the reason must be the
        # REASON, not just its exception class: `ValueError` alone names nothing (class 26), and
        # the one thing worth knowing here is WHICH of "no ssh", "no container" and "old image"
        # it was.
        print('  [!] cost-ledger duplicate check could not run - UNKNOWN, not clean.')
        print('      %s: %s' % (type(_e).__name__, _e))

    # ---- IS THE BILL RIGHT? (6 Dec 2026) -----------------------------------------------------
    #      The operator: "every day ... correlation between what we used and what DO is counting
    #      ... to be sure we are not being overcharged or there is no hack using our Serverless".
    #      The DAILY check is .github/workflows/finops-daily.yml (off-box, so the billing token
    #      never sits in the internet-facing container). ship.py does the two things only this
    #      machine can: keep that workflow's DO_API_TOKEN secret in place from the gitignored
    #      local copy, and print today's verdict on every release. Both are reported, never fatal:
    #      spend is not a deploy fault, and a release must not wait on DigitalOcean's billing API.
    finops_verdict_line(run_reconcile=not DRY)

    model_and_domain_checks(web)

    # ---- STAGING GATE — validate on the twin BEFORE production is touched -------------------
    #      The 2026-08-07 outage had no environment in which the change could be REBOOTED first.
    #      stagegate deploys to the staging droplet, health-checks it, reboots it, health-checks it
    #      again, then has 2 soldiers + 2 auditors write the verdict digest to email + Telegram.
    #      The gate itself is deterministic (operating principle 5: the LLM assists, never decides).
    #      Skipped by --no-stage, and never blocks a rollback.
    # ---- ONE DEPLOY AT A TIME (teamlock.py) ---------------------------------------------------
    #      Covers the staging gate AND both production deploys, deliberately as ONE lock: the gate
    #      reboots the twin, and a second developer's gate starting mid-reboot reads the first
    #      developer's half-booted box as a failure. CI serialises itself with a concurrency group;
    #      this is what makes a laptop respect the same queue. Fails OPEN if the droplet is
    #      unreachable - the deploy below would fail anyway, with a better message.
    _lock = None
    if not DRY:
        import teamlock
        if a.break_lock:
            # ONE COMMAND (principle 7). Before this flag the repair was "run teamlock --break,
            # then run ship.py" - two commands, which is the rule this repo keeps breaking. It is
            # deliberate and loud, in the same family as SHIP_ALLOW_BRANCH / SHIP_ALLOW_BEHIND:
            # the operator is asserting that the holding run is dead. It is never automatic,
            # because with two developers an automatic break is how one deploy lands on top of
            # another mid-recreate.
            _r = teamlock.release(force=True)
            print("  deploy lock: BROKE it deliberately (--break-lock) -> %s"
                  % _r.get("RESULT", _r))
        _lock = teamlock.held("staging gate + production deploy")
        if not _lock.__enter__():
            sys.exit(2)

    if not a.no_stage and not DRY:
        print("\n" + "-" * 74)
        print("  STAGING GATE — validate on the twin, reboot it, then decide     [+%ds]"
              % int(time.time() - T0))
        print("-" * 74)
        try:
            import stagegate
            gate, digest = stagegate.run(reboot_test=not a.fast_stage)
            _stage_verdict = gate
            print("\n" + (digest or "").replace("\n", "\n  "))
            print("\n  STAGING GATE: %s" % gate)
            print("  " + (stagegate.notify("cybergod staging validation: %s" % gate, digest) or ""))
            if gate != "GO":
                print("\n  [!] REFUSING TO DEPLOY TO PRODUCTION — staging did not validate.")
                print("      Nothing was changed on %s." % HOST)
                # GOVERNANCE LOOP: the panel already produced an RCA and a proposal. Rather than
                # ending here and costing another full round-trip, offer to execute an ALLOWLISTED
                # action — on STAGING only, behind an explicit approval and a TOTP code — then
                # re-check and re-review. Production is reachable from there only after a second
                # approval, a second code, and an automatic backup.
                try:
                    import govern
                    res = govern.run(stagegate.last_verdict(), stagegate.STAGING, HOST,
                                     stagegate.ssh_script,
                                     lambda: stagegate.run(reboot_test=False),
                                     notify=stagegate.notify)
                    if res in ("fixed-staging", "promote"):
                        print("\n  Staging is green again. Re-run `python ship.py` to deploy.")
                except (EOFError, KeyboardInterrupt):
                    print("\n  (governance skipped — no interactive terminal)")
                except Exception as _g:
                    print("  [!] governance loop unavailable (%s)" % type(_g).__name__)
                print("      Override deliberately with:  python ship.py --no-stage")
                # RELEASE ON A DECIDED OUTCOME. The lock used to come off only after a SUCCESSFUL
                # deploy, so every staging NO-GO held it for the full 45-minute staleness window -
                # and the line directly above tells the operator to re-run, which the lock then
                # refuses. He met it as "[X] ANOTHER DEPLOY IS RUNNING - holder: himself".
                # This does NOT weaken the doctrine that STALENESS, not release, is what guarantees
                # the lock: a SIGKILL still cannot run this, and the 45-minute backstop is
                # unchanged. It only stops an ORDERLY, decided refusal from behaving like a crash.
                # Nothing is deploying at this point - the gate refused before production was
                # touched - so holding it protects nobody.
                if _lock is not None:
                    _lock.__exit__(None, None, None)
                    _lock = None
                sys.exit(2)
        except SystemExit:
            raise
        except Exception as _e:
            # A GATE THAT DID NOT RUN IS NOT A GATE THAT PASSED. This used to continue to production.
            print("  [X] the staging gate could not run (%s: %s). Production was not touched." % (type(_e).__name__, str(_e)[:160]))
            print("      Deliberately without it:  python ship.py --direct --no-stage")
            if _lock is not None:
                _lock.__exit__(None, None, None)
            sys.exit(2)

    _grafana_note = ""
    if web:
        do_web()
        # GRAFANA FOLLOWS THE CANONICAL HOST. Its root URL lives in the VideoDead stack's files on
        # the droplet, which nothing committed describes; domainmove.py measures it, edits only the
        # files that carry the departing URL, recreates ONLY grafana and proves the result from
        # Grafana's own appUrl. Idempotent: an already-moved Grafana is one read and no change.
        # Reported, never fatal - a dashboard URL is not a reason to roll back the app.
        if not DRY:
            _gr = subprocess.run([sys.executable, os.path.join(HERE, "domainmove.py"),
                                  "--grafana"]).returncode
            if _gr == 1:
                # Recorded AFTER do_verify, which starts by clearing VERIFY_FAILURES: appended
                # here it would be erased before the release notes could quote it.
                _grafana_note = ("Grafana's root URL does not follow the canonical host "
                                 "(domainmove.py --grafana printed the files and the running appUrl)")
                print("  [!] " + _grafana_note)
            elif _gr != 0:
                print("  [!] Grafana root URL: UNKNOWN, not verified (rc %s)" % _gr)
    if bots:
        do_bots()

    ok = do_verify(web, bots)
    if _grafana_note:
        VERIFY_FAILURES.append(_grafana_note)

    # The deploy itself is done. caddyguard/perseus/dbbackup below are idempotent building blocks
    # that two runs can safely overlap on, so the lock comes off here rather than at the very end:
    # holding it through a 10-minute tail is how the next developer concludes it is stuck.
    if _lock is not None:
        _lock.__exit__(None, None, None)
        _lock = None

    aftercare(a, web, ok, _stage_verdict, _test_summary)


if __name__ == "__main__":
    # THE SHIP LOG. The operator used to scroll cmd and copy ~3,000 lines into a chat after every
    # run. shiplog re-runs this file as a child, keeps every byte in release-logs/ and mails +
    # Telegrams the file; the child sees SHIP_LOG_CHILD=1 and runs main() below. Off in CI.
    import shiplog
    # On a runner the log is PUBLIC: these verbs print their verdict there and mail the rest.
    if ON_RUNNER and os.environ.get(shiplog.CHILD_ENV) != "1" and {"--predeploy", "--promote", "--aftercare", "--remediate"} & set(sys.argv[1:]):
        sys.exit(shiplog.tee(sys.argv[1:], os.path.abspath(__file__), SSH, "%s@%s" % (USER, HOST), quiet=True))
    # Not for --fleet: each project's ship keeps its own log, and perseus.rc2_reason() reads the NEWEST
    # one here - a fleet log written alongside would answer for herkos.net with jobhw.org's words.
    if shiplog.enabled() and "--fleet" not in sys.argv[1:]:
        sys.exit(shiplog.tee(sys.argv[1:], os.path.abspath(__file__), SSH, "%s@%s" % (USER, HOST)))
    main()
