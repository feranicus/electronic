# CRM mail sync: Google's 403 is a "wait" (26 Dec 2026)

**Measured:** 7,399 `[email.sync] failed` lines in 24 h, one mailbox, 403 `rateLimitExceeded`.

**Cause, three faults in warpdrive that feed each other** (v2.31.1, and still in v2.46.0):
1. `workerJobs.ts` waits only on HTTP 429. Gmail reports a used-up quota as **403**.
2. `sync.ts` saved its cursor only after the whole backlog; every retry downloaded all of it again.
   At 60 units a message and 6,000 a minute (Google, since 1 May 2026) a large one never ends.
3. A run cut off by its timeout threw before the next tick was planned: after the retries, silence.

**Decision:** a small patch on the pinned commit, applied and tested by CI
(`deploy/crm/patches/gmail-quota.patch`), not an upgrade: v2.44 also makes linked mail visible to
everyone who can see the deal, and that is the owner's choice. The image tag carries the patch hash,
because CI never rebuilds a published tag.

**Prevention:** `crmboard.watch_mail` tells once when a mailbox stops for 2 h and once when it is back.
