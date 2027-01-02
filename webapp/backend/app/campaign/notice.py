"""notice.py - security notices: one flaw of the CVE Radar, some countries, and everybody there who should know.

    radar.py + products.py   which flaw, how it looks in Shodan          (the engine's, one home)
    hunt()    asks Shodan for the product in a country, one page at a time. Reads stored scans, touches nobody
    owner()   whose server is it? A NAME IN ITS OWN CERTIFICATE or redirect says it. The network's name does not
    check()   the company behind the domain, by the web search (door.py). A customer of ours is called, not mailed
    letters() a notice for the security mailbox, and for people where the country allows it
    still()   the last look, directly before sending: free, in Shodan's store. Closed meanwhile = no letter

A NOTICE IS NO ADVERTISEMENT. It names the server, the day it was seen, the flaw, the vendor's own page and three steps. It
never says "you are hacked" and never "vulnerable" when only the product is visible. An offer of help stands only where the
country is open for a first mail; elsewhere one sentence says that we answer questions. A person approves the first 20.
"""
import json
import os
import re
import time

from . import door, rules, store

API = "https://api.shodan.io"
PAGES, OLD_DAYS, WORDS_MAX = 5, 30, 290
SLOTS = (("SECURITY", "Security mailbox"), ("OWNER", "Managing director"), ("CISO", "Head of information security"), ("IT", "Head of IT"))
_SEC_BOX = re.compile(r"^(security|cert|csirt|soc|psirt|abuse|infosec|it-?security|cyber\w*|seguranca|securite)\b", re.I)
_CISO = re.compile(r"\b(ciso|cso|chief (information )?security|information security|cyber ?security|it.?security|informationssicherheit\w*|s[eé]curit[eé]|seguran[cç]a)\b", re.I)
_IT = re.compile(r"\b(cio|cto|chief (information|technology)|head of it|it (director|manager|lead\w*)|director of it|it-?leit\w*|leiter\w* it|infrastructure|infraestrutura|dsi|diretor[a]? de ti|sistemas)\b", re.I)


class Refused(Exception):
    """Shodan answered: not with this key."""


def engine():
    door.engine()
    import products
    import radar
    return radar, products


def problems():
    """The rows of the radar for the page. `findable` = Shodan can be asked for it."""
    radar, products = engine()
    keep = ("cve", "key", "name", "group", "since", "score", "why", "ransomware", "epss", "eu", "bsi", "link", "text", "cvss", "old", "also")
    d = radar.load()
    more = keep + ("list", "claimed", "day", "title", "url", "source", "papers", "top")
    news = [dict({k: r.get(k) for k in more}, findable=bool(r.get("list") and r["key"] and products.BY_KEY[r["key"]].find)) for r in d.get("news") or []]
    return {"news": news, "date": d.get("date") or "", "sources": d.get("sources") or {}, "watch": d.get("watch") or [],
            "rows": [dict({k: r.get(k) for k in keep}, findable=bool(r["key"] and products.BY_KEY[r["key"]].find)) for r in d.get("rows") or []]}


def chosen(cve, key):
    """The row a campaign is made of, or None. Only what the radar holds and Shodan can be asked for."""
    radar, products = engine()
    r = radar.find(str(cve), str(key))
    return r if r and r["key"] in products.BY_KEY and products.BY_KEY[r["key"]].find and str(r["link"]).startswith("https://") else None


# ---------------------------------------------------------------- Shodan
def shodan(path, get=None, **q):
    key = os.environ.get("SHODAN_API_KEY", "")
    if get is None:
        if not key:
            raise Refused("no Shodan key on this server")
        import requests

        def get(p, q):
            try:
                r = requests.get(API + p, params=dict(q, key=key), timeout=40)
            except requests.RequestException as e:
                raise RuntimeError(type(e).__name__) from None          # the text of the fault holds the key
            try:
                return r.status_code, r.json()
            except ValueError:
                return r.status_code, {}
    code, d = get(path, q)
    if code in (401, 403) or "credits" in str((d or {}).get("error") or "").lower():
        raise Refused("Shodan refuses this search (%s). It needs a paid plan with query credits" % code)
    if code == 404:
        return {}
    if code != 200:
        raise RuntimeError("Shodan said HTTP %s" % code)
    return d


