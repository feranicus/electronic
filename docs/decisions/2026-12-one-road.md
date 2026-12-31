# 24 Dec 2026 - one road to production, and a security fix is a deploy

Operator: "we have literally two deployment processes, one pc->test->prod and later PC-Github->test->Prod ... later it
needs to support two more developers"; "full automation of our SBOM remediation, because now it destroyed our database".

## Measured (GitHub's API and the ship log of 23 Dec 16:36)

- Every ship: the PC built colt-web on production and deployed it (818 s to verified, 1,819 s in total). The same push
  started pipeline.yml: build, scan, twin again.
- Run 85 (b31a7b8, 22 Dec 18:13) waited for an approval for more than a day, inside the concurrency group of the
  droplet. 86 was cancelled, 87 stayed pending. Approved late, 85 would have replaced ae59500 with b31a7b8.
- cve-daily was red every morning (exit 3 = a fixable HIGH is open).
- `ship.py`: "staging gate could not run ... continuing to production".
- `docker-compose.ghcr.yml` and `docker-compose.web.yml` did not travel on the GHCR path: a changed file never reached
  the server, and the bots would have started from an October copy with the retired promtail.
- Seven scripts name no ssh key and fail on a runner. The composite action now writes ~/.ssh/config.
- DROPLET_SSH_KEY was a repository secret: any collaborator's branch could have printed root on production.
- The database: its data was never damaged. The full disk stopped it on 22 Dec 21:17; the repair agent's images, scans
  and copies were a large part of what filled the disk. The CRM's pages were broken by the agent itself.

## Decided

- GitHub deploys, the PC follows. The opposite (PC deploys, GitHub only checks) cannot work for people without the key.
- The approval is a job without a concurrency group. The owner's `ship.py` approves its own commit after the twin said GO.
- `strict: false` on the required check: with three people `strict` means rebasing in circles. The merge commit is gated
  again on main before the twin is touched.
- Admins are not bound by the protection: `--direct` has to work when GitHub is the problem.
- The rehearsal runs on production, not on the twin: customer data does not leave production, and the images are there.
  It needs memory (LAB_MEM_MB); without it nothing is changed.
- The lab network is `--internal`: a second copy of the CRM worker with real data must not be able to send a mail.
- When today's image cannot be judged in the lab either, the swap still happens, with the live page check and the way
  back. Refusing would freeze every service that cannot start alone.
- After one live failure the rehearsal did not see, the run stops: the lab was wrong once, so it proves nothing more.

## Not proven here

No docker, no GitHub and no server is reachable from where this was written. The unit tests, the gate and 14 mutations
ran; the first real run of the pipeline, of `gh attestation verify`, of the five Go builds and of the lab is the
operator's next `python ship.py`. A failure before production changes nothing there; a failure on production goes back.

## The first real run (24 Dec 2026 08:28 UTC, PR 27): stopped at the merge, production untouched

- Branch, pull request, gate (115 s): worked. The merge was refused with "the base branch policy prohibits the merge".
  merge_pr looked for the word "review", because its test had an invented refusal. Now the reason is asked for
  (`may_waive_review`), and the test carries GitHub's words. The owner's merge never goes over "changes requested", over an
  open question by a person, or over somebody else's change.
- CodeQL had 5 high findings on the pull request and the ship said nothing: it only knew the required check. Now every
  check of the commit has to answer (`other_checks`). The findings: status lines built from answers of functions that
  handle the key. No value was printed; the lines now use fixed sentences.
- "no usable key on this PC": colt_ci, the key made for GitHub, was missing from the list of places to look.
- governance() counted more than one person with access, so the review rule was on. It now names them on every ship.

## The first complete run, 24 Dec 2026 (pull request 27, pipeline run 88)

| Stage | Minutes |
|---|---|
| gate, build, scan | 3 |
| waiting for the queue of the servers | 15 |
| test platform with reboot | 3 |
| production, checked | 7 |
| aftercare | 16, red |

* **Aftercare was red, production was fine.** One dashboard panel used every address a visitor asked for as a series.
  Scanners asked jobhw.org for more than 500 different ones in a day and Loki refuses such a query. Addresses are now
  sorted into seven fixed kinds, visited pages by their first part (measured: at most 256 in 30 days), and a test
  forbids a series per anything a visitor types.
* **Two kinds of bad news.** A service that is down or a backup that failed is `VERIFY_FAILURES`: red. A dashboard that
  needs repair is `TO_REPAIR`: green, named in the mail, and shown on the PC by `follow()`.
* **When only the aftercare fails**, the PC still does its own part (key isolation, reports, tasks): `LIVE_NOT_CLEAN`.
* **The 15 minutes.** Nothing else was running. Run 87 had waited in the same queue since the day before and was cancelled
  8 seconds into run 88. The most likely reason is that GitHub released its place late; the new road never waits inside that
  queue. Not proven until the next run. `follow()` now says when a job waits longer than 2 minutes.
* **The security repair ran on production with its rehearsal for the first time**: loki, prometheus, node-exporter and caddy
  went from 31 HIGH to 0, every page answered before and after. 44 HIGH and no CRITICAL were left in containers.

## 24 Dec 2026, evening: one lock for the test platform

jobhw.org took this road over the same day. Its migration found that our staging gate deployed to and rebooted the shared test
platform without the lock jobhw.org takes there. `stagegate.run()` now takes `teamlock.TWIN_LOCK` first and waits for the holder: 60
minutes on GitHub, 20 on a PC, because the ship holds production's lock meanwhile and that one goes stale after 45.
The owner name starts with `herkos.net/`: jobhw.org takes over a lock its own PC left behind, and both ship from the same PC.
`shipflow.follow()` started a second run when a run ended between two looks; `watched` ends that.

## 31 Dec 2026: "another developer pushed", and it was his own release

Files were edited (by Claude) while release #44 was on its way. After the merge `shipflow.run()` did `git checkout main`; git refused,
because the old local main differed in the edited files; the refusal was never read. The folder stayed on the finished ship/ branch,
and the next run counted its own merge as one commit it did not have.
`shipflow.land()` goes straight to GitHub's main (after a squash merge the same content, so no edited file is touched) and says so when it
can not. `leave_merged_branch()` does it at the start of a run too. Commits only this PC has are never thrown away. On main, a newer
release of somebody else is taken in by a fast-forward; only when it touches a file that is open here a person has to look.
Both repositories have it now (jobhw.org was stuck in the same way after its release #31). After the merge `run()` names the files that
were changed meanwhile, because they are NOT in that release. `run()` calls `leave_merged_branch()` itself, so no caller can forget it.
Every project leaves a sign while it ships (`release-logs/*_running.log`; jobhw.org: a log without its last line), and
`innersource/release_running.py` reads it. Claude asks it before each write: FREE, BUSY or UNKNOWN.

## 31 Dec 2026: CodeQL stopped #45, a name and a real weakness

CodeQL reads names: whatever is assigned to a variable called `...secret...`, `password`, `api_key` counts as a secret, and printing it is a
"high" finding. `authz_audit.SECRET_SWEEP` is a list of addresses like `/.env`, no secret in it, and our new line printed it. The name is
`FILE_SWEEP` now. Looking at that line showed a real weakness: if one of those addresses had ever answered, the first 200 letters of the
file would have gone into the log, the mail and Telegram. The audit now says what kind of answer came, never what it says (jobhw.org too).
CodeQL runs only on GitHub, so the laptop could not know. `tests/test_log_names.py` holds the same rule (GitHub's own word list) and runs
before the push. It covers this one CodeQL rule; path and injection findings still show up on GitHub first.
