"""rules.py - what the campaign may do, in one place and without any network.

A country opens a door in one of four ways:
    open     a first mail to a person is fine, with a real sender and an easy no
    company  the first mail goes to the general address of the company only
    ask      one short question first, nothing else before the yes
    yes      nobody gets a mail before he said yes; LinkedIn without an offer, a letter, a call
Every country that is not in the list is "yes". A person with the right `campaign.rules` changes a
line when the lawyer has answered; who and when is stored beside it. This is not legal advice.
"""
import re
import time

DOORS = ("open", "company", "ask", "yes")
COUNTRIES = {}
for _door, _codes in (("open", "GB IE FR SE FI EE LT BG US TH AO"),
                      ("company", "BE NO PT KE NG SA AE"),
                      ("ask", "ZA IL"),
                      ("yes", "DE AT CH NL IT ES PL DK CZ RO GR CY MT")):
    for _c in _codes.split():
        COUNTRIES[_c] = _door

# Why a line stands where it stands, when somebody read the law itself. Shown on the page Rules.
SOURCE = {
    "AO": "Lei 22/11, artigo 19.º n.º 2 a): no consent and no notice to the APD when the mail goes to a person as representative or employee "
          "of a company. The mail names us, says where the address is from and offers a free no; we keep the list of objections. Read 30 Dec 2026: "
          "https://lex.ao/docs/assembleia-nacional/2011/lei-n-o-22-11-de-17-de-junho/",
}
NAMES = {
    "GB": "United Kingdom", "IE": "Ireland", "FR": "France", "SE": "Sweden", "FI": "Finland",
    "EE": "Estonia", "LT": "Lithuania", "BG": "Bulgaria", "US": "United States", "TH": "Thailand",
    "BE": "Belgium", "NO": "Norway", "PT": "Portugal", "KE": "Kenya", "NG": "Nigeria",
    "SA": "Saudi Arabia", "AE": "United Arab Emirates", "ZA": "South Africa", "IL": "Israel",
    "DE": "Germany", "AT": "Austria", "CH": "Switzerland", "NL": "Netherlands", "IT": "Italy",
    "ES": "Spain", "PL": "Poland", "DK": "Denmark", "CZ": "Czechia", "RO": "Romania",
    "GR": "Greece", "CY": "Cyprus", "MT": "Malta", "AO": "Angola", "CV": "Cape Verde",
    "MZ": "Mozambique", "LV": "Latvia", "LU": "Luxembourg", "HU": "Hungary", "SK": "Slovakia",
    "SI": "Slovenia", "HR": "Croatia", "GH": "Ghana", "NA": "Namibia", "EG": "Egypt",
    "MA": "Morocco", "SN": "Senegal", "CI": "Ivory Coast", "TZ": "Tanzania", "UG": "Uganda",
    "RW": "Rwanda", "ZM": "Zambia", "BW": "Botswana", "MU": "Mauritius", "CA": "Canada",
    "SG": "Singapore", "IN": "India", "AU": "Australia", "NZ": "New Zealand", "TR": "Turkey",
    "GE": "Georgia", "KZ": "Kazakhstan", "QA": "Qatar", "KW": "Kuwait", "BH": "Bahrain",
    "OM": "Oman", "JO": "Jordan",
}
# No business there, whatever a list says (sanctions and our own decision).
NEVER = {"RU", "BY", "IR", "KP", "SY", "CU"}

LANG_OF = {"DE": "de", "AT": "de", "CH": "de", "FR": "fr", "SN": "fr", "CI": "fr", "MA": "fr",
           "PT": "pt", "AO": "pt", "MZ": "pt", "CV": "pt"}

# (key, words, what we look for on the web)
TYPES = (
    ("msp", "MSP", "managed service providers (managed IT, managed firewall)"),
    ("mssp", "MSSP / SOC", "managed security service providers with an own SOC"),
    ("si", "Integrator", "IT system integrators with a cybersecurity practice"),
    ("var", "VAR", "value added resellers of network and security products"),
    ("isp", "ISP / carrier", "internet service providers and carriers that sell to business customers"),
    ("consulting", "Consulting", "consulting companies for cybersecurity, NIS2 or ISO 27001"),
    ("distributor", "Distributor", "distributors of cybersecurity products"),
)
TYPE_KEYS = tuple(k for k, _l, _w in TYPES)

