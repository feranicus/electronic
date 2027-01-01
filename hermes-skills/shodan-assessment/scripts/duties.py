"""duties.py - whom a company must tell after an attack, and how fast. One table, each line read in the law itself or on the page of the authority.

NOT LEGAL ADVICE, and it says so on the slide. A country that is not here gets no invented line: it gets the question for the local lawyer.
`trade` "" = every company. `checked` = the day somebody read the source.
"""
import places

EU_ROWS = (
    {"trade": "finance", "who": "Financial supervisor of your country", "when": "4 hours after you call it a major incident, at most 24 hours after you noticed it. Then 72 hours, then one month", "law": "DORA, Regulation (EU) 2025/301, article 5", "url": "https://eur-lex.europa.eu/eli/reg_del/2025/301/oj", "checked": "2026-12-31"},
    {"trade": "", "who": "Data protection authority", "when": "72 hours, when data of people is concerned", "law": "GDPR, article 33", "url": "https://eur-lex.europa.eu/eli/reg/2016/679/oj", "checked": "2026-12-31"},
    {"trade": "", "who": "National cyber security office, when NIS2 concerns you", "when": "24 hours for the first warning, 72 hours for the report, one month for the end", "law": "NIS2, Directive (EU) 2022/2555, article 23", "url": "https://eur-lex.europa.eu/eli/dir/2022/2555/oj", "checked": "2026-12-31"})
TABLE = {
    "AO": ({"trade": "finance", "who": "Banco Nacional de Angola, portal PIF", "when": "4 hours after you noticed it, then news every 4 hours, a report after 20 days and the end after 45 days", "law": "Aviso 8/20, article 8, and Instrutivo 10/2020", "url": "https://lex.ao/docs/banco-nacional-de-angola/2020/aviso-n-o-8-20-de-02-de-abril/", "checked": "2026-12-31"},
           {"trade": "", "who": "CERT.ao", "when": "At once when the effect is large. The exact time is still to be fixed by a decree", "law": "Lei da Ciberseguran\u00e7a 9/26, article 30", "url": "https://leiciber.ao/lei/texto-integral/", "checked": "2026-12-31"},
           {"trade": "", "who": "Centro Nacional de Ciberseguran\u00e7a", "when": "Registration by 27 March 2027, 180 days after the law began, for companies that the law names", "law": "Lei da Ciberseguran\u00e7a 9/26, note of the law firm PLMJ", "url": "https://www.plmj.com/pt/conhecimento/notas-informativas/Angola-Lei-da-Ciberseguranca/34718/", "checked": "2026-12-31"})}


# A label of a law on a finding. European and German rules stand only where they apply: a bank in Angola has no duty under NIS2.
_EU_ONLY = ("NIS2", "GDPR", "DORA", "Cyber Resilience", "CRA")
_DE_ONLY = ("BSI",)
CRYPTO = {"AO": ("Central bank of Angola, Aviso 8/20, article 4: cryptography (banks)", "Angola, Lei da Ciberseguran\u00e7a 9/26: security of networks and systems")}


def fits(label, countries):
    """May this label stand in a report about these countries? No country known = nothing is taken away."""
    cc = {c for c in countries if c}
    if not cc:
        return True
    if str(label).startswith(_EU_ONLY):
        return bool(cc & places.EU)
    return not str(label).startswith(_DE_ONLY) or "DE" in cc


def rows(cc, sector):
    """[{who, when, law, url}] for one country and trade. [] = we do not know this law, and the report says so."""
    got = TABLE.get(cc) or (EU_ROWS if cc in places.EU else ())
    return [{k: r[k] for k in ("who", "when", "law", "url")} for r in got if r["trade"] in ("", sector)]
