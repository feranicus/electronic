# 2026-12-21 - MOM deck action items become tasks on tasks.herkos.net

## Asked

"action items in each of those ppts needs to be created as task inside tasks.herkos.net and for
now assigned to myself and with each following create mom ppt as well, what LLM if any we need".

## LLM: none

The action items are already extracted once, by Claude, when the hourly MOM job turns the Tactiq
transcript into the deck spec. After that they are structured data on a slide (OWNER / ACTION /
DUE). Reading them back is parsing, so `momtasks.py` reads the delivered .pptx deterministically.
A model at this step could only add cost and a way to create a task nobody agreed to (doctrine:
models propose, code decides; no invented identifiers). Revisit only when tasks are assigned to the
named owner instead of the administrator, and even then a roster map (EVGENY -> evgeny@s4biz.io)
is code, not a model.

## How

1. **Read** (PC): `momtasks.py` reads every `S4biz_*_MOM_*.pptx` in `~/Downloads/Tactiq`, which is
   where the MOM job writes each deck before uploading the same bytes to Drive "S4biz Team > MOM".
   Stdlib only (the .pptx is a ZIP of XML): slides in presentation.xml order, the
   "MINUTES · ACTION ..." slides, rows = text boxes sharing a top edge, columns = nearest header.
   Measured on both decks that exist today: 7 + 7 items, owner/action/due exactly as on the slide.
2. **Send** (one ssh session): JSON on stdin to `docker exec -i colt-web python3 -m app.mom_tasks`.
3. **Create** (colt-web, inside the docker network, never via the public gate): workspace -> project
   "MOM" (created once, slug `mom`) -> first open column, read from the board -> Kaneo's import
   route with the assignee as an EMAIL (the first `colt_auth.ADMIN_EMAILS`, or `MOM_ASSIGNEE`).
   Title `OWNER: action`; description carries owner and due as written on the slide, deck, slide
   number, MOM folder link and `mom-key`. A due date is set only when the slide names a day.
4. **Once each**: the key is a hash of deck (without `_2` rebuild suffixes), owner and action
   text. The ledger `DATA_DIR/tasks/mom_ledger.json` (beside roster.json) records a key only after
   Kaneo answered success, so a failure retries next hour and a rebuilt deck creates nothing new.
5. **Every new deck**: ship.py runs it after each release and installs the Windows task
   "Herkos MOM to tasks" (hourly at :50; the MOM job runs at :25). `pctask.py` is now the one home
   for these Windows tasks (cvewatch's daily copy uses it too).

Verified against Kaneo v2.49.0 source (the pinned image): `POST /api/task/import/{projectId}`
accepts `userId` as an email and returns per-task `success`; `GET/POST /api/project`;
`GET /api/workspace`; API keys are Bearer tokens, 100 requests a minute.

## The one human step

Kaneo -> Settings -> Account -> API Keys -> create a key named `herkos-mom`, then
`python set_secret.py KANEO_API_KEY` (value on stdin, recreates colt-web). Until then every run
prints `FAILED no KANEO_API_KEY ... N task(s) waiting` and creates nothing.
If the key sees more than one workspace, set `KANEO_WORKSPACE` (id or name) the same way.

Tests: `tests/test_momtasks.py` (24). Mutations caught: slide order from file names, a refused task
recorded as done, a final column chosen.
