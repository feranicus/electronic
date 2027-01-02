"""Cybergod.ai — Sales & Pre-Sales cyber-risk platform. FastAPI backend.

Turns the Telegram-bot logic into a web app:
  * colt_auth.Auth for zero-trust login (email + shared password + emailed 6-digit OTP),
    email used as the uid; success sets an httpOnly signed session cookie.
  * run_assessment.py driven as a subprocess; its stdout event lines are streamed to the
    browser over Server-Sent Events; decks (.pptx) are served as owner-scoped downloads.
  * cassandra assistant (DeepSeek + allowlisted live research) behind /api/assist.
  * serves the built SPA (webapp/frontend/dist) with SPA fallback.
"""
import subprocess, sys
import os
import shutil
import re
import json
import time
import uuid
import asyncio
import threading
from pathlib import Path

from fastapi import FastAPI, Request, Response, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (
    JSONResponse, StreamingResponse, FileResponse, HTMLResponse, PlainTextResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import store, assistant, brand
from .deep import runner as deep
from .auth import AUTH, make_session, read_session, session_since, email_ok, _log
# IMPORTED AFTER .auth ON PURPOSE: importing .auth is what puts the repo root (local dev) and /opt
# (container) on sys.path, so these two resolve in both places. Moving this line above it would
# work on the developer's machine and fail inside the image.
import colt_auth      # noqa: E402  — the shared gate: allow-list, admin list, password_ok
import user_store     # noqa: E402  — per-user credentials, shared with the Telegram bots
from .settings import (
    ENGINE, COMPLIANCE_ENGINE, JOBS_DIR, FRONTEND_DIST, SESSION_COOKIE, SESSION_MAX_AGE,
    SESSION_COOKIE_SECURE, CORS_ORIGINS,
)

# No public route list: attack agents read /openapi.json and /docs first. Our API guide is docs/API.md.
app = FastAPI(title="Herkos API", version="1.0.0", docs_url=None, redoc_url=None, openapi_url=None)

# PERSEUS SIDECAR — blocks what the hub published and reports every request to the
# shared event log, which is what makes this project visible in cybergod.ai ->
# Admin -> Fleet and what lets the ONE alerting brain page the operator about it.
# It holds no credentials and sends nothing itself. Wrapped because a defence that
# stops the site it protects is worse than no defence.
try:
    from . import perseus_client
    app.add_middleware(perseus_client.Middleware)
except Exception as _perseus_exc:  # never take the app down over telemetry
    print('PERSEUS SIDECAR NOT WIRED: %r' % (_perseus_exc,), flush=True)


# ---- visitor telemetry + security alerting -------------------------------------------------------
# One JSON event per request (ip/device/bot/status/ms) -> Loki -> Grafana "Visitor Log", and the same
# event feeds the alert rules (DDoS, scanners, IDOR probing, exfil). Detection only: it never blocks
# a request and never touches the firewall (Amnezia VPN shares this host).
try:
    from . import telemetry as _telemetry, alerts as _alerts

    def _session_user(request):
        try:
            tok = request.cookies.get(SESSION_COOKIE)
            return read_session(tok) if tok else ""
        except Exception:
            return ""

    _telemetry.install(app, _session_user)

    # AFTER telemetry ON PURPOSE. Starlette makes the LAST middleware added the OUTERMOST, so
    # this one wraps the telemetry middleware and therefore also decorates the 404s that the
    # shield and the bot gate return before the app is ever reached. Installed first, it would
    # have left every blocked-scanner response bare. Asserted by tests/test_security_headers.py.
    from . import security_headers as _sec
    _sec.install(app)

    # daily "who used the platform and what did they run" report -> ALERT_EMAIL at 07:00 UTC.
    # In-app task on purpose: no cron inside the container, no systemd unit on the droplet that would
    # drift out of this repo.
    from . import daily_report as _daily

    @app.on_event("startup")
    async def _start_daily_report():
        import asyncio as _aio
        _aio.create_task(_daily.scheduler())

    # SHIELD REVIEW — the same four models, out of band, on a timer. Same reasoning as the daily
    # report: an in-app asyncio task, so there is no cron in the container and no systemd unit on
    # the droplet to drift out of this repo. It NEVER touches a request; it reads what the
    # deterministic shield already did and proposes bounded threshold changes.
    @app.on_event("startup")
    async def _start_shield_panel():
        import asyncio as _aio

        # TWO LOOPS, AND SPLITTING THEM IS THE POINT.
        # The first version applied the operator's Telegram taps inside the SIX-HOURLY panel loop.
        # So he tapped "Hold 24h", the bot said "Applying", and the confirmation that anything had
        # actually happened could be six hours away. A button that reports success and then goes
        # quiet for a working day is worse than no button: the next time it matters he will not
        # trust it. Applying a decision is a small file read; deliberating with four models is
        # expensive. They do not belong on the same clock.
        async def _decisions_loop():
            every = max(5, int(os.environ.get("SHIELD_APPLY_EVERY_S", 20)))
            while True:
                await _aio.sleep(every)
                try:
                    from . import shield, shield_console
                    shield_console.apply_decisions(shield)
                except Exception as exc:
                    print('{"evt":"shield_apply_error","err":"%s"}' % repr(exc)[:160], flush=True)

        async def _panel_loop():
            every = max(3600, int(os.environ.get("SHIELD_REVIEW_EVERY_S", 21600)))
            while True:
                await _aio.sleep(every)
                try:
                    from . import shield, shield_panel
                    # Nothing happened, so there is nothing to review and no tokens to spend.
                    if not (shield.state().get("blocked") or shield.state().get("watching")):
                        continue
                    await _aio.get_event_loop().run_in_executor(None, shield_panel.main)
                except Exception as exc:                    # a review must never kill the app
                    print('{"evt":"shield_panel_error","err":"%s"}' % repr(exc)[:160], flush=True)

        async def _digest_loop():
            """The DAILY digest: attacks per day, and what we could NOT classify.

            This is a different question from the panel's. The panel reviews decisions the shield
            already made, so it only ever sees traffic the detector understands; a genuinely new
            technique scores nothing, is never blocked, never becomes evidence, and is invisible
            exactly because it is new. attack_digest.unknowns() looks at the other side of that
            line. Once a day is the right cadence: a new scanner family is not an hourly event,
            and the four models cost tokens.
            """
            hour = max(0, min(23, int(os.environ.get("DIGEST_HOUR", 7))))
            while True:
                now = time.gmtime()
                secs = ((hour - now.tm_hour) % 24) * 3600 - now.tm_min * 60 - now.tm_sec
                await _aio.sleep(secs if secs > 60 else secs + 86400)
                try:
                    from . import attack_digest as _ad
                    await _aio.get_event_loop().run_in_executor(None, _ad.send, None)
                except Exception as exc:
                    print('{"evt":"digest_error","err":"%s"}' % repr(exc)[:160], flush=True)

        async def _spend_loop():
            """AI SERVERLESS SPEND: is today unlike the last fortnight?

            A different question again from the cap. `llm_meter.DAILY_USD` is a wall that stops a
            runaway once the day has already cost $3; this asks whether something CHANGED, which on
            2026-09-01 was the question nobody could answer -- the spend was still small in absolute
            terms and had jumped hard against every previous day.

            It reads the DO account balance as well as our own meter, and that second source is the
            point: >96% of the tokens in that incident belonged to two model ids that appear in no
            configuration in this repository, so a watcher built only on what we meter would have
            reported a perfectly normal fortnight while the invoice tripled.
            """
            from . import spend_watch as _sw
            while True:
                await _aio.sleep(max(300, _sw.EVERY_S))
                try:
                    await _aio.get_event_loop().run_in_executor(None, _sw.run_once)
                except Exception as exc:
                    print('{"evt":"spend_watch_error","err":"%s"}' % repr(exc)[:160], flush=True)

        async def _fleet_loop():
            """DID A PROJECT GO DARK? Telegram, hourly, and only when the state CHANGES.

            The operator: "after implementing our security guardrails I do not get nothing on to my
            telegram from jev.best from jobhuntwow from polara". He was right, and the reason was
            that nothing was ever wired to tell him -- perseus_client was copied into those projects
            and imported by nothing, and it carries no telemetry in any case.

            EDGE-TRIGGERED, NOT LEVEL-TRIGGERED. A project that has been silent for a month must not
            page every hour: an alert that fires every time is how the one that matters gets read
            past, which this repository has already paid for with the roster warning and the 8/10
            bot-gate line. So the message is sent when a project ENTERS or LEAVES a bad state."""
            from . import fleet as _fl
            from . import notify as _nt
            seen, seen_ts = {}, int(time.time())
            # Has the fleet PAGE itself been working? Edge-triggered like everything else here: a
            # page that has been broken for a day must not re-page every five minutes, and a page
            # that comes back must say so. None = we have not observed it yet, so the first
            # observation never pages (a restart is not an incident).
            page_ok = None
            while True:
                await _aio.sleep(300)
                try:
                    # Scanners on the OTHER projects, using cybergod's own detector and its own
                    # Telegram credentials. No Markdown: an attacker chooses the path text, and one
                    # stray underscore makes Telegram reject the whole message.
                    seen_ts = await _aio.get_event_loop().run_in_executor(
                        None, _fl.watch, seen_ts, _nt.telegram)
                    st = await _aio.get_event_loop().run_in_executor(None, _fl.status)
                    changed = []
                    for p in st["projects"]:
                        was = seen.get(p["key"])
                        seen[p["key"]] = p["state"]
                        if was is not None and was != p["state"]:
                            changed.append("%s: %s -> %s" % (p["name"], was, p["state"]))
                    if changed:
                        _nt.telegram("FLEET STATE CHANGED\n" + "\n".join(changed) +
                                     "\n\nherkos.net/app/admin -> Fleet")
                    # THE PAGE CAME BACK. Only worth saying if we had reported it broken.
                    if page_ok is False:
                        _nt.telegram("FLEET PAGE RECOVERED\nherkos.net/app/admin -> Fleet is "
                                     "computing again.")
                    page_ok = True
                except Exception as exc:
                    print('{"evt":"fleet_watch_error","err":"%s"}' % repr(exc)[:160], flush=True)
                    # AND NOW IT SAYS SO. The Admin page was dead for three consecutive ships while
                    # this handler quietly printed one line into a log nobody was reading. An alert
                    # nobody gets is not an alert, and the operator found out by opening the page.
                    # Edge-triggered: it pages on the transition, never on the steady state.
                    if page_ok is not False:
                        try:
                            import traceback as _tb
                            _nt.telegram(
                                "FLEET PAGE IS BROKEN\n"
                                "herkos.net/app/admin -> Fleet cannot compute its status.\n\n"
                                + repr(exc)[:300] + "\n\n"
                                + "\n".join(_tb.format_exc().strip().splitlines()[-3:]))
                        except Exception:
                            pass
                    page_ok = False

        _aio.create_task(_decisions_loop())
        _aio.create_task(_panel_loop())
        _aio.create_task(_digest_loop())
        _aio.create_task(_spend_loop())
        _aio.create_task(_fleet_loop())
except Exception as _e:  # telemetry must never stop the app from booting
    print('{"evt":"telemetry_init","result":"error","err":"%s"}' % repr(_e)[:120], flush=True)

if CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in CORS_ORIGINS.split(",")] if CORS_ORIGINS != "*" else ["*"],
        allow_methods=["*"], allow_headers=["*"], allow_credentials=True,
    )


# ---------------- models ----------------
class BeginReq(BaseModel):
    email: str
    password: str


class VerifyReq(BaseModel):
    email: str
    code: str


class AssessReq(BaseModel):
    company: str
    lang: str = "en"          # coerced by doc_lang() to what the engine can render
    # EXPLICIT OPERATOR ASSERTION. Seeding a shared zone (gov.ru, co.uk) is declined by default
    # because it would imply a single owner for thousands of independent bodies — the budget.gov.ru
    # incident. A regulator or researcher may legitimately want exactly that, so they can say so,
    # and the run is then labelled a ZONE SURVEY rather than an assessment of one company.
    zone_survey: bool = False
    # Companies they took over, as the person knows them: "oldbank.com, Old Bank SA". A domain is
    # searched at once (a person said so), a name goes to the research of the deep pass.
    acquired: str = ""
    country: str = ""         # the country that matters most to the reader: searched first, and its own chapter in the report
    # "Is this company under attack right now?" A normal run opens its website; then it must not start (leaks.py).
    incident: bool = False


class RefineReq(BaseModel):
    # answers keyed by the clarify question's `maps_to` (clarify.py). The backend turns them into
    # run_assessment override flags — the frontend stays dumb, all parsing lives server-side.
    answers: dict = {}
    lang: str = "en"          # inherited from the parent run; the operator can also switch language


class ComplianceReq(BaseModel):
    company: str
    lang: str = "en"          # language of the compliance decks + HTML
    jurisdiction: str = ""    # "EU" | "CA" — WHICH REGIME SET is graded. Resolved through the
                              # engine's registry; an unknown value falls back to the EU set.


class ComplianceRefineReq(BaseModel):
    # answers keyed by compliance_clarify's `maps_to` (sector/size_band/sells_digital_products/...)
    answers: dict = {}
    lang: str = "en"
    jurisdiction: str = ""    # carried through the refine run, or the child re-grades against the
                              # WRONG regime set the moment the operator answers a question.


class AssistReq(BaseModel):
    message: str


class AdminUserReq(BaseModel):
    email: str
    password: str = ""        # blank -> the server generates one and returns it ONCE
    must_change: bool = True
    note: str = ""
    # EMPTY MEANS "do not decide" - the account gets the default role and no row is written, which
    # is not the same as somebody choosing `user`. The create form sends a value explicitly.
    role: str = ""


class ChangePwReq(BaseModel):
    current_password: str = ""
    new_password: str


# ---------------- session helpers ----------------
def _current_email(request: Request):
    tok = request.cookies.get(SESSION_COOKIE)
    return read_session(tok) if tok else None


def _require_email(request: Request) -> str:
    email = _current_email(request)
    if not email:
        raise HTTPException(status_code=401, detail="not authenticated")
    return email


def _must_change(email: str) -> bool:
    """Does this identity still owe us a password change?

    Read from the STORE on every request rather than trusted from the session cookie. A flag baked
    into the cookie at login would survive the change itself, and worse, would let an old cookie
    keep asserting a stale answer. The store is the only thing that knows.
    """
    try:
        import user_store
        rec = user_store.get(email)
        return bool(rec and rec.get("must_change"))
    except Exception:
        return False


def _require_ready(request: Request) -> str:
    """Authenticated AND not owing a password change.

    THIS IS THE ENFORCEMENT. Routing the browser to a change-password screen is presentation: the
    endpoints it would otherwise call are still reachable with curl and the session cookie. Every
    functional endpoint depends on THIS, so a user who has not set their own password cannot run an
    assessment, read history or download a deck no matter what client they use.
    """
    email = _require_email(request)
    if _must_change(email):
        raise HTTPException(status_code=403, detail="password_change_required")
    return email


