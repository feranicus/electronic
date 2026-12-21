# The architecture as three generated documents (21 Dec 2026)

**Ask.** A full, deep architecture for Herkos and the estate, always as three documents (diagram in
SVG, white paper in Word and in Markdown), refreshed weekly "because we keep adding all the time".

**Built.** `docs/architecture/archgen.py` MEASURES the facts (model chain from `enrich._FALLBACKS`,
hosts from `estate.LIVE` / `RETIRED`, routes from the route decorators, pages, languages, gates,
deck builders, timers from the unit text, workflows from their `on:` blocks, retirements from
`stackretire.RETIRABLE`, running containers from the last CVE-watch scan, the staging gate from the
last OK release log) and renders the SVG, rewrites the FACTS block of the white paper, and builds
the Word file (python-docx, pinned in `docs/architecture/requirements.txt`; the diagram is embedded
when cairosvg is available). Unmeasurable facts print as "n/a (why)". Files are rewritten only when
their substance changes (the stamp and commit alone are not a change), so ships do not churn.
Flows are drawn behind the boxes with numbered badges and a legend, so no line crosses a word.

**Kept current.** ship.py runs it before every commit (never in CI or a dry run; non-fatal). The
narrative is reviewed weekly by a scheduled task. Tests: `tests/test_architecture_docs.py`.
