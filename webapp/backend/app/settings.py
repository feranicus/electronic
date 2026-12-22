"""Central config for the Cybergod.ai web app backend — everything from env (same names the bots use)."""
import os
from pathlib import Path

# --- repo layout (for the default local engine path) ---
# app/ -> backend/ -> webapp/ -> repo root
_APP_DIR   = Path(__file__).resolve().parent
BACKEND_DIR = _APP_DIR.parent
WEBAPP_DIR  = BACKEND_DIR.parent
REPO_ROOT   = WEBAPP_DIR.parent

# --- data / sessions ---
DATA_DIR = Path(os.getenv("DATA_DIR", str(BACKEND_DIR / "data")))
JOBS_DIR = Path(os.getenv("JOBS_DIR", str(DATA_DIR / "jobs")))

# --- auth / session ---
_INSECURE_DEFAULT = "dev-insecure-change-me"


def _session_secret():
    """(secret, source). The key that signs every login cookie, and it must OUTLIVE the container.

    WHY (18 Dec 2026). Every ship logged every user out. A session is a signed cookie, so it
    survives a redeploy only if the signing key does. The key came from the SESSION_SECRET env var,
    which no deploy path writes, so the container fell back to the literal default above - which is
    also in this PUBLIC repository, meaning anyone could have signed a cookie for any address.

    Now: an explicit SESSION_SECRET still wins (staging, tests, a deliberate rotation). Otherwise the
    key is generated ONCE and kept beside the user store on the persistent /data volume, mode 0600,
    so every later container signs and verifies with the same key and nobody is thrown out by a
    deploy. The default literal is never used for signing again.
    """
    env = os.getenv("SESSION_SECRET", "")
    if env and env != _INSECURE_DEFAULT:
        return env, "env"
    path = DATA_DIR / ".session_secret"
    try:
        if path.exists():
            v = path.read_text(encoding="utf-8").strip()
            if len(v) >= 32:
                return v, "file"
        import secrets
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        v = secrets.token_hex(32)
        # O_EXCL: if two workers start together, exactly one writes and the other reads its key.
        try:
            fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(v)
            return v, "generated"
        except FileExistsError:
            return path.read_text(encoding="utf-8").strip(), "file"
    except OSError as exc:
        # A data volume we cannot write is a broken deployment. Refuse to sign with a key everyone
        # can read; a random per-process key logs people out on restart, which is the lesser harm.
        import secrets
        print('{"evt":"session_secret","source":"ephemeral","err":%r}' % str(exc)[:200], flush=True)
        return secrets.token_hex(32), "ephemeral"


SESSION_SECRET, SESSION_SECRET_SOURCE = _session_secret()
SESSION_COOKIE       = os.getenv("SESSION_COOKIE", "colt_session")
SESSION_MAX_AGE      = int(os.getenv("SESSION_MAX_AGE", str(60 * 60 * 12)))  # 12h
SESSION_COOKIE_SECURE = os.getenv("SESSION_COOKIE_SECURE", "0").lower() in ("1", "true", "yes")
ALLOWED_EMAIL_DOMAIN = os.getenv("ALLOWED_EMAIL_DOMAIN", "colt.net")

# COLT_BOT_PASSWORD / GMAIL_SENDER / GMAIL_SA_B64 / REQUIRE_2FA are consumed directly by colt_auth.

# --- assessment engine (subprocess) ---
# In the container the engine lives at /opt/shodan-skill/scripts/run_assessment.py.
# Locally, default to the repo copy so `python -m app.main` works out of the box.
_DEFAULT_ENGINE = REPO_ROOT / "hermes-skills" / "shodan-assessment" / "scripts" / "run_assessment.py"
ENGINE = os.getenv("ENGINE", str(_DEFAULT_ENGINE))
# Compliance module engine (NIS2 / CRA / EU AI Act) lives BESIDE the security engine — derive it from
# ENGINE's own directory, never from REPO_ROOT. In the container ENGINE is overridden by env to
# /opt/shodan-skill/scripts/run_assessment.py, so REPO_ROOT-relative paths point at a non-existent
# /hermes-skills/... (this exact bug 404'd the first live compliance run). Both scripts are COPYed
# into the same dir, so with_name() always resolves correctly whatever ENGINE points to.
COMPLIANCE_ENGINE = os.getenv("COMPLIANCE_ENGINE") or str(Path(ENGINE).with_name("compliance_assess.py"))

# --- assistant (cassandra / DeepSeek on DO serverless) ---
OPENAI_API_KEY  = os.getenv("OPENAI_API_KEY", "")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://inference.do-ai.run/v1").rstrip("/")
ASSIST_MODEL    = os.getenv("ASSIST_MODEL", os.getenv("ENRICH_MODEL", "deepseek-v4.1-flash-1214"))
ASSIST_FALLBACK = os.getenv("ASSIST_FALLBACK_MODEL", "openai-gpt-oss-120b")
ASSIST_TIMEOUT  = int(os.getenv("ASSIST_TIMEOUT", "60"))
ASSIST_MAX_TOKENS = int(os.getenv("ASSIST_MAX_TOKENS", "1200"))

# --- SPA (built frontend) ---
FRONTEND_DIST = Path(os.getenv("FRONTEND_DIST", str(WEBAPP_DIR / "frontend" / "dist")))

# --- CORS (dev convenience; prod serves SPA same-origin) ---
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "")

DATA_DIR.mkdir(parents=True, exist_ok=True)
JOBS_DIR.mkdir(parents=True, exist_ok=True)