def role_for(email: str) -> str:
    """The signed-in person's effective role. ONE HOME for the lookup, so no route re-derives it.

    The store is consulted for the row and roles.py decides what that row MEANS: a missing row, a
    stale role name or a typo all degrade to the least-privileged role rather than to a crash or,
    worse, to a silent pass. colt_auth.ADMIN_EMAILS still wins, so a bad row can never lock the
    platform out of its own administration.
    """
    try:
        import roles as _roles
        import user_store as _us
        return _roles.role_of(email, _us.get_role(email))
    except Exception:
        # A BROKEN STORE REFUSES rather than guesses, exactly as the password path does. The
        # least-privileged role is the safe answer; the admin floor above still applies.
        try:
            import roles as _roles
            return _roles.role_of(email, None)
        except Exception:
            return "user"


def _require_perm(perm: str):
    """A FastAPI dependency that demands a VERB, not an identity.

    `Depends(_require_perm("pipeline.view"))`. An unknown verb answers NO (roles.can), so a typo
    in a decorator closes a route instead of opening it - deny by default, which is the rule
    authz_audit.py exists to prove. The denial is logged with the verb and the role, because
    "403" with no subject is the diagnostic that sends the next investigation nowhere.
    """
    def dep(request: Request) -> str:
        import roles as _roles
        email = _require_ready(request)
        role = role_for(email)
        if _roles.can(perm, role, email):
            return email
        _log(evt="perm_denied", user=email, role=role, perm=perm)
        raise HTTPException(status_code=403, detail="permission required: %s" % perm)
    return dep


def _require_admin(request: Request) -> str:
    """Authenticated, ready, AND on the committed administrator list.

    Checked here on the server for every administrative route. Hiding the menu item is not
    authorisation — anyone can issue the request the menu would have issued.
    """
    email = _require_ready(request)
    try:
        import colt_auth
        if colt_auth.is_admin(email):
            return email
    except Exception:
        pass
    _log(evt="admin_denied", user=email)
    raise HTTPException(status_code=403, detail="administrator access required")


def _set_session_cookie(resp: Response, email: str) -> None:
    resp.set_cookie(
        key=SESSION_COOKIE,
        value=make_session(email),
        max_age=SESSION_MAX_AGE,
        httponly=True,
        secure=SESSION_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


# ---------------- auth ----------------
@app.post("/api/auth/begin")
def auth_begin(req: BeginReq, request: Request):
    email = (req.email or "").strip().lower()
    # colt_auth.begin uses email as the uid; it also does the strict regex + password check.
    state, message = AUTH.begin(email, email, req.password or "")
    try:
        from . import telemetry as _t, alerts as _a
        ip = _t.client_ip(request); ua = request.headers.get("user-agent", "")
        if state in ("error", "denied", "locked"):
            # wrong password / not an allowed identity -> forensics + alert past the threshold
            _a.observe_login_failure(email, ip, state, ua)
        elif state in ("otp_sent", "authed"):
            _a.observe_login_success(email, ip, ua)
    except Exception:
        pass
    return {"state": state, "message": message}


@app.post("/api/auth/verify")
def auth_verify(req: VerifyReq, request: Request):
    email = (req.email or "").strip().lower()
    ok, message = AUTH.verify(email, (req.code or "").strip())
    if not ok:
        try:
            from . import telemetry as _t, alerts as _a
            _a.observe_otp_failure(email, _t.client_ip(request))
        except Exception:
            pass
        return JSONResponse({"ok": False, "message": message})
    resp = JSONResponse({"ok": True, "email": email})
    _set_session_cookie(resp, email)
    # The operator asked to be told about EVERY sign-in. Threaded inside notify, so a slow
    # Telegram/Gmail call can never delay the user's login or block the event loop.
    try:
        from . import telemetry as _t, geoip as _g, notify as _n
        _ip = _t.client_ip(request)
        _n.notify_login(email, ip=_ip, ua=request.headers.get("user-agent", "")[:200],
                        country=(request.headers.get("cf-ipcountry") or _g.country(_ip)), how="web")
    except Exception:
        pass
    return resp


@app.post("/api/privacy/ack")
def privacy_ack(request: Request):
    """Record that the Art.13 data-processing notice was displayed and accepted.
    GDPR Art. 5(2) accountability: being able to SHOW that you informed people is the point."""
    try:
        from . import telemetry as _t
        email = ""
        try:
            tok = request.cookies.get(SESSION_COOKIE)
            email = (read_session(tok) or "") if tok else ""
        except Exception:
            pass
        _log(evt="privacy_ack", user=email, ip=_t.client_ip(request),
             ua=request.headers.get("user-agent", "")[:160], notice="art13-v1")
    except Exception:
        pass
    return {"ok": True}


@app.post("/api/auth/logout")
def auth_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE, path="/")
    return resp


# ------------------------------------------------------------------ PUBLIC DEMO ---
# "Trojan Empire" — a FICTIONAL company with FABRICATED findings, open to anyone.
# Deliberately NOT gated behind auth and deliberately NOT running the engine:
#   * running the real pipeline for every anonymous visitor would burn Shodan query credits and
#     inference tokens, and a crawler could drain both;
#   * the data is invented anyway, so there is nothing to discover.
# The artifacts are pre-built once by scripts/demo_build.py using the SAME deterministic deck
# builders the paid product uses, then served as static files. Every host uses an RFC 5737
# documentation range (192.0.2.x / 198.51.100.x / 203.0.113.x) which can never route to a real
# machine, so a demo finding can never be mistaken for a live one.
DEMO_DIR = Path(os.environ.get("DEMO_DIR", "/data/demo"))
DEMO_COMPANY = "Trojan Empire"
DEMO_NOTICE = ("All results on this page are FABRICATED. Trojan Empire is a fictional company; "
               "every host, certificate, CVE and euro figure is invented to demonstrate the format "
               "of the deliverable. Nothing was scanned and no real organisation is described.")


_DEMO_HASH = []        # computed once per process: the code only changes with a redeploy


def _demo_inputs_hash() -> str:
    """sha256 over everything that shapes the demo artifacts: the fixture, every builder, the brand
    layer and the translation packs.

    WHY (18 Dec 2026). The demo was built ONCE into the persistent /data/demo volume and then served
    forever: `_demo_ready()` only asked whether a .pptx existed. So every rebrand of the builders
    reached paying customers' decks and never reached the public /demo page, which kept serving
    decks built months earlier, Colt-branded, to every visitor. The artifacts now carry a stamp of
    the code that made them, and a different stamp means rebuild.
    """
    if _DEMO_HASH:
        return _DEMO_HASH[0]
    import hashlib
    eng = Path(os.path.dirname(ENGINE))
    h = hashlib.sha256()
    pats = ("demo_build.py", "run_assessment.py", "build_*.js", "brand.js", "creed.js",
            "i18n/*.json", "geopol_html/**/*")
    for pat in pats:
        for f in sorted(eng.glob(pat)):
            if f.is_file():
                h.update(f.relative_to(eng).as_posix().encode())
                h.update(f.read_bytes())
    _DEMO_HASH.append(h.hexdigest()[:16])
    return _DEMO_HASH[0]


_DEMO_STAMP = ".built-from"


def _demo_ready() -> bool:
    if not (DEMO_DIR.exists() and any(DEMO_DIR.glob("*.pptx"))):
        return False
    try:
        return (DEMO_DIR / _DEMO_STAMP).read_text().strip() == _demo_inputs_hash()
    except OSError:
        return False                    # no stamp = built by code older than the stamp = stale


_DEMO_LOCK = threading.Lock()


def _ensure_demo() -> bool:
    """Build the demo artifacts once. Idempotent, serialised and best-effort.

    The LOCK is load-bearing, not decoration: /api/demo is public, so N simultaneous visitors on a
    cold volume would otherwise each fork node and write the same four files concurrently — a
    half-written .pptx served to the visitor who arrived second. One builder, everyone else waits,
    and the double-check inside the lock means the wait is a no-op once the first has finished.
    """
    if _demo_ready():
        return True
    with _DEMO_LOCK:
        if _demo_ready():
            return True
        try:
            DEMO_DIR.mkdir(parents=True, exist_ok=True)
            want = _demo_inputs_hash()
            # Build BESIDE the live files, then swap each one in with os.replace: a visitor who
            # downloads during a rebuild gets the old deck or the new one, never half of either.
            tmp = DEMO_DIR / (".build-%d" % os.getpid())
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            r = subprocess.run([sys.executable,
                                os.path.join(os.path.dirname(ENGINE), "demo_build.py"),
                                "--out", str(tmp)],
                               capture_output=True, text=True, timeout=300)
            built = sorted(tmp.glob("*.pptx")) + sorted(tmp.glob("*.html"))
            if r.returncode == 0 and built:
                for f in built:
                    os.replace(f, DEMO_DIR / f.name)
                # A renamed artifact must not stay on the page beside its successor.
                for old in list(DEMO_DIR.glob("*.pptx")) + list(DEMO_DIR.glob("*.html")):
                    if old.name not in {f.name for f in built}:
                        old.unlink(missing_ok=True)
                (DEMO_DIR / _DEMO_STAMP).write_text(want)
                _log(evt="demo_build", result="ok", stamp=want, files=len(built))
            shutil.rmtree(tmp, ignore_errors=True)
            if not _demo_ready():
                # A demo that silently fails to build looks identical to "no demo exists". Say so.
                _log(evt="demo_build", result="error", rc=r.returncode,
                     err=(r.stderr or r.stdout or "")[-300:])
        except Exception as e:
            _log(evt="demo_build", result="error", err=repr(e)[:200])
    return _demo_ready()


@app.on_event("startup")
async def _session_key_source():
    """Say where the session-signing key came from (never the key). `ephemeral` means /data was not
    writable and every restart will sign everybody out again: a deployment fault worth an alarm."""
    from .settings import SESSION_SECRET_SOURCE
    print('{"evt":"session_secret","source":"%s"}' % SESSION_SECRET_SOURCE, flush=True)


@app.on_event("startup")
async def _warm_demo():
    """Build the demo at boot, off the request path, so the first visitor never waits ~40s."""
    asyncio.get_event_loop().run_in_executor(None, _ensure_demo)



@app.get("/api/siege")
def api_siege(since: int = None):
    """PUBLIC, REDACTED live attack feed for the siege page.

    Everything here is already anonymised by siege.record() on the way IN: addresses truncated to
    a /24, ordinary visitor traffic never recorded at all, paths echoed only when they match the
    probe corpus with no query string. No user, no session, no user agent.
    Cheap by construction: an in-memory ring buffer with a short snapshot cache, so a public
    endpoint cannot be used to make the server work.
    """
    from . import siege
    return siege.snapshot(since)

@app.get("/api/demo")
def demo_meta():
    """Everything the Demo page needs: the notice, the company, and the artifact list."""
    ready = _ensure_demo()
    decks = []
    if ready:
        decks = [{"name": p.name, "url": "/api/demo/deck/%s" % p.name}
                 for p in sorted(DEMO_DIR.glob("*.pptx"))]
        decks += [{"name": p.name, "url": "/api/demo/deck/%s" % p.name}
                  for p in sorted(DEMO_DIR.glob("*_Animated*.html"))]
    return {"company": DEMO_COMPANY, "fabricated": True, "notice": DEMO_NOTICE,
            "ready": ready, "decks": decks,
            "access_contact": "feranicus@s4biz.io",
            "access_note": ("Live assessments against your own estate are available to "
                            "Cybergod partners and licensed customers.")}


@app.get("/api/demo/deck/{name}")
def demo_deck(name: str):
    low = name.lower()
    if "/" in name or "\\" in name or ".." in name or not (low.endswith(".pptx") or low.endswith(".html")):
        raise HTTPException(status_code=400, detail="bad filename")
    _ensure_demo()
    path = DEMO_DIR / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="demo artifact not found")
    media = ("text/html" if low.endswith(".html")
             else "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    return FileResponse(str(path), media_type=media, filename=name,
                        content_disposition_type=("inline" if low.endswith(".html") else "attachment"))


def _deck_langs_mod():
    """The engine's deck_langs module, loaded once. Returns None if unavailable."""
    global _DECK_LANGS
    if _DECK_LANGS is None:
        try:
            import importlib.util as _ilu
            _p = os.path.join(os.path.dirname(ENGINE), "deck_langs.py")
            _s = _ilu.spec_from_file_location("deck_langs", _p)
            _m = _ilu.module_from_spec(_s)
            _s.loader.exec_module(_m)
            _DECK_LANGS = _m
        except Exception:
            _DECK_LANGS = False
    return _DECK_LANGS or None


_DECK_LANGS = None


def doc_lang(requested, fallback=None):
    """Coerce a requested document language to one the ENGINE can actually render.

    THE BUG THIS REPLACES, and it is the whole reason Russian decks came out English:
        lang = doc_lang(req.lang)
    That line appeared FIVE times (assess, assess-refine, compliance, compliance-refine, and again
    in store.create_job). It hard-codes a two-language world, so `ru` was flattened to `en` at the
    API boundary — before the engine, which had just been generalised to N languages, ever saw it.
    The run log said `"lang": "en"` and the filenames carried no `_RU` suffix; the engine was
    innocent. Generalising the engine while leaving the request path on a `de`-only ternary is the
    same defect class as a value having four homes: one of them stays stale and silently wins.
    deck_langs.supported() is the single authority — it derives the answer from the dictionaries
    and prompt blocks actually present, and fails closed to English."""
    want = str(requested or fallback or "en").strip().lower()[:2]
    m = _deck_langs_mod()
    return m.supported(want) if m else ("de" if want == "de" else "en")


_COMPLIANCE_ENRICH = None


def _compliance_mod():
    """The engine's compliance_enrich module, loaded once. Returns None if unavailable."""
    global _COMPLIANCE_ENRICH
    if _COMPLIANCE_ENRICH is None:
        try:
            import importlib.util as _ilu
            _p = os.path.join(os.path.dirname(ENGINE), "compliance_enrich.py")
            _s = _ilu.spec_from_file_location("compliance_enrich", _p)
            _m = _ilu.module_from_spec(_s)
            _s.loader.exec_module(_m)
            _COMPLIANCE_ENRICH = _m
        except Exception:
            _COMPLIANCE_ENRICH = False
    return _COMPLIANCE_ENRICH or None


def jurisdiction_ok(want):
    """Resolve a requested jurisdiction through the ENGINE's registry, never a list in this file.

    This exists because of the `ru` incident: the engine gained a capability, the API flattened it
    on the way in, and the whole feature was invisible from the web while every engine test passed.
    A capability is not shipped until the process that does the work will accept it, so the API asks
    the engine what it supports rather than keeping its own copy.
    """
    m = _compliance_mod()
    if not m:
        return ""
    return m.jurisdiction(want)[0]


