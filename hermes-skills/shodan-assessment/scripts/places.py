"""places.py - the country a seed names by itself, and what may be said about its regulator.

`angola.example.com`, `example.co.ao` and `portal-ao.example.com` all say Angola. The country gives
PRIORITY and WORDING. It never removes a finding from another country and it is never guessed:
unknown stays unknown, and the text is then neutral.
"""
import re

_ISO = """AE united arab emirates,uae;AL albania;AM armenia;AO angola;AR argentina;AT austria;AU australia;
AZ azerbaijan;BA bosnia;BD bangladesh;BE belgium;BF burkina faso;BG bulgaria;BH bahrain;BI burundi;BJ benin;
BO bolivia;BR brazil,brasil;BW botswana;BY belarus;CA canada;CD congo,drc;CF central african republic;CH switzerland;
CI ivory coast,cote d ivoire;CL chile;CM cameroon;CN china;CO colombia;CR costa rica;CV cape verde,cabo verde;
CY cyprus;CZ czechia,czech republic;DE germany,deutschland;DJ djibouti;DK denmark;DO dominican republic;DZ algeria;
EC ecuador;EE estonia;EG egypt;ER eritrea;ES spain;ET ethiopia;FI finland;FR france;GA gabon;GE georgia;GH ghana;
GM gambia;GN guinea;GQ equatorial guinea;GR greece;GT guatemala;GW guinea bissau;HK hong kong;HN honduras;
HR croatia;HU hungary;ID indonesia;IE ireland;IL israel;IN india;IQ iraq;IR iran;IS iceland;IT italy;JM jamaica;
JO jordan;JP japan;KE kenya;KG kyrgyzstan;KH cambodia;KM comoros;KR korea,south korea;KW kuwait;KZ kazakhstan;
LA laos;LB lebanon;LI liechtenstein;LK sri lanka;LR liberia;LS lesotho;LT lithuania;LU luxembourg;LV latvia;
LY libya;MA morocco;MC monaco;MD moldova;ME montenegro;MG madagascar;MK north macedonia;ML mali;MM myanmar;
MN mongolia;MR mauritania;MT malta;MU mauritius;MW malawi;MX mexico;MY malaysia;MZ mozambique;NA namibia;NE niger;
NG nigeria;NI nicaragua;NL netherlands;NO norway;NP nepal;NZ new zealand;OM oman;PA panama;PE peru;PH philippines;
PK pakistan;PL poland;PT portugal;PY paraguay;QA qatar;RO romania;RS serbia;RU russia;RW rwanda;SA saudi arabia,ksa;
SC seychelles;SD sudan;SE sweden;SG singapore;SI slovenia;SK slovakia;SL sierra leone;SN senegal;SO somalia;
SS south sudan;ST sao tome;SV el salvador;SZ eswatini;TD chad;TG togo;TH thailand;TJ tajikistan;TM turkmenistan;
TN tunisia;TR turkey,turkiye;TW taiwan;TZ tanzania;UA ukraine;UG uganda;GB united kingdom,uk;US united states,usa;
UY uruguay;UZ uzbekistan;VE venezuela;VN vietnam;YE yemen;ZA south africa;ZM zambia;ZW zimbabwe"""
NAMES = {}
WORDS = {}
for _row in _ISO.replace("\n", "").split(";"):
    _cc, _w = _row.strip().split(" ", 1)
    NAMES[_cc] = _w.split(",")[0].title()
    for _x in _w.split(","):
        WORDS[_x.replace(" ", "")] = _cc
# Endings that are sold as plain words, not as countries.
_NOT_A_COUNTRY = {"io", "co", "ai", "me", "tv", "cc", "ly", "gg", "to", "ws", "fm", "am", "sh", "st", "la", "sc"}
# Two letters that mean something else inside a host name far more often than the country.
_NOT_IN_A_NAME = {"id", "in", "is", "it", "no", "so", "do", "be", "by", "me", "my", "ma", "co", "us", "tv", "ad", "ai", "db", "dc", "sc"}
EU = set("AT BE BG CY CZ DE DK EE ES FI FR GR HR HU IE IT LT LU LV MT NL PL PT RO SE SI SK".split())


# Alone between two dots these are test systems and gateways, not Qatar, Ivory Coast, Congo or Guinea-Bissau.
_NOT_ALONE = _NOT_IN_A_NAME | {"qa", "ci", "cd", "gw", "pe", "ae", "st", "sd", "mx"}


def of(seed):
    """ISO code of the country a host name or company name carries, or ''."""
    s = str(seed or "").strip().lower()
    if not s:
        return ""
    if "." in s and " " not in s:
        labels = [x for x in re.sub(r"^https?://", "", s).split("/")[0].split(".") if x]
        tld = labels[-1]
        if len(tld) == 2 and tld not in _NOT_A_COUNTRY:
            return "GB" if tld == "uk" else (tld.upper() if tld.upper() in NAMES else "")
        for lab in labels[:-1]:
            if lab in WORDS:
                return WORDS[lab]
        for lab in labels[1:-2]:                 # grafana.ao.example.com
            if len(lab) == 2 and lab not in _NOT_ALONE and lab.upper() in NAMES:
                return lab.upper()
        for lab in labels[:-1]:
            for part in lab.split("-"):
                if part in WORDS:
                    return WORDS[part]
            if "-" in lab:
                end = lab.rsplit("-", 1)[1]
                if len(end) == 2 and end not in _NOT_IN_A_NAME and end.upper() in NAMES:
                    return end.upper()
        return ""
    t = re.sub(r"[^a-z ]", " ", s)
    for w, cc in sorted(WORDS.items(), key=lambda x: -len(x[0])):
        if len(w) > 3 and w in re.sub(r"\s+", "", t) and re.search(r"\b" + re.escape(NAMES[cc].lower()), t):
            return cc
    return ""


def name(cc):
    return NAMES.get(str(cc or "").upper(), "")


def matches(host, cc):
    """Does this host name carry this country? Used to put its names first, never to drop one."""
    return bool(cc) and of(host) == cc
