# Report 5: PKI, crypto exposure and quantum readiness (19 Dec 2026)

Spec: `Herkos_Report5_PKI_Quantum_Readiness_Spec.md` v1.0. This note records what the first build
does, what it does not do yet, and the one finding that changed the plan.

## The finding that changed the plan

The spec planned Cloudflare Radar (week 2) for post-quantum key exchange. Shodan's own banner
schema (datapedia.shodan.io, v42, read 19 Dec 2026) already measures it:

- `ssl.kex_groups`: the PQ groups (e.g. X25519MLKEM768) the server accepted in TLS 1.3.
  An EMPTY list means tested and none accepted; a MISSING field means not tested.
- `ssl.chain`: the served chain as PEM, so the CA keys behind C01 are parsed, not guessed.
- `ssh.kex.kex_algorithms`: the server's offered SSH key exchanges (S01).
- the `pqc` tag on any TLS, SSH or IKEv2 service that supports a hybrid PQ exchange.

So T04 and S01 run fully passive on data recon already fetched: no new source, no new key, no
packet. Radar stays useful later for the handshake-bug flags (T06).

## What runs now

`hermes-skills/shodan-assessment/scripts/report5/`, wired into every assessment:

- `shodan_recon.run()` hands Report 5 the TLS/SSH fields of the hosts that passed the ownership
  gate (`fj["crypto_services"]`), after the last gate, so no neighbour's server can enter it.
- `run_assessment.py` writes `quantum.json`, `quantum_cbom.json` (CycloneDX 1.6) and
  `quantum_findings.csv` beside `findings.json`, inside its own `try`: a fault costs nothing else.
- Checks: C01 C03 C04 C06 C07 C08 C10 T01 T02 T03 T04 S01 S02. Deterministic, one table
  (`rules.py`) for every date, weight, regulation and fix.
- Score: five pillars, grade, the three cover numbers. "Automation readiness" needs C05 (CT
  renewal history), which does not run yet, so it is reported `measured: false` and the other
  weights are renormalised. A pillar nobody measured is not a perfect pillar.
- Unknown stays unknown: TLS 1.3 without a PQ test, or an unparseable chain, goes to `unknowns`,
  never to a finding.
- `euro` is `null`: no figure until the C-BIQ sector table is wired to this report.

## Not yet (listed in `report["not_yet_checked"]` so nothing implies they ran)

C02 (CCADB root programmes), C05/C09/C11/C12 (CT history), C13 (CAA, already in Report 1),
T05 (verification mode), T06 (Radar bug flags), T07 (vendor PQC table), D01/D02 (DNSSEC),
M01 (MTA-STS/DANE), the euro model, the deck and the live-report section, and the opt-in
verification container.

`tests/test_report5.py`: 20 tests on real generated X.509 chains; six mutations, all caught.