@app.get("/api/jurisdictions")
def jurisdictions():
    """Which regime sets the compliance engine can actually grade. Public capability list.

    Derived from compliance_enrich.JURISDICTIONS on disk — a hardcoded list in the frontend would
    be a second source of truth and would drift the moment a jurisdiction is added.
    """
    m = _compliance_mod()
    if not m:
        return {"jurisdictions": [{"code": "EU", "label": "EU", "regimes": 3}], "default": "EU"}
    out = []
    for code in m.JURISDICTIONS:
        j = m.JURISDICTIONS[code]
        out.append({"code": code, "label": j["label"], "title": j["title"],
                    "regimes": len(j["regimes"]), "decks": len(j["decks"]) + 1,
                    "names": [m.FIXED[k]["name"] for k in j["regimes"] if k in m.FIXED]})
    return {"jurisdictions": out, "default": m.DEFAULT_JURISDICTION}


@app.get("/api/langs")
def langs():
    """Which languages the UI ships in, and which the DECK ENGINE can actually produce.

    These are DIFFERENT SETS and conflating them ships a lie. The interface now speaks six languages;
    a deck language additionally needs a `scripts/i18n/<lang>.json`, an i18n.py post-pass and a LANG_*
    prompt block in enrich.py — so today the decks are English and German only. Before this endpoint
    the Assess screen defaulted the document language from the SITE language, which meant an Italian
    reader silently sent `--lang it`, the engine fell back to English, and nothing said so.

    Derived from the dictionaries on disk (deck_langs.doc_langs()), never from a constant in the
    frontend: a hardcoded list in the UI is a second source of truth and would drift the moment a
    dictionary is added or removed. Public — it is a capability list, not configuration.
    """
    ui = ["en", "de", "it", "fr", "es", "pl"]
    try:
        _m = _deck_langs_mod()
        if _m:
            return {"ui": ui, "doc": _m.catalogue()}
        raise RuntimeError("deck_langs unavailable")
    except Exception:
        # Never fail the Assess screen over a capability probe: English always works.
        return {"ui": ui, "doc": [{"code": "en", "name": "English"}]}


@app.get("/api/diag")
def diag(request: Request):
    """What is ACTUALLY in force in this container — chain, detectors, budgets, engine hashes.

    Exists because the enrichment chain had FOUR possible homes (committed _FALLBACKS, compose
    `environment:`, .env ENRICH_MODELS, legacy .env ENRICH_MODEL) and answering "which model will
    run?" meant SSH-ing in and reading five files. Authenticated: it reports configuration and
    file hashes, which is operational detail, not public information.
    """
    email = _current_email(request)
    if not email:
        raise HTTPException(status_code=401, detail="not authenticated")
    try:
        import importlib.util as _ilu
        _p = os.path.join(os.path.dirname(ENGINE), "engine_config.py")
        _s = _ilu.spec_from_file_location("engine_config", _p)
        _m = _ilu.module_from_spec(_s)
        _s.loader.exec_module(_m)
        return _m.collect()
    except Exception as e:
        return {"error": "%s: %s" % (type(e).__name__, e)}


# SLIDING RENEWAL WITH A HARD CAP (18 Dec 2026). The cabinet asks /api/me whenever it opens, so
# that is where an ACTIVE session is extended: a fresh 12-hour cookie carrying the ORIGINAL sign-in
# time. Idle for 12 hours still means signed out; a full password + emailed-code sign-in is still
# required at least every SESSION_ABSOLUTE_MAX, however active the person is.
SESSION_ABSOLUTE_MAX = int(os.environ.get("SESSION_ABSOLUTE_MAX", str(7 * 86400)))


def _renew_session(request: Request, response: Response, email: str) -> bool:
    tok = request.cookies.get(SESSION_COOKIE) or ""
    since = session_since(tok) or int(time.time())     # a pre-renewal cookie starts its clock now
    if time.time() - since > SESSION_ABSOLUTE_MAX:
        return False
    response.set_cookie(key=SESSION_COOKIE, value=make_session(email, since=since),
                        max_age=SESSION_MAX_AGE, httponly=True, secure=SESSION_COOKIE_SECURE,
                        samesite="lax", path="/")
    return True


@app.get("/api/me")
def me(request: Request, response: Response):
    email = _current_email(request)
    if not email:
        raise HTTPException(status_code=401, detail="not authenticated")
    _renew_session(request, response, email)
    is_admin = False
    try:
        import colt_auth
        is_admin = colt_auth.is_admin(email)
    except Exception:
        pass
    # `must_change` is advisory to the UI only. The refusal itself lives in _require_ready, so a
    # client that ignores this field gains nothing.
    # WHAT THIS PERSON MAY DO, so the cabinet can render the nav it will actually be allowed to
    # use. PRESENTATION ONLY - every route depends on _require_perm independently, so a client
    # that lies to itself about `perms` gains nothing but a 403. The alternative, hiding the
    # Pipeline link behind an email-domain check in the frontend, would be a second authorisation
    # model with no server behind it.
    perms, role = [], "user"
    try:
        import roles as _roles
        role = role_for(email)
        perms = sorted(_roles.perms_of(role, email))
    except Exception:
        pass
    return {"email": email, "is_admin": is_admin, "must_change": _must_change(email),
            "role": role, "perms": perms, "min_password_len": user_store.MIN_PASSWORD_LEN}


# ---------------- password self-service ----------------
@app.post("/api/auth/change-password")
def change_password(req: ChangePwReq, request: Request):
    """Set your own password. Deliberately reachable while a change is OWED (it depends on
    _require_email, not _require_ready) or the forced-change state would be a locked door with no
    handle."""
    email = _require_email(request)
    new = (req.new_password or "").strip()
    problem = user_store.password_problem(new)
    if problem:
        raise HTTPException(status_code=400, detail=problem)
    owed = _must_change(email)
    # PROVE IT IS STILL YOU. A session cookie is a bearer token: if it were enough on its own, a
    # borrowed laptop would be a password change. The one exception is the very first login on an
    # administrator-issued password, where the user has just proved the old password AND the OTP
    # minutes ago and is being forced to replace it.
    if not owed:
        ok, _ = colt_auth.password_ok(email, req.current_password or "")
        if not ok:
            _log(evt="password_change", user=email, result="bad_current")
            raise HTTPException(status_code=403, detail="current password is incorrect")
    try:
        user_store.set_password(email, new, must_change=False, by=email)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    _log(evt="password_change", user=email, result="ok", was_forced=owed)
    return {"ok": True}


# ---------------- administration ----------------
# Every route below depends on _require_admin. The committed list is colt_auth.ADMIN_EMAILS.
@app.get("/api/admin/cmdb")
def admin_cmdb(request: Request, form: str = "page"):
    """Everything we run, made new every day by itself (cmdb.py). form=cyclonedx gives the file for other programs."""
    _require_admin(request)
    from . import cmdb
    p = os.path.join(cmdb.folder(), "cmdb.cdx.json" if form == "cyclonedx" else "cmdb.html")
    if not os.path.exists(p):
        raise HTTPException(status_code=404, detail="The first list is made within an hour after a release.")
    return FileResponse(p, media_type="application/vnd.cyclonedx+json" if form == "cyclonedx" else "text/html", headers={"Cache-Control": "no-store"})


@app.get("/api/admin/fleet")
def admin_fleet(request: Request):
    """Is the security sidecar connected to every project, and is anything watching them?

    Built because the operator asked why he receives nothing from jev.best, jobhuntwow or polara.
    The answer was that perseus_client.py was copied into those projects and imported by nothing,
    and that it is an enforcement client with no telemetry anyway -- so no message could ever have
    reached him. This page makes that state visible instead of leaving it to be discovered."""
    _require_admin(request)
    # THE PAGE MUST SAY WHAT BROKE. This route spent three deploy cycles rendering nothing but
    # "Could not read the fleet status." because any exception -- including an ImportError on the
    # module itself, which a bare `from . import fleet` raises on EVERY request -- became a 500 with
    # an empty body. The operator then has a dead page and no cause, and I get to guess.
    #
    # So a failure is CAUGHT, printed to stdout (promtail ships it to Loki, so it survives), and
    # returned as a rendered page carrying the error. It is NOT swallowed into a plausible default:
    # `projects` stays EMPTY and `error` is set, because a fleet page that invents rows is the exact
    # defect this module exists to prevent.
    try:
        from . import fleet
        return fleet.status()
    except Exception as exc:
        import traceback
        tb = traceback.format_exc()
        print('{"evt":"fleet_status_error","err":%s}' % json.dumps(repr(exc)[:300]), flush=True)
        print(tb, flush=True)
        return {
            "generated": int(time.time()), "window_h": 24, "projects": [],
            "published": {"cycle": None, "patterns": 0, "age_s": None},
            "guarded": 0, "blind": 0, "elsewhere": 0,
            "error": "%s: %s" % (type(exc).__name__, str(exc)[:200]),
            "error_where": (tb.strip().splitlines() or ["?"])[-2:],
            "caveat": ("The fleet status could not be computed, so NOTHING below is a statement "
                       "about the projects. The cause is named above and the full traceback is in "
                       "colt-web's log."),
        }


class TasksPersonReq(BaseModel):
    email: str
    name: str = ""
    admin: bool = False


class TasksDisableReq(BaseModel):
    email: str
    disabled: bool = True


@app.get("/api/admin/tasks")
def admin_tasks(request: Request):
    """Admin -> Kaneo: who may use tasks.herkos.net, who administers it, and what they did there.

    The roster is the decision (written here); the snapshot is the measurement (written by the
    droplet agent from Kaneo's own Postgres every 5 minutes). Same failure doctrine as the fleet
    page: a fault is CAUGHT, logged and RENDERED with its cause, never an invented empty team."""
    _require_admin(request)
    try:
        from . import taskboard
        return taskboard.view()
    except Exception as exc:
        import traceback
        print('{"evt":"tasks_admin_error","err":%s}' % json.dumps(repr(exc)[:300]), flush=True)
        print(traceback.format_exc(), flush=True)
        return {"people": [], "activity": [], "totals": {}, "floor": [],
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])}


@app.post("/api/admin/tasks")
def admin_tasks_upsert(req: TasksPersonReq, request: Request):
    """Add a person to the board (or change their name / admin flag).

    Adding AUTHORISES: they sign in at tasks.herkos.net with the herkos.net code, Kaneo creates
    their account on that first sign-in, and the next sync applies the role. An address the shared
    gate (colt_auth) refuses is refused here too, with the reason, rather than stored as a person
    who can never get in."""
    admin = _require_admin(request)
    from . import taskboard
    email = (req.email or "").strip().lower()
    if not taskboard.valid_email(email):
        raise HTTPException(status_code=400, detail="that is not an email address")
    try:
        import colt_auth
        ok = bool(colt_auth.email_allowed(email))
    except Exception:
        ok = False
    if not ok:
        raise HTTPException(status_code=400, detail=(
            "%s is not admitted by the herkos.net sign-in. Create their herkos.net account on "
            "the Users tab first, then add them here." % email))
    row = taskboard.upsert(email, name=req.name, admin=req.admin, by=admin)
    _log(evt="tasks_roster", user=admin, target=email, admin=row["admin"], action="upsert")
    return {"ok": True, "person": row}


@app.post("/api/admin/tasks/disable")
def admin_tasks_disable(req: TasksDisableReq, request: Request):
    """Lock a person out of the board (the gate refuses them at their next request; the sync ends
    their Kaneo sessions) or let them back in."""
    admin = _require_admin(request)
    from . import taskboard
    try:
        row = taskboard.set_disabled(req.email, req.disabled, by=admin)
    except KeyError:
        raise HTTPException(status_code=404, detail="not on the board's roster")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _log(evt="tasks_roster", user=admin, target=row["email"], disabled=row["disabled"],
         action="disable" if row["disabled"] else "enable")
    return {"ok": True, "person": row}


@app.get("/api/admin/crm")
def admin_crm(request: Request):
    """Admin -> CRM (warpdrive, crm.herkos.net): the roster (who is an administrator, who is locked
    out) and the snapshot of what everyone does there. Same doctrine as /api/admin/tasks."""
    _require_admin(request)
    try:
        from . import crmboard
        return crmboard.view()
    except Exception as exc:
        import traceback
        print('{"evt":"crm_admin_error","err":%s}' % json.dumps(repr(exc)[:300]), flush=True)
        print(traceback.format_exc(), flush=True)
        return {"people": [], "activity": [], "totals": {}, "floor": [],
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:200])}


@app.post("/api/admin/crm")
def admin_crm_upsert(req: TasksPersonReq, request: Request):
    """Add a person to the CRM roster or change their name / administrator flag. @s4biz.io only."""
    admin = _require_admin(request)
    from . import crmboard
    email = (req.email or "").strip().lower()
    if not crmboard.valid_email(email) or not crmboard.in_domain(email):
        raise HTTPException(status_code=400, detail="the CRM is for @s4biz.io addresses only")
    try:
        import colt_auth
        ok = bool(colt_auth.email_allowed(email))
    except Exception:
        ok = False
    if not ok:
        raise HTTPException(status_code=400, detail=(
            "%s is not admitted by the herkos.net sign-in. Enable it on the Users tab first."
            % email))
    row = crmboard.upsert(email, name=req.name, admin=req.admin, by=admin)
    _log(evt="crm_roster", user=admin, target=email, admin=row["admin"], action="upsert")
    return {"ok": True, "person": row}


@app.post("/api/admin/crm/disable")
def admin_crm_disable(req: TasksDisableReq, request: Request):
    """Lock a person out of the CRM (the gate refuses them at their next request; the sync marks
    them inactive in warpdrive and revokes their sessions) or let them back in."""
    admin = _require_admin(request)
    from . import crmboard
    try:
        row = crmboard.set_disabled(req.email, req.disabled, by=admin)
    except KeyError:
        raise HTTPException(status_code=404, detail="not an @s4biz.io address")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _log(evt="crm_roster", user=admin, target=row["email"], disabled=row["disabled"],
         action="disable" if row["disabled"] else "enable")
    return {"ok": True, "person": row}


