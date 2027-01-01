# Working on this repository

One command for everybody: `python ship.py`. You need no server key and no secrets.

## Once

1. Accept the GitHub invitation.
2. Install Git, Python 3.12 or newer, Node 22, and the GitHub CLI. Then `gh auth login`.
3. `git clone https://github.com/feranicus/electronic.git`

No installation wanted? Open the folder in VS Code and choose "Reopen in Container", or start a Codespace on GitHub. `.devcontainer` is the same
machine the gate runs on, so "works for me" and "works on GitHub" are one thing. Any place, any computer.

## Every change

1. Change the code. `python ship.py --test` runs every check on your PC; it is optional, GitHub runs them anyway.
2. A change of the web pages only: `python preview.py`, and look at them. ship.py asks for it.
3. `python ship.py -m "what changed"`

What happens then: your change goes to its own branch and a pull request. GitHub runs the gate (2 to 3 minutes). One
review is needed; paths in `.github/CODEOWNERS` need the owner's. After the merge GitHub builds once, scans, deploys to
the test platform, reboots it, checks again, waits for the owner's yes, deploys the same images to production, checks,
and goes back by itself when something is wrong. An owner is who stands behind `/ship*.py` in `.github/CODEOWNERS`; his yes is `python ship.py`, from
any computer. Run `python ship.py` again at any time: it continues where it stopped.

## When it is red

| What you see | What to do |
|---|---|
| `gate not green` | Open the link. The failed check is named there. Fix it on the same branch, run ship.py again. |
| `another check says no: CodeQL` | Open the link and fix the finding. If it is wrong, the owner dismisses it on GitHub with a reason. |
| `it waits for a review` | Ask for the review, then run ship.py again. |
| `NOT DEPLOYED: a newer version exists` | Somebody merged after you. The newer run carries your change too. |
| `ANOTHER DEPLOY IS RUNNING` | Wait. One deploy at a time, for people and machines. |
| `went back` | Production runs the version before. The owner has the details by mail. |

## Rules that are checked

- Secrets never go into git. It was public until January 2027: everything that ever stood in it counts as read by strangers.
- No new script in the main folder: put it in the module that owns the subject, behind ship.py.
- Dependencies are pinned exactly. GitHub actions are pinned to a commit.
- A new check must be able to fail. Break the thing once and see it turn red.

`--direct` deploys from a PC straight to the server. It needs the server key, only the owner has it, and it is for the
day GitHub is down.