def queries(row, countries):
    _r, products = engine()
    return ['%s country:"%s"' % (f, c) for c in countries for f in products.BY_KEY[row["key"]].find]


def count(row, countries, get=None):
    """{country: servers}. Counting is free at Shodan. The biggest single search counts, so nothing is counted twice."""
    out = {}
    for c in countries:
        out[c] = max(int(shodan("/shodan/host/count", get, query=q).get("total") or 0) for q in queries(row, [c]))
    return out


def _names(m):
    cert = (m.get("ssl") or {}).get("cert") or {}
    cn = str((cert.get("subject") or {}).get("CN") or "")
    san = [str(x) for e in cert.get("extensions") or [] if str(e.get("name")) == "subjectAltName" for x in re.findall(r"[\w.*-]+\.[a-z]{2,24}", str(e.get("data")), re.I)]
    h = m.get("http") or {}
    red = [str(x.get("host") or "") for x in h.get("redirects") or [] if isinstance(x, dict)] + re.findall(r"^https?://([^/:]+)", str(h.get("location") or ""))
    return cn, san, red


def owner(m):
    """(domain, name that proves it), or ("", ""). Many companies on one certificate, a device's own name, the provider of
    the line and a shared platform are nobody we could write to."""
    door.engine()
    import psl
    import scope_deny
    cn, san, red = _names(m)
    good = []
    for n in [cn] + san + red:
        n = n.lower().lstrip("*.").strip(".")
        d = psl.registrable(n) if store.clean_domain(n) else ""
        if not d or re.search(r"\.(local|lan|internal|localdomain|home|corp|arpa)$", n + ".") or re.search(r"\d+[-.]\d+[-.]\d+", n):
            continue
        if not scope_deny.is_denied(d):
            good.append((d, n))
    if len({d for d, _ in good}) > 5 or not good:
        return "", ""
    return good[0]


def called(m, dom):
    """The company's name as its certificate writes it, when it fits the domain. Otherwise the domain."""
    o = " ".join(str((((m.get("ssl") or {}).get("cert") or {}).get("subject") or {}).get("O") or "").split())
    a, b = re.sub(r"[^a-z0-9]", "", o.lower()), re.sub(r"[^a-z0-9]", "", dom.split(".")[0])
    return o[:80] if len(b) > 2 and (b in a or (len(a) > 3 and a[:5] in b)) else dom


def hit(m, row, now=None):
    """What one record says about this flaw, or None."""
    radar, _p = engine()
    lev = radar.evidence(m, row)
    day = str(m.get("timestamp") or "")[:10]
    try:
        import calendar
        age = ((now or time.time()) - calendar.timegm(time.strptime(day, "%Y-%m-%d"))) / 86400.0
    except ValueError:
        return None
    if not lev or age > OLD_DAYS or not m.get("ip_str"):
        return None
    return {"ip": str(m["ip_str"]), "port": int(m.get("port") or 0), "level": lev, "seen": day}


