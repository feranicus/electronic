"""Report 5: PKI, Crypto Exposure and Quantum Readiness.

Spec: Herkos_Report5_PKI_Quantum_Readiness_Spec.md (19 Dec 2026), sections 4-9.

PASSIVE. Every input is a Shodan banner the recon step already fetched and gated for ownership, so
Report 5 adds no request to the customer and no request to Shodan. The post-quantum signal is
Shodan's own measurement: `ssl.kex_groups` lists the PQ groups the server accepted in TLS 1.3
(an EMPTY list = tested, none accepted; MISSING = not tested), and `ssh.kex.kex_algorithms` is the
server's offered key-exchange list. Unknown stays unknown (spec principle 6): a service Shodan did
not test is reported as "not verifiable from outside", never as a gap.

DETERMINISTIC. Severity, score and euro figures come from the tables in this package. No model.

Modules:
  inventory.py   Shodan banner -> service record (TLS, certificate, chain CA keys, SSH)
  checks.py      the check catalogue (C*, T*, S*), pure functions over service records
  score.py       pillars, Quantum Readiness Score, grade, the three cover numbers
  rules.py       ONE HOME for dates, deadlines, severities, regulations, effort, fixes
  export.py      CycloneDX 1.6 CBOM and CSV
  build.py       the entry point: build(fj, services, now) -> report dict
"""
