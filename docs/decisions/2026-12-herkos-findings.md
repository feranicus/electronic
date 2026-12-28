# The main report is "Herkos Findings"; the quantum deck wears the house colours (28 Dec 2026)

**Name.** The operator: it is not only Shodan. The estate comes from certificates, DNS, BGP/RIR data and
scan data, so the file is `<company>_Herkos_Findings.pptx` and the cover, title and method slides say
public sources. Shodan stays named where it is the exact source of one fact (`Shodan-tagged` CVEs, its
own ML-KEM test) and as a re-scan tool. Older jobs keep the file name they were delivered with.

**Colours.** `brand.js` mapped every colour in the quantum deck correctly. The deck used them in the
wrong ROLES: a dark cover instead of the brand cover, and the theme's second colour (violet for S4Biz)
on every bar and dot. It now uses the findings deck's cover, footer and chevrons, and no second colour.
`tests/test_report5.py` builds both decks with one theme and compares them.

**Also seen in the same run.** 16 of 16 findings were written by the shards and the log ended "AI
enrichment: not used"; it now names the authors. A saved partner theme still printed the old domain.
