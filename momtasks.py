#!/usr/bin/env python3
"""momtasks.py - every action item in every S4biz MOM deck becomes a task on tasks.herkos.net.

    python momtasks.py              read the decks, create what is new (ship.py and the hourly task)
    python momtasks.py --dry-run    print what would be created, touch nothing
    python momtasks.py --install    (re)install the hourly Windows task only

Operator, 21 Dec 2026: "action items in each of those ppts needs to be created as task inside
tasks.herkos.net and for now assigned to myself and with each following create mom ppt as well".

WHERE THE DECKS COME FROM. The hourly MOM job (Tactiq -> spec -> make_deck.py) writes every deck to
~/Downloads/Tactiq FIRST and then uploads the same bytes to Drive "S4biz Team > MOM". So the PC
copy IS the final deck, and reading it needs no Drive credential. (MOM_DECK_DIR overrides.)

NO LLM. The action items were already extracted when the deck was written (Claude, in the MOM job,
from the transcript). Here they are READ back from the delivered artifact: the "MINUTES · ACTION"
slides lay out OWNER / ACTION / DUE as positioned text boxes, so a row is the boxes that share a
top edge and a column is the header box nearest on the x axis. A model here could only add cost
and a way to invent a task nobody agreed to.

HOW THEY REACH KANEO. One ssh session: the items travel as JSON on stdin to
`docker exec -i colt-web python3 -m app.mom_tasks`, which holds KANEO_API_KEY and calls Kaneo
inside the docker network (http://tasks-kaneo:5173/api), never through the public gate. The ledger
of what was already created lives THERE (one home, beside roster.json), so a deck read twice, by
two PCs or on every hourly run, creates each task once.
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DECK_DIR = os.environ.get("MOM_DECK_DIR") or os.path.join(os.path.expanduser("~"), "Downloads", "Tactiq")
DECK_GLOB = re.compile(r"^S4biz_.+_MOM_\d{4}-\d{2}-\d{2}.*\.pptx$", re.I)
DRIVE_MOM_FOLDER = "https://drive.google.com/drive/folders/1V06e_2WD0qDAU-uHkCX1s3GhkPDENoXj"
PC_TASK = "Herkos MOM to tasks"
PC_TASK_MINUTE = 50              # the MOM job runs at :25; its deck is on disk well before :50

MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
FOOTER = re.compile(r"^S4BIZ GROUP\s*·\s*(?P<client>.+?)\s*·\s*CONFIDENTIAL\s*·\s*(?P<date>.+)$")


# ---------------------------------------------------------------------- reading a deck

NS = {"p": "http://schemas.openxmlformats.org/presentationml/2006/main",
      "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


def _presentation_order(z):
    """The order a viewer shows the slides in (presentation.xml's sldIdLst), not the file names."""
    import xml.etree.ElementTree as ET
    try:
        rels = ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        target = {r.get("Id"): "ppt/" + r.get("Target").lstrip("/").replace("ppt/", "", 1) for r in rels}
        pres = ET.fromstring(z.read("ppt/presentation.xml"))
        rid = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        return [target.get(s.get(rid)) for s in pres.iter("{%s}sldId" % NS["p"])]
    except (KeyError, ET.ParseError):
        return []


def _slides(path):
    """-> [(slide number, [(top, left, text)])] from the .pptx ZIP itself. No python-pptx: the
    reader needs nothing the operator's Python, the CI gate or colt-web does not already have."""
    import xml.etree.ElementTree as ET
    import zipfile
    out = []
    with zipfile.ZipFile(path) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
        order = _presentation_order(z) or sorted(names, key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        for pos, n in enumerate([n for n in order if n in names], 1):
            root = ET.fromstring(z.read(n))
            boxes = []
            for sp in root.iter("{%s}sp" % NS["p"]):
                off = sp.find(".//a:xfrm/a:off", NS)
                body = sp.find("p:txBody", NS)
                if off is None or body is None:
                    continue
                paras = [" ".join("".join(t.text or "" for t in para.iter("{%s}t" % NS["a"])).split())
                         for para in body.findall("a:p", NS)]
                text = " ".join(x for x in paras if x)
                if text:
                    boxes.append((int(off.get("y")), int(off.get("x")), text))
            out.append((pos, boxes))
    return out


def _deck_date(name, footer_date):
    m = re.search(r"_MOM_(\d{4}-\d{2}-\d{2})", name)
    if m:
        return datetime.date.fromisoformat(m.group(1))
    try:
        return datetime.datetime.strptime(footer_date.title(), "%d %B %Y").date()
    except Exception:
        return None


def parse_due(text, meeting):
    """'4 JAN' / 'BEFORE 4 JAN' / '15 January 2027' -> ISO date; anything vaguer -> None.
    A day without a year belongs to the first such date ON OR AFTER the meeting."""
    t = (text or "").upper()
    m = re.search(r"\b(\d{1,2})\s+([A-Z]{3})[A-Z]*\.?(?:\s+(\d{4}))?\b", t)
    if not m or m.group(2) not in MONTHS or meeting is None:
        m2 = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
        if m2:
            try:
                return datetime.date(int(m2.group(1)), int(m2.group(2)), int(m2.group(3))).isoformat()
            except ValueError:
                return None
        return None
    day, mon = int(m.group(1)), MONTHS[m.group(2)]
    year = int(m.group(3)) if m.group(3) else meeting.year
    try:
        d = datetime.date(year, mon, day)
    except ValueError:
        return None
    if not m.group(3) and d < meeting:
        try:
            d = datetime.date(year + 1, mon, day)
        except ValueError:
            return None
    return d.isoformat()


def read_deck(path):
    """-> (meta, [items]). Items come only from 'MINUTES · ACTION...' slides (CONTINUED included)."""
    name = os.path.basename(path)
    client, fdate, items = "", "", []
    for idx, boxes in _slides(path):
        for _, _, t in boxes:
            fm = FOOTER.match(t)
            if fm and not client:
                client, fdate = fm.group("client").strip(), fm.group("date").strip()
        if not any(t.upper().startswith("MINUTES · ACTION") for _, _, t in boxes):
            continue
        heads = {t.upper(): (top, left) for top, left, t in boxes if t.upper() in ("OWNER", "ACTION", "DUE")}
        if "OWNER" not in heads or "ACTION" not in heads:
            continue
        htop = heads["ACTION"][0]
        cols = {k: v[1] for k, v in heads.items()}
        rows = {}
        for top, left, t in boxes:
            if top <= htop or FOOTER.match(t) or re.fullmatch(r">>\s*\d+", t):
                continue
            col = min(cols, key=lambda k: abs(cols[k] - left))
            rows.setdefault(top, {})[col] = t
        for top in sorted(rows):
            r = rows[top]
            if r.get("ACTION"):
                items.append({"owner": r.get("OWNER", ""), "action": r["ACTION"],
                              "due_text": r.get("DUE", ""), "slide": idx})
    meeting = _deck_date(name, fdate)
    meta = {"deck": name, "client": client.title() if client else "", "date": meeting.isoformat() if meeting else ""}
    for it in items:
        it["due"] = parse_due(it["due_text"], meeting)
        # THE KEY IS THE CONTENT, not the row number: a rebuilt deck (`_2`) with the same row
        # creates nothing new, and an edited action is a new task rather than a silent overwrite.
        base = re.sub(r"_\d+(?=_EN\.pptx$|\.pptx$)", "", name)
        it["key"] = hashlib.sha256(("%s|%s|%s" % (base, it["owner"].upper(), it["action"])).encode("utf-8")).hexdigest()[:20]
    return meta, items


def collect(deck_dir=None):
    """-> list of {deck, client, date, items}; unreadable decks are reported, never skipped silently."""
    d = deck_dir or DECK_DIR
    decks, problems = [], []
    if not os.path.isdir(d):
        return decks, ["deck folder not found: %s" % d]
    for f in sorted(os.listdir(d)):
        if not DECK_GLOB.match(f):
            continue
        try:
            meta, items = read_deck(os.path.join(d, f))
        except Exception as e:
            problems.append("%s: %s: %s" % (f, type(e).__name__, e))
            continue
        if not items:
            problems.append("%s: no ACTION slide with OWNER/ACTION columns" % f)
        decks.append(dict(meta, items=items))
    return decks, problems


# ---------------------------------------------------------------------- delivery

def push(decks, dry_run=False, runner=subprocess.run, ssh_cmd=None, target=None):
    """One ssh session -> (ok, text). The payload is data on stdin; argv carries no content."""
    if ssh_cmd is None:
        import cvewatch
        ssh_cmd, target = cvewatch.default_ssh()
    remote = "docker exec -i colt-web python3 -m app.mom_tasks" + (" --dry-run" if dry_run else "")
    payload = json.dumps({"decks": decks, "drive_folder": DRIVE_MOM_FOLDER}).encode("utf-8")
    try:
        r = runner(list(ssh_cmd) + [target, remote], input=payload, capture_output=True, timeout=300)
    except Exception as e:
        return False, "%s: %s" % (type(e).__name__, e)
    out = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", "replace").strip()
    return r.returncode == 0 and "mom_tasks: ok" in out, out


def install_task(runner=subprocess.run, is_windows=None):
    import pctask
    exe = sys.executable
    w = os.path.join(os.path.dirname(exe), "pythonw.exe")
    xml = pctask.task_xml("Herkos: MOM deck action items -> tasks.herkos.net (momtasks.py)",
                          w if os.path.exists(w) else exe, os.path.abspath(__file__), "--no-install",
                          "00:%02d" % PC_TASK_MINUTE, hourly=True)
    return pctask.install(PC_TASK, xml, runner=runner, is_windows=is_windows,
                          ok_line="'%s' every hour at :%02d" % (PC_TASK, PC_TASK_MINUTE))


def run(dry_run=False, install=None, deck_dir=None, runner=subprocess.run):
    decks, problems = collect(deck_dir)
    n = sum(len(d["items"]) for d in decks)
    print("  MOM -> TASKS: %d deck(s), %d action item(s) in %s" % (len(decks), n, deck_dir or DECK_DIR))
    for p in problems:
        print("    [?] " + p)
    rc = 0
    if decks:
        ok, said = push(decks, dry_run=dry_run, runner=runner)
        for ln in said.splitlines()[-40:]:
            print("    " + ln)
        rc = 0 if ok else 2
    if install if install is not None else os.name == "nt":
        print("    " + install_task(runner=runner))
    return rc


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--install", action="store_true", help="only (re)install the hourly Windows task")
    ap.add_argument("--no-install", action="store_true", help="do not touch the Windows task")
    a = ap.parse_args()
    if a.install:
        print("  " + install_task())
        return 0
    rc = run(dry_run=a.dry_run, install=False if (a.no_install or a.dry_run) else None)
    if a.dry_run or os.environ.get("SHIP_BACKLOG", "1") == "0":
        return rc
    # The open points of the sprint board and the backlog go to the same place, project DEV (2 Jan 2027: nothing falls between the chairs).
    try:
        sys.path.insert(0, os.path.join(HERE, "deploy", "tasks"))
        import backlog
        rc = backlog.run() or rc
    except Exception as e:
        print("  BACKLOG -> TASKS: not done (%s: %s)" % (type(e).__name__, e))
        rc = rc or 2
    try:                                                       # what the AI developers have finished becomes a pull request in the owner's name
        import shipflow
        shipflow.open_agent_prs()
    except Exception as e:
        print("  AI DEVELOPERS: not looked (%s: %s)" % (type(e).__name__, e))
    return rc


if __name__ == "__main__":
    sys.exit(main())
