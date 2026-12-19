"""ONE HOME for every date, severity, penalty, regulation, fix and effort in Report 5.

Sourced from the spec (sections 1, 5, 6, 7). Change a date here and every finding, the clock slide
and the score follow. Nothing in checks.py or score.py may restate a date or a weight.
"""
import datetime

D = datetime.date

# Section 1, the deadline clock. `key` is what a check cites; `label` is what the deck prints.
DEADLINES = {
    "cabf_200":   {"date": D(2026, 3, 15), "label": "Public TLS certificates max 200 days (CA/B Forum SC-081v3)"},
    "le_64":      {"date": D(2027, 2, 1),  "label": "Let's Encrypt default lifetime 64 days"},
    "ms_p256":    {"date": D(2027, 2, 1),  "label": "Microsoft removes trust in P-256 roots (Windows)"},
    "chrome_p256": {"date": D(2027, 3, 1), "label": "Chrome and Edge warn on chains with ECDSA P-256 CA keys"},
    "cabf_100":   {"date": D(2027, 3, 15), "label": "Public TLS certificates max 100 days (CA/B Forum SC-081v3)"},
    "le_45":      {"date": D(2028, 1, 1),  "label": "Let's Encrypt moves to 45 days"},
    "cabf_47":    {"date": D(2029, 3, 15), "label": "Public TLS certificates max 47 days; DCV reuse 10 days"},
    "eu_2030":    {"date": D(2030, 12, 31), "label": "EU PQC roadmap: high-risk and critical infrastructure on PQC"},
    "nist_2030":  {"date": D(2030, 12, 31), "label": "NIST IR 8547: quantum-vulnerable public-key algorithms deprecated"},
    "bsi_2031":   {"date": D(2031, 12, 31), "label": "BSI TR-02102-1: classical key agreement alone no longer recommended"},
    "nist_2035":  {"date": D(2035, 12, 31), "label": "NIST IR 8547: quantum-vulnerable algorithms disallowed; EU target"},
}

# The cover's second number: "certificates that break or get distrusted before 1 April 2027".
COVER_CUTOFF = D(2027, 4, 1)

SEVERITIES = ("critical", "high", "medium", "low")
PENALTY = {"critical": 40, "high": 20, "medium": 8, "low": 2}          # section 6.1

# Section 6.1. Weights sum to 100.
PILLARS = {
    "hygiene":    {"label": "Certificate hygiene",          "weight": 25},
    "trust_2027": {"label": "2027 trust changes",           "weight": 20},
    "automation": {"label": "Automation readiness",         "weight": 20},
    "pq_transport": {"label": "Post-quantum transport",     "weight": 25},
    "agility":    {"label": "Crypto agility and hygiene",   "weight": 10},
}

GRADES = ((85, "A"), (70, "B"), (50, "C"), (30, "D"), (0, "E"))

# THE NORMALISATION (section 6.1: "normalised by the number of in-scope services so large estates are
# not punished for size alone"). The spec names the intent, not the formula, so this is ours and it
# is stated: a pillar loses SCALE points per average penalty point per service in scope.
#   10 services, one Critical (40)  -> 40/10 * 4 = 16 -> pillar 84
#    2 services, one High each (40) -> 40/2  * 4 = 80 -> pillar 20
SCALE = 4.0

# Section 7. Clause text the deck prints, keyed for reuse.
REG = {
    "nis2_h":  "NIS2 Art. 21(2)(h) cryptography and encryption",
    "nis2_d":  "NIS2 Art. 21(2)(d) supply chain",
    "dora":    "DORA RTS (EU) 2024/1774 Art. 6-7",
    "cra":     "Cyber Resilience Act Annex I",
    "gdpr":    "GDPR Art. 32",
    "bsi":     "BSI TR-02102-1/-2 (2026)",
    "nist":    "NIST IR 8547",
    "cabf":    "CA/B Forum SC-081v3",
    "pci":     "PCI DSS v4.0 Req. 4.2.1, 12.3.3",
}