def hunt(camp, get=None, now=None):
    """One page of one search. -> new companies. The same company with three servers gets one letter that names them."""
    row, ccs, turn = json.loads(camp["flaw"]), json.loads(camp["countries"] or "[]"), int(camp["hunted"] or 0)
    qs = queries(row, ccs)
    if turn >= len(qs) * PAGES:
        return 0
    q, page = qs[turn // PAGES], turn % PAGES + 1
    try:
        d = shodan("/shodan/host/search", get, query=q, page=page)
    except Refused as e:
        store.run("UPDATE sc_campaigns SET state='paused', note=? WHERE id=?", str(e)[:200], camp["id"])
        store.say(camp["org"], "paused: %s" % e, camp["id"])
        return 0
    ms, by, name_of, nobody = d.get("matches") or [], {}, {}, 0
    for m in ms:
        h = hit(m, row, now)
        if not h:
            continue
        dom, name = owner(m)
        if not dom:
            nobody += 1
            continue
        by.setdefault(dom, []).append(dict(h, name=name))
        if name_of.get(dom, dom) == dom:
            name_of[dom] = called(m, dom)
    n, cc = 0, ccs[turn // PAGES // max(1, len(qs) // len(ccs))]
    for dom, hits in sorted(by.items()):
        have = store.one("SELECT * FROM sc_companies WHERE campaign=? AND domain=?", camp["id"], dom)
        if have:
            f = json.loads(have["facts"] or "{}")
            old = {(x["ip"], x["port"]) for x in f.get("hits") or []}
            f["hits"] = (f.get("hits") or []) + [h for h in hits if (h["ip"], h["port"]) not in old]
            if have["state"] in ("found", "good"):
                store.set_company(have["id"], facts=f)
            continue
        i, _why = store.add_company(camp["org"], camp["id"], name_of[dom], dom, cc, source="Shodan")
        if i:
            store.set_company(i, facts={"hits": hits})
            n += 1
    # A short page is the last page: go on with the next search.
    nxt = turn + 1 if len(ms) >= 100 else (turn // PAGES + 1) * PAGES
    store.run("UPDATE sc_campaigns SET hunted=? WHERE id=?", nxt, camp["id"])
    store.say(camp["org"], "%s: %d records read, %d new companies, %d servers name nobody" % (q, len(ms), n, nobody), camp["id"])
    return n


def check(co, camp, ask=None):
    """Who is behind the domain. The certificate has proven the domain; the search brings name, country and addresses."""
    from . import finder
    door.use(co["org"])
    a = (ask or door.ask)({"kind": "site", "item": co["id"], "uses": 2, "prompt": finder.question(co)})
    if not a.get("ok") and not a.get("seen") and co["tries"] < 2:
        store.set_company(co["id"], why="the search did not answer: %s" % str(a.get("why"))[:160], tries=co["tries"] + (0 if a.get("off") else 1))
        return ""
    f, _dom, cc, _kind, _no = finder.read(co, a)
    f["hits"] = json.loads(co["facts"] or "{}").get("hits") or []
    cc = cc or co["country"]
    name = co["name"]
    mine, no = finder.ours(dict(co, name=name)), ""
    if store.stopped(domain=co["domain"]) is not False:
        no = "on the stop list"
    elif cc in rules.NEVER:
        no = "no business in this country"
    elif mine is not False:
        no = "a customer or partner of ours: please call them today, no letter" if mine else "our own deals could not be read"
    elif not f["hits"]:
        no = "no server is left"
    else:
        from .. import leaks
        no = "marked as under attack: a person calls them, no letter" if leaks.stop_reason(co["domain"]) else ""
    store.set_company(co["id"], state="notforus" if no else "good", why=no, country=cc, facts=f, tries=0)
    store.say(co["org"], "%s: %s" % (name, no or "%d servers, ready for a notice" % len(f["hits"])), co["campaign"])
    return "notforus" if no else "good"


# ---------------------------------------------------------------- who gets it
def slot_of(role):
    r = " ".join(str(role or "").split())
    if rules._TOP.search(r) and not rules._NOT_TOP.search(r):
        return "OWNER"
    if rules._LOW.search(r):
        return ""
    if _CISO.search(r) and (rules._LEAD.search(r) or re.search(r"\b(ciso|cso)\b", r, re.I)):
        return "CISO"
    return "IT" if _IT.search(r) else ""


def boxes(co):
    """The security mailbox: one the company shows on its own pages, then the names RFC 2142 reserves for this."""
    seen = [a for a in json.loads(co["facts"] or "{}").get("emails") or [] if a.endswith("@" + co["domain"])]
    out = [a for a in seen if _SEC_BOX.search(a)] + ["abuse@" + co["domain"], "security@" + co["domain"]]
    out += [a for a in seen if re.match(r"(info|contact|kontakt|geral|office|it|support)@", a)][:1]
    return list(dict.fromkeys(out))[:4]


T = {
 "en": {
  "hello": "Hello %s,", "hello0": "Hello,", "bye": "Kind regards",
  "s": "Security notice for {company}: {name}, {cve}", "s2": "Re: ",
  "who": "we are S4Biz, a cyber security and research company. In public internet scan data (Shodan) we saw a server with your company's name in its certificate. We did not access it.",
  "server": "Server: {hosts}\nProduct: {name}\nFlaw: {cve}",
  "tested": "Shodan tested this flaw on the server, and it answered as open.",
  "version": "The version the server shows is one of the affected versions.",
  "product": "The version is not visible from outside, so please check it. It may already be repaired.",
  "what": "What is going on: attackers use this flaw in real attacks. It has been on the official list of {list} since {since}.", "ransom": " Ransomware groups use it too.",
  "do": "What to do now:\n1. Compare your version with the vendor's page: {link}\n2. Install the update named there. If that is not possible today, take the server off the open internet.\n3. Look for signs of a break-in since {since}. An update does not remove somebody who is already inside.",
  "wrong": "If this is not your server, or it is already done, a short answer is enough.",
  "free": "Our help with these steps is free. If you want to know more after that, we are glad to talk.", "ask": "If you have a question about this notice, just answer.",
  "2": "Did my notice about {cve} reach the right person? If somebody else looks after {name} at {company}, please pass it on.\n\nThe vendor's page: {link}",
  "note": "Hello {first}, I sent a security notice about a server of {company} to {box}. Could you make sure the right person sees it? {me}",
  "foot": "Your company's name stands in the certificate of this server. No more notices: answer no, or click {stop}\n{address} | https://herkos.net/privacy"},
 "de": {
  "hello": "Guten Tag %s,", "hello0": "Guten Tag,", "bye": "Mit freundlichen Grüßen",
  "s": "Sicherheitshinweis für {company}: {name}, {cve}", "s2": "Re: ",
  "who": "wir sind S4Biz, ein Unternehmen für Cybersicherheit und Forschung. In öffentlichen Scandaten des Internets (Shodan) haben wir einen Server gesehen, in dessen Zertifikat der Name Ihres Unternehmens steht. Wir haben nicht darauf zugegriffen.",
  "server": "Server: {hosts}\nProdukt: {name}\nSchwachstelle: {cve}",
  "tested": "Shodan hat diese Schwachstelle auf dem Server geprüft, er antwortete als offen.",
  "version": "Die Version, die der Server zeigt, ist eine der betroffenen Versionen.",
  "product": "Die Version ist von außen nicht sichtbar, bitte prüfen Sie sie. Vielleicht ist alles schon behoben.",
  "what": "Worum es geht: Diese Schwachstelle wird in echten Angriffen ausgenutzt. Sie steht seit {since} auf der amtlichen Liste von {list}.", "ransom": " Auch Erpressergruppen nutzen sie.",
  "do": "Was jetzt zu tun ist:\n1. Vergleichen Sie Ihre Version mit der Seite des Herstellers: {link}\n2. Installieren Sie das dort genannte Update. Geht das heute nicht, nehmen Sie den Server vom offenen Internet.\n3. Suchen Sie Spuren eines Einbruchs seit {since}. Ein Update entfernt niemanden, der schon drin ist.",
  "wrong": "Wenn das nicht Ihr Server ist oder alles erledigt ist, genügt eine kurze Antwort.",
  "free": "Unsere Hilfe bei diesen Schritten ist kostenlos. Wenn Sie danach mehr wissen möchten, sprechen wir gern darüber.", "ask": "Wenn Sie eine Frage zu diesem Hinweis haben, antworten Sie einfach.",
  "2": "Hat mein Hinweis zu {cve} die richtige Person erreicht? Wenn sich bei {company} jemand anderes um {name} kümmert, geben Sie ihn bitte weiter.\n\nDie Seite des Herstellers: {link}",
  "note": "Guten Tag {first}, ich habe an {box} einen Sicherheitshinweis zu einem Server von {company} geschickt. Können Sie dafür sorgen, dass ihn die richtige Person sieht? {me}",
  "foot": "Der Name Ihres Unternehmens steht im Zertifikat dieses Servers. Keine Hinweise mehr: Antworten Sie mit Nein oder klicken Sie {stop}\n{address} | https://herkos.net/privacy"},
 "fr": {
  "hello": "Bonjour %s,", "hello0": "Bonjour,", "bye": "Cordialement",
  "s": "Avis de sécurité pour {company} : {name}, {cve}", "s2": "Re: ",
  "who": "nous sommes S4Biz, une société de cybersécurité et de recherche. Dans des données publiques d'analyse d'Internet (Shodan), nous avons vu un serveur dont le certificat porte le nom de votre entreprise. Nous n'y avons pas accédé.",
  "server": "Serveur : {hosts}\nProduit : {name}\nFaille : {cve}",
  "tested": "Shodan a testé cette faille sur le serveur, qui a répondu comme ouvert.",
  "version": "La version affichée par le serveur fait partie des versions touchées.",
  "product": "La version n'est pas visible de l'extérieur, merci de la vérifier. Elle est peut-être déjà corrigée.",
  "what": "Ce qui se passe : cette faille est utilisée dans de vraies attaques. Elle figure sur la liste officielle de {list} depuis le {since}.", "ransom": " Des groupes de rançongiciels l'utilisent aussi.",
  "do": "Que faire maintenant :\n1. Comparez votre version avec la page de l'éditeur : {link}\n2. Installez la mise à jour indiquée. Si c'est impossible aujourd'hui, retirez le serveur de l'Internet ouvert.\n3. Cherchez des traces d'intrusion depuis le {since}. Une mise à jour ne chasse pas quelqu'un qui est déjà entré.",
  "wrong": "Si ce n'est pas votre serveur ou si c'est déjà fait, une courte réponse suffit.",
  "free": "Notre aide pour ces étapes est gratuite. Si vous voulez en savoir plus ensuite, nous en parlerons volontiers.", "ask": "Une question sur cet avis ? Répondez simplement.",
  "2": "Mon avis sur {cve} est-il arrivé à la bonne personne ? Si quelqu'un d'autre s'occupe de {name} chez {company}, merci de le transmettre.\n\nLa page de l'éditeur : {link}",
  "note": "Bonjour {first}, j'ai envoyé à {box} un avis de sécurité sur un serveur de {company}. Pouvez-vous vérifier que la bonne personne le voit ? {me}",
  "foot": "Le nom de votre entreprise figure dans le certificat de ce serveur. Plus d'avis : répondez non ou cliquez {stop}\n{address} | https://herkos.net/privacy"},
 "pt": {
  "hello": "Bom dia %s,", "hello0": "Bom dia,", "bye": "Com os melhores cumprimentos",
  "s": "Aviso de segurança para {company}: {name}, {cve}", "s2": "Re: ",
  "who": "somos a S4Biz, uma empresa de cibersegurança e investigação. Em dados públicos de análise da Internet (Shodan) vimos um servidor cujo certificado tem o nome da vossa empresa. Não acedemos a ele.",
  "server": "Servidor: {hosts}\nProduto: {name}\nFalha: {cve}",
  "tested": "O Shodan testou esta falha no servidor, que respondeu como aberto.",
  "version": "A versão que o servidor mostra é uma das versões afetadas.",
  "product": "A versão não é visível de fora, por isso verifiquem-na, por favor. Pode já estar corrigida.",
  "what": "O que se passa: esta falha é usada em ataques reais. Está na lista oficial de {list} desde {since}.", "ransom": " Grupos de ransomware também a usam.",
  "do": "O que fazer agora:\n1. Comparem a vossa versão com a página do fabricante: {link}\n2. Instalem a atualização indicada. Se hoje não for possível, retirem o servidor da Internet aberta.\n3. Procurem sinais de intrusão desde {since}. Uma atualização não remove quem já entrou.",
  "wrong": "Se este servidor não for vosso, ou se já estiver resolvido, basta uma resposta curta.",
  "free": "A nossa ajuda nestes passos é gratuita. Se depois quiserem saber mais, falamos com gosto.", "ask": "Se tiverem uma pergunta sobre este aviso, basta responder.",
  "2": "O meu aviso sobre {cve} chegou à pessoa certa? Se for outra pessoa a tratar de {name} na {company}, reencaminhe-o, por favor.\n\nA página do fabricante: {link}",
  "note": "Bom dia {first}, enviei para {box} um aviso de segurança sobre um servidor da {company}. Pode confirmar que a pessoa certa o vê? {me}",
  "foot": "O nome da vossa empresa está no certificado deste servidor. Sem mais avisos: responda não ou clique {stop}\n{address} | https://herkos.net/privacy"},
}


def mail(step, row, hits, company, person, lang, me, stop, address, offer):
    from . import writer
    t = T.get(lang) or T["en"]
    company = " ".join(str(company or "").split())[:60]
    best = min((h["level"] for h in hits), key=("tested", "version", "product").index)
    hosts = ", ".join("%s:%d (%s, %s)" % (h["ip"], h["port"], h["name"], h["seen"]) for h in hits[:3]) + (" +%d" % (len(hits) - 3) if len(hits) > 3 else "")
    kw = dict(company=company, name=row["name"], cve=row["cve"], link=row["link"], since=row["since"], hosts=hosts, list="CISA" + (" / ENISA" if row.get("eu") else ""))
    hello = (t["hello"] % (person["name"] if lang == "de" else writer.first_name(person["name"]))) if person else t["hello0"]
    if step == 0:
        paras = [t["who"], t["server"].format(**kw), t[best], t["what"].format(**kw) + (t["ransom"] if row.get("ransomware") else ""), t["do"].format(**kw),
                 t["wrong"] + " " + (t["free"] if offer else t["ask"])]
    else:
        paras = [t["2"].format(**kw)]
    return {"subject": ((t["s2"] if step else "") + t["s"].format(**kw))[:200],
            "body": "\n\n".join([hello] + paras + [t["bye"] + "\n" + me + ", S4Biz Group", t["foot"].format(stop=stop, address=address)])}


def note(person, company, box, me, lang):
    from . import writer
    t = T.get(lang) or T["en"]
    who = person["name"] if lang == "de" else writer.first_name(person["name"])
    for co in (company, company[:24], ""):
        s = " ".join(t["note"].format(first=who, company=co, box=box, me=writer.first_name(me)).split())
        if len(s) <= writer.NOTE_MAX and co:
            return s
    return ("Hello %s, I sent a security notice to %s. Could you make sure the right person sees it? %s" % (writer.first_name(person["name"])[:20], box, writer.first_name(me)))[:writer.NOTE_MAX]


_NO_WORD = re.compile(r"\b(bitcoin|ransom payment|we will (publish|report)|legal steps|fine of|penalty|price|discount|special offer|buy|you (are|were) hacked|"
                      r"wir werden (ver[oö]ffentlichen|melden)|rabatt|angebot|bu[sß]geld|gehackt|remise|amende|desconto|multa|pre[cç]o)\b", re.I)


def wrong(m, sender, stop, address):
    """The check of a notice. A person may change the text; these points stay. -> [why not]"""
    body = str(m.get("body") or "")
    main = body.split("\n\n")
    text, foot, bad = "\n\n".join(main[:-1]), main[-1], []
    if len(re.findall(r"\S+", text)) > WORDS_MAX:
        bad.append("more than %d words" % WORDS_MAX)
    if not re.search(r"CVE-\d{4}-\d{4,7}", text):
        bad.append("the flaw is not named")
    links = re.findall(r"https?://[^\s,|]+", text)
    if len(links) != 1 or not links[0].startswith("https://"):
        bad.append("exactly one link, the vendor's page")
    if m.get("step") == 0 and not re.search(r"\b\d{1,3}(\.\d{1,3}){3}:\d+", text):
        bad.append("the server is not named")
    if stop not in foot:
        bad.append("the way to say no is missing")
    if not address or address not in foot:
        bad.append("the postal address is missing")
    if not sender or sender not in text:
        bad.append("no person signs it")
    hot = _NO_WORD.search(text)
    if hot:
        bad.append("a notice does not say '%s'" % hot.group(0))
    if re.search(r"[{}]|%s|\bNone\b", text) or "\u2014" in body or re.search(r"<\s*(img|script|a)\b", body, re.I):
        bad.append("a placeholder, a long dash or HTML is in it")
    if not str(m.get("subject") or "").strip() or re.search(r"[\r\n]", str(m.get("subject"))):
        bad.append("no proper subject")
    return bad


def letters(co, camp, me, addr, stop_url, now):
    """The rows for sc_msgs. The security mailbox may be told in every country we work with. A person by name gets a mail
    only where the country is open; everywhere else a colleague asks him on LinkedIn to look into that mailbox."""
    row, f = json.loads(camp["flaw"]), json.loads(co["facts"] or "{}")
    way, lang, hits, out = rules.door_of(co["country"], store.doors()), rules.lang_of(co["country"]), f.get("hits") or [], []
    if way == "never" or not hits:
        return []
    to, openly = boxes(co), way == "open"
    sec = store.nid("p")
    store.run("INSERT OR IGNORE INTO sc_people(id, org, company, slot, name, role, url, how, addrs, proven) VALUES (?,?,?,'SECURITY','Security mailbox',"
              "'security mailbox','','the name in the certificate',?,?)", sec, co["org"], co["id"], json.dumps(to), now)
    sec = store.one("SELECT id FROM sc_people WHERE company=? AND slot='SECURITY'", co["id"])["id"]

    def add(channel, step, template, person, rcpt, due, subject="", body="", token=""):
        out.append((store.nid("m"), co["org"], camp["id"], co["id"], person, channel, step, template, rcpt, camp["sender"], subject, body, "draft", due, token, now))

    def write(pid, person, rcpt):
        token = store.nid("s") + store.nid("")[1:]
        for i in range(2 if openly else 1):
            m = mail(i, row, hits, co["name"], person, lang, me, stop_url + token, addr, openly)
            add("email", i, "notice", pid, rcpt, now if i == 0 else 0, m["subject"], m["body"], token)
    write(sec, None, to[0])
    for p in store.rows("SELECT * FROM sc_people WHERE company=? AND state='proven' AND slot IN ('OWNER','CISO','IT')", co["id"]):
        ad = json.loads(p["addrs"] or "[]")
        if openly and ad:
            write(p["id"], p, ad[p["idx"]])
        if "/in/" in str(p["url"]):
            add("linkedin", 0, "note", p["id"], p["url"], 0, "", note(p, co["name"], to[0], me, lang))
    return out


def told(m, now):
    """The security mailbox has the letter: now the people may be asked to look there."""
    store.run("UPDATE sc_msgs SET due=? WHERE company=? AND channel='linkedin' AND due=0", now + 86400, m["company"])


def still(co, camp, get=None, now=None):
    """Is one of the servers still like that? True / False / None (Shodan did not answer). Asking for one address is free."""
    row, any_none = json.loads(camp["flaw"]), False
    door.engine()
    import shodan_recon
    for ip in sorted({h["ip"] for h in json.loads(co["facts"] or "{}").get("hits") or []})[:5]:
        try:
            d = shodan("/shodan/host/" + ip, get)
        except Exception:
            any_none = True
            continue
        if any(hit(x, row, now) for x in shodan_recon.host_to_matches(d)):
            return True
    return None if any_none else False
