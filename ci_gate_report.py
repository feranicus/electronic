"""ci_gate_report.py - make a red CI gate SAY WHAT BROKE where anyone can read it.

WHY (2026-12-17, commit b383fe6). `quality-and-secrets` went red and the only thing visible
without signing in to GitHub was the annotation "Process completed with exit code 1". The step log
needs a login; the operator's own PC, the sandbox and a fresh clone under the CI pins all passed,
so the cause could not be measured from anywhere. A gate whose failure only one logged-in browser
can read is an alert nobody gets (CLAUDE.md, "THE GATE MUST SAY WHAT BROKE").

Annotations and the job summary are public on a public repo and readable through the check-runs
API, so this turns the tee'd gate log into both:
  * one ::error:: per ship.py verdict line ("[X] ...") and per pytest FAILED/ERROR line
  * the last exception line of every traceback (class 25: a traceback's cause is its LAST line)
  * a job-summary block with the failing lines in full and the log tail before the verdict

READ-ONLY: it reads one file and writes to stdout and $GITHUB_STEP_SUMMARY. The gate has no
secrets (asserted in test_pipeline_architecture), so nothing printed here can carry one.

    python ci_gate_report.py gate.log
"""
import os
import re
import sys

MAX_ANNOTATIONS = 20        # GitHub keeps 10 error annotations per step; extra go to the summary
TAIL = 80

_PYTEST = re.compile(r"^(FAILED|ERROR) (\S+)(?: - (.*))?$")
_VERDICT = re.compile(r"^\s*\[X\]\s*(.+)$")
_EXC = re.compile(r"^\s*(?:E\s+)?([A-Za-z_][\w.]*(?:Error|Exception|Exit|Interrupt))\b:?\s*(.*)$")
_GATE_FAIL = re.compile(r"^\s*(FAIL)\s+(.+)$")   # "[!]" is advisory and fires on green runs


def _esc(s):
    """GitHub workflow-command escaping for the message part."""
    return s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def findings(lines):
    """Return [(title, message)] in log order, de-duplicated. Pure, so it is testable."""
    out, seen = [], set()

    def add(title, msg):
        key = (title, msg)
        if msg and key not in seen:
            seen.add(key)
            out.append(key)

    in_tb = False
    last_exc = None
    for raw in lines:
        line = raw.rstrip("\n")
        m = _PYTEST.match(line.strip())
        if m:
            add("pytest %s" % m.group(1).lower(), "%s%s" % (
                m.group(2), (" - " + m.group(3)) if m.group(3) else ""))
            continue
        m = _VERDICT.match(line)
        if m:
            add("ship.py verdict", m.group(1).strip())
            continue
        m = _GATE_FAIL.match(line)
        if m:
            add("gate check", m.group(2).strip())
            continue
        if line.startswith("Traceback (most recent call last)"):
            in_tb, last_exc = True, None
            continue
        if in_tb:
            m = _EXC.match(line)
            if m and not line.startswith(" "):
                last_exc = line.strip()
                add("exception", last_exc)
                in_tb = False
    # GitHub shows ~10 error annotations per step, so the decisive ones go first.
    rank = {"pytest failed": 0, "pytest error": 0, "ship.py verdict": 1, "exception": 2}
    return sorted(out, key=lambda f: rank.get(f[0], 3))


def tail_before_verdict(lines, n=TAIL):
    """The n lines that lead up to the LAST verdict, or the end of the log if there is none."""
    idx = len(lines)
    for i in range(len(lines) - 1, -1, -1):
        if _VERDICT.match(lines[i]):
            idx = i + 1
            break
    return lines[max(0, idx - n):idx]


def main(argv):
    if len(argv) != 2:
        print("usage: python ci_gate_report.py <gate.log>")
        return 2
    path = argv[1]
    try:
        with open(path, "rb") as fh:
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError as e:
        # Class 1: a report that cannot see its subject must say so, not invent a verdict.
        print("::error title=gate report::the gate log %s could not be read (%s) - the gate "
              "output above is the only record" % (path, e))
        return 1

    found = findings(lines)
    if not found:
        print("::error title=gate report::the gate failed but its log names no verdict, failing "
              "test or exception - read the last lines of the job summary")
    for title, msg in found[:MAX_ANNOTATIONS]:
        print("::error title=%s::%s" % (title, _esc(msg[:900])))
    print("gate report: %d finding(s) in %d log line(s)" % (len(found), len(lines)))

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        tail = tail_before_verdict(lines)
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write("## quality-and-secrets: what broke\n\n")
            for title, msg in found:
                fh.write("- **%s**: `%s`\n" % (title, msg.replace("`", "'")[:900]))
            if not found:
                fh.write("- no verdict line found in the gate log\n")
            fh.write("\n<details><summary>last %d log lines before the verdict</summary>\n\n"
                     "```\n%s\n```\n</details>\n" % (len(tail), "\n".join(tail)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
