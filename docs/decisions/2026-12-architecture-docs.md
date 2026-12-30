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

## 30 Dec 2026: every version is kept, and a log says what changed

Operator: "the architecture file is rewritten to the same file all the time ... each time new version and updated
architecture and separate log what changed". Git kept every state, but nobody reads a white paper through `git log`.

**Decided.** The files keep their names and stay the newest version, because ship.py, the tests, the README links
and the weekly review all point at them. When the substance moves, `archgen.cut_version()` freezes the white paper
and both SVGs in `docs/architecture/versions/vNNN_<date>/` and writes the entry at the top of
`docs/architecture/CHANGELOG.md`. The entry is measured, never written: facts before and after, the narrative
sections with the lines added and removed, the diagram boxes added or removed. `--summary "text"` adds one line
written by a person (the weekly review). A new time or commit alone is no change.

**Not kept per version:** the Word file and the PNGs. They are made from the copies that are kept, and at about
1.7 MB a version they would grow the public repository by tens of MB a year.

**Measured on the first run:** HEAD already carried this week's narrative, so comparing with HEAD showed nothing.
The baseline of v001 is the newest committed copy that differs. The version line first did not reach the white
paper, because the stale check ignored the whole generated line; it now ignores only the time and the commit.

Tests: `tests/test_architecture_docs.py` (cut only on substance, frozen copy is complete, the log names facts,
sections and boxes, newest first). Four mutations turn it red.


## 30 December 2026: the numbers were fresh, the boxes were not

The owner opened the diagram and did not find Jev. Also missing: the deep pass, the Sales campaign, the signing service. The
generator measured numbers at every release, but which boxes exist was typed by a person, and the weekly review came too late. It
also counted 80 routes instead of 109, because it did not look into packages.

Now `archparts.py` finds every part by code (modules, packages, pages, agents, workflows, libraries, models outside the chain). The
first DeepSeek model of the chain describes new and changed ones and writes what the release changed. Code checks each sentence:
a file must exist, a number must stand in the source, no address, no link. Refused, or no model: the part's own first
sentence. The diagram draws all parts, new ones green for 30 days; chapter 19 of the white paper lists them with the history of
the releases and names the parts no chapter mentions yet, which is the work list of the weekly review.

Decided: a model words it, code decides what exists. At most 200 seconds of model time per release; what is left waits for the next one.
Nothing here can stop a release.


## 30 December 2026: the picture showed containers, not the business

The owner asked why the business logic is missing, as jobhw.org has it, and where Documenso is. Documenso was there, but as a
small box "Document signing" in the column of the test server. Now `archflow.py` draws two rows on top: what happens to one
customer (9 steps) and what happens to one assessment (9 steps), each with "AI" and "Decides", the idea of jobhw.org's
`build_architecture_svg.py`. Under the first row stand the stages of the commercial process map, read from `pipeline.py`; a stage that
needs a signature is pink. Documenso has its name in steps 4 and 8. The same steps are section 1.2 of the white paper.

Not connected, and the picture says so: a signature in Documenso does not move the card, a person does.