# Section 5. One row per check this build implements. `pillar` drives the score (section 6.1);
# severity is decided per finding by the check, inside the band the spec gives.
CHECKS = {
    "C01": {"title": "Certificate chain anchored on an ECDSA P-256 CA key", "pillar": "trust_2027",
            "deadline": "chrome_p256", "reg": ["nis2_h", "dora", "cabf"], "effort": "S",
            "fix": "Reissue on an RSA-3072 or ECDSA P-384 chain from a CA not affected; automate with ACME"},
    "C03": {"title": "Leaf key weak for the 2030 horizon", "pillar": "agility",
            "deadline": "nist_2030", "reg": ["nist", "bsi", "nis2_h"], "effort": "S",
            "fix": "Reissue with RSA-3072 or ECDSA P-384 now; plan ML-DSA as CAs and HSMs support it"},
    "C04": {"title": "Certificate validity longer than the next CA/B Forum cap", "pillar": "hygiene",
            "deadline": "cabf_100", "reg": ["cabf", "nis2_h"], "effort": "S",
            "fix": "Reissue at or below the current cap and move renewal to ACME automation"},
    "C06": {"title": "Certificate expired or expiring within 30 days", "pillar": "hygiene",
            "deadline": None, "reg": ["nis2_h", "dora", "pci"], "effort": "S",
            "fix": "Renew now and put the endpoint under automated renewal with expiry alerting"},
    "C07": {"title": "SHA-1 or MD5 in the certificate signature", "pillar": "hygiene",
            "deadline": None, "reg": ["nis2_h", "pci", "bsi"], "effort": "S",
            "fix": "Reissue with a SHA-256 or stronger signature"},
    "C08": {"title": "Private or self-signed CA on a public service", "pillar": "agility",
            "deadline": None, "reg": ["nis2_h", "dora"], "effort": "M",
            "fix": "Serve a publicly trusted certificate, or remove the service from the internet; add the private CA to the internal inventory"},
    "C10": {"title": "Same key reused across several certificates or hosts", "pillar": "agility",
            "deadline": None, "reg": ["dora", "nis2_h"], "effort": "M",
            "fix": "Generate a distinct key per service; one compromise must not expose many"},
    "T01": {"title": "TLS 1.0 or 1.1 still offered", "pillar": "agility",
            "deadline": None, "reg": ["bsi", "pci", "nis2_h"], "effort": "S",
            "fix": "Disable TLS 1.0 and 1.1; keep TLS 1.2 and 1.3"},
    "T02": {"title": "No TLS 1.3, so no post-quantum key exchange is possible", "pillar": "pq_transport",
            "deadline": "eu_2030", "reg": ["bsi", "nist", "nis2_h"], "effort": "M",
            "fix": "Enable TLS 1.3 (OpenSSL 3.5+ negotiates X25519MLKEM768 by default)"},
    "T03": {"title": "Weak cipher suite negotiated", "pillar": "agility",
            "deadline": None, "reg": ["bsi", "pci"], "effort": "S",
            "fix": "Restrict to AEAD suites (AES-GCM, ChaCha20-Poly1305) with ECDHE"},
    "T04": {"title": "No hybrid post-quantum key exchange", "pillar": "pq_transport",
            "deadline": "eu_2030", "reg": ["nis2_h", "nist", "bsi", "gdpr"], "effort": "M",
            "fix": "Enable X25519MLKEM768 (TLS library upgrade or one setting on modern stacks)"},
    "S01": {"title": "SSH without post-quantum key exchange", "pillar": "pq_transport",
            "deadline": "bsi_2031", "reg": ["bsi", "nist", "nis2_h"], "effort": "S",
            "fix": "Upgrade OpenSSH and offer mlkem768x25519-sha256 or sntrup761x25519-sha512"},
    "S02": {"title": "SSH exposed to the internet", "pillar": "agility",
            "deadline": None, "reg": ["nis2_h"], "effort": "M",
            "fix": "Put administrative SSH behind a VPN or ZTNA broker (cross-linked with Report 1)"},
}

# Section 5.4, always stated on the "what we cannot see" slide and turned into workshop questions.
NOT_VISIBLE = [
    ("Internal AD CS and private CAs", "Which internal CAs issue your certificates, and on which key algorithms?"),
    ("HSMs and key stores", "Which HSM models and firmware hold your CA and signing keys, and do they support ML-DSA / ML-KEM?"),
    ("Code signing", "Which keys sign your software and firmware releases, and where do they live?"),
    ("IPsec / IKE between sites", "Which IKE groups and certificates protect site-to-site and remote-access VPN?"),
    ("IoT, OT and 802.1X device certificates", "How many device certificates exist, who issues them, and can they be renewed remotely?"),
]

# Post-quantum hybrid groups (TLS) and key exchanges (SSH) that count as "hybrid PQ".
PQ_TLS_GROUPS = ("x25519mlkem768", "secp256r1mlkem768", "secp384r1mlkem1024", "x25519kyber768")
PQ_SSH_KEX = ("mlkem768x25519-sha256", "sntrup761x25519-sha512", "sntrup761x25519-sha512@openssh.com")