# THE THREE PEOPLE. The same slots in the code of jobhw.org are VP, HR and MANAGER.
SLOTS = (("OWNER", "Owner, managing director"), ("SALES", "Head of sales"),
         ("PARTNER", "Partners, alliances, product or practice lead"))

# ---------------------------------------------------------------- the rhythm and the brakes
STEP_DAYS = (0, 5, 12)            # the three mails
LINKEDIN_DAY, CALL_DAY = 2, 8
REST_DAYS = 180                   # after the last word nobody writes again for this long
SAME_COMPANY_DAYS = 90
PROOF_DAYS = 60                   # a proven person is looked up again after this
RAMP = (5, 10, 15, 25)            # new people a day and sender, by week since the first mail
LINKEDIN_DAY_MAX = 15
APPROVE_FIRST = 20
BOUNCE_SHARE, BOUNCE_MIN = 0.05, 3
MIN_GAP_S = 240                   # between two mails of one mailbox
HOURS = (7, 16)                   # UTC, Monday to Friday

DEFAULTS = {"on": True, "day_searches": 120, "day_usd": 1.50, "demo_places": 8,
            "linkedin_day": LINKEDIN_DAY_MAX, "address": ""}


def country_code(text):
    """'Germany', 'de', 'DE' -> 'DE'; '' when nobody knows it."""
    t = " ".join(str(text or "").split()).strip()
    if len(t) == 2 and t.isalpha():
        t = t.upper()
        return "GB" if t == "UK" else t
    low = t.lower()
    also = {"uk": "GB", "england": "GB", "great britain": "GB", "scotland": "GB", "usa": "US",
            "united states of america": "US", "deutschland": "DE", "uae": "AE",
            "czech republic": "CZ", "holland": "NL", "schweiz": "CH", "türkiye": "TR"}
    if low in also:
        return also[low]
    return next((c for c, n in NAMES.items() if n.lower() == low), "")


def door_of(cc, changed=None):
    """How this country may be opened. `changed`: {code: door} set by a person."""
    cc = country_code(cc)
    if cc in NEVER:
        return "never"
    d = (changed or {}).get(cc) or COUNTRIES.get(cc, "yes")
    return d if d in DOORS else "yes"


def lang_of(cc):
    return LANG_OF.get(country_code(cc), "en")


