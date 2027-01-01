"""agents.py - AI attack agents (ARTEX and its relatives) and what they would try first at THIS company. In every findings report.

Since August 2026 attackers use free programs in which AI models plan, run the usual tools, read the answer and try again. They bring no
new trick. They bring speed, so the old open doors count more. The page has five steps of such an agent. For each step: what of this
company is visible for it (from the findings, nothing is guessed), how to spot it, how to protect and to deflect.

It never says that an agent attacked the company, and an empty step says "nothing seen from outside", never "safe".
Runs after the false positive audit, so a server that left the findings is not named here.
"""
NOTHING, INSIDE = "Nothing seen from outside", "Not visible from outside. Ask your own team"
STEPS = (
    ("find", "Finds what was forgotten", "Reads certificates, scripts and lists of functions. Asks for pages that cannot exist to learn how you say no.",
     ("nonprod_exposed", "console_names", "open_listing", "ops_console", "control_plane", "ecm_exposed", "snmp_exposed", "dns_no_service", "dangling_cloud", "ot_exposed", "ics"),
     "Requests for nonsense pages, then many different pages within a minute.", "Take test systems off the internet. Give the same answer for blocked and for missing."),
    ("login", "Guesses logins", "One try each second for up to an hour, across many accounts, from changing addresses.",
     ("vpn_appliance", "remote_admin", "rdp", "exposed_panel", "exchange_onprem", "pbx_exposed", "ike_v1", "secrets_manager"),
     "Failed logins in a steady rhythm. The same program name from many addresses.", "Passkeys or hardware keys. A limit for each account, not only for each address."),
    ("flaw", "Uses a known flaw", "Tries published flaws within hours after they become known.",
     ("vuln_tagged", "edge_appliance", "eol_software", "exchange_onprem"),
     "A web server that starts a command line or loads files.", "Update edge devices first. Put a web application firewall in front until then."),
    ("data", "Reads what lies open", "Copies databases, backups and file shares in bulk.",
     ("db_exposed", "nas_exposed", "backup_console", "open_listing", "bucket_open", "ai_exposed"),
     "Large reads at unusual hours. Uploads to unknown addresses.", "No data service on the internet. Let servers talk only to a short list of addresses."),
    ("keys", "Collects keys and moves on", "Reads passwords and keys within minutes and uses each one it finds.",
     ("key_in_page",), "Any use of a false key that you placed yourself.", "Keys with a short life. Place false keys and false servers: the first touch is the alarm."),
)
SOURCES = (("FBI FLASH-20261113-001", "2026-11-13", "https://www.ic3.gov/CSA/2026/261113.pdf"),
           ("Microsoft", "2026-11-25", "https://www.microsoft.com/en-us/security/blog/2026/11/25/what-defenders-need-to-know-artex-agentic-ai-framework-threat-actors-abuse/"),
           ("Shadowserver", "2026-11-25", "https://www.shadowserver.org/news/agentic-ai-attack-frameworks-in-the-wild-what-our-scans-and-honeypots-show/"))
RANK = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}


def block(fj):
    """findings.json -> its `agents` part: five rows, the worst servers of each step first, the chosen country before the others."""
    focus = str((fj.get("identity") or {}).get("seed_country") or "").upper()
    rows = []
    for key, name, does, kinds, spot, protect in STEPS:
        seen, ids = [], []
        for f in sorted((f for f in fj.get("findings") or [] if f.get("ft") in kinds and not f.get("ask")), key=lambda f: RANK.get(f.get("sev"), 4)):
            hosts = [str(h) for h in f.get("hosts") or [] if h] or [str(o.get("address")) for o in f.get("observed") or [] if o.get("address")]
            near = {str(o.get("address")) for o in f.get("observed") or [] if focus and str(o.get("cc") or "").upper() == focus}
            seen += [h for h in sorted(hosts, key=lambda h: h not in near) if h not in seen]
            ids.append(f.get("id"))
        if key == "flaw":
            seen += [h for r in (fj.get("radar") or {}).get("rows") or [] for h in r.get("hosts") or [] if h not in seen]
        rows.append({"step": key, "name": name, "does": does, "hosts": seen, "findings": ids, "none": "" if seen or ids else INSIDE if key == "keys" else NOTHING, "spot": spot, "protect": protect})
    return {"rows": rows, "open": sum(bool(r["hosts"] or r["findings"]) for r in rows), "sources": [{"name": n, "date": d, "url": u} for n, d, u in SOURCES]}
