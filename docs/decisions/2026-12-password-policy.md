# 2026-12-21 - password reset on the Admin page, and a 30-character policy

## Asked

"there is no possibility on my admin page to reset the password? ... it needs to be minimum 30
items including special characters".

## What was already true

The top form on Admin -> Users is an upsert (`user_store.set_password`): an existing address plus a
password replaced it. Nothing on the page said so, and the administrator's own row had no action at
all. Self-service has been at sidebar -> Password (`/api/auth/change-password`) since November.

## Built

- **Reset password** on EVERY row, including the administrator's and the shared-password people.
  It pre-fills the same form and puts the cursor in the password box. One code path, one policy.
- **Policy, one home: `user_store.password_problem()`**: at least 30 characters and at least one
  special character (whitespace does not count). The store, the admin route and the self-service
  route all ask it; `MIN_PASSWORD_LEN` in an env file can raise the floor, never lower it below 30.
- **Generated passwords** are 30 characters with three specials from a read-aloud-safe set, shuffled
  with the CSPRNG.
- **An administrator resetting their own password does not owe a change** (they chose it). Anybody
  else's reset still does.
- Existing stored hashes are never re-judged, so nobody is locked out by the change; the policy
  bites the next time a password is set. The shared `COLT_BOT_PASSWORD` is not a stored account and
  is untouched.

Tests: `tests/test_admin_users.py` (policy, generator x200, one-policy wiring by AST, reset on every
row, self vs other must_change). Mutations: special-character rule off, self-exemption off -> each
fails a test. The i18n audit caught a missing `useRef` import before it shipped.
