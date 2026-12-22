# 2026-12-21 - the daily CVE + SBOM report as one HTML page (scan2html)

## Asked

"lets build scan2html ... every day update this report and send it to our google drive ... as well
as on my personal pc".

## Built

- **Where it is built.** On the droplet, inside the run that already exists (`deploy/cvewatch/remote.py`),
  because the Trivy JSON lives there. Every image's full report is kept as
  `/var/lib/cvewatch/reports/<image>.json` with `ArtifactName` set to the IMAGE (the scan reads the
  SBOM file, and a report that names a cache path tells nobody what is running). One page from all of
  them: `/var/lib/cvewatch/html/herkos_sbom_<date>.html` + `latest.html`, 30 days kept.
- **scan2html is pinned and verified.** fatihtokus/scan2html v0.3.27 linux-amd64, SHA-256 from the
  GitHub release digest, checked in Python before use. A mismatch is refused and the archive deleted.
  Only the one regular file named `scan2html` is read out of the tarball; no member path is trusted.
  Why the pin matters: the March 2026 Trivy compromise (CVE-2026-33634) was a hijacked release tag.
  Run under `nice`/`ionice` like Trivy itself.
- **Drive.** colt-web holds the Google service account, so the droplet pipes the page into
  `docker exec -i colt-web python3 -m app.drive_put --name ... --folder <id>`. drive_put impersonates
  the folder owner (derived from `colt_auth.ADMIN_EMAILS`, or `DRIVE_OWNER`), updates a same-named
  file instead of adding a twin, and says `drive_put: ok` only when Google returned the file.
- **When.** Daily by `cve-daily.yml` (05:40 UTC) and after every ship.
- **The PC.** `ship.py` runs `cvewatch.py --send`; on Windows that pulls `latest.html` over one ssh
  session into `~/Downloads/SBOM Herkos` and (re)installs the Windows task "Herkos SBOM report",
  daily 08:15, `StartWhenAvailable` so a PC that was off catches up. The task runs
  `cvewatch.py --pull-html` and nothing else. No username is in the repo.

## The one human step

The service account's domain-wide delegation carries the Gmail scopes only. A Workspace admin adds
`https://www.googleapis.com/auth/drive` to that client id once (Admin console -> Security -> Access and
data control -> API controls -> Domain-wide delegation). Until then every run prints
`Google Drive: NOT uploaded ... unauthorized_client ... client id <id>` and the PC copy still arrives.

## Why not a Cowork scheduled task for the PC copy

This computer refuses new Cowork scheduled tasks from a session. A Windows task created by code is
also the better fit: no model is needed to copy a file.

## Tests

`tests/test_sbom_html.py` (17): stub scan2html executable renders every report; tampered download
refused and removed; path-traversal member ignored; docker exec reaches only colt-web drive_put;
upload OK only on Google's confirmation; create vs update; the missing-scope message names the client
id and never a token; pull writes dated + latest; no report is said, not written; task XML catches up.
Mutations (checksum check off, confirmation check off, `--drive` dropped) each fail a test.

## 22 Dec 2026 - the first run produced an empty page

Measured in the 21 Dec 18:15 report: `Not built: scan2html rc 0: ... has been created successfully!`.
Cause, read in scan2html v0.3.27 `internal/report/generator.go` + `internal/common/common.go`: the
page is built from `report_template.html`, read from the directory of the scan2html EXECUTABLE,
and a read failure is ignored (`templateContent, _ :=`), so it writes an empty file, returns 0 and
logs success. `ensure_scan2html()` had extracted only the binary. So no page, no Drive upload and
nothing for the PC task to copy.

Fix: the release is installed whole into `bin/scan2html-v0.3.27/` (every regular file by basename),
the install counts only when `scan2html` AND `report_template.html` are there, an archive without
the template is refused, and the size check names what it saw ("page is 0 bytes ... template
missing?") instead of echoing scan2html's own success line. A stub that behaves like the real
generator (template beside the binary, silent when missing) is in `tests/test_sbom_html.py`.