@app.get("/api/admin/users")
def admin_users(request: Request):
    """Everyone who can reach cybergod.ai, from all three sources that decide it.

    A list built only from the credential table would omit every user who signed in with the shared
    password, which is most of them today — and "who is registered" would then be a comforting
    subset rather than an answer.
    """
    me = _require_admin(request)
    import roles as _roles
    stored_roles = user_store.list_roles()
    mail_optin = user_store.list_mail_optin()
    accounts = {u["email"]: dict(u, source="assigned") for u in user_store.list_all()}
    # Everyone who has ever completed email + password + OTP. This is the de-facto register.
    for uid, rec in (getattr(AUTH, "authed", {}) or {}).items():
        e = (rec or {}).get("email") or uid
        e = str(e).strip().lower()
        if not e:
            continue
        row = accounts.setdefault(e, {"email": e, "must_change": False, "disabled": False,
                                      "created_ts": None, "updated_ts": None, "created_by": "",
                                      "note": "", "source": "self-served"})
        row["last_login_ts"] = (rec or {}).get("ts")
    # AND EVERYONE SOMEBODY HAS GIVEN A ROLE. Without this the page is built from credential rows
    # plus people who have signed in SINCE THIS PROCESS STARTED, so assigning a role to somebody
    # who has not logged in here makes them disappear from the only screen that could change it
    # back. Found by a request-path test, not by reading: the write succeeded and the row was gone.
    # ...AND EVERYONE WHO HAS A DECISION RECORDED ABOUT THEM, of either kind. The role case was
    # found the hard way; the mailbox case is the same defect and would have shipped with it -
    # a person whose mail was switched on but who has no credential row and no live session would
    # disappear from the only page that could switch it off again.
    for e in set(stored_roles) | set(mail_optin):
        accounts.setdefault(e, {"email": e, "must_change": False, "disabled": False,
                                "created_ts": None, "updated_ts": None, "created_by": "",
                                "note": "", "source": "decision-only", "last_login_ts": None})
    out = []
    for e, row in accounts.items():
        row.setdefault("last_login_ts", None)
        row["has_password"] = row.get("source") == "assigned"
        row["is_admin"] = colt_auth.is_admin(e)
        row["allowed"] = colt_auth.email_allowed(e)
        row["quota"] = colt_auth.quota_for(e)
        # THE EFFECTIVE ROLE, never the raw column. An address on colt_auth.ADMIN_EMAILS is admin
        # whatever the table says, and the page must show what the server will actually enforce or
        # it is a different question's answer. `role_set` says whether somebody decided it.
        row["role"] = _roles.role_of(e, stored_roles.get(e))
        row["role_set"] = bool(stored_roles.get(e))
        row["role_fixed"] = colt_auth.is_admin(e)      # the floor: cannot be changed from here
        row["org"] = _roles.org_of(e)
        # WHOSE MAILBOX THE PIPELINE MAY READ. Three states, not two: allowed, explicitly not
        # allowed, and nobody has decided - which is why `mail_read` is None rather than False
        # when there is no row. `mail_possible` is whether the control can do anything at all;
        # offering a switch that cannot work is a control nobody can trust (class 2).
        row["mail_read"] = mail_optin.get(e)
        row["mail_possible"] = _mail_possible(e)
        try:
            row["assessments"] = store.count_jobs(e)
        except Exception:
            row["assessments"] = None
        out.append(row)
    out.sort(key=lambda r: (not r["is_admin"], r["email"]))
    # THE CATALOGUE AND THE GRANT LIST COME FROM THE SERVER, because the server is what enforces
    # them. A picker built from a list hardcoded in the frontend would drift from roles.py the
    # first time a role is added, and the drift would show up as a 403 the operator cannot explain.
    my_role = role_for(me)
    return {"users": out, "store_ok": user_store.available(),
            "min_password_len": user_store.MIN_PASSWORD_LEN,
            "shared_password_active": bool(colt_auth.COLT_PW),
            "me": {"email": me, "role": my_role},
            # `perms` and `permissions` are what let the page SHOW what a role grants instead of
            # asking the operator to trust a label. Both come from roles.py, which is the thing the
            # server enforces - a second description in the frontend would drift from the policy
            # the first time a verb is added, and the drift would be invisible until somebody was
            # refused something the screen said they had.
            "roles": [{"key": k, "label": v["label"], "about": v["about"], "rank": v["rank"],
                       "perms": sorted(v["perms"])}
                      for k, v in sorted(_roles.ROLES.items(), key=lambda kv: kv[1]["rank"])],
            "permissions": dict(_roles.PERMISSIONS),
            "grantable": [k for k in _roles.ROLES if _roles.may_grant(my_role, k)]}


def _grant_role(actor, email, want):
    """Apply a role, or raise the HTTPException that says why not. ONE HOME for the decision.

    Two routes need this - the row picker on the administration page and the role field on the
    create-user form - and an authorisation rule answered in two places is how a partner ends up
    able to do something the other screen would have refused. The policy itself is not restated
    here either: roles.may_grant() refuses upward and sideways grants and refuses outright for a
    role holding no invite permission, roles.may_touch() confines a company administrator to their
    own tenant. This function carries only the two refusals that belong to this product rather
    than to the policy, and both are about RECOVERY.
    """
    import roles as _roles
    actor_role = role_for(actor)
    target = (email or "").strip().lower()
    want = (want or "").strip().lower()

    # 1. NOBODY EDITS THEIR OWN ROLE. Not a privilege question - a recovery one. An administrator
    #    who is not on the committed ADMIN_EMAILS floor could otherwise demote themselves out of
    #    the page they would need in order to undo it, and nothing in the product could put it back.
    if target == actor.strip().lower():
        raise HTTPException(status_code=400, detail="you cannot change your own role")
    # 2. THE COMMITTED FLOOR IS NOT EDITABLE HERE. colt_auth.ADMIN_EMAILS wins over any stored row
    #    (roles.role_of), so writing one for such an address would store a value the server then
    #    ignores, and the page would display a role nobody is actually being given.
    if colt_auth.is_admin(target):
        raise HTTPException(status_code=400,
                            detail="%s is an administrator by configuration; change "
                                   "colt_auth.ADMIN_EMAILS to alter that" % target)

    effective = want or _roles.DEFAULT_ROLE
    if not _roles.may_grant(actor_role, effective) or not _roles.may_touch(actor_role, actor, target):
        _log(evt="role_denied", user=actor, role=actor_role, target=target, want=effective)
        raise HTTPException(status_code=403,
                            detail="a %s may not grant %s" % (actor_role, effective))
    if not user_store.set_role(target, want, by=actor):
        raise HTTPException(status_code=400, detail="could not record the role for %s" % target)
    _log(evt="role_set", user=actor, role=actor_role, target=target, granted=effective)
    return {"ok": True, "email": target, "role": _roles.role_of(target, want)}


# ---------------------------------------------------------------------------------------------
# THE CHANNEL PIPELINE. The router is BUILT here rather than declared in pipeline.py, so the
# permissions it demands come from roles.py through _require_perm - one home for the policy, and a
# module that can be exercised in a test without an auth stack.
#
# WIRED AT IMPORT, NOT BEHIND A TRY THAT SWALLOWS. A feature wrapped in `except Exception: pass`
# is a feature that can be absent from production while every log stays clean (class 37); if this
# cannot be built the app must fail loudly at boot, because a board the sales team cannot open is
# not a degraded mode, it is an outage they will report as "the site is broken".
# ---------------------------------------------------------------------------------------------
from . import pipeline as _pipeline      # noqa: E402

app.include_router(_pipeline.build_router(
    require_view=_require_perm("pipeline.view"),
    require_edit=_require_perm("pipeline.edit"),
    require_admin=_require_perm("pipeline.admin"),
))

# DEAL REGISTRATION. A fourth board beside the three process-map tracks, and a different KIND of
# object: the tracks follow a partner relationship, a registration follows one deal and carries a
# protection window with a clock on it.
#
# `dealreg.view.own` is the view dependency, NOT `view.all`: a partner must reach the board to see
# their own registrations, and `visible_to()` is the single place that decides what comes back.
# Gating the route on view.all instead would have been the easy wiring and would have shut every
# partner out of the thing they are supposed to use.
# THE TEAM TASK BOARD'S DOOR (tasks.herkos.net, Kaneo). herkos.net's own sign-in - allow-list,
# access password, emailed code - in front of every request to the board (Caddy forward_auth), plus
# the OIDC provider Kaneo signs in through, so one code is the whole sign-in. Every route answers
# 404 unless the request is for tasks.herkos.net (the token and userinfo calls are server-to-server
# from Kaneo and are guarded by the derived client secret and a 5-minute bearer instead).
from . import taskgate as _taskgate      # noqa: E402


def _tasks_login_notice(email, request):
    from . import telemetry as _t, geoip as _g, notify as _n
    _ip = _t.client_ip(request)
    _n.notify_login(email, ip=_ip, ua=request.headers.get("user-agent", "")[:200],
                    country=(request.headers.get("cf-ipcountry") or _g.country(_ip)), how="tasks")


app.include_router(_taskgate.build_router(AUTH, log=_log, notify_login=_tasks_login_notice))

# THE CRM (warpdrive, crm.herkos.net): the same code gate, plus a strict OIDC provider (discovery,
# JWKS, RS256 ID token) because warpdrive verifies an ID token. Its own path prefix, /api/crmgate,
# so the two gates never shadow each other's routes. Mounted before the SPA catch-all.
from . import crmgate as _crmgate      # noqa: E402


def _crm_login_notice(email, request):
    from . import telemetry as _t, geoip as _g, notify as _n
    _ip = _t.client_ip(request)
    _n.notify_login(email, ip=_ip, ua=request.headers.get("user-agent", "")[:200],
                    country=(request.headers.get("cf-ipcountry") or _g.country(_ip)), how="crm")


app.include_router(_crmgate.build_router(AUTH, log=_log, notify_login=_crm_login_notice))

from . import dealreg as _dealreg        # noqa: E402

app.include_router(_dealreg.build_router(
    require_submit=_require_perm("dealreg.submit"),
    require_view=_require_perm("dealreg.view.own"),
    require_decide=_require_perm("dealreg.decide"),
    perms_of=lambda email: __import__("roles").perms_of(role_for(email)),
))


# THE SALES CAMPAIGN (docs/SALES_CAMPAIGN.md). Wired at import like the pipeline: a fault in it must
# stop the start, not hide. The loop itself starts with the server, below.
from .campaign import api as _campaign, public as _campaign_public, worker as _campaign_worker  # noqa: E402
from .telemetry import client_ip as _client_ip  # noqa: E402

app.include_router(_campaign.build_router(
    view=_require_perm("campaign.view"),
    work=_require_perm("campaign.work"),
    start=_require_perm("campaign.start"),
    rule=_require_perm("campaign.rules"),
))
# Two pages without a sign-in, on purpose: "yes, write to me" and "never again".
app.include_router(_campaign_public.build_router(_client_ip))


# Leak watch lives beside the campaign: the same people, the same database file, the same loop.
from . import leaks  # noqa: E402

def _hosts_of(email, company):
    """The addresses our own last assessment of this company has confirmed: stored, so nothing has to be looked up."""
    for j in store.history(email):
        if j.get("status") == "done" and leaks._squash(j.get("company")) == leaks._squash(company):
            try:
                fj = json.loads((_job_dir(email, j["job_id"]) / "findings.json").read_text(encoding="utf-8"))
                return [str(x) for x in (fj.get("identity") or {}).get("scanned_ips") or []]
            except (OSError, ValueError, KeyError):
                continue
    return []


app.include_router(leaks.build_router(view=_require_perm("campaign.view"), work=_require_perm("campaign.work"), boss=_require_perm("campaign.rules"), hosts_of=_hosts_of))

# RED ALERTS: the security news of the day, reports about the big incidents, and the LinkedIn text. /alerts and /alerts/<name> are public on purpose, and
# show only what a person has posted.
from . import redalerts  # noqa: E402

app.include_router(redalerts.build_router(view=_require_perm("campaign.view"), work_=_require_perm("campaign.work"), runs=lambda u: store.history(u), folder=lambda u, j: _job_dir(u, j)))

# The live log of every long job, for the person who started it (or his house), and the mail reputation report.
from . import footprint, joblog, mailrep  # noqa: E402
from .campaign.store import org_of as _house_of  # noqa: E402

app.include_router(joblog.build_router(_require_ready, _house_of))


def _servers_of(email, domain):
    """Public addresses that the own last assessment of this domain has confirmed."""
    for j in store.history(email)[:60]:
        if j.get("status") == "done":
            try:
                idn = json.loads((_job_dir(email, j["job_id"]) / "findings.json").read_text(encoding="utf-8")).get("identity") or {}
            except (OSError, ValueError, KeyError):
                continue
            if domain in {str(idn.get(k) or "").lower() for k in ("domain", "seed", "apex", "seed_domain")}:
                return [str(x) for x in idn.get("scanned_ips") or []][:24]
    return []


app.include_router(mailrep.build_router(may=_require_perm("assess.run"), known=_servers_of, stop=lambda what: _no_incident(what), log=_log))

# K10, inside a cloud account: the result file of a customer's own check, or our own DigitalOcean.
from . import inside  # noqa: E402

from . import assure  # noqa: E402

app.include_router(assure.build_router(_require_admin))          # our own house: good practice and the road to ISO 27001, page for administrators

app.include_router(inside.build_router(view=_require_perm("campaign.view"), admin=_require_admin, log=_log))


def _no_incident(company, said=False):
    """409 for a company under attack. Asked before every run that leaves this server: assess, refine, deep, compliance."""
    why = leaks.stop_reason(company, said)
    if why:
        _log(evt="assess_incident_stop", said=bool(said))
        raise HTTPException(status_code=409, detail=why)


@app.on_event("startup")
async def _start_campaign():
    _campaign_worker.start()


def _mail_possible(email):
    """Can this mailbox be read at all? Only inside the Workspace our service account is delegated
    in; another company's Gmail is not ours to open however the page is clicked."""
    try:
        from . import gmail_read
        return bool(gmail_read.readable_domain(email))
    except Exception:
        return False


class AdminMailReq(BaseModel):
    enabled: bool = False


class AdminRoleReq(BaseModel):
    role: str = ""


@app.post("/api/admin/users/{email}/role")
def admin_set_role(email: str, req: AdminRoleReq, request: Request):
    """Assign a role. Works for an address with no credential row, which is most of them.

    THE POLICY IS NOT RE-STATED HERE. roles.may_grant() decides whether this actor may hand out
    this role at all (it refuses upward and sideways grants, and refuses entirely for a role that
    holds no invite permission), and roles.may_touch() decides whether this actor may administer
    this particular person (a company administrator is confined to their own tenant). Both live in
    roles.py; this route only carries the two refusals that are about THIS endpoint rather than
    about the policy.
    """
    actor = _require_ready(request)
    return _grant_role(actor, email, req.role)