def ramp(first_ts, now):
    """New people today for a sender whose first campaign mail left at first_ts (0 = never)."""
    if not first_ts:
        return RAMP[0]
    return RAMP[min(len(RAMP) - 1, int(max(0, now - first_ts) // (7 * 86400)))]


def working_time(now):
    t = time.gmtime(now)
    return t.tm_wday < 5 and HOURS[0] <= t.tm_hour < HOURS[1]


def tired(sent, back):
    """Too much came back: the mailbox would be taken for a spammer's."""
    return back >= BOUNCE_MIN and sent > 0 and back / float(sent) > BOUNCE_SHARE


# ---------------------------------------------------------------- the score, 100 points
SCORE = (
    ("mid", 20, "its customers have 50 to 500 people"),
    ("security", 20, "sells security today or hires for it"),
    ("strong", 15, "strong in its own country"),
    ("country", 15, "a country of this campaign with an open door"),
    ("size", 10, "20 to 500 employees"),
    ("few", 10, "few vendors, clear focus"),
    ("fresh", 10, "a fresh reason to write"),
)


def score(facts, door, wanted=True):
    """(points, grade, [{key, points, why, ok}]). `facts` holds only what the check found word for
    word on the company's own pages, so a missing fact is no point and never a guess."""
    f = facts or {}
    emp, ven = f.get("employees"), f.get("vendors")
    got = {
        "mid": bool(f.get("mid")), "security": bool(f.get("security")),
        "strong": bool(f.get("strong")),
        "country": bool(wanted) and door in ("open", "company", "ask"),
        "size": isinstance(emp, int) and 20 <= emp <= 500,
        "few": isinstance(ven, int) and 0 < ven < 10,
        "fresh": bool(f.get("fresh")),
    }
    parts = [{"key": k, "points": n if got[k] else 0, "of": n, "why": w} for k, n, w in SCORE]
    n = sum(p["points"] for p in parts)
    return n, grade(n), parts


def grade(n):
    return "A" if n >= 70 else "B" if n >= 50 else "C"


# ---------------------------------------------------------------- who is who
_TOP = re.compile(r"\b(owner|founder|co-?founder|ceo|chief executive( officer)?|managing director|general "
                  r"manager|president|gesch[aä]ftsf[uü]hr\w*|inhaber\w*|vorstand\w*|g[ée]rant\w*|"
                  r"directeur g[ée]n[ée]ral|pdg|diretor[a]? geral|administrador\w*|partner and founder)\b", re.I)
_NOT_TOP = re.compile(r"\b(vice president|vp|assistant|office of|product owner|process owner|"
                      r"business owner|to the (ceo|president|managing director))\b", re.I)
_PART = re.compile(r"\b(partner(s|ships?)?|alliances?|channel|vendor|product|portfolio|practice|"
                   r"cyber ?security|information security|security services|managed services|soc|"
                   r"partenaires?|parceiros?)\b", re.I)
_SALES = re.compile(r"\b(sales|vertrieb\w*|commercial|revenue|business development|vendas|ventes|"
                    r"cro|chief revenue officer)\b", re.I)
_LEAD = re.compile(r"\b(head|director|vp|vice president|chief|lead|leader|manager|\w*leiter\w*|"
                   r"responsable|diretor[a]?|directeur|directrice|cro|cso|ciso)\b", re.I)
_LOW = re.compile(r"\b(assistant|intern|student|trainee|junior|coordinator|account manager|project "
                  r"manager|marketing|internal sales|inside sales|recruit\w*|hr|werkstudent\w*)\b", re.I)


def slot_of(role):
    """PURE. Which of our three letters is for this job title? '' = none."""
    r = " ".join(str(role or "").split())
    if _TOP.search(r) and not _NOT_TOP.search(r):
        return "OWNER"
    if _LOW.search(r) or not _LEAD.search(r):
        return ""
    if _SALES.search(r) and not re.search(r"\b(partner|alliances?|channel)\b", r, re.I):
        return "SALES"
    return "PARTNER" if _PART.search(r) else ""


# ---------------------------------------------------------------- what an answer says
_KINDS = (
    ("angry", r"\b(lawyer|solicitor|legal action|anwalt\w*|abmahn\w*|avocat|advogado|cease and "
              r"desist|gdpr complaint|data protection authority|datenschutzbeh\w*|cnil|report(ed|ing)? "
              r"(you|this) (as|for) spam)\b"),
    ("never", r"\b(whole company|entire company|nobody (here|at)|do not contact (us|anyone|our company)|"
              r"kontaktieren sie uns nicht|unsere firma nicht)\b"),
    ("no", r"\b(unsubscribe|remove me|take me off|stop (writing|emailing|contacting)|not\b[^.!?\n]{0,20}\binterested|"
           r"no interest|please stop|don'?t (write|contact|email)|do not (write|contact|email)|"
           r"no,? thank(s| you)|kein(e|en)? interesse|bitte (streichen|entfernen|keine)|nein,? danke|"
           r"pas int[ée]ress[ée]|ne plus|d[ée]sinscri\w*|n[aã]o (temos|tenho|estou) interess\w*|"
           r"sem interesse|remover)\b"),
    ("ooo", r"\b(out of (the )?office|automatic reply|auto-?reply|on (annual )?leave|on vacation|"
            r"abwesenheit\w*|automatische antwort|nicht im b[uü]ro|absence|absent\w* du bureau|"
            r"r[ée]ponse automatique|resposta autom[aá]tica|fora do escrit[oó]rio)\b"),
    ("notnow", r"\b(not (right )?now|next (quarter|year)|later this year|in (some|a few) months|"
               r"come back (to me )?in|sp[aä]ter|n[aä]chstes (jahr|quartal)|plus tard|mais tarde)\b"),
    ("wrong", r"\b(wrong person|not (the )?(right|responsible) person|not responsible|please (contact|"
              r"write to|speak to)|(is|are) responsible for|nicht zust[aä]ndig|zust[aä]ndig (ist|sind)|"
              r"pas la bonne personne|n[aã]o sou a pessoa)\b"),
    ("yes", r"\b(sounds (good|interesting)|happy to|interested|let'?s (talk|meet|speak)|send me|tell me "
            r"more|book|calendar|teams call|zoom|gerne|interessant|interessiert|volontiers|"
            r"int[ée]ress[ée]|com prazer|tenho interesse|^\s*yes\b|^\s*ja\b|^\s*oui\b|^\s*sim\b)"),
)


def quoted_off(text):
    """The person's own words: everything before the quoted old mail."""
    t = str(text or "")
    cut = re.search(r"(?m)^\s*>|^\s*On .{5,120} wrote:|^\s*Am .{5,120} schrieb|^\s*Le .{5,120} [ée]crit|"
                    r"^\s*Em .{5,120} escreveu|^-{2,}\s*(Original|Urspr)|^\s*(From|Von|De): .+@", t)
    return (t[:cut.start()] if cut else t).strip()


def kind_of(subject, body):
    """PURE. One word for an answer. A 'no' is looked for BEFORE a 'yes': "not interested" holds
    the word interested. What fits nothing is a question, and a person reads it."""
    own = quoted_off(body)[:3000]
    head = str(subject or "")
    for k, rx in _KINDS:
        if re.search(rx, own, re.I) or (k == "ooo" and re.search(rx, head, re.I)):
            return k
    return "question"


BACK_FROM = re.compile(r"mailer-daemon|postmaster|mail delivery (subsystem|system)", re.I)
_FULL = re.compile(r"mailbox (is |was )?(full|over quota)|quota exceeded", re.I)
ADDR = re.compile(r"[a-z0-9][a-z0-9._%+-]{0,62}@(?:[a-z0-9-]{1,63}\.){1,5}[a-z]{2,24}", re.I)


def came_back(msg):
    """{'to': set of addresses, 'full': bool} of a returned mail, {} for any other mail. A full
    mailbox is no wrong address (jobhw.org, 29 Dec 2026)."""
    if not BACK_FROM.search(str(msg.get("from") or "")):
        return {}
    text = "%s %s %s" % (msg.get("subject") or "", msg.get("snippet") or "", msg.get("body") or "")
    return {"to": {a.lower() for a in ADDR.findall(text)}, "full": bool(_FULL.search(text))}


# ---------------------------------------------------------------- the eight last questions
def last_questions(f):
    """Asked again directly before EVERY message. `f` holds measured facts; a fact that could not be
    read is None, and None is never a yes. -> [{q, ok, why}]"""
    def line(q, ok, why):
        return {"q": q, "ok": bool(ok), "why": why}
    door, step = f.get("door"), f.get("step") or 0
    general, asked = bool(f.get("general")), bool(f.get("opted_in"))
    allowed = asked or door == "open" or (door == "company" and (general or step > 0)) \
        or (door == "ask" and f.get("template") == "ask") \
        or (general and f.get("template") == "notice")        # a warning to the security mailbox is no advertisement
    return [
        line("no_said", f.get("stopped") is False, "nobody there ever said no"),
        line("known", f.get("ours") is False, "no customer, partner or registered deal of ours"),
        line("other", f.get("other_mail") == 0, "no other mail of ours to them in %d days"
             % SAME_COMPANY_DAYS),
        line("person_rest", f.get("person_free") is True, "this person had nothing from us lately"),
        line("country", allowed and door != "never", "the country allows this way (%s)" % (door or "?")),
        line("proof", f.get("proven") is True and f.get("still", True) is True, "the person is proven, the proof is fresh, and the server still shows it"),
        line("text", f.get("text_ok") is True and f.get("approved") is True,
             "the text is checked and approved, with sender and a way to say no"),
        line("room", f.get("room") is True and f.get("healthy") is True,
             "there is room today and the mailbox is healthy"),
    ]
