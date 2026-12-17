#!/usr/bin/env python3
"""
caddyguard agent — runs ON THE DROPLET. Makes the shared Caddyfile un-breakable.

    caddyguard migrate            split the live monolith into per-project fragments
    caddyguard write NAME FILE    replace ONE project's fragment, validate, apply, rollback on fail
    caddyguard assemble --apply   rebuild the monolith from fragments, validate, apply
    caddyguard restore NAME       recover one project's fragment from the newest good backup
    caddyguard check [--heal]     validate the LIVE file; alert; optionally self-heal
    caddyguard show               what the guard currently knows

WHY (the 2026-08-07 outage)
---------------------------
Four projects (colt, polara/klima, jhw, jev) each append a MARKED block into ONE shared file,
/opt/videodead/Caddyfile. On 2026-08-06 16:15:56 UTC a deploy truncated jobhuntwow's block —
directives and closing brace gone. Nothing noticed, because **Caddy reads its config only at
start**: the running process served from memory for 12 hours. Patchwatch's kernel upgrade rebooted
the box at 04:22:42; Caddy re-read the file, rejected it, and every domain died together.

Three properties fix that class of failure, and this file implements all three:
  1. ISOLATION  — a project may only ever write its OWN fragment. The monolith is GENERATED.
                  One project can no longer delete another's bytes, because it never touches them.
  2. WRITE-TIME VALIDATION — nothing reaches the live file until `caddy validate` accepts it, using
                  the running container's OWN image AND environment (line 3 uses an env placeholder;
                  validating without the env produces a phantom error — that cost us a whole cycle).
  3. RUNTIME DETECTION — `check` runs on a timer against the LIVE file, so latent damage is found
                  in minutes instead of at the next reboot.

WHY NOT conf.d + import: the container bind-mounts a single FILE (/opt/videodead/Caddyfile ->
/etc/caddy/Caddyfile). An import directory would need a new mount, i.e. editing videodead's compose
and RECREATING the shared proxy — a deliberate outage of every site to fix an outage. The fragment
+ assembler design gives the same isolation guarantee with no mount change.

IN-PLACE WRITES ONLY. The mount is a single file, so the container is bound to its INODE. `mv` onto
the target swaps the inode and the container silently keeps reading the OLD file forever. Every
write here is truncate-and-write (`open(...,"w")`), which preserves the inode.
"""
import contextlib
import hashlib
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.parse
import urllib.request

LIVE = os.environ.get("CADDYFILE", "/opt/videodead/Caddyfile")
ROOT = "/opt/caddyguard"
FRAG = os.path.join(ROOT, "blocks")
BAKD = os.path.join(ROOT, "backups")
STATE = os.path.join(ROOT, "state.json")
ENVF = "/opt/colt-stack/assess-bot/.env"

BEGIN = re.compile(r"^#\s*([A-Za-z0-9_.:-]+)\s+BEGIN\b")
END = re.compile(r"^#\s*([A-Za-z0-9_.:-]+)\s+END\b")