@app.post("/api/admin/users/{email}/mail")
def admin_set_mail(email: str, req: AdminMailReq, request: Request):
    """Allow (or withdraw) reading this person's mailbox into the channel pipeline.

    THE MOST SENSITIVE SWITCH ON THIS PAGE, so it is the platform administrator's alone - not
    `users.invite.org`, which a company administrator holds. Reading a colleague's mail is not an
    act of user administration; it is a decision about surveillance of a person, and it is
    recorded with who made it and when.
    """
    admin = _require_admin(request)
    target = (email or "").strip().lower()
    if req.enabled and not _mail_possible(target):
        # A CONTROL THAT CANNOT WORK MUST REFUSE, LOUDLY - and NAME THE REAL REASON (class 26).
        # Two different faults land here and they need opposite repairs: a mailbox in somebody
        # else's Workspace (nothing will ever fix that), and a deployment where GMAIL_SENDER is
        # not set, so we cannot tell which domain is ours. Saying "outside this Workspace" for
        # the second sends the operator to argue with Google about an address that was fine.
        try:
            from . import gmail_read as _gr
            _dom = _gr._domain()
        except Exception:
            _dom = ""
        if not _dom:
            detail = ("this deployment does not know which Workspace it belongs to "
                      "(GMAIL_SENDER is not set), so no mailbox can be enabled")
        else:
            detail = ("%s is outside @%s, so the service account cannot open it. Domain-wide "
                      "delegation reaches our own domain only." % (target, _dom))
        raise HTTPException(status_code=400, detail=detail)
    if not user_store.set_mail_optin(target, bool(req.enabled), by=admin):
        raise HTTPException(status_code=400, detail="could not record that for %s" % target)
    _log(evt="mail_optin", user=admin, target=target, enabled=bool(req.enabled))
    return {"ok": True, "email": target, "mail_read": bool(req.enabled)}


