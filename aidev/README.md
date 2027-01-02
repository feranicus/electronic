# Agents

An agent gets a goal and chooses its own next step. Code sets the limits and checks the result, a person merges.

| File | What |
|---|---|
| `loop.py` | the AI developer as a LangGraph graph with circles: plan, act, check, review, gate. It sees what went wrong and corrects itself |
| `tools.py` | its hands, a closed list: list, search, read, edit, create, test. Tests run in the container of our gate, without network and without rights |
| `policy.py` | what may not be in a change: the rules, the release road, keys, removed files, weaker tests, unknown packages, dangerous calls |
| `brain.py` | which model does what. The writer is never the checker. Two tries, then another maker, then a rest |
| `board.py` | between tasks.herkos.net and the issues here |
| `ship.py` | puts a finished change on its own branch, `agent/DEV-12-...` |
| `LESSONS.md` | what earlier runs learned. Only a person adds a line |

**The way of a task.** `SPRINTS.md` and `BACKLOG.md` (private) -> board, project DEV -> every three hours `agents.yml` takes the next cards with `Who: AI` -> issue -> one task is developed -> branch -> the next
`python ship.py`, or the hourly task on the owner's PC, opens the pull request in his name -> the normal gate and CodeQL -> a person merges -> the normal road.

**What never comes here:** cards about security (while this code is public), and cards with a customer, an address, a mail, a foreign link or something like a key (`webapp/backend/app/devtasks.py`, `clean()`).

**Stop:** repository variable `AGENTS` = `off`. **Limits:** 60 steps, 1.5 million tokens, 75 minutes, 12 files, 900 lines, at most 3 changes that wait for a reader.

**No.** It can not merge, release, see a server key, add a package, change its own rules or take a test away. Then it gives the task back and says why (label `needs-person`).
