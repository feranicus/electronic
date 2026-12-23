"""ship_log.py - the full `python ship.py` console log, delivered as a FILE to email and Telegram.

WHY THIS EXISTS (operator, 20 Dec 2026): after every ship he opened cmd, scrolled 3,000 lines,
copied them and pasted them into a chat. The log already existed; nobody kept it. Now the root
`shiplog.py` tees the whole run into `release-logs/` on his PC and pipes the same bytes in here:

    ssh <droplet> 'docker exec -i colt-web python3 -m app.ship_log --name F --rc N ...' < F

WHY IT RUNS INSIDE colt-web: the Gmail API service account and BOT_TOKEN live here and never on
the PC or in git, exactly like app.release_notes. The release notes are the four models' prose;
this is the raw evidence, attached whole.

IT CAN NEVER FAIL A SHIP. It runs after ship.py has exited; every channel is independent and every
exception is reported, never raised.
"""
import argparse
import gzip
import re
import sys

# A line the operator must read. Derived from the vocabulary ship.py and its gates already print
# (`[X]` = stop, `[!]` = warning, `[?]` = unknown), never from a list of check names.
ATTENTION = re.compile(r"^\s*(?:- )?(\[X\]|\[!\]|\[\?\]|\[silent\])|NO-GO|STAGING GATE: (?!GO)|"
                       r"FINISHED WITH WARNINGS|Traceback \(most recent call last\)|"
                       r"\bFAILED\b(?!.*\b0 failed\b)")
DONE = re.compile(r"^\s*(DONE in \d+s|FINISHED WITH WARNINGS in \d+s|ALL TESTS PASSED|"
                  r"\[X\] .*)", re.M)

# Gmail's plain messages.send takes a few MB; a log past this goes as .gz, which every mail client
# opens. Measured: the 20 Dec ship log was ~0.3 MB, so this is headroom, not the normal path.
GZIP_OVER = 3 * 1024 * 1024
TG_CAPTION = 1000          # Telegram allows 1024 characters in a document caption


def verdict(rc):
    rc = int(rc)
    if rc == 0:
        return "OK"
    if rc == 130:
        return "INTERRUPTED"
    return "FAILED (exit %d)" % rc


def attention_lines(text, limit=25):
    """Every line that says something went wrong, in order, de-duplicated."""
    out, seen = [], set()
    for ln in text.splitlines():
        if ATTENTION.search(ln):
            s = ln.strip()[:220]
            if s and s not in seen:
                seen.add(s)
                out.append(s)
                if len(out) >= limit:
                    break
    return out


def last_outcome(text):
    m = None
    for m in DONE.finditer(text):
        pass
    return m.group(1).strip() if m else ""


def summary(text, rc, seconds, commit, title=""):
    lines = text.splitlines()
    att = attention_lines(text)
    L = [("%s  |  %d lines" % (title, len(lines))) if title else
         "ship.py %s  |  %ss  |  commit %s  |  %d lines"
         % (verdict(rc), seconds, commit or "?", len(lines))]
    end = last_outcome(text)
    if end:
        L.append("ended: " + end)
    L.append("")
    if att:
        L.append("NEEDS A LOOK (%d):" % len(att))
        L += ["  " + a for a in att]
    else:
        L.append("Nothing flagged [X] / [!] / NO-GO.")
    L += ["", "The full %s is attached." % ("report" if title else "console log")]
    return "\n".join(L)


def attachment(name, data):
    if name.endswith(".html"):
        return name, data, "text", "html"
    if len(data) > GZIP_OVER:
        return name + ".gz", gzip.compress(data), "application", "gzip"
    return name, data, "text", "plain"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--rc", type=int, default=0)
    ap.add_argument("--seconds", default="?")
    ap.add_argument("--commit", default="")
    ap.add_argument("--title", default="", help="subject prefix, e.g. cve-watch-ACTION (default: ship)")
    ap.add_argument("--note", default="", help="the message text for a report that is not a log")
    ap.add_argument("--print", dest="dry", action="store_true")
    a = ap.parse_args(argv)
    name = re.sub(r"[^\w.\-]", "_", a.name)[:120] or "ship.log"

    data = sys.stdin.buffer.read()
    if not data:
        print("ship_log: empty log on stdin, nothing sent")
        return 1
    text = data.decode("utf-8", "replace")
    title = re.sub(r"[^\w.\-]", "_", a.title)[:60]
    body = a.note or summary(text, a.rc, a.seconds, a.commit, title)
    subject = (title or "ship %s - %s" % (a.commit or name, verdict(a.rc)))
    if a.dry:
        print(body)
        return 0

    fname, payload, maintype, subtype = attachment(name, data)
    sent_tg = sent_mail = False
    try:
        from . import notify
        # Independent channels: one failing must never silence the other.
        cap = (subject + "\n\n" + (a.note or "\n".join(attention_lines(text, 8))))[:TG_CAPTION]
        sent_tg = bool(notify.telegram_document(fname, payload, cap))
        sent_mail = bool(notify.email("[herkos.net] " + subject, body,
                                      attachments=[(fname, payload, maintype, subtype)]))
    except Exception as e:
        print("ship_log: delivery failed: %s: %s" % (type(e).__name__, e))
    print("ship_log: %s (%d KB) | telegram=%s | email=%s"
          % (fname, len(payload) // 1024, sent_tg, sent_mail))
    return 0


if __name__ == "__main__":
    sys.exit(main())
