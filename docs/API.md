# Herkos for your own tools: API key, files, webhook

Make a key on the page **History**, block "Connect your own tools". It is shown once; the server keeps only its hash. At most 5 keys and 3 webhooks for one account.
A key can do the four calls below and nothing else. Block the account in Admin and its keys stop in the same moment.

    H="Authorization: Bearer hk_..."
    curl -H "$H" https://herkos.net/api/v1/assessments                                  # your runs
    curl -H "$H" -H "Content-Type: application/json" -d '{"company":"example.com"}' https://herkos.net/api/v1/assessments    # start one (202)
    curl -H "$H" https://herkos.net/api/v1/assessments/ID                               # state and counts
    curl -H "$H" https://herkos.net/api/v1/assessments/ID/findings                      # JSON; ?format=csv for a table

A start by key has the same stops and the same limits as a start on the page. 60 calls a minute, then 429. 409 = the run is not finished, or it is older than this function.

**Fields** (schema `herkos.findings/1`, code: `findings_export.py`). Each finding holds `proof`:

| state | meaning |
|---|---|
| `tested` | Shodan tested this flaw and the server answered as open |
| `version` | the server shows an affected version; it was not tested |
| `observed` | the condition itself was seen, for example an expired certificate |
| `visible` | the service is visible; that alone does not prove a flaw |

A finding with several servers carries the weakest state. `observed` lists every address with port, day and its own state.

**Webhook.** A POST when a run is finished: event, id, company, counts, link. No finding is in it. Check it like this:

    good = hmac.compare_digest("sha256=" + hmac.new(secret, timestamp + b"." + body, "sha256").hexdigest(), header)

`timestamp` = header `X-Herkos-Timestamp`, `header` = `X-Herkos-Signature`. Refuse a timestamp older than 5 minutes. Answer 2xx; else it is tried again after 30 seconds and 5 minutes,
and the page shows why it failed. Only https to a public address; a redirect counts as a no. Code: `webapp/backend/app/connect.py`.

## Attack check

`POST /api/attack-check`, signed in, body = the log file itself (up to 20 MB, `.gz` too). Answer: `verdict` (agent, attack, scan, clean, unread), `signs`, `senders`, `answered`.
Read in memory only. Apache, nginx, Caddy and other JSON, IIS.

## Cost, weekly letter, bait

Signed in, not by key. `GET /api/assess/{id}/cost`; `POST` with `{"answers": {"day_income", "max_payment", "hours", "pay_days", "customers", "cover", "own_part", "excluded": ["theft", "stop", "supplier", "data"]}, "deck": true}` rolls 10,000 years again.
`GET|POST /api/assess/{id}/weekly` `{"on": true}`. `GET|POST /api/bait` `{"kind": "key"|"page", "name"}`, `GET /api/bait/{id}/file`, `DELETE /api/bait/{id}`.
`/t/{token}` is open to everybody: it is the bait. It always answers 403 "access denied", for real and invented tokens. Touches are kept 30 days. Code: `webapp/backend/app/extras.py`.
`/api/attack-check` also reads a table (.csv) of Shadowserver: `verdict` sensor, `kinds`.
