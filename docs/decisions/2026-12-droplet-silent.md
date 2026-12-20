# 2026-12-20 — The whole droplet went SILENT (timeouts, ping alive): recover.py asks DigitalOcean

jobhw.org, herkos.net and s4biz.io all timed out at once, mid-session; ping to 64.225.108.200 answered, the
staging twin answered TLS, jobhuntwow.com (hosted elsewhere) answered. A dead Caddy would have REFUSED
instantly; a timeout with ping alive means the kernel answers ICMP but TCP is dropped - the box thrashing
(memory/CPU), a full connection table, or a firewall. recover.py assumed refusals: it went straight to ssh and
printed "the host answers ping, so this is sshd or your key".

Now step [0] probes TCP 22 and 443 (open / refused / timeout). Only when NEITHER answers does it read the
DigitalOcean API with the token already on this PC (assess-bot/.env, value never printed): the droplet's
status and its last actions, then power_on (off) or power_cycle (on but silent) - only after the operator
types POWER CYCLE / POWER ON - and waits for :443. If ssh answers, the existing inside view runs as before.

tests/test_recover_unreachable.py: 8 tests; 4 of 4 mutations caught (typed confirmation, reachable host never
touches the API, main runs the check, powered-off droplet is powered on).