def sh(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", **kw)


# ---------------------------------------------------------------- container facts
def container():
    r = sh(["docker", "ps", "-a", "--format", "{{.Names}}"])
    for n in (r.stdout or "").split():
        if "caddy" in n.lower():
            return n
    return ""


def image_and_env(c):
    img = sh(["docker", "inspect", "-f", "{{.Config.Image}}", c]).stdout.strip() or "caddy:2-alpine"
    env = sh(["docker", "inspect", "-f", "{{range .Config.Env}}{{println .}}{{end}}", c]).stdout
    args = []
    for e in env.splitlines():
        e = e.strip()
        if "=" in e and not e.startswith(("PATH=", "HOME=", "HOSTNAME=")):
            args += ["-e", e]
    return img, args


# ---------------------------------------------------------------- structural checks
def balance(text):
    code = "\n".join(l.split("#")[0] for l in text.split("\n"))
    return code.count("{"), code.count("}")


def markers(text):
    """{name: (begin_idx, end_idx)} plus a list of structural complaints."""
    lines, open_at, spans, bad = text.split("\n"), {}, {}, []
    for i, ln in enumerate(lines):
        mb, me = BEGIN.match(ln.strip()), END.match(ln.strip())
        if mb:
            if mb.group(1) in open_at:
                bad.append("duplicate BEGIN for %s at line %d" % (mb.group(1), i + 1))
            open_at[mb.group(1)] = i
        elif me:
            n = me.group(1)
            if n not in open_at:
                bad.append("END without BEGIN for %s at line %d" % (n, i + 1))
            else:
                spans[n] = (open_at.pop(n), i)
    for n, i in open_at.items():
        bad.append("BEGIN without END for %s at line %d" % (n, i + 1))
    return spans, bad


def structural(text):
    """Cheap, dependency-free checks. Catch the 2026-08-07 defect without starting a container."""
    problems = []
    o, c = balance(text)
    if o != c:
        problems.append("brace imbalance: open=%d close=%d" % (o, c))
    _, bad = markers(text)
    problems += bad
    return problems


def validate(text, c=None):
    """caddy validate, in the container's OWN image AND environment. (ok, message)"""
    c = c or container()
    if not c:
        return False, "no caddy container found"
    img, envargs = image_and_env(c)
    d = "/tmp/_cgval"
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "Caddyfile"), "w", encoding="utf-8") as fh:
        fh.write(text)
    r = sh(["docker", "run", "--rm", "-v", "%s:/etc/caddy:ro" % d] + envargs +
           [img, "caddy", "validate", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"])
    return r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip()[-500:]


def acceptable(text, c=None):
    probs = structural(text)
    if probs:
        return False, "; ".join(probs)
    return validate(text, c)


# ---------------------------------------------------------------- fragments
def read(p):
    return open(p, encoding="utf-8", errors="replace").read() if os.path.exists(p) else ""


def write_inplace(p, text):
    # truncate-and-write: preserves the inode, which a single-file bind mount depends on.
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


def split(text):
    """(base_text, {name: block_text}) — base is everything outside any marker pair."""
    lines = text.split("\n")
    spans, _ = markers(text)
    owned = set()
    frags = {}
    for n, (a, b) in spans.items():
        frags[n] = "\n".join(lines[a:b + 1])
        owned |= set(range(a, b + 1))
    base = "\n".join(l for i, l in enumerate(lines) if i not in owned)
    return base.rstrip() + "\n", frags


def assemble():
    base = read(os.path.join(FRAG, "_base.caddy"))
    out = [base.rstrip()]
    for n in sorted(os.listdir(FRAG)) if os.path.isdir(FRAG) else []:
        if n.startswith("_") or not n.endswith(".caddy"):
            continue
        out.append(read(os.path.join(FRAG, n)).rstrip())
    return "\n\n".join(x for x in out if x.strip()) + "\n"


def name_to_file(n):
    return os.path.join(FRAG, n.replace(":", "__") + ".caddy")


def file_to_name(f):
    return os.path.basename(f)[:-len(".caddy")].replace("__", ":")


# ---------------------------------------------------------------- apply
def backup(tag="auto"):
    os.makedirs(BAKD, exist_ok=True)
    p = os.path.join(BAKD, "Caddyfile.%s.%s" % (tag, time.strftime("%Y%m%d-%H%M%S")))
    write_inplace(p, read(LIVE))
    return p


def _sha_host(p):
    import hashlib
    return hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.exists(p) else ""


def mount_source(c):
    """Where does THIS container's /etc/caddy/Caddyfile actually come from on the host?

    NEVER assume LIVE. The default (/opt/videodead/Caddyfile) is production's path; staging's
    proxy mounts a different file, so hashing LIVE there produced an empty hash and the check
    reported a stale mount on a healthy box. Docker knows the answer - ask it, and fall back to
    LIVE only when there is no such mount to inspect.
    """
    if not c:
        return ""
    out = sh(["docker", "inspect", c, "--format",
              '{{range .Mounts}}{{if eq .Destination "/etc/caddy/Caddyfile"}}{{.Source}}{{end}}{{end}}'
              ]).stdout.strip()
    return out or ""


def _sha_in_container(c):
    o = sh(["docker", "exec", c, "sha256sum", "/etc/caddy/Caddyfile"]).stdout.strip()
    return o.split()[0] if o else ""


def mount_sync(c, fix=True):
    """Does the CONTAINER see the file we just wrote? (ok, message)

    THE HOP NOTHING WAS CHECKING. /etc/caddy/Caddyfile is a single-FILE bind mount, so the mount
    is pinned to an INODE. Anything that replaces the file rather than truncating it (`mv`,
    `sed -i`, a tmp-file-plus-rename, an editor writing a new file) leaves the container reading
    the OLD inode forever. `caddy reload` then succeeds and loads the STALE bytes, `caddy validate`
    passes because it validates a freshly-mounted temp copy, and the drift check passes because
    BOTH of its sides read from inside the container. Three green lights over a dead site.
    This is the only comparison that spans the mount, so it is the only one that can see it.
    """
    if not c:
        return True, "no container - nothing to compare"
    src = mount_source(c) or LIVE
    h, k = _sha_host(src), _sha_in_container(c)
    if not k:
        return True, "could not read the file inside the container - skipping"
    if not h:
        # A MISSING HOST FILE IS NOT STALENESS. It means this box does not mount a Caddyfile from
        # the path we looked at - there is nothing to compare, and the honest answer is SKIP.
        # Reading absence as failure is the mirror of "absence of evidence is never a finding".
        return True, "no host file at %s - single-file mount not in use here, nothing to compare" % src
    if h == k:
        return True, "container reads the current file (%s)" % h[:12]
    if not fix:
        return False, "STALE MOUNT: %s host=%s container=%s" % (src, h[:12], k[:12])
    # A restart is the only way to re-resolve a single-file bind mount. It is a few seconds of
    # blip for EVERY vhost on this box, so it is done only when the hashes actually disagree.
    sh(["docker", "restart", c])
    for _ in range(20):
        time.sleep(1)
        if sh(["docker", "exec", c, "true"]).returncode == 0:
            break
    time.sleep(3)
    k2 = _sha_in_container(c)
    if k2 == h:
        return True, "stale mount repaired by restart (now %s)" % h[:12]
    return False, ("STILL STALE after restart: host=%s container=%s - the mount source is not %s"
                   % (h[:12], k2[:12], src))


def site_blocks(text):
    """The site headers in a Caddyfile: every unindented line that opens a block.

    Text-level on purpose. This guards the write that happens BEFORE any container, admin API or
    `caddy adapt` is consulted, so it must work with none of them. The global options block is a
    bare `{` with no address in front of it, and is excluded.
    """
    out = []
    for ln in (text or "").splitlines():
        if not ln or ln[:1].isspace() or ln.lstrip().startswith("#"):
            continue
        t = ln.strip()
        if t.endswith("{") and t != "{":
            out.append(t[:-1].strip())
    return out


def apply(text, why=""):
    """Validate -> backup -> in-place write -> graceful reload. Rolls back on any failure."""
    c = container()
    ok, msg = acceptable(text, c)
    if not ok:
        return False, "REFUSED (%s): %s" % (why, msg)
    before = read(LIVE)

    # NEVER EMPTY A LIVE PROXY. 10 Aug 2026: a staging check called `assemble --apply` on a box
    # whose /opt/caddyguard/blocks/ was empty -- staging composes its Caddyfile directly and is not
    # fragment-managed -- so the assembly was EMPTY, this function wrote it, Caddy carried on
    # serving from memory, and the next reboot detonated it. That is the exact 2026-08-07 outage
    # mechanism, reproduced by the check written to detect it.
    # A config with no site blocks is never a legitimate deployment onto a proxy that is currently
    # serving sites. Same doctrine as the co-tenant guard and the FP auditor: an automatic process
    # may narrow the estate, it may not wipe it. CADDYGUARD_ALLOW_EMPTY is the deliberate escape.
    new_sites, old_sites = site_blocks(text), site_blocks(before)
    if old_sites and not new_sites and not os.environ.get("CADDYGUARD_ALLOW_EMPTY"):
        return False, ("REFUSED (%s): the new config serves NO sites while the live one serves %d "
                       "(%s). Refusing to empty a running proxy. Set CADDYGUARD_ALLOW_EMPTY=1 if "
                       "that is genuinely intended."
                       % (why, len(old_sites), ", ".join(old_sites[:4])))
    b = backup("pre")
    write_inplace(LIVE, text)
    # BEFORE reloading: prove the container can even SEE what we just wrote. Reloading through a
    # stale mount re-applies the old config and reports success.
    msync, mmsg = mount_sync(c)
    print("   mount: %s" % mmsg)
    if not msync:
        write_inplace(LIVE, before)
        return False, "cannot reach the running proxy's config (%s) - NOT applied, %s" % (mmsg, b)
    r = sh(["docker", "exec", c, "caddy", "reload", "--config", "/etc/caddy/Caddyfile"])
    if r.returncode != 0:
        # exec fails while the container is restarting; a stop/start is the only path then.
        sh(["docker", "restart", c])
        for _ in range(18):
            time.sleep(5)
            if sh(["docker", "inspect", "-f", "{{.State.Status}}", c]).stdout.strip() == "running":
                break
    st = sh(["docker", "inspect", "-f", "{{.State.Status}}", c]).stdout.strip()
    if st != "running":
        write_inplace(LIVE, before)
        sh(["docker", "restart", c])
        return False, "proxy did not come up (%s) — ROLLED BACK, backup at %s" % (st, b)
    return True, "applied (%s), backup %s" % (why, b)


# ---------------------------------------------------------------- alerting
def notify(text):
    """Telegram. Never raises: an alerting failure must not become a second outage."""
    tok = chat = ""
    for ln in read(ENVF).splitlines():
        if ln.startswith("BOT_TOKEN="):
            tok = ln.split("=", 1)[1].strip().strip('"')
        elif ln.startswith("ALERT_TG_CHAT="):
            chat = ln.split("=", 1)[1].strip().strip('"').split(",")[0]
    tok = os.environ.get("BOT_TOKEN", tok)
    chat = os.environ.get("ALERT_TG_CHAT", chat)
    if not (tok and chat):
        # FALL BACK TO THE APP, WHICH ALREADY KNOWS HOW TO REACH THE OPERATOR.
        # colt-web's notify.py resolves the chat the full way (ALERT_TG_CHAT, else every
        # authenticated uid from the auth store) and it holds the credentials this host does not.
        # Asking it is better than giving the agent a SECOND home for a token — the "one value,
        # four homes" defect this repository has paid for before. Text goes over STDIN, never
        # argv: an attacker-shaped path in the body must not reach a shell, and argv has a length
        # limit that already broke one payload here.
        # On the 2026-08-13 run this printed "no telegram credentials" while correctly detecting
        # a DAMAGED live Caddyfile — an alert nobody received is not an alert.
        try:
            r = subprocess.run(
                ["docker", "exec", "-i", "colt-web", "python3", "-c",
                 "import sys;from app import notify;"
                 "notify.telegram(sys.stdin.read())"],
                input=text.encode("utf-8"), stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=30)
            if r.returncode == 0:
                print("   alert delivered via colt-web")
                return True
            print("[warn] colt-web could not send the alert: %s"
                  % (r.stdout or b"").decode("utf-8", "replace").strip()[:160])
        except Exception as e:
            print("[warn] no telegram credentials on this host and colt-web is unreachable (%s)"
                  % type(e).__name__)
        return False
    try:
        data = urllib.parse.urlencode({"chat_id": chat, "text": text[:3900],
                                       "disable_web_page_preview": "true"}).encode()
        urllib.request.urlopen("https://api.telegram.org/bot%s/sendMessage" % tok, data, timeout=15)
        return True
    except Exception as e:
        print("[warn] telegram: %s" % e)
        return False


# ---------------------------------------------------------------- commands
def cmd_migrate():
    os.makedirs(FRAG, exist_ok=True)
    live = read(LIVE)
    base, frags = split(live)
    write_inplace(os.path.join(FRAG, "_base.caddy"), base)
    for n, t in frags.items():
        write_inplace(name_to_file(n), t.rstrip() + "\n")
    print("migrated: base + %d fragments -> %s" % (len(frags), FRAG))
    broken = []
    for n in sorted(frags):
        o, c = balance(frags[n])
        print("   %-22s %4d lines  braces %d/%d%s"
              % (n, frags[n].count("\n") + 1, o, c, "  <-- UNBALANCED" if o != c else ""))
        if o != c:
            broken.append((n, frags[n].count("\n") + 1, o, c))
    json.dump({"migrated": time.time(), "live": LIVE}, open(STATE, "w"))

    # AN UNBALANCED BLOCK IN THE LIVE FILE IS THE 6 AUGUST OUTAGE, FOUND EARLY.
    # migrate splits whatever is CURRENTLY live, so an unbalanced fragment is not a defect in the
    # fragment - it is proof that the shared Caddyfile on disk is damaged right now. Caddy reads
    # its config only at start, so the running process is still serving fine from memory and
    # NOTHING WILL LOOK WRONG until the next reboot or reload detonates it. That is exactly the
    # 12-hour gap that took every domain on this box down together.
    # The 2026-08-13 run found `jhw:jobhuntwow 14 lines braces 3/2` and only PRINTED it, inside a
    # table, in a deploy log nobody re-reads. cmd_restore then quietly repaired it. Silent repair
    # of recurring damage means the thing DOING the damage is never found.
    # It does not fail the run: restore fixes it, and failing a deploy over damage we just healed
    # would train the operator to pass --force. But it must reach a human.
    if broken:
        detail = ["CADDY: the LIVE shared config is DAMAGED on %s" % socket.gethostname(),
                  "",
                  "%d block(s) have unbalanced braces in %s:" % (len(broken), LIVE)]
        for n, lines, o, c in broken:
            detail.append("  %-22s %d lines, %d open vs %d close" % (n, lines, o, c))
        detail += ["",
                   "Caddy is still serving from MEMORY, so nothing looks wrong yet. The next",
                   "reboot or reload would fail and take EVERY domain on this host down together.",
                   "caddyguard restores the committed block automatically; the open question is",
                   "WHICH project wrote this, because it will do it again."]
        print("   !! ALERTING: %d damaged block(s) in the live shared config" % len(broken))
        notify("\n".join(detail))
    return 0


def cmd_restore(name, src=None, force=False):
    """Recover one project's fragment from the newest backup whose copy of it is BALANCED.

    IDEMPOTENT BY DEFAULT. This runs on every `python ship.py`, so it must be a no-op once the
    block is healthy — otherwise a routine deploy would silently overwrite a project's current
    config with whatever an old backup happened to contain. It only acts when the fragment is
    missing, empty (markers but no site block), or brace-unbalanced. `--force` overrides."""
    # "HEALTHY" MUST MEAN IT ROUTES SOMETHING.
    # The first version accepted any brace-balanced, non-empty block — so jobhuntwow's clobbered
    # block, which is comments plus a `log { }` and NO reverse_proxy, passed as healthy and the
    # restore skipped it for days. Caddy served it as 200-with-an-empty-body: the site "worked"
    # by every structural measure and showed a blank page to every visitor.
    # A site block with no routing directive is not a site. Check for one.
    ROUTES = ("reverse_proxy", "respond", "redir", "file_server", "php_fastcgi", "import")
    cur = read(name_to_file(name))
    if cur and not force:
        o, c = balance(cur)
        code = "\n".join(l.split("#")[0] for l in cur.split("\n"))
        routes = [d for d in ROUTES if d in code]
        if o == c and o > 0 and routes:
            print("%s already healthy (%d lines, braces %d/%d, routes via %s) — nothing to restore"
                  % (name, cur.count("\n") + 1, o, c, "/".join(routes)))
            return 0
        if o == c and o > 0 and not routes:
            print("%s parses but has NO routing directive (%s) — it would serve an empty 200. "
                  "Restoring." % (name, ", ".join(ROUTES[:3]) + ", ..."))
    def _ls(d, pref=""):
        # Never let an unreadable directory abort the search — a restore that dies on /root
        # permissions is a restore that does not happen.
        try:
            return sorted((os.path.join(d, f) for f in os.listdir(d) if f.startswith(pref)),
                          reverse=True)
        except Exception:
            return []

    if src:
        cands = [src]
    else:
        cands = (_ls(os.path.dirname(LIVE), "Caddyfile.")
                 + _ls(BAKD) + _ls("/root", "Caddyfile.bak"))
    for p in cands:
        if not os.path.isfile(p):
            continue
        _, frags = split(read(p))
        blk = frags.get(name)
        if not blk:
            continue
        o, c = balance(blk)
        if o != c or o == 0:
            print("   skip %s (block present but braces %d/%d)" % (p, o, c))
            continue
        # A candidate must ROUTE, not merely parse — otherwise we would "restore" the same empty
        # block that caused the blank page, from a backup taken after the damage.
        bcode = "\n".join(x.split("#")[0] for x in blk.split("\n"))
        if not any(d in bcode for d in ROUTES):
            print("   skip %s (block parses but routes nothing)" % p)
            continue
        write_inplace(name_to_file(name), blk.rstrip() + "\n")
        print("restored %s from %s (%d lines, braces %d/%d)"
              % (name, p, blk.count("\n") + 1, o, c))
        return 0
    print("no backup contained a balanced '%s' block" % name)
    return 1


def cmd_write(name, path):
    new = read(path)
    spans, bad = markers(new)
    if name not in spans:
        print("refused: %s does not contain '# %s BEGIN/END'" % (path, name))
        return 2
    if len(spans) != 1 or bad:
        print("refused: a fragment must contain exactly its own marker pair (%s)" % (bad or spans))
        return 2
    prev = read(name_to_file(name))
    write_inplace(name_to_file(name), new.rstrip() + "\n")
    ok, msg = apply(assemble(), "write %s" % name)
    print(msg)
    if not ok:
        if prev:
            write_inplace(name_to_file(name), prev)
        else:
            os.remove(name_to_file(name))
        return 1
    return 0


# ---------------------------------------------------------------------------------------------
# RETIRED SITES. Declarative, idempotent, and part of the ordinary assemble.
#
# WHY THIS LIVES HERE AND NOT IN ITS OWN SCRIPT (corrected 20 Nov 2026). It was written as a
# separate `observemove.py --apply`, which made the operator run a second command. Operating
# principle 7 says a migration is wired INTO the orchestrator in the same change, and a new
# script somebody has to remember is a bug. It is also the wrong SHAPE: "the proxy should serve
# exactly what estate.py says" is not a one-off migration, it is a convergence step, and a
# convergence step belongs on every run.
#
# The names arrive in CADDY_RETIRE, exported by caddyguard.py from estate.RETIRED, because that
# file is the ONE HOME and this agent runs on the droplet with no repo beside it.
#
# Idempotent by construction: with nothing retired left it changes nothing and says so, which is
# what makes it safe to run on every single ship.
RETIRE = [d for d in os.environ.get("CADDY_RETIRE", "").split(",") if d.strip()]


def _is_retired_header(line):
    """NOT \b after the name. The godeyes.ai block's header is `{$DOMAIN} {` - a placeholder, so
    its hostname appears nowhere - and there is no word boundary between `}` and a space, so a
    \b pattern silently never matched the one site this was written for."""
    return any(re.match(r"^%s(\s|,|\{|$)" % re.escape(w), line) for w in RETIRE)


def _block_bounds(lines, start):
    """End of the site block that opens at `start`, counting braces that are STRUCTURE.

    A brace inside a comment or a quoted string is not structure. decommission.py already records
    what the naive version costs: the counter runs past the real closing brace, the braces balance
    again further down, and the edit takes the NEXT vhost with it."""
    depth = 0
    for i in range(start, len(lines)):
        t = re.sub(r'"[^"]*"', '""', lines[i]).split("#", 1)[0]
        depth += t.count("{") - t.count("}")
        if depth <= 0 and i > start:
            return i
    return None


def retire_blocks():
    """Drop every retired site from _base.caddy, and delete any fragment that is ALL retired.

    Returns a list of what it did. Nothing is written when there is nothing to do, so the mtime
    of a clean fragment set never moves."""
    done = []
    if not RETIRE or not os.path.isdir(FRAG):
        return done

    base_p = os.path.join(FRAG, "_base.caddy")
    if os.path.exists(base_p):
        src = read(base_p)
        lines, changed = src.split("\n"), True
        while changed:
            changed = False
            for i, l in enumerate(lines):
                if not _is_retired_header(l):
                    continue
                end = _block_bounds(lines, i)
                if end is None:
                    print("  [!] %s: the block at line %d never closes - left alone"
                          % (os.path.basename(base_p), i + 1))
                    break
                done.append("_base.caddy: %s" % l.rstrip(" {").strip())
                lines = lines[:i] + lines[end + 1:]
                changed = True
                break
        if done:
            write_inplace(base_p, "\n".join(lines))

    for n in sorted(os.listdir(FRAG)):
        if n.startswith("_") or not n.endswith(".caddy"):
            continue
        f = os.path.join(FRAG, n)
        heads = [l for l in read(f).split("\n") if re.match(r"^[^\s#(].*\{\s*$", l)]
        if not heads:
            continue
        dead = [h for h in heads if _is_retired_header(h)]
        if not dead:
            continue
        if len(dead) != len(heads):
            # A fragment with even one LIVE header is never deleted: that would retire a site
            # nobody asked to retire. Say so and leave it for a human.
            print("  [!] %s: %d of %d headers retired, the rest are live - left alone"
                  % (n, len(dead), len(heads)))
            continue
        os.rename(f, f + ".retired")
        done.append("%s (every header retired)" % n)
    return done


def cmd_assemble(do_apply):
    for what in retire_blocks():
        print("  retired %s" % what)
    text = assemble()
    ok, msg = acceptable(text)
    print("assembled %d bytes — %s" % (len(text), "OK" if ok else "INVALID: " + msg))
    if not ok:
        return 1
    if do_apply:
        ok, msg = apply(text, "assemble")
        print(msg)
        return 0 if ok else 1
    return 0


def cmd_check(heal):
    """The watchdog. Runs on a timer. This is what turns a 12-hour latent bomb into a 10-min alert."""
    c = container()
    live = read(LIVE)
    probs = structural(live)
    vok, vmsg = (True, "") if probs else validate(live, c)
    st = sh(["docker", "inspect", "-f", "{{.State.Status}}", c]).stdout.strip() if c else "missing"
    # THE PORT IS CONFIGURABLE. Hardcoding :443 made this check FAIL on staging, where the twin's
    # caddy listens on :8080 — and the failure detail was truncated right before the line that
    # said so, producing "FAIL ... structural: ok validate: ok". An auditor model caught it:
    # "the ok field is false both times, indicating a parsing or reporting bug in the check itself".
    port = os.environ.get("CADDY_PORT", "443")
    bound = (":%s" % port) in sh(["bash", "-c", "ss -lnt 2>/dev/null || netstat -lnt"]).stdout

    # THE MOUNT IS PART OF HEALTH. `validate` checks the HOST file and `st` checks the container,
    # but if the single-file bind mount is pinned to a replaced inode the proxy is serving bytes
    # neither of those two ever looks at. --heal restarts to re-resolve it; a read-only run
    # reports it. Never silently: a proxy reading a file nobody can see is the latent bomb.
    msync, mmsg = mount_sync(c, fix=bool(heal)) if c else (True, "no container")

    # HOPS 2-3: IS THE RUNNING PROCESS ACTUALLY SERVING THE FILE?
    # Raised by kimi-k2.6 on 2026-08-13 and it is the sharpest gap it has found. Until now this
    # watchdog checked that the file is VALID and that the container can SEE it - hop 1 - and
    # stopped there. So a config that is valid on disk and was never RELOADED was invisible to it
    # and would sit undetected until the next ship or the next reboot.
    # THAT IS THE 2026-08-07 OUTAGE WITH THE INVALIDITY REMOVED: the file changed at 16:15, Caddy
    # kept serving from memory, and a kernel reboot 12 hours later detonated it. The whole purpose
    # of a 10-minute timer is to turn a 12-hour latent window into a 10-minute one, and it was
    # only doing that for the half of the problem that `validate` happens to catch.
    # cmd_drift() already compares hostnames, terminal handlers and path matchers - stable under
    # re-serialisation - so this REUSES it rather than growing a second implementation that could
    # disagree with the one the deploy runs. It returns 0 on OK *and* on SKIP (admin API off,
    # unparseable), so only a real DRIFT verdict marks the box unhealthy.
    drift_ok = True
    if c:
        _buf = io.StringIO()
        with contextlib.redirect_stdout(_buf):
            drift_ok = cmd_drift() == 0
        dmsg = " ".join(_buf.getvalue().split())[:200]

    healthy = (not probs) and vok and st == "running" and bound and msync and drift_ok
    if healthy:
        print("OK  live config valid · proxy running · :%s bound · %s" % (port, mmsg))
        return 0
    if not drift_ok:
        probs.append("the running process is NOT serving the file on disk: %s" % dmsg)
        if heal:
            # The file is VALID (checked above) and it is what we want served, so re-applying it
            # is the correct repair - the same validate -> write -> mount-check -> reload path a
            # deploy uses. apply() still refuses an empty config over a serving proxy.
            print("   drift detected - re-applying the validated live config")
            # apply(text, why="") — NOT tag=. Read the signature; do not assume it.
            _ok_apply, amsg = apply(live, why="drift-heal")
            print("   %s" % amsg)

    detail = ["CADDY GUARD — the shared proxy config is NOT healthy",
              "file:      %s" % LIVE,
              "container: %s (%s)" % (c or "none", st),
              ":%s bound: %s" % (port, "yes" if bound else "NO"),
              "structural: %s" % ("; ".join(probs) if probs else "ok"),
              "validate:   %s" % ("ok" if vok else vmsg),
              "mount:      %s" % mmsg]
    print("\n".join(detail))

    if heal and os.path.isdir(FRAG):
        # Fragments are the source of truth and each was validated when written, so rebuilding
        # from them is strictly safer than leaving a crash loop in place.
        text = assemble()
        ok, msg = acceptable(text)
        if ok:
            ok, msg = apply(text, "self-heal")
            detail.append("self-heal: %s" % msg)
            print("self-heal: %s" % msg)
            if ok:
                notify("\n".join(detail) + "\n\nSELF-HEALED from validated fragments.")
                return 0
        else:
            detail.append("self-heal REFUSED: %s" % msg)
    notify("\n".join(detail))
    return 1


def cmd_show():
    print("live:      %s" % LIVE)
    print("fragments: %s" % FRAG)
    if os.path.isdir(FRAG):
        for f in sorted(os.listdir(FRAG)):
            t = read(os.path.join(FRAG, f))
            o, c = balance(t)
            print("   %-26s %4d lines  braces %d/%d" % (f, t.count("\n") + 1, o, c))
    live = read(LIVE)
    o, c = balance(live)
    print("live braces %d/%d · structural: %s" % (o, c, structural(live) or "ok"))
    print("container: %s" % (container() or "none"))
    return 0


# ---------------------------------------------------------------------------------------------
# DRIFT — is the RUNNING process serving what the FILE says?
#
# This is the 2026-08-07 mechanism: Caddy reads its config ONLY at start, so a file edited after
# startup is silently unapplied and nothing notices until the next restart. With the admin API on,
# we can ask the running process directly.
#
# WHY NOT COMPARE HASHES. The first version md5'd `caddy adapt` against `GET /config/` and reported
# DRIFT on a perfectly healthy box — including immediately after a reboot, with the SAME two hashes
# before and after. That is the tell: a reboot makes Caddy re-read the file, so a genuinely stale
# process CANNOT survive one. Two hashes that stay different across a restart are not two configs,
# they are two SERIALISATIONS of one config. `adapt` emits the adapter's JSON; the admin API
# re-marshals from parsed Go structs, which reorders keys and fills in defaults. Byte equality was
# never achievable and the check could only ever fail.
#
# So compare the thing the question is actually about: WHAT IS SERVED. The set of matched hostnames
# and the set of terminal handlers (proxy upstreams, file roots, redirect/respond) is stable under
# re-serialisation and is exactly what changes when a block is truncated or replaced — which is the
# defect this check exists to catch.
def _served(cfg):
    hosts, handlers = set(), set()

    def walk(o):
        if isinstance(o, dict):
            h = o.get("host")
            if isinstance(h, list):
                hosts.update(str(x) for x in h)
            hd = o.get("handler")
            if hd == "reverse_proxy":
                for u in o.get("upstreams") or []:
                    if isinstance(u, dict) and u.get("dial"):
                        handlers.add("proxy:" + str(u["dial"]))
            elif hd == "file_server":
                handlers.add("file_server")
            elif hd == "static_response":
                handlers.add("respond:%s" % (o.get("status_code") or o.get("headers") or ""))
            elif hd == "vars" and o.get("root"):
                handlers.add("root:" + str(o["root"]))
            # PATH MATCHERS. kimi-k2.6 was right that hosts + terminal handlers alone is coarse:
            # a fragment rewritten so /api routes elsewhere keeps the same host set and the same
            # handler TYPES, and the old comparison saw nothing. A path matcher is stable under
            # re-serialisation, so it can be compared safely.
            p = o.get("path")
            if isinstance(p, list) and p:
                handlers.add("path:" + ",".join(sorted(str(x) for x in p)))
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk((cfg or {}).get("apps", {}))
    return hosts, handlers


# The domains this proxy is EXPECTED to serve. Committed, so a vhost silently disappearing is a
# failure rather than a quiet 404 nobody notices for twelve hours. Kimi flagged the gap on
# 2026-08-07: config_drift compares disk to running, so a deploy that rewrites the file AND reloads
# leaves both sides agreeing on an estate that is missing a customer's domain.
# Override per-host with CADDY_EXPECT="a.com,b.com"; empty disables the check rather than failing
# a box that legitimately serves something else (staging serves one vhost, production eleven).
# 2026-08: s4biz.io joined the box as a SIXTH project (container s4biz-web, published on
# 127.0.0.1:8091, fragment s4biz__site.caddy). It was serving traffic while absent from this list,
# which is the half of the roster that matters: an unexpected vhost only WARNS, but a vhost that
# is not expected can never be reported as MISSING. Its disappearance was invisible.
EXPECT = [d for d in os.environ.get(
    "CADDY_EXPECT",
    # jev.best and the two klimaanlage domains were retired on 19 Nov 2026 and godeyes.ai on
    # the 21st. A retired name left here is reported MISSING on every run, which is the warning
    # that teaches you to read past the real one. The one home is estate.py in the repo; this
    # agent runs ON the droplet with no repo beside it, so the list is passed in CADDY_EXPECT by
    # caddyguard.py and this literal is only the fallback.
    # jobhw.org / www.jobhw.org joined on 30 Nov 2026. They had been SERVED since before this
    # roster existed and were on neither side of it, which is the worst place to be: the drift
    # check reported them as unexpected on every run (the warning you learn to ignore) and could
    # never have reported them MISSING - which is why www.jobhw.org was dark for six days in
    # October before anyone noticed.
    # jobhuntwow.com / www.jobhuntwow.com RETIRED 6 Dec 2026: the domain is no longer ours
    # (measured - it answers 114 bytes from somebody else's server) and the canonical host
    # moved to jobhw.org. Left here they would be reported MISSING on every single run.
    # cybergod.ai / www.cybergod.ai RETIRED 17 Dec 2026 (parked by the registrar, measured).
    "herkos.net,www.herkos.net,"
    "jobhw.org,www.jobhw.org,s4biz.io,www.s4biz.io"
).split(",") if d.strip()]


def cmd_admin():
    """Is Caddy's admin API reachable from anywhere but localhost?

    THE POINT kimi-k2.6 RAISED AND NOBODY HAD CHECKED (9 Aug 2026). Every drift and roster check in
    this file READS `http://127.0.0.1:2019/config/`, and the deploy WRITES through it
    (`POST /load`). That endpoint replaces the running configuration for EVERY domain on the box
    and has no authentication of its own: Caddy's only protection is that it binds to loopback by
    default. Nothing asserted that it still does. If a config ever set `admin { listen :2019 }`, or
    the port were published by Docker, anyone able to reach it would own the shared proxy, and
    every check in this file would keep reporting green while they did.

    Two independent questions, because either alone can be wrong:
      1. what the RUNNING config says the admin endpoint binds to;
      2. whether the port is actually published to a public interface by Docker.
    """
    c = container()
    if not c:
        print("SKIP no proxy container"); return 0

    bad = []
    raw = sh(["docker", "exec", c, "wget", "-qO-", "http://127.0.0.1:2019/config/"]).stdout
    listen = None
    if (raw or "").strip():
        try:
            listen = ((json.loads(raw).get("admin") or {}).get("listen"))
        except Exception:
            listen = None
    # Absent means Caddy's default, which IS localhost:2019. An explicit value must be loopback.
    if listen is not None:
        v = str(listen)
        if not (v.startswith("localhost") or v.startswith("127.0.0.1") or v.startswith("[::1]")):
            bad.append("the running config binds the admin API to %r, not loopback" % v)

    ports = sh(["docker", "port", c]).stdout or ""
    for line in ports.splitlines():
        if "2019" in line and ("0.0.0.0" in line or "[::]" in line):
            bad.append("docker publishes the admin port to the world: %s" % line.strip())

    # PROVE IT, DO NOT INFER IT. kimi-k2.6 argued (9 Aug 2026) that loopback plus not-published
    # does not establish isolation from co-tenant containers on the shared Docker bridge. Its
    # stated mechanism is wrong -- each container has its OWN network namespace, so `localhost`
    # inside videodead-caddy is not reachable from colt-web, and only `network_mode: container:`
    # or `service:` sharing would change that, which nothing here uses.
    #
    # But the CONSTRUCTIVE half of the objection stands and is the doctrine of this whole file: a
    # check that reasons about its subject is weaker than one that reproduces it. So actually TRY
    # to reach the admin API from a DIFFERENT container over the bridge address. If something ever
    # does share a namespace, or a future config binds 0.0.0.0, this measures it instead of
    # arguing about it.
    notes = []
    ip = (sh(["docker", "inspect", "-f",
              "{{range .NetworkSettings.Networks}}{{.IPAddress}} {{end}}", c]).stdout or "").split()
    probe_from = None
    for cand in ("colt-web", "jhw-web", "s4biz-web"):
        if (sh(["docker", "inspect", "-f", "{{.State.Running}}", cand]).stdout or "").strip() == "true":
            probe_from = cand
            break
    if ip and probe_from:
        r = sh(["docker", "exec", probe_from, "sh", "-c",
                "wget -qO- --timeout=3 http://%s:2019/config/ 2>/dev/null | head -c 40" % ip[0]])
        if (r.stdout or "").strip():
            bad.append("the admin API ANSWERED a request from another container (%s -> %s:2019); "
                       "it is reachable across the shared bridge" % (probe_from, ip[0]))
        else:
            notes.append("probed from %s -> %s:2019: no answer (isolated, measured not assumed)"
                         % (probe_from, ip[0]))

    # HOST-SIDE PROBE (kimi-k2.6, 7 Sep 2026, and it is a real gap). The two checks above cover
    # "what does the running config bind" and "does Docker publish the port", and the probe above
    # covers the shared bridge. NONE of them covers a proxy on `network_mode: host`, where the
    # container's localhost IS the host's localhost and no port needs publishing for the admin API
    # to be reachable from every process on the box. That is one curl, so measure it rather than
    # reason about it -- the same correction that produced the cross-container probe.
    hp = sh(["sh", "-c",
             "curl -s -m 3 http://127.0.0.1:2019/config/ 2>/dev/null | head -c 40"])
    if (hp.stdout or "").strip():
        bad.append("the admin API ANSWERED from the HOST (127.0.0.1:2019); every process on this "
                   "droplet can replace the running config of EVERY domain")
    else:
        notes.append("probed from the HOST -> 127.0.0.1:2019: no answer (host namespace clear)")

    # THE VERDICT IS THE FIRST LINE. This check reported FAIL on a healthy box for one reason: it
    # printed a diagnostic line BEFORE its verdict, the caller matches `OK*` on the flattened
    # output, and so a correct result never matched and fell through to the wildcard -- which I
    # had (correctly) made a FAILURE the day before. A machine-readable verdict that is not in a
    # fixed position is not machine-readable. Notes come after, never before.
    if bad:
        print("EXPOSED " + " | ".join(bad))
        for n in notes:
            print("   " + n)
        return 1
    print("OK admin API is loopback-only (%s) and not published"
          % (listen or "Caddy default localhost:2019"))
    for n in notes:
        print("   " + n)
    return 0


def cmd_roster():
    """Is every domain we are supposed to serve actually in the RUNNING config?"""
    c = container()
    if not c or not EXPECT:
        print("SKIP no container or no expected roster configured"); return 0
    raw = sh(["docker", "exec", c, "wget", "-qO-", "http://127.0.0.1:2019/config/"]).stdout
    if not (raw or "").strip():
        print("SKIP admin API unreachable - cannot read the running roster"); return 0
    try:
        hosts, _ = _served(json.loads(raw))
    except Exception as e:
        print("SKIP could not parse the running config (%s)" % e); return 0
    missing = [d for d in EXPECT if d.strip() and d.strip() not in hosts]
    if missing:
        print("MISSING the running proxy does not serve: %s" % ", ".join(missing))
        print("   serving: %s" % ", ".join(sorted(hosts)))
        return 1

    # UNEXPECTED VHOSTS ARE ALSO A FINDING. kimi-k2.6 made the symmetry argument on 2026-08-09 and
    # it is correct: this check's whole premise is that "a vhost that silently disappears is a
    # failure", and on a SHARED reverse proxy a vhost that silently APPEARS is the same class of
    # event. An unexplained hostname in the running config means either a project wrote outside the
    # guard, or something is claiming traffic and certificates for a name nobody committed.
    #
    # It is a WARNING, not a failure, and deliberately so: legitimately adding a site is a normal
    # operation, and a gate that fails the deploy every time somebody launches a project would be
    # switched off within a week. It names them so the operator decides.
    known = {d.strip() for d in EXPECT if d.strip()}
    # Caddy's own internal names are not vhosts anyone committed and are not traffic-bearing.
    _INTERNAL = {"localhost", "127.0.0.1", "::1", ""}
    extra = sorted(h for h in hosts
                   if h not in known and h.lower() not in _INTERNAL
                   and not any(h == "www." + d or h.endswith("." + d) for d in known))
    # EXPLAIN THE COUNT. Printing "all 1 expected domain(s) are served (2 host(s) total)" and
    # nothing else makes a benign exemption indistinguishable from a blind check: kimi-k2.6 read
    # exactly that line on 2026-08-13 and concluded the roster "does NOT flag unexpected hosts",
    # which is wrong - the extra was www.cybergod.ai, deliberately exempted three lines above.
    # It cost a review slot, for the second time (the model-authored artifact SIZE was the same
    # shape on 11 Aug). A number that legitimately differs must carry its own explanation.
    allowed = sorted(h for h in hosts
                     if h not in known and h.lower() not in _INTERNAL and h not in extra)
    print("OK all %d expected domain(s) are served (%d host(s) total)" % (len(EXPECT), len(hosts)))
    if allowed:
        print("   (+%d www/subdomain variant(s) of committed domains, expected: %s)"
              % (len(allowed), ", ".join(allowed[:6])))
    if extra:
        print("   [!] %d host(s) served that are NOT on the committed roster: %s"
              % (len(extra), ", ".join(extra[:8])))
        # NAME THE SOURCE, do not tell the operator to go and find it (defect class 26).
        # "Add it to the roster, or find out who wrote it" fired on four consecutive ships and
        # nobody could act on it, because the one fact needed to act - WHICH FRAGMENT declares
        # this name - was sitting in FRAG the whole time and this check never looked.
        # A warning that repeats without becoming actionable is the benign-every-time alert
        # CLAUDE.md warns about: it trains the operator to read past the one that matters.
        for h in extra[:8]:
            print("       %-24s %s" % (h, _declared_in(h)))
        print("       On a shared proxy an unexpected vhost claims traffic and certificates for a "
              "name nobody committed. Commit the fragment it comes from, or retire the vhost "
              "(python decommission.py).")
    return 0


def _declared_in(host):
    """Which fragment declares this hostname? (a sentence, never a bare path).

    The guard ASSEMBLES the live file from FRAG, so any surviving vhost is declared by one of
    those fragments - and knowing which one turns "somebody wrote this" into either "a project
    wrote outside the guard" or "it is in a fragment nobody has committed". Those two have
    completely different remedies, and the old message could not tell them apart.
    """
    try:
        names = sorted(f for f in os.listdir(FRAG) if f.endswith(".caddy"))
    except OSError as e:                                     # noqa: BLE001 - reported, not silent
        return "could not read %s (%s) - source not determined" % (FRAG, type(e).__name__)
    hits = []
    for f in names:
        try:
            with open(os.path.join(FRAG, f), encoding="utf-8", errors="replace") as fh:
                body = fh.read()
        except OSError:
            continue
        # A site header is the hostname at the start of a line, before the opening brace.
        for line in body.splitlines():
            head = line.split("{", 1)[0]
            if host in [p.strip().rstrip(",") for p in head.split(",")]:
                hits.append(f)
                break
    if not hits:
        return ("declared by NO fragment in %s - it is in the running config but not in anything "
                "the guard assembles, so a reload would drop it" % FRAG)
    return "declared in %s" % ", ".join(hits)


def cmd_drift():
    c = container()
    if not c:
        # SKIP, not a bare note: a caller matching on the verdict token cannot classify "[!] ..."
        # and would score this either as a pass it did not earn or as a failure it did not deserve.
        print("SKIP no caddy container - nothing to compare"); return 0
    # HOP 1 - HOST FILE  ->  CONTAINER FILE (across the bind mount).
    # The first version of this check compared only hops 2 and 3, BOTH of which read from inside
    # the container. A stale single-file mount makes both sides agree perfectly on the wrong
    # bytes, so the check reported OK over a dead site. Check the mount first, always.
    ok, msg = mount_sync(c, fix=False)
    print(("OK   mount: " if ok else "STALE MOUNT ") + msg)
    if not ok:
        print("   the container is reading a REPLACED INODE - `caddy reload` is loading old bytes")
        print("   fix: caddyguard check --heal (restarts the proxy so the mount re-resolves)")
        return 1
    disk_raw = sh(["docker", "exec", c, "caddy", "adapt", "--config", "/etc/caddy/Caddyfile"]).stdout
    run_raw = sh(["docker", "exec", c, "wget", "-qO-", "http://127.0.0.1:2019/config/"]).stdout
    if not (run_raw or "").strip():
        # NOT a failure. `admin off` is a legitimate configuration; a check that cannot see its
        # subject must say so, not invent a verdict. (The ruff gate and the esbuild probe taught
        # this the expensive way.)
        print("SKIP admin API unreachable (admin off?) - cannot read the running config"); return 0
    try:
        d_hosts, d_h = _served(json.loads(disk_raw))
        r_hosts, r_h = _served(json.loads(run_raw))
    except Exception as e:
        print("SKIP could not parse a config (%s)" % e); return 0
    # AN EMPTY RUNNING CONFIG IS DEGENERATE, NOT THE ABSENCE OF DRIFT. Raised by gemma-4-31B-it
    # and kimi-k2.6 on the same run and both were right: after the reboot this reported OK on
    # "0 host(s), 0 handler(s)" while the proxy served nothing and the roster check correctly
    # failed. Equal emptiness compares fine and means the box is down.
    if not d_hosts and not r_hosts:
        print("DRIFT the running config serves NO hosts at all - the proxy is up but serving "
              "nothing. That is a degenerate config, not the absence of drift.")
        return 1
    if d_hosts == r_hosts and d_h == r_h:
        print("OK running config serves exactly what the file says "
              "(%d host(s), %d handler(s))" % (len(r_hosts), len(r_h)))
        return 0
    print("DRIFT the running process is NOT serving the file on disk")
    for label, dset, rset in (("hosts", d_hosts, r_hosts), ("handlers", d_h, r_h)):
        only_d, only_r = sorted(dset - rset), sorted(rset - dset)
        if only_d:
            print("   %s on DISK but NOT running : %s" % (label, ", ".join(only_d)))
        if only_r:
            print("   %s RUNNING but not on disk  : %s" % (label, ", ".join(only_r)))
    return 1


def cmd_selftest():
    """Prove the REFUSAL paths work, without ever touching live state.

    kimi-k2.6, 2026-08-13: "No check exercises the Caddyfile under ERROR conditions ...
    config_change_propagates only shows the happy path." Correct, and it had a reason: an earlier
    negative test wrote a deliberately broken fragment into the LIVE blocks directory and
    reassembled the running config, which took staging down. A negative test that mutates
    production-shaped state is an outage with a pass/fail label.

    This is the version that carries no such risk. validate() writes to a temp dir and runs a
    THROWAWAY container; it never reads or writes /etc/caddy on the running proxy. So we can feed
    it deliberate garbage and watch it say no.

    THE SECOND ASSERTION IS THE ONE THAT MATTERS. A validator that rejects everything passes a
    "does it reject garbage" test perfectly and is useless. So the live text must still VALIDATE
    in the same breath. And the live file's hash is compared before and after, because the whole
    point is that proving the refusal cost nothing.

    NEVER ASSUME `LIVE` — AND I DID, ON THE SAME DAY, IN THIS FILE.
    The first version read `LIVE`, which defaults to production's /opt/videodead/Caddyfile.
    Staging's proxy mounts a DIFFERENT path, so on staging `read()` returned "", `site_blocks("")`
    was 0, validating an empty string errored, and this check reported "the LIVE config does not
    validate" about a box whose config was demonstrably healthy — every other check passed and the
    site served traffic. That is the identical defect `mount_source()` was written to fix three
    functions above, whose docstring says NEVER ASSUME LIVE in capital letters, and it is absence
    of evidence being turned into a finding, which is the oldest rule in this repository.
    All four review models diagnosed it correctly and the gate refused to promote. Ask docker
    where the file is; if there is no file to read, SKIP.
    """
    try:
        c = container()
    except Exception as e:
        # docker absent (or unusable) is not a finding about the config. Say so and stop, rather
        # than crashing: a check that dies is strictly worse than one that reports it could not
        # look, because a traceback in a deploy log reads as "the system is broken".
        print("SKIP cannot reach docker on this host (%s) - nothing to validate against"
              % type(e).__name__)
        return 0
    if not c:
        print("SKIP no caddy container on this host - nothing to validate against")
        return 0

    src = mount_source(c) or LIVE
    before = read(src)
    if not before.strip():
        print("SKIP the proxy's config source (%s) is empty or unreadable from here - there is "
              "nothing to validate, which is not the same as a config that fails to validate"
              % src)
        return 0
    h0 = hashlib.sha256(before.encode("utf-8", "replace")).hexdigest()[:12]

    bad_ok, bad_msg = validate("example.com {\n  reverse_proxy nope:8000\n", c)   # missing brace
    junk_ok, _ = validate("this is not a caddyfile at all %%%\n", c)
    live_ok, live_msg = validate(before, c)
    # site_blocks() returns the LIST of site headers, not a count. The first version of this
    # compared the list against an integer, which would have raised TypeError the first time it
    # ran on the droplet - inside a check written to prove other things fail safely. Read the
    # helper; do not assume its return type.
    empty_blocks = len(site_blocks(""))
    live_blocks = len(site_blocks(before))

    after = read(src)          # the SAME source we read before, not the hardcoded default
    h1 = hashlib.sha256(after.encode("utf-8", "replace")).hexdigest()[:12]

    fails = []
    if bad_ok:
        fails.append("an unbalanced config VALIDATED - the 6 Aug damage would pass the gate")
    if junk_ok:
        fails.append("arbitrary junk VALIDATED")
    if not live_ok:
        fails.append("the LIVE config does not validate: %s" % live_msg[:120])
    if empty_blocks != 0:
        fails.append("site_blocks('') = %d, so the empty-config refusal cannot fire" % empty_blocks)
    if live_blocks < 1:
        fails.append("site_blocks(live) = 0, so apply() would treat a healthy file as empty")
    if h0 != h1:
        fails.append("THE LIVE FILE CHANGED during a read-only selftest (%s -> %s)" % (h0, h1))

    if fails:
        print("FAIL " + " | ".join(fails))
        return 1
    # WORD IT AS AN OUTCOME, NOT AS A CAPABILITY. The first version said "refuses an unbalanced
    # config and junk" — and stagegate's self-contradiction demoter scans a PASS detail for
    # failure vocabulary, where `refus` is on the list. So a correct PASS was flipped to a FAILURE
    # and the gate refused a good release. The word was this check's SUCCESS condition and its own
    # name, but a substring scan cannot know that.
    # A check's detail should say what it OBSERVED. Restating the check's name in the detail adds
    # nothing a reader did not already have, and here it cost a deploy.
    print("OK   unbalanced config rejected, junk rejected, live config accepted "
          "(%s = the proxy's OWN bind-mount source, i.e. the live file, read via docker inspect; "
          "%d site block(s)); source file unchanged (%s)" % (src, live_blocks, h0))
    return 0


def cmd_staleproof():
    """Prove the NEGATIVE: a bare file edit does NOT reach the running config, and a reload does.

    WHY THIS EXISTS. `guard_write_path_reloads` proves the happy path - a change written through
    apply() reaches the running config - and its own detail then ASSERTS the other half in prose:
    "a bare file edit does NOT propagate, because Caddy reads its config at start or on reload".
    mistral-3-14B on the 22 Nov panel called that out and was right: the clause that matters is
    the one nobody measured, and it is the exact mechanism of the 2026-08-07 outage, where a file
    damaged at 16:15 served happily from memory until a 04:22 reboot took six domains down.

    The reason it stayed unmeasured was sound. Editing the LIVE shared config to watch it fail is
    an outage with a pass/fail label, and an earlier attempt at a negative test did exactly that
    and took staging down. So this never touches the live proxy: it starts a THROWAWAY caddy on
    the proxy's own image, on its own config file, and does the experiment there. The live file is
    hashed before and after and the hash is reported, because a negative test that costs something
    is not worth having.

    WHAT IT MEASURES, in order, and every step is an assertion:
      1. the throwaway serves vhost A and NOT vhost B                 (the baseline)
      2. the file is edited IN PLACE to add B, with no reload         (the 2026-08-07 action)
      3. the running config STILL does not serve B                    <- the claim under test
      4. the config is loaded through the admin API, as apply() does  (the repair)
      5. the running config NOW serves B                              (the control)
    Step 3 is the point. Steps 1 and 5 are what stop it passing for the wrong reason: without
    them, a throwaway that never served anything would score step 3 perfectly (class 3).
    """
    try:
        c = container()
    except Exception as e:
        print("SKIP cannot reach docker on this host (%s)" % type(e).__name__); return 0
    if not c:
        print("SKIP no caddy container on this host - nothing to borrow an image from"); return 0

    src = mount_source(c) or LIVE
    live_before = read(src)
    h0 = hashlib.sha256(live_before.encode("utf-8", "replace")).hexdigest()[:12]

    img, envargs = image_and_env(c)
    d = "/tmp/_cgstale"
    os.makedirs(d, exist_ok=True)
    cfg = os.path.join(d, "Caddyfile")
    A = "a.invalid"          # RFC 2606: cannot resolve, cannot be reached, cannot collide
    B = "b.invalid"
    base = "{\n  admin 0.0.0.0:2019\n  auto_https off\n}\n\n%s:8080 {\n  respond \"a\"\n}\n"
    write_inplace(cfg, base % A)

    name = "cg-staleproof-%d" % os.getpid()
    run = sh(["docker", "run", "-d", "--rm", "--name", name,
              "-v", "%s:/etc/caddy" % d] + envargs +
             [img, "caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"])
    if run.returncode != 0:
        print("SKIP could not start a throwaway caddy: %s"
              % ((run.stderr or run.stdout or "").strip()[-200:]))
        return 0

    def served():
        """The hosts the THROWAWAY is actually serving, read from its own admin API."""
        for _ in range(20):
            r = sh(["docker", "exec", name, "wget", "-qO-", "http://127.0.0.1:2019/config/"])
            if (r.stdout or "").strip():
                try:
                    hosts, _h = _served(json.loads(r.stdout))
                    return hosts
                except Exception:
                    return None
            time.sleep(0.5)
        return None

    fails = []
    try:
        start = served()
        if start is None:
            print("SKIP the throwaway caddy never answered its admin API - cannot run the "
                  "experiment (this is a failure to OBSERVE, not a finding about the proxy)")
            return 0
        # 1. BASELINE. Without this, every later assertion could pass on a dead container.
        if A not in start:
            fails.append("the throwaway did not serve %s at all (%s) - the fixture does not "
                         "reproduce the condition, so nothing below would mean anything"
                         % (A, sorted(start)))
        if B in start:
            fails.append("%s was already being served before the edit" % B)

        if not fails:
            # 2. THE 2026-08-07 ACTION: edit the file in place, change nothing else.
            write_inplace(cfg, (base % A) + "\n%s:8081 {\n  respond \"b\"\n}\n" % B)
            time.sleep(1.0)
            # 3. THE CLAIM UNDER TEST.
            after_edit = served()
            if after_edit is None:
                fails.append("lost sight of the throwaway's admin API after the edit")
            elif B in after_edit:
                fails.append("A BARE FILE EDIT REACHED THE RUNNING CONFIG. Every write path in "
                             "this repo is built on the opposite being true; if this ever fires, "
                             "the reload doctrine in CLAUDE.md is wrong, not this check")
            else:
                # 4 + 5. THE REPAIR, and the control that proves step 3 was not a dead container.
                ad = sh(["docker", "exec", name, "sh", "-c",
                         "caddy adapt --config /etc/caddy/Caddyfile > /tmp/c.json && "
                         "wget -qO- --post-file=/tmp/c.json "
                         "--header='Content-Type: application/json' "
                         "http://127.0.0.1:2019/load"])
                time.sleep(1.0)
                after_load = served()
                if after_load is None:
                    fails.append("lost sight of the throwaway's admin API after the load")
                elif B not in after_load:
                    fails.append("an explicit admin load did NOT publish %s either (%s) - the "
                                 "experiment proves nothing about bare edits, because this "
                                 "throwaway never accepted any change: %s"
                                 % (B, sorted(after_load),
                                    ((ad.stderr or ad.stdout or "").strip()[-160:])))
    finally:
        sh(["docker", "rm", "-f", name])

    live_after = read(src)
    h1 = hashlib.sha256(live_after.encode("utf-8", "replace")).hexdigest()[:12]
    if h0 != h1:
        fails.append("THE LIVE FILE CHANGED during a read-only experiment (%s -> %s)" % (h0, h1))

    if fails:
        print("FAIL " + " | ".join(fails))
        return 1
    print("OK   measured on a throwaway proxy, never the live one: an in-place file edit did NOT "
          "reach the running config, and an explicit admin load of the same file DID. That is the "
          "2026-08-07 mechanism reproduced end to end - the live source (%s) is byte-identical "
          "before and after (%s)" % (src, h0))
    return 0


def main(argv):
    if not argv:
        return cmd_show()
    cmd, rest = argv[0], argv[1:]
    os.makedirs(ROOT, exist_ok=True)
    if cmd == "migrate":
        return cmd_migrate()
    if cmd == "restore":
        pos = [x for x in rest if not x.startswith("--")]
        return cmd_restore(pos[0], pos[1] if len(pos) > 1 else None, "--force" in rest)
    if cmd == "write":
        return cmd_write(rest[0], rest[1])
    if cmd == "assemble":
        return cmd_assemble("--apply" in rest)
    if cmd == "check":
        return cmd_check("--heal" in rest)
    if cmd == "drift":
        return cmd_drift()
    if cmd == "roster":
        return cmd_roster()
    if cmd == "admin":
        return cmd_admin()
    if cmd == "selftest":
        return cmd_selftest()
    if cmd == "staleproof":
        return cmd_staleproof()
    if cmd == "show":
        return cmd_show()
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
