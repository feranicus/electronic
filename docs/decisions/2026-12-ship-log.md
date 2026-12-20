# The ship log (20 Dec 2026)

**Ask.** After every `python ship.py` the operator scrolled cmd, copied ~3,000 lines and pasted
them into a chat. He wants the log as a file on his PC in a proper folder, mailed to him and sent
to Telegram, every run.

**Built.**
- `shiplog.py` (root, building block). ship.py's `__main__` guard re-runs ship.py as a child with
  stdout+stderr on ONE pipe and copies every byte to the console and to
  `release-logs/<date>_<time>_<commit>_<OK|FAILED|INTERRUPTED>.log`, plus `latest.log`. A pipe and
  not print()-capture, because the ~40 subprocesses ship.py starts write to the inherited handle.
  `PYTHONUNBUFFERED=1` keeps the console live; stdin is inherited so a `[y/N]` still works; Ctrl+C
  keeps draining so the child's last words land in the file. The child's exit code is returned
  unchanged.
- Delivery: ONE ssh session using ship.py's own `SSH` list (one home for the identity), file on
  stdin as bytes, into `docker exec -i colt-web python3 -m app.ship_log`. The Gmail service account
  and BOT_TOKEN live there, never on the PC. Email = summary (every `[X]`/`[!]`/`[?]`/NO-GO line)
  plus the log attached (gzipped above 3 MB); Telegram = `sendDocument` with a plain caption.
- Scrubbing: ANSI codes stripped and vendor token SHAPES redacted before the file is written or
  sent. ship.py is written never to print a secret; this is the second line.

**Why release-logs/ is in .gitignore and why that is asserted.** The file is being written while
ship.py runs `git add -A`, and the repo is public. `tests/test_shiplog.py` asks `git check-ignore`.

**Off in CI** (`SHIP_GATES_OFFLINE=1`, `CI`, `GITHUB_ACTIONS`): read-only checkout, no network,
nobody to tell. `SHIP_LOG=0` is the operator's off switch.

**Limit, stated.** If a ship fails before colt-web is up (or on the first ship, before this module
is in the image), the mail/Telegram step fails and says so; the file is still on disk.

Tests: `tests/test_shiplog.py` (end-to-end tee with a grandchild writing stderr, rc passthrough,
same bytes delivered, scrub wired in, unreachable droplet, summary vocabulary, multipart upload,
attachment wiring). Mutations: dropping `stderr=STDOUT`, dropping the scrub, and dropping the
gitignore line each fail a test.