@app.post("/api/admin/users")
def admin_create_user(req: AdminUserReq, request: Request):
    """Create an account or reset a password. The plaintext is returned HERE and nowhere else.

    It is not emailed: mailing a password puts it in two mailboxes and a transit log for as long as
    those exist, and the OTP already proves control of the mailbox, so mailing the password there
    would collapse two factors into one channel.
    """
    admin = _require_admin(request)
    email = (req.email or "").strip().lower()
    # NO ALLOW-LIST PRE-CHECK. Creating the account IS the act of authorisation: colt_auth
    # .email_allowed() treats an enabled row in the credential store as a source in its own right.
    # An earlier version refused any address outside the committed sets and told the operator to
    # edit colt_auth.PARTNER_EMAILS and redeploy first — which made this page unable to do the one
    # thing it exists for, and put the decision in two places with the newer one losing.
    # The address itself is still validated (user_store.set_password requires a real one), the
    # administrator is still authenticated and authorised, and the act is logged below with WHO
    # granted it. Revocation is disable or delete on this same screen.
    pw = (req.password or "").strip() or user_store.generate_password()
    # AN ADMINISTRATOR RESETTING THEIR OWN PASSWORD CHOSE IT, so owing a change would only make
    # them type a second one. Anybody else's reset is a password somebody else has seen: owed.
    must_change = bool(req.must_change) and email != admin
    try:
        rec = user_store.set_password(email, pw, must_change=must_change,
                                      by=admin, note=(req.note or "").strip() or None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    # THE ROLE IS APPLIED IN THE SAME REQUEST, through the SAME decision. Creating the account and
    # then having to go find the row to set a role is how somebody ends up live with the default
    # one. If the grant is refused the exception propagates: a 403 here is honest, and the account
    # still exists with its password, which the detail says so the administrator can fix the role
    # rather than wonder whether the user was created at all.
    role_detail = ""
    if (req.role or "").strip():
        try:
            _grant_role(admin, email, req.role)
        except HTTPException as e:
            role_detail = ("the account and password were created, but the role was NOT applied: "
                           "%s" % e.detail)
    _log(evt="admin_user_set", user=admin, target=email, must_change=must_change,
         role=(req.role or "").strip().lower() or None)
    import roles as _roles
    return {"ok": True, "user": rec, "password": pw,          # shown once, never stored
            "role": _roles.role_of(email, user_store.get_role(email)),
            "role_error": role_detail}


@app.post("/api/admin/users/{email}/disable")
def admin_disable(email: str, request: Request, disabled: bool = True):
    admin = _require_admin(request)
    target = (email or "").strip().lower()
    if disabled and colt_auth.is_admin(target):
        # Locking the last administrator out of the administration page is not a state anyone can
        # recover from through the product.
        raise HTTPException(status_code=400, detail="an administrator account cannot be disabled here")
    rec = user_store.set_disabled(target, disabled)
    if rec is None:
        raise HTTPException(status_code=404, detail="no assigned account for %s" % target)
    _log(evt="admin_user_disable", user=admin, target=target, disabled=disabled)
    return {"ok": True, "user": rec}


@app.delete("/api/admin/users/{email}")
def admin_delete(email: str, request: Request):
    """Remove the assigned password. NOTE this does not revoke access on its own: if the address is
    still on the allow-list it falls back to the shared password. The UI says so."""
    admin = _require_admin(request)
    target = (email or "").strip().lower()
    if colt_auth.is_admin(target):
        raise HTTPException(status_code=400, detail="an administrator account cannot be removed here")
    ok = user_store.delete(target)
    _log(evt="admin_user_delete", user=admin, target=target, existed=ok)
    return {"ok": ok}


# ---------------- White Label (Proteus) ----------------
# A partner uploads their own PowerPoint; we read the palette, fonts and logo out of it and every
# artifact they generate afterwards carries their design. Owner-scoped throughout: a brand belongs
# to the identity that uploaded it and there is no route that takes an email from the caller.
@app.get("/api/brand")
def brand_get(request: Request):
    email = _require_ready(request)
    t = brand.get(email)
    if not t:
        return {"active": False, "max_logo_kb": proteus_max_logo_kb()}
    return {"active": True, "brand": _brand_public(t), "max_logo_kb": proteus_max_logo_kb()}


def proteus_max_logo_kb():
    from proteus import MAX_LOGO_BYTES
    return MAX_LOGO_BYTES // 1024


def _brand_public(t):
    """What the cabinet may see. The panel's per-model votes are included deliberately — the
    partner should be able to read WHY their colour was chosen and disagree with it — but nothing
    here is a secret and nothing here is another user's."""
    return {k: t.get(k) for k in
            ("name", "wordmark", "palette", "palette_why", "fonts", "logo", "logo_w", "logo_h",
             "mode", "powered_by", "decided_by", "why", "votes", "warnings", "updated_ts",
             "has_logo")}


@app.post("/api/brand")
async def brand_set(request: Request,
                    template: UploadFile = File(None),
                    logo: UploadFile = File(None),
                    name: str = Form(""),
                    panel: str = Form("1"),
                    brand_light: str = Form(""),
                    brand_mid: str = Form(""),
                    brand_dark: str = Form(""),
                    heading: str = Form(""),
                    body: str = Form("")):
    email = _require_ready(request)
    # Read with a hard ceiling rather than trusting Content-Length: the cap has to be enforced on
    # the bytes we actually took, not on a number the client sent.
    from proteus import MAX_UPLOAD
    tpl = await template.read(MAX_UPLOAD + 1) if template is not None else None
    lg = await logo.read(MAX_UPLOAD + 1) if logo is not None else None
    for blob, what in ((tpl, "template"), (lg, "logo")):
        if blob is not None and len(blob) > MAX_UPLOAD:
            raise HTTPException(status_code=413, detail="%s is larger than %d MB"
                                % (what, MAX_UPLOAD // (1024 * 1024)))
    # RETURN IMMEDIATELY AND REPORT PROGRESS, rather than holding the request open.
    #
    # With the panel on, four models at a 45s timeout is up to a minute of wall clock even in
    # parallel, and a spinner that says nothing for a minute is indistinguishable from a hang. That
    # is the same lesson the assessment progress bar was built from: a long job with no visible
    # phase makes people refresh. The work is CPU/network-bound and synchronous, so it goes to a
    # worker thread; the event loop stays free to answer the poll.
    # The cheap refusals happen NOW, synchronously: a file that is not a presentation, or a logo
    # we will not accept, is answered with a 400 and a reason instead of becoming a job the
    # operator has to watch in order to learn it was never going to work.
    try:
        brand.precheck(tpl or None, lg or None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        _log(evt="brand_error", user=email, error=repr(e)[:200])
        raise HTTPException(status_code=400, detail="could not read that file: %r" % (e,))

    job = uuid.uuid4().hex[:12]
    st = {"pct": 0, "lines": [], "done": False, "error": "", "brand": None, "warnings": [],
          "user": email, "started": time.time()}
    _BRAND_JOBS[job] = st
    _brand_jobs_gc()

    def say(pct, msg):
        st["pct"] = max(st["pct"], int(pct))
        st["lines"].append({"pct": st["pct"], "msg": str(msg)[:300], "t": time.time() - st["started"]})
        del st["lines"][:-200]

    # The partner's own word about their palette. Everything the machine reads out of a deck is a
    # PROPOSAL; these fields are the human correcting it, and the same doctrine as the assessment's
    # clarify/refine loop applies — the assertion wins and is recorded. Validated in proteus, which
    # ignores anything that is not a six-digit hex, so a junk value cannot reach a slide.
    ov = {"brandLight": brand_light, "brandMid": brand_mid, "brandDark": brand_dark,
          "heading": heading, "body": body, "wordmark": name}
    ov = {k: v for k, v in ov.items() if str(v or "").strip()}

    def work():
        try:
            theme, warnings = brand.save(email, template=tpl or None, logo=lg or None,
                                         name=name, use_panel=str(panel) != "0", on=say,
                                         overrides=ov or None)
            st["brand"] = _brand_public(theme)
            st["warnings"] = warnings
            _log(evt="brand_set", user=email, name=theme.get("name", ""),
                 decided_by=theme.get("decided_by", ""), warnings=len(warnings))
        except ValueError as e:
            st["error"] = str(e)
            say(100, "refused: " + str(e))
        except Exception as e:
            st["error"] = "could not read that file: %r" % (e,)
            say(100, st["error"])
            _log(evt="brand_error", user=email, error=repr(e)[:200])
        finally:
            # ALWAYS. A job that never reports done leaves the page spinning for ever, which is the
            # exact defect this endpoint was rewritten to fix.
            st["pct"] = 100
            st["done"] = True

    asyncio.get_event_loop().run_in_executor(None, work)
    return {"ok": True, "job": job}


# In-memory and deliberately so: this is a 60-second progress feed, not a record. It is rebuilt on
# restart, and the THEME itself is already on disk by the time a job finishes — losing the progress
# of an in-flight upload costs a re-upload, while persisting it would be a second store to reason
# about for no benefit.
_BRAND_JOBS = {}


def _brand_jobs_gc():
    old = [k for k, v in _BRAND_JOBS.items() if time.time() - v.get("started", 0) > 1800]
    for k in old:
        _BRAND_JOBS.pop(k, None)


@app.get("/api/brand/job/{job}")
def brand_job(job: str, request: Request, since: int = 0):
    """Poll, not SSE, and that is a considered choice.

    The assessment stream is minutes long, resumable and survives a phone locking, which is what
    justifies EventSource plus Last-Event-ID plus a reconnect path. This is under a minute and the
    page is open in front of the person who started it. A poll every second has no reconnect
    semantics to get wrong, and `since` keeps each response to the new lines only.
    """
    email = _require_ready(request)
    st = _BRAND_JOBS.get(job)
    if not st:
        raise HTTPException(status_code=404, detail="no such upload")
    if st.get("user") != email:
        # Owner-scoped like everything else here: a job id is not an authorisation.
        raise HTTPException(status_code=404, detail="no such upload")
    return {"pct": st["pct"], "done": st["done"], "error": st["error"],
            "brand": st["brand"], "warnings": st["warnings"],
            "lines": st["lines"][max(0, int(since or 0)):], "total": len(st["lines"])}


@app.get("/api/brand/preview")
def brand_preview(request: Request, brand_light: str = "", brand_mid: str = "",
                  brand_dark: str = "", slide: int = 1):
    """The partner's own cover slide, as SVG, before anything is committed.

    NO EXTRACTOR IS RIGHT FOR EVERY DECK, and two wrong readings reached the operator before anyone
    looked at a slide: Microsoft's default blue on the first pass, and a synthesised dark fill within
    (1,-2,15) of the palette we had just retired on the second. The durable fix is not a cleverer
    heuristic, it is showing the artifact and letting a human say no.

    The three query parameters let the page preview an EDIT that has not been saved, so the loop is
    change -> look -> change, rather than save-and-hope. They go through proteus like any other
    override, which drops anything that is not a colour.
    """
    email = _require_ready(request)
    t = brand.get(email)
    if not t or t.get("broken"):
        raise HTTPException(status_code=404, detail="no brand to preview yet")
    ov = {"brandLight": brand_light, "brandMid": brand_mid, "brandDark": brand_dark}
    ov = {k: v for k, v in ov.items() if str(v or "").strip()}
    if ov:
        import proteus
        pal = dict(t.get("palette") or {})
        for k, v in ov.items():
            h = proteus._hex(v)
            if h:
                pal[k] = h
        # The ink is MEASURED against whatever they typed, here as everywhere else. Echoing back a
        # preview with white text on a colour that cannot carry it would be a lie in the one place
        # the partner is relying on us to be literal.
        pal["onBrandLight"] = proteus.ink_for(pal["brandLight"])
        pal["onBrandMid"] = proteus.ink_for(pal["brandMid"])
        pal["onBrandDark"] = proteus.ink_for(pal["brandDark"])
        t = dict(t, palette=pal)
    try:
        svg = brand.preview(email, theme=t, slide=max(1, min(int(slide or 1), 12)))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        _log(evt="brand_error", user=email, error=repr(e)[:200])
        raise HTTPException(status_code=500, detail="the preview could not be rendered")
    return Response(content=svg, media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store"})


@app.delete("/api/brand")
def brand_delete(request: Request):
    email = _require_ready(request)
    existed = brand.delete(email)
    _log(evt="brand_delete", user=email, existed=existed)
    return {"ok": True, "existed": existed}


@app.get("/api/brand/logo")
def brand_logo(request: Request):
    """The partner's own logo, to preview it. Owner-scoped: the path is derived from the SESSION,
    never from anything the caller sends, so there is no identifier to tamper with."""
    email = _require_ready(request)
    p = brand.logo_path(email)
    if not p:
        raise HTTPException(status_code=404, detail="no logo")
    return FileResponse(p, media_type="image/png",
                        headers={"Cache-Control": "no-store"})


# ---------------- assessment ----------------
def _job_dir(email: str, job_id: str) -> Path:
    """The one door to the files of a run. The run number can come from a web address, so the finished path
    is checked: it has to lie inside the folder of all runs."""
    base = os.path.realpath(str(JOBS_DIR))
    safe_email = re.sub(r"[^a-z0-9._-]", "_", email.lower())
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id) or safe_email.strip(".") == "":
        raise HTTPException(status_code=404, detail="job not found")
    full = os.path.normpath(os.path.join(base, safe_email, job_id))
    if not full.startswith(base + os.sep):
        raise HTTPException(status_code=404, detail="job not found")
    os.makedirs(full, exist_ok=True)
    return Path(full)


def _enforce_quota(email: str) -> None:
    """Refuse to start a run once an evaluation account has used its allowance.

    The quota lives in colt_auth beside the allow-list, because "who may use this" and "how much"
    are the same question and answering them in two places is how they drift apart. Absent from the
    map = unlimited, so every existing user is unaffected.
    Enforced HERE, before the job row is created, so a refused attempt does not consume a slot and
    does not appear in History as a run that never happened. Refusal is a 429 with the numbers in
    it, not a generic error: the person should be able to see exactly where they stand.
    """
    try:
        import colt_auth
        cap = colt_auth.quota_for(email)
    except Exception:
        return                              # never let a quota lookup break an assessment
    if not cap:
        return
    used = store.count_jobs(email)
    if used >= cap:
        _log(evt="quota_exceeded", user=email, used=used, cap=cap)
        raise HTTPException(
            status_code=429,
            detail=("Assessment limit reached: %d of %d used. This is an evaluation account. "
                    "Contact feranicus@s4biz.io to raise the limit." % (used, cap)))
    if used + 1 == cap:
        _log(evt="quota_last", user=email, used=used + 1, cap=cap)


@app.post("/api/assess")
async def assess(req: AssessReq, request: Request):
    return await _start_assessment(_require_ready(request), req, request)


async def _start_assessment(email: str, req: AssessReq, request: Request):
    """ONE way to start a run, for the page and for a key (connect.py): the same stops, the same limits, the same notices."""
    company = (req.company or "").strip()
    if not company:
        raise HTTPException(status_code=400, detail="company required")
    _no_incident(company, req.incident)
    _enforce_quota(email)
    lang = doc_lang(req.lang)
    job_id = uuid.uuid4().hex
    _job_dir(email, job_id)  # pre-create owner-scoped dir
    store.create_job(job_id, email, company, lang)
    _log(evt="assess_request", user=email, company=company, job=job_id, lang=lang)
    try:
        from . import telemetry as _t2, notify as _n2
        _n2.notify_report(email, company, kind="security assessment", phase="started",
                          ip=_t2.client_ip(request), extra={"lang": lang, "job": job_id[:8]})
    except Exception:
        pass
    try:
        from . import telemetry as _t, alerts as _a
        _a.observe_assess(email, company, _t.client_ip(request))
    except Exception:
        pass
    # Start the engine NOW, server-side, detached from any HTTP connection.
    # It used to be the SSE generator that spawned the subprocess — so closing the tab, refreshing,
    # or a phone locking its screen cancelled the generator and killed a 5-minute run. The job is now
    # owned by the server; the stream is just a viewer.
    _taken = req.acquired.strip()[:300]
    _ov = (["--allow-public-suffix"] if req.zone_survey else []) + _refine_flags(
        {"acquired_domains": _taken, "notes": "Taken over: " + _taken if _taken else "", "focus_country": req.country})
    if _ov:                                       # a second round (refine) keeps what the person said at the start, the country too
        try:
            (_job_dir(email, job_id) / "refine_request.json").write_text(json.dumps(
                {"parent": "", "answers": {"notes": "Taken over: " + _taken} if _taken else {}, "flags": _ov}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    asyncio.create_task(_run_job(job_id, email, company, lang, overrides=_ov))
    return {"job_id": job_id}


from . import connect  # noqa: E402


def _key_allowed(email: str) -> bool:
    """May this account still work? Asked at every call with a key, so a blocked account blocks its keys at once."""
    try:
        rec = user_store.get(email)
        return bool(colt_auth.email_allowed(email)) and not (rec and rec.get("disabled")) and not _must_change(email)
    except Exception:
        return False                                  # a store that can not be read refuses


async def _start_by_key(email, company, lang, request):
    return await _start_assessment(email, AssessReq(company=company, lang=lang), request)


app.include_router(connect.build_router(signed_in=_require_ready, allowed=_key_allowed, runs=lambda e: store.history(e), run_of=store.get_job, folder=_job_dir,
                                        start=_start_by_key, log=_log))


def _deck_entry(job_id: str, path: Path) -> dict:
    return {"name": path.name, "url": f"/api/assess/{job_id}/deck/{path.name}",
            "v": 2 if path.name.startswith("v2_") else 1}


def _collect_decks(job_id: str, jobdir: Path) -> list:
    # .pptx decks first, then the combined _Report.html artifact (5th deliverable).
    out = [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*.pptx"))]
    # the 5th deliverable — bespoke animated GEOPOL HTML (also accept the older _Report name)
    out += [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*_GEOPOL_Animated*.html"))]
    out += [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*_Report*.html"))]
    # footprint.py: what strangers can find about the company, and whether its mail arrives
    out += [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*_Digital_Footprint.html")) + sorted(jobdir.glob("*_Mail_Reputation.html"))]
    # THE RUN LOG, as a customer-readable txt. It is written by the engine from run.log with the
    # operator's email, our internal paths and the COST LEDGER stripped out. See
    # scripts/run_log.py for exactly what is removed and why: handing a customer the per-run AI
    # cost and the lifetime assessment count is worse than a privacy leak, it is a negotiating
    # position given away. The raw run.log is NEVER offered here.
    out += [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*_Run_Log_*.txt"))]
    # REPORT 5's machine-readable half: the CycloneDX CBOM a PKI team imports, and the findings CSV
    # for ticketing. Names come from report5.build.names() (`<company>_Quantum_CBOM.json`, ...).
    out += [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*_Quantum_CBOM.json"))]
    out += [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*_Quantum_Findings.csv"))]
    # The findings for the customer's own tools (findings_export.py): documented fields only.
    out += [_deck_entry(job_id, p) for p in sorted(jobdir.glob("*_Herkos_Findings.json")) + sorted(jobdir.glob("*_Herkos_Findings.csv"))]
    return sorted(out, key=lambda d: -d["v"])         # version 2 of the deep pass stands first


_RUNNING: dict = {}          # job_id -> asyncio.Task, so we can see what is in flight
_CANCELLED: set = set()      # job_ids the USER asked to stop — a cancel is not a crash

# THE HARD WALL. The engine bounds its own phases (RECON_BUDGET_S, ENRICH_WALL_S), but nothing
# bounded the subprocess as a whole, so a hang anywhere outside those two phases ran until the
# container was recreated. Every long-running call needs a ceiling sized to what it legitimately
# takes: a full run with a large estate and a slow model is ~12 minutes, so 45 is generous and
# still finite. Raise it with JOB_WALL_S in the droplet .env if a real run ever needs more.
JOB_WALL_S = int(os.environ.get("JOB_WALL_S") or 2700)

# WHICH INTERPRETER RUNS THE ENGINE, in one place. The container has python3 on PATH and that is
# still the default, but a hardcoded "python3" means the subprocess path cannot be exercised
# anywhere else — on Windows `python3` is a Store alias that opens a shop. A test that cannot run
# the real code is a test of a copy of it (class 2), so the name is settable.
ENGINE_PYTHON = os.environ.get("ENGINE_PYTHON") or "python3"


def _reap_orphans() -> int:
    """At boot, every row still marked `running` belongs to a process that no longer exists.

    NOT A HEURISTIC AND NOT A TIMEOUT. _RUNNING is in-process state; this function runs before any
    job can be started in THIS process, so a `running` row here is an orphan by construction. The
    browser's re-attach believes the DB, which is why the operator's 11 Nov run sat at 88% with
    nothing behind it and could not be ended by logging out.

    The reason is written into that job's own run.log, because the next thing the user does is
    open the log and ask what happened.
    """
    n = 0
    for job in store.running_jobs():
        try:
            logp = _job_dir(job["email"], job["job_id"]) / "run.log"
            with open(logp, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({
                    "evt": "error", "message": "assessment stopped: the server restarted",
                    "detail": "The run was ended by a restart of the service (a deploy, a reboot "
                              "or a crash). Nothing was running behind this page. Start it again."
                }) + "\n")
        except Exception:
            pass
        store.finish_job(job["job_id"], [], {}, status="interrupted")
        _log(evt="job_reaped", job=job["job_id"], company=job.get("company", ""),
             user=job.get("email", ""))
        n += 1
    if n:
        print("[startup] reaped %d orphaned job(s) left running by a previous process" % n,
              flush=True)
    return n


@app.on_event("startup")
async def _reap_on_boot():
    # Synchronous and cheap (one indexed query, usually zero rows). Deliberately NOT a background
    # task: a job must never be reaped AFTER this process has started a new one with the same id.
    _reap_orphans()


async def _run_job(job_id: str, email: str, company: str, lang: str, overrides: list = None,
                   engine: str = None, seed_flag: str = "--seed"):
    """Own the engine run. Writes every line to <jobdir>/run.log and finalises the DB row.
    Nothing here depends on an HTTP client being connected.

    `engine`/`seed_flag` select which engine runs: the security engine (run_assessment.py, --seed) or
    the compliance engine (compliance_assess.py, --company). Both stream PROGRESS/JSON the same way and
    print "ASSESSMENT COMPLETE", so the shared SSE viewer + deck collection work for both.

    `overrides` are extra engine flags from the post-run clarification loop (a REFINE run). They are the
    sanctioned way scope changes after the first run — the operator asserted the fact."""
    engine = engine or ENGINE
    jobdir = _job_dir(email, job_id)
    logp = jobdir / "run.log"
    _RUNNING[job_id] = asyncio.current_task()

    def _w(line: str):
        try:
            with open(logp, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
        except Exception:
            pass

    if not Path(engine).exists():
        _w(json.dumps({"evt": "error", "message": f"engine not found at {engine}"}))
        store.finish_job(job_id, [], {}, status="error"); _RUNNING.pop(job_id, None); return

    # ONE CUSTOMER, SEVERAL ANCHORS. The box takes "AS37517, alou.cv" or
    # "AS16107, AS16365, commerzbank.de, commerzbank.com" and this is where that becomes the
    # engine's own repeatable flags, which it has understood all along.
    #
    # Typed whole, "AS37517, alou.cv" became a COMPANY NAME: every ASN source was asked for an org
    # by that literal string and failed, no brand token could be derived, and the attribution gate
    # then correctly dropped eight records that DID name alou.cv - because nothing in the run said
    # alou.cv was the customer. The engine was right at every step and the input never told it
    # what it was looking at. [1 Dec 2026]
    #
    # SECURITY ENGINE ONLY. The compliance engine takes `--company` and a single legal entity, and
    # splitting a company name there would be a different, wrong thing.
    _seed, _extra, _note = company, [], ""
    if seed_flag == "--seed":
        try:
            import sys as _sys
            # Beside the engine that is ACTUALLY running, not the module-level default - same
            # shape as deck_langs/compliance_enrich above, and correct if `engine` is overridden.
            _sp = os.path.dirname(engine)
            if _sp and _sp not in _sys.path:
                _sys.path.insert(0, _sp)
            import seedparse as _seedparse
            _p = _seedparse.parse(company)
            _seed, _extra = (_p["seed"] or company), _seedparse.engine_args(_p)
            _note = _seedparse.corroboration(_p)
        except Exception as _e:
            # A PARSER THAT FAILS MUST NOT EAT THE RUN. Falling back to the raw string is exactly
            # today's behaviour, so the worst case is the old one, said out loud (class 37).
            _w(json.dumps({"evt": "warn", "message":
                           "seed parse failed (%s) - using the typed string whole"
                           % type(_e).__name__}))
    if _note:
        # SAY WHAT WAS COMBINED. Merging several anchors into one deck is a scope-widening
        # assertion by the operator; a quiet merge is the thing that puts strangers in a
        # customer's deck. It goes in the run log, where every other assertion goes.
        _w(json.dumps({"evt": "scope_asserted", "company": company, "seed": _seed,
                       "flags": _extra, "note": _note}))
        _w("[auto] " + _note)

    cmd = [ENGINE_PYTHON, "-u", engine, seed_flag, _seed, "--outdir", str(jobdir), "--lang", lang]
    cmd += _extra
    cmd += list(overrides or [])
    _then_deep = deep.on() and seed_flag == "--seed" and "--allow-public-suffix" not in cmd
    # Beside the engine: the company's own numbers (C-BIQ), attacks around it (GEOPOL), its mail reputation. An addition: a fault costs a page, never the run.
    _beside, _wait = {}, None
    if seed_flag == "--seed" and "--allow-public-suffix" not in cmd and footprint.on():
        try:
            _beside, _wait = footprint.begin(job_id, email, _seed, _extra + list(overrides or []), lang, jobdir, _w)
        except Exception as _e:
            _w(json.dumps({"evt": "warn", "message": "the parts beside the run did not start: %s" % type(_e).__name__}))
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            # COLT_USER -> the engine stamps every event + the cost ledger with the requester,
            # so Grafana can answer "which AE ran this?" and cost is attributable per person.
            # BRAND_THEME -> White Label. Set HERE, once, for the whole engine run: every deck and
            # HTML builder is a subprocess of this one and inherits os.environ, so the five
            # artifacts cannot end up half-branded. Absent when the user has no brand, and the
            # builders then render exactly as they always did.
            # QUICK: the first result comes in 3 to 7 minutes, the deep pass goes on after it.
            env={**os.environ, **(deep.QUICK if _then_deep else {}), **_beside, "COLT_USER": email, **brand.env_for(email)})
    except Exception as e:
        _w(json.dumps({"evt": "error", "message": f"failed to start engine: {e!r}"}))
        store.finish_job(job_id, [], {}, status="error"); _RUNNING.pop(job_id, None); return

    summary, completed, tail = {}, False, []
    assert proc.stdout is not None

    # THE WALL, as a watchdog rather than a wait_for around the loop: a timed-out run must keep
    # every line it already produced, and wait_for would discard the partially consumed stream.
    hit_wall = {"yes": False}

    async def _wall():
        await asyncio.sleep(JOB_WALL_S)
        hit_wall["yes"] = True
        _w(json.dumps({"evt": "error",
                       "message": "assessment stopped: it exceeded the %d minute limit"
                                  % (JOB_WALL_S // 60),
                       "detail": "The engine was still working when the time limit was reached. "
                                 "The last lines above say which phase it was in."}))
        try:
            proc.kill()
        except Exception:
            pass

    watchdog = asyncio.create_task(_wall())
    try:
        async for raw in proc.stdout:
            line = raw.decode("utf-8", "ignore").rstrip()
            if not line:
                continue
            _w(line)
            tail.append(line); tail[:] = tail[-15:]
            if line.startswith("{"):
                try:
                    o = json.loads(line)
                    if isinstance(o, dict) and o.get("evt") == "assess_done":
                        summary = {"company": o.get("company", company), "critical": o.get("crit", 0),
                                   "high": o.get("high", 0), "medium": o.get("med", 0),
                                   "low": o.get("low", 0), "decks": o.get("decks", 0),
                                   "qwen_used": o.get("qwen_used", False)}
                except Exception:
                    pass
            if "ASSESSMENT COMPLETE" in line:
                completed = True
        await proc.wait()
    except asyncio.CancelledError:
        try: proc.kill()
        except Exception: pass
        # A CANCEL IS NOT A CRASH. The same CancelledError arrives whether the user pressed Cancel
        # or the server is shutting down, and the two need different words on the page, so the
        # endpoint records the intent in _CANCELLED before it cancels the task.
        _asked = job_id in _CANCELLED
        if _asked:
            _w(json.dumps({"evt": "error", "message": "assessment cancelled",
                           "detail": "You stopped this run. The engine was killed; nothing else "
                                     "was left running."}))
        store.finish_job(job_id, [], summary, status="cancelled" if _asked else "interrupted")
        watchdog.cancel()
        _CANCELLED.discard(job_id); _RUNNING.pop(job_id, None); raise
    except Exception as e:
        _w(json.dumps({"evt": "error", "message": repr(e)[:200]}))
    finally:
        watchdog.cancel()

    if completed:
        if _wait:
            try:
                await asyncio.get_running_loop().run_in_executor(None, footprint.finish, jobdir, company, _wait, _w)
            except Exception as _e:
                _w(json.dumps({"evt": "warn", "message": "the digital footprint was not made: %s" % type(_e).__name__}))
        # THE CUSTOMER RUN LOG, written here rather than in the engine because the engine's stdout
        # IS run.log: it cannot read the file it is still writing. Redaction lives in the engine's
        # scripts/run_log.py so the rules travel with the engine and are tested with it.
        try:
            import importlib.util as _ilu
            _rl_path = os.path.join(os.path.dirname(ENGINE), "run_log.py")
            _spec = _ilu.spec_from_file_location("run_log", _rl_path)
            _rl = _ilu.module_from_spec(_spec)
            _spec.loader.exec_module(_rl)
            _rl.write(logp.read_text(encoding="utf-8", errors="replace"), company, lang, str(jobdir))
        except Exception as _e:
            # A missing log must never fail a completed assessment. The decks are the deliverable.
            print('{"evt":"run_log_error","err":"%s"}' % repr(_e)[:140], flush=True)
        decks = _collect_decks(job_id, jobdir)
        if _then_deep:
            try:
                deep.add(job_id, email, company, lang, overrides or [])       # before "done": the page asks at once
            except Exception as _e:
                _w(json.dumps({"evt": "warn", "message": "the deep pass was not queued: %s" % type(_e).__name__}))
        store.finish_job(job_id, decks, summary, status="done")
        connect.finished(email, job_id, company, "done", summary)
        try:
            from . import notify as _n3
            _kind = "compliance assessment" if engine != ENGINE else "security assessment"
            _extra = {"files": len(decks), "lang": lang}
            for _k in ("critical", "high", "medium", "low"):
                if summary.get(_k) is not None:
                    _extra[_k] = summary.get(_k)
            _n3.notify_report(email, company, kind=_kind, phase="finished", extra=_extra)
        except Exception:
            pass
    elif hit_wall["yes"]:
        # The reason is already in the log, written by the watchdog at the moment it fired. Saying
        # "assessment failed" on top of it would describe the same event twice, in two voices.
        store.finish_job(job_id, [], summary, status="timeout")
    else:
        _w(json.dumps({"evt": "error", "message": "assessment failed",
                       "detail": "\n".join(tail) or "no output"}))
        store.finish_job(job_id, [], summary, status="error")
    _CANCELLED.discard(job_id)
    _RUNNING.pop(job_id, None)


async def _assess_stream(job_id: str, email: str, start_line: int = 0):
    """SSE viewer over <jobdir>/run.log. Resumable: each frame carries an `id:` (the line number),
    so on reconnect the browser sends Last-Event-ID and we resume exactly where it left off —
    no duplicate lines, no lost progress, and the run itself never depended on this connection."""
    job = store.get_job(job_id)
    if not job or job["email"] != email.lower():
        yield _sse({"evt": "error", "message": "job not found"})
        return

    jobdir = _job_dir(email, job_id)
    logp = jobdir / "run.log"
    n = 0                      # lines emitted so far
    idle = 0.0

    while True:
        if logp.exists():
            try:
                with open(logp, "r", encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().split("\n")
            except Exception:
                lines = []
            while n < len(lines) - 1:            # last element is the partial/empty tail
                line = lines[n]; n += 1
                if n <= start_line:              # already delivered before the reconnect
                    continue
                if line.strip():
                    yield _sse({"evt": "progress", "line": line}, eid=n)

        job = store.get_job(job_id) or {}
        status = job.get("status", "running")
        if status != "running":
            # drain whatever landed between the last read and the status flip
            await asyncio.sleep(0.2)
            if logp.exists():
                try:
                    with open(logp, "r", encoding="utf-8", errors="replace") as fh:
                        lines = fh.read().split("\n")
                except Exception:
                    lines = []
                while n < len(lines) - 1:
                    line = lines[n]; n += 1
                    if n > start_line and line.strip():
                        yield _sse({"evt": "progress", "line": line}, eid=n)
            if status == "done":
                yield _sse({"evt": "done", "decks": job.get("decks") or [],
                            "summary": job.get("summary") or {}})
            else:
                # CARRY THE STATUS, not just "failed". cancelled / timeout / interrupted are four
                # different things to tell a person, and the page cannot distinguish them from a
                # generic error message. The log already holds the full reason; this is the label.
                yield _sse({"evt": "error", "status": status,
                            "message": "assessment failed", "detail": "see the log above"})
            return

        await asyncio.sleep(0.4)
        idle += 0.4
        if idle >= 15:                            # keep proxies + mobile radios from idling us out
            idle = 0.0
            yield ": keepalive\n\n"


def _sse(obj: dict, eid: int = None) -> str:
    # `id:` makes the stream RESUMABLE — the browser replays it back as Last-Event-ID on reconnect.
    head = ("id: %d\n" % eid) if eid is not None else ""
    return head + "data: " + json.dumps(obj) + "\n\n"


@app.get("/api/assess/{job_id}/status")
def assess_status(job_id: str, request: Request):
    """Polling fallback: works when SSE is impossible (locked phone, dead radio, proxy that buffers).
    The truth lives in the DB + run.log, not in a connection."""
    email = _require_ready(request)
    job = store.get_job(job_id)
    if not job or job["email"] != email.lower():
        raise HTTPException(status_code=404, detail="job not found")
    logp = _job_dir(email, job_id) / "run.log"
    lines = []
    if logp.exists():
        try:
            lines = [l for l in logp.read_text(encoding="utf-8", errors="replace").split("\n") if l.strip()]
        except Exception:
            pass
    return {"status": job.get("status"), "company": job.get("company"), "lang": job.get("lang"),
            "lines": lines, "decks": job.get("decks") or [], "summary": job.get("summary") or {},
            "running": job_id in _RUNNING}


@app.post("/api/assess/{job_id}/cancel")
async def assess_cancel(job_id: str, request: Request):
    """Stop a run. Owner-scoped, idempotent, and honest about which of the two cases it hit.

    TWO CASES, ONE BUTTON:
      * the job is in _RUNNING  -> cancel the task; the handler kills the engine subprocess and
        writes status='cancelled'. The kill is what actually stops the work; flipping the DB row
        without it would leave Shodan queries and paid model calls running behind a finished page.
      * the job is NOT in _RUNNING but the row says running -> an orphan this process does not own
        (a restart between the reaper and now). There is nothing to kill, so the row is corrected.

    `stopped` says which one happened, because "we killed it" and "there was nothing to kill" are
    different facts and a button that reports the same thing either way teaches nobody anything.
    """
    email = _require_ready(request)
    job = store.get_job(job_id)
    if not job or job["email"] != email.lower():
        raise HTTPException(status_code=404, detail="job not found")
    if job.get("status") != "running":
        # Idempotent on purpose: a double click, or a cancel that races the engine finishing, must
        # not 500 and must not rewrite a finished run.
        return {"ok": True, "status": job.get("status"), "stopped": False, "already": True}

    task = _RUNNING.get(job_id)
    if task is not None:
        _CANCELLED.add(job_id)
        task.cancel()
        _log(evt="assess_cancel", user=email, job=job_id, company=job.get("company", ""),
             owned=True)
        return {"ok": True, "status": "cancelled", "stopped": True, "already": False}

    store.finish_job(job_id, [], {}, status="interrupted")
    _log(evt="assess_cancel", user=email, job=job_id, company=job.get("company", ""),
         owned=False)
    return {"ok": True, "status": "interrupted", "stopped": False, "already": False}


# ------------------------------------------------------------------ the deep pass (deep/) ---
@app.on_event("startup")
async def _start_deep():
    deep.start(_job_dir, _collect_decks)
    from . import cmdb
    cmdb.start()
    assure.start()


def _own_job(request: Request, job_id: str) -> dict:
    email = _require_ready(request)
    job = store.get_job(job_id)
    if not job or job["email"] != email.lower():
        raise HTTPException(status_code=404, detail="job not found")
    return job


@app.post("/api/attack-check")
async def attack_check(request: Request):
    """Reads a log of the customer's own web server or firewall and says whether a machine attacked it (attackcheck.py). In memory
    only: the file is not stored, not logged and not sent to a model. Our own log gets the verdict and the size, nothing of the content."""
    email = _require_ready(request)
    most, buf = 20 * 1024 * 1024, bytearray()
    async for part in request.stream():
        buf += part
        if len(buf) > most:
            raise HTTPException(status_code=413, detail="The file is larger than 20 MB. Take the last day only.")
    raw = bytes(buf)
    if raw[:2] == b"\x1f\x8b":
        import zlib
        try:
            raw = zlib.decompressobj(31).decompress(raw, 8 * most)        # a small packed file must not fill the memory
        except zlib.error:
            raise HTTPException(status_code=422, detail="This .gz file is broken.")
    if not raw.strip():
        raise HTTPException(status_code=422, detail="The file is empty.")
    if os.path.dirname(ENGINE) not in sys.path:
        sys.path.insert(0, os.path.dirname(ENGINE))
    import attackcheck
    out = await asyncio.to_thread(attackcheck.check, raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8", "replace"))
    _log(evt="attack_check", user=email, verdict=out["verdict"], lines=out["lines"], signs=[s["key"] for s in out["signs"]])
    return out


from . import extras  # noqa: E402

app.include_router(extras.build_router(ready=_require_ready, own_job=_own_job, job_dir=_job_dir, client_ip=_client_ip, log=_log))


@app.get("/api/assess/{job_id}/deep")
def deep_state(job_id: str, request: Request):
    """Where the deep pass of this run stands. state: off | none | waiting | running | done | failed | stopped."""
    job = _own_job(request, job_id)
    d = deep.get(job_id)
    if not d:
        return {"state": "none" if deep.on() else "off"}
    out = {k: d[k] for k in ("state", "step", "note", "ahead", "began", "ended", "result")}
    if d["state"] in ("running", "failed"):
        out["log"] = deep.tail(_job_dir(job["email"], job_id))
    return dict(out, decks=job.get("decks") or []) if d["state"] == "done" else out


@app.post("/api/assess/{job_id}/deep")
def deep_start(job_id: str, request: Request):
    """Start it by hand: for an older run, or once more after a fault."""
    job = _own_job(request, job_id)
    d = deep.get(job_id)
    if job["status"] != "done" or (d and d["state"] in ("waiting", "running")):
        raise HTTPException(status_code=409, detail="it is already in work, or there is no first result yet")
    _no_incident(job["company"])
    jd = _job_dir(job["email"], job_id)
    if not (jd / "findings.json").exists():
        raise HTTPException(status_code=409, detail="only a security assessment can be researched deeper")
    try:
        flags = json.loads((jd / "refine_request.json").read_text(encoding="utf-8")).get("flags") or []
    except (OSError, ValueError):
        flags = []
    if not deep.add(job_id, job["email"], job["company"], job["lang"], flags):
        raise HTTPException(status_code=429, detail="today's deep passes are used, or it is switched off")
    return {"ok": True}


@app.post("/api/assess/{job_id}/deep/stop")
def deep_stop(job_id: str, request: Request):
    _own_job(request, job_id)
    return {"ok": True, "stopped": deep.stop(job_id)}


@app.get("/api/assess/{job_id}/events")
async def assess_events(job_id: str, request: Request):
    email = _require_ready(request)
    # Standard SSE resume: the browser sends back the last id it saw.
    try:
        start_line = int(request.headers.get("last-event-id") or 0)
    except ValueError:
        start_line = 0
    return StreamingResponse(
        _assess_stream(job_id, email, start_line),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/assess/{job_id}/deck/{name}")
def assess_deck(job_id: str, name: str, request: Request):
    email = _require_ready(request)
    job = store.get_job(job_id)
    if not job or job["email"] != email.lower():
        raise HTTPException(status_code=404, detail="not found")
    # prevent path traversal — only a bare filename; allow the .pptx decks, the _Report.html,
    # and the GENERATED customer run log. `.txt` is gated on the _Run_Log_ marker on purpose:
    # run.log itself carries the operator's email on every line and must never be reachable here.
    low = name.lower()
    if ("/" in name or "\\" in name or ".." in name
            or not (low.endswith(".pptx") or low.endswith(".html")
                    or (low.endswith(".txt") and "_run_log_" in low)
                    or low.endswith("_quantum_cbom.json") or low.endswith("_quantum_findings.csv")
                    or low.endswith("_herkos_findings.json") or low.endswith("_herkos_findings.csv"))):
        raise HTTPException(status_code=400, detail="bad filename")
    jobdir = _job_dir(email, job_id)
    path = jobdir / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="deck not found")
    media = ("text/html" if low.endswith(".html")
             else "text/plain; charset=utf-8" if low.endswith(".txt")
             else "application/json" if low.endswith(".json")
             else "text/csv; charset=utf-8" if low.endswith(".csv")
             else "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    # HTML report and the run log open in the browser; decks download as attachments.
    disp = "inline" if (low.endswith(".html") or low.endswith(".txt")) else "attachment"
    return FileResponse(str(path), media_type=media, filename=name,
                        content_disposition_type=disp)


# ---------------------------------------------------------------- clarify + refine ---
# jobhuntwow gap->answer model (docs/TAILOR_LOGIC.md §4): deliver the artifacts first, then let the
# operator answer clarification questions / add facts and REFINE. clarify.json is written by the
# engine at the end of every run; /refine turns answers into override flags and re-runs the engine.

_IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")
_CIDR_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}/\d{1,2}$")
_ASN_RE = re.compile(r"^AS?\d+$", re.I)


def _split_tokens(v) -> list:
    """Accept a list OR a free-text string ('a, b; c') and return clean tokens."""
    if isinstance(v, list):
        items = v
    else:
        items = re.split(r"[,\n;]+", str(v or ""))
    return [t.strip() for t in items if str(t).strip()]


def _refine_flags(answers: dict) -> list:
    """Map clarify answers (keyed by the question's `maps_to`) into run_assessment.py flags.

    All parsing lives here so the frontend just posts the raw answers. A token that looks like an IP
    becomes --pin, a CIDR becomes --net, an ASxxxx becomes --asn, otherwise a domain (--domain), and
    'not mine' answers become --exclude-domain (autodiscover normalises IP vs apex)."""
    flags: list = []
    a = answers or {}

    def _host_of(tok: str) -> str:
        return tok.split()[0].split(":")[0].strip()   # "1.2.3.4:443 nginx" -> "1.2.3.4"

    for tok in _split_tokens(a.get("include_domains")):
        flags += ["--domain", _host_of(tok)]
    for tok in _split_tokens(a.get("acquired_domains")):
        if re.match(r"^(https?://)?([a-z0-9-]+\.)+[a-z]{2,24}(/|$)", tok, re.I):
            flags += ["--acquired", re.sub(r"^https?://", "", tok.lower()).split("/")[0]]
    if re.fullmatch(r"[A-Za-z]{2}", str(a.get("focus_country") or "")):
        flags += ["--country", str(a["focus_country"]).upper()]
    for tok in _split_tokens(a.get("service_hosts")):
        if re.fullmatch(r"([a-z0-9-]+\.){1,8}[a-z]{2,24}", tok.lower()):
            flags += ["--service-host", tok.lower()]
    for tok in _split_tokens(a.get("include_nets")):
        flags += ["--net", tok]
    for tok in _split_tokens(a.get("include_asns")):
        flags += ["--asn", tok]

    # free-text "known netblocks or ASNs" — split by shape
    for tok in _split_tokens(a.get("netblocks_or_asns")):
        if _CIDR_RE.match(tok):
            flags += ["--net", tok]
        elif _ASN_RE.match(tok):
            flags += ["--asn", "AS" + re.sub(r"\D", "", tok)]
        elif _IP_RE.match(tok):
            flags += ["--pin", tok]
        elif "." in tok:
            flags += ["--domain", _host_of(tok)]

    # free-text "extra hosts/domains to add"
    for tok in _split_tokens(a.get("hosts_or_domains")):
        h = _host_of(tok)
        if _IP_RE.match(h):
            flags += ["--pin", h]
        elif _CIDR_RE.match(h):
            flags += ["--net", h]
        elif "." in h:
            flags += ["--domain", h]

    # "do these servers belong to the customer?" checkboxes. Own key: the free-text question above
    # shares one form field per key, so a shared key would overwrite the ticked boxes.
    for tok in _split_tokens(a.get("pin_hosts")):
        if _IP_RE.match(_host_of(tok)):
            flags += ["--pin", _host_of(tok)]

    # "these are NOT mine" — from the exclude checkboxes (host:port) or a free-text list
    for tok in _split_tokens(a.get("exclude_hosts")) + _split_tokens(a.get("exclude_domains")):
        flags += ["--exclude-domain", _host_of(tok)]

    if a.get("platform_operator") in (True, "true", "yes", "on", 1, "1"):
        flags += ["--platform-operator"]

    notes = str(a.get("notes") or "").strip()
    if notes:
        flags += ["--notes", notes[:2000]]

    return flags


@app.get("/api/assess/{job_id}/clarify")
def assess_clarify(job_id: str, request: Request):
    """Return the post-run clarification questions (clarify.json) for a finished job."""
    email = _require_ready(request)
    job = store.get_job(job_id)
    if not job or job["email"] != email.lower():
        raise HTTPException(status_code=404, detail="job not found")
    p = _job_dir(email, job_id) / "clarify.json"
    if not p.exists():
        return {"questions": [], "summary": {}, "company": job.get("company")}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {"questions": [], "summary": {}, "company": job.get("company")}


@app.post("/api/assess/{job_id}/refine")
async def assess_refine(job_id: str, req: RefineReq, request: Request):
    """Answer the clarification questions -> a NEW child run, correctly re-scoped.

    We re-run the whole engine (from --seed company) with the answer-derived override flags rather
    than patching the old artifacts: recon is where scope is decided, so the clean way to change
    scope is to re-resolve it with the operator's asserted facts. The child streams exactly like the
    original assessment (same /events + /status)."""
    email = _require_ready(request)
    parent = store.get_job(job_id)
    if not parent or parent["email"] != email.lower():
        raise HTTPException(status_code=404, detail="job not found")

    flags = _refine_flags(req.answers)
    if not flags:
        raise HTTPException(status_code=400, detail="no changes supplied")

    company = parent.get("company") or ""
    _no_incident(company)
    lang = doc_lang(req.lang, parent.get("lang"))
    # WHAT WAS ANSWERED BEFORE STILL HOLDS. Each round used to start from nothing, so the second set
    # of answers forgot the first.
    try:
        before = json.loads((_job_dir(email, job_id) / "refine_request.json").read_text(encoding="utf-8")).get("flags") or []
    except (OSError, ValueError):
        before = []
    flags = list(before) + flags
    try:
        deep.stop(job_id)                        # its successor starts now, two would do the same work
    except Exception:
        pass
    child_id = uuid.uuid4().hex
    cdir = _job_dir(email, child_id)
    store.create_job(child_id, email, company, lang)
    # provenance: what the operator asserted, and which run it refines
    try:
        (cdir / "refine_request.json").write_text(
            json.dumps({"parent": job_id, "answers": req.answers, "flags": flags}, ensure_ascii=False),
            encoding="utf-8")
    except Exception:
        pass
    _log(evt="assess_refine", user=email, company=company, job=child_id, parent=job_id,
         flags=len(flags))
    asyncio.create_task(_run_job(child_id, email, company, lang, overrides=flags))
    return {"job_id": child_id, "parent": job_id}


# ---------------------------------------------------------------- COMPLIANCE MODULE ---
# NIS2 / Cyber Resilience Act / EU AI Act. Same shape as Assess: one company-name input -> the
# compliance engine (compliance_assess.py) produces 3 regime decks + a roadmap deck + an animated HTML
# report, then surfaces clarification questions the operator answers to refine scope. The shared
# streaming/status/deck/clarify endpoints are engine-agnostic (they read the job's run.log + jobdir);
# only START and REFINE need to know the engine, so only those are compliance-specific.

def _compliance_refine_flags(answers: dict) -> list:
    """Map compliance clarify answers (keyed by `maps_to`) into compliance_assess.py flags."""
    a = answers or {}
    flags: list = []
    sector = str(a.get("sector") or "").strip()
    if sector:
        flags += ["--sector", sector[:160]]
    size = str(a.get("size_band") or "").strip().lower()
    if size in ("micro", "small", "medium", "large"):
        flags += ["--size-band", size]
    if a.get("sells_digital_products") is not None:
        flags += ["--sells-digital", "yes" if a.get("sells_digital_products") in (True, "true", "yes", "on", 1, "1") else "no"]
    if a.get("builds_or_deploys_ai") is not None:
        flags += ["--builds-ai", "yes" if a.get("builds_or_deploys_ai") in (True, "true", "yes", "on", 1, "1") else "no"]
    for tok in _split_tokens(a.get("countries")):
        c = re.sub(r"[^A-Za-z]", "", tok).upper()[:2]
        if len(c) == 2:
            flags += ["--country", c]
    notes = str(a.get("notes") or "").strip()
    if notes:
        flags += ["--notes", notes[:2000]]
    return flags


@app.post("/api/compliance")
async def compliance(req: ComplianceReq, request: Request):
    email = _require_ready(request)
    company = (req.company or "").strip()
    if not company:
        raise HTTPException(status_code=400, detail="company required")
    _no_incident(company)
    _enforce_quota(email)          # Assess and Compliance share one allowance
    lang = doc_lang(req.lang)
    job_id = uuid.uuid4().hex
    _job_dir(email, job_id)
    store.create_job(job_id, email, company, lang)
    _log(evt="compliance_request", user=email, company=company, job=job_id, lang=lang)
    try:
        from . import telemetry as _t2, notify as _n2
        _n2.notify_report(email, company, kind="compliance assessment", phase="started",
                          ip=_t2.client_ip(request), extra={"lang": lang, "job": job_id[:8]})
    except Exception:
        pass
    try:
        from . import telemetry as _t, alerts as _a
        _a.observe_assess(email, company, _t.client_ip(request))
    except Exception:
        pass
    _j = jurisdiction_ok(req.jurisdiction)
    asyncio.create_task(_run_job(job_id, email, company, lang,
                                 overrides=(["--jurisdiction", _j] if _j else []),
                                 engine=COMPLIANCE_ENGINE, seed_flag="--company"))
    return {"job_id": job_id, "jurisdiction": _j}


@app.post("/api/compliance/{job_id}/refine")
async def compliance_refine(job_id: str, req: ComplianceRefineReq, request: Request):
    """Answer the compliance clarification questions -> a NEW child run, re-scoped with the
    operator-confirmed facts (which OVERRIDE the model's inference)."""
    email = _require_ready(request)
    parent = store.get_job(job_id)
    if not parent or parent["email"] != email.lower():
        raise HTTPException(status_code=404, detail="job not found")
    flags = _compliance_refine_flags(req.answers)
    if not flags:
        raise HTTPException(status_code=400, detail="no changes supplied")
    company = parent.get("company") or ""
    _no_incident(company)
    lang = doc_lang(req.lang, parent.get("lang"))
    child_id = uuid.uuid4().hex
    cdir = _job_dir(email, child_id)
    store.create_job(child_id, email, company, lang)
    try:
        (cdir / "refine_request.json").write_text(
            json.dumps({"parent": job_id, "answers": req.answers, "flags": flags}, ensure_ascii=False),
            encoding="utf-8")
    except Exception:
        pass
    _log(evt="compliance_refine", user=email, company=company, job=child_id, parent=job_id,
         flags=len(flags))
    _j = jurisdiction_ok(req.jurisdiction)
    asyncio.create_task(_run_job(child_id, email, company, lang,
                                 overrides=(["--jurisdiction", _j] if _j else []) + flags,
                                 engine=COMPLIANCE_ENGINE, seed_flag="--company"))
    return {"job_id": child_id, "parent": job_id, "jurisdiction": _j}


@app.get("/api/history")
def history(request: Request):
    email = _require_ready(request)
    out = []
    try:
        second = deep.states(email)
    except Exception:
        second = {}                                    # an extra on this page never costs the page
    for j in store.history(email):
        out.append({
            "job_id": j["job_id"],
            "company": j["company"],
            "date": j["created"],
            "status": j["status"],
            "deep": second.get(j["job_id"], ""),
            "decks": j["decks"],
            "summary": j.get("summary", {}),
        })
    return out


# ---------------- assistant (cassandra) ----------------
@app.post("/api/assist")
async def assist(req: AssistReq, request: Request):
    _require_ready(request)
    message = (req.message or "").strip()
    if not message:
        return {"reply": "(say something and I'll help)"}
    _log(evt="assist_query", chars=len(message))
    try:
        reply = await asyncio.to_thread(assistant.assist, message)
    except Exception as e:
        reply = ("The inference service is busy right now (I tried the primary and the fallback). "
                 "Give it a few seconds and resend.  [%s]" % (repr(e)[:120]))
    return {"reply": reply}


# ---------------- SPA (built frontend) ----------------
_DIST = Path(FRONTEND_DIST)
if (_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_DIST / "assets")), name="assets")


# A single-page app catch-all answers 200 to EVERYTHING, which is wrong twice over:
#   1. a scanner walking a wordlist (/file6.php, /wp-includes/..., /.env) gets 200 on every entry, so
#      its report says our host "has" all of it — free advertising that we look like a soft target;
#   2. our own path_probe / dir_bruteforce alert rules key on 404/403, so the textbook case they were
#      written for never fired.
# Real SPA routes are a short, known list. Everything else that looks like a FILE (has an extension)
# or matches a known probe gets an honest 404.
# Keep this in step with App.jsx's <Route> list. It was already stale (impressum/contact were
# missing) — harmless only because _is_probe ALSO requires a probe hint, but a whitelist that does
# not list the real routes is a trap waiting for the first route whose name contains ".git" or "sh".
_APP_ROUTES = {"", "login", "app", "privacy", "impressum", "contact", "demo",
               "experience", "partners", "perseus", "partner-news", "alerts"}
_PROBE_HINT = (".php", ".asp", ".aspx", ".jsp", ".cgi", ".env", ".git", ".sql", ".bak", ".old",
               ".zip", ".tar", ".gz", ".yml", ".yaml", ".ini", ".conf", ".sh", ".py", ".rb",
               ".db", ".sqlite", ".pem", ".key", ".log", ".swp", ".htpasswd",
               "wp-", "wordpress", "phpmyadmin", "xmlrpc", "vendor/", "cgi-bin", "shell",
               "adminer", "solr", "actuator", "struts", "config.json", "credentials",
               "id_rsa", "backup", "dump")

# THE DOT-DIRECTORY GAP (found in production, 2026-07). A scanner asked for `/.svn/wc.db` and got
# 200 — because the old rule looked for the substring "/." while `strip("/")` had already removed
# the LEADING slash, so ".svn/wc.db" never matched. `.aws/credentials` and `.ssh/id_rsa` leaked the
# same way. These are the highest-value paths a scanner asks for: a readable .svn or .git working
# copy leaks SOURCE, .aws leaks cloud keys, .ssh leaks private keys.
# Any path SEGMENT beginning with a dot is a probe. We serve no dotfiles; /.well-known is exempt
# because ACME and security.txt legitimately live there.
_DOTSEG = re.compile(r"(?:^|/)\.[^/]")


def _is_probe(path: str) -> bool:
    p = path.lower().strip("/")
    if not p:
        return False
    root = p.split("/", 1)[0]
    if root in _APP_ROUTES:
        return False
    if p.startswith(".well-known/"):
        return False
    if _DOTSEG.search("/" + p):
        return True
    return any(h in p for h in _PROBE_HINT)


@app.get("/{full_path:path}")
def spa(full_path: str):
    # never shadow the API namespace
    if full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="not found")
    # serve a real static file if it exists (favicon, etc.)
    if full_path:
        candidate = _DIST / full_path
        if candidate.is_file() and _DIST in candidate.resolve().parents:
            return FileResponse(str(candidate))
    # obvious scanner bait -> 404. It never existed; say so.
    if _is_probe(full_path):
        raise HTTPException(status_code=404, detail="not found")
    index = _DIST / "index.html"
    if index.is_file():
        # Never from a cache: this small file names the scripts of the current release.
        return FileResponse(str(index), headers={"Cache-Control": "no-cache"})
    # tolerate dist/ being absent during dev
    return HTMLResponse(
        "<h1>cybergod.ai</h1>"
        "<p>Frontend build not found (webapp/frontend/dist). The API is live under /api/.</p>",
        status_code=200,
    )
