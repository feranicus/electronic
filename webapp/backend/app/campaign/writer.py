"""writer.py - every text the campaign may send, and the check of a text. No model writes here.

The words are fixed and were read by people. What changes from mail to mail is the name, the
company, and ONE fact: a service, word for word from the company's own page (finder.read). No
fitting fact, no sentence about it.

The message: "We help IT companies sell more cybersecurity." Then what the tool does. Never: we
found holes at your company.
"""
import re
import time


SITE = "https://herkos.net"
WORDS_MAX, NOTE_MAX = 110, 200
LANGS = ("en", "de", "fr", "pt")

T = {
 "en": {
  "hello": "Hello %s,", "hello0": "Hello,", "year": "happy New Year! ", "bye": "Kind regards",
  "s1": "Partners for {year}", "s_general": "Who looks after partners at {company}?",
  "lead": {"OWNER": "We help IT companies sell cybersecurity without hiring a security team.",
           "SALES": "We help your team win the first security meeting with a customer.",
           "PARTNER": "We help IT companies sell more cybersecurity to the customers they already have."},
  "tool": "Our AI tool looks at an organisation from an attacker's point of view and turns that into evidence that a business leader can act on in minutes, all without accessing their systems.",
  "you": "Your sales people bring it to a customer. You sell the repair, and the customer stays yours.",
  "fact": "I read that {company} offers {service}, so this could open the next conversation with these customers.",
  "ask": "May I show it to you live, on a company of your choice? 15 minutes are enough.",
  "ask_general": "Who looks after partners at {company}? I would like to show it live, on a company of your choice.",
  "2": "One page says more than my mail: this is a sample report for an invented company.\n{link}\n\nYour sales person could have this for a real customer before the next meeting. Which customer would you try first?",
  "3": "Maybe I wrote to the wrong person. Who at {company} decides what your team offers in security?\n\nIf this is no topic for you, a short no is fine and I will close it.",
  "q": "May I send you information about a tool that helps IT partners sell cybersecurity? Please answer yes or no. Without a yes I will not write again.",
  "s_q": "One question",
  "yes": "You asked us for information, thank you. {tool}\n\n{you}\n\nShall I show it to you live, on a company of your choice? 15 minutes are enough.",
  "foot": "I found {what} here: {source}. If you prefer not to hear from me, just answer no, or click: {stop}\n{address} | " + SITE + "/privacy",
  "your_name": "your name", "your_company": "your company",
  "note": "Hello {first}, we help IT partners sell cybersecurity: a customer report in minutes, the repair is your business. May I show you? {me}",
  "note_plain": "Hello {first}, we both work with IT partners in security. I would be glad to connect. {me}",
  "friend": "Hi {first},\n\n{year}I hope you are well.\n\nI am looking for a few good partners. We help IT companies sell more cybersecurity: our AI tool looks at an organisation from an attacker's point of view and turns that into evidence that a business leader can act on in minutes, all without accessing their systems. You take it to your customer, and you sell the repair.\n\nWould this fit {company}? And if a colleague decides about partners, could you introduce me?\n\nI can show it to you in 15 minutes, on any company you like.\n\nBest regards\n{me}",
 },
 "de": {
  "hello": "Guten Tag %s,", "hello0": "Guten Tag,", "year": "ein gutes neues Jahr! ", "bye": "Mit freundlichen Grüßen",
  "s1": "Partner für {year}", "s_general": "Wer betreut Partner bei {company}?",
  "lead": {"OWNER": "Wir helfen IT-Unternehmen, Cybersicherheit zu verkaufen, ohne ein eigenes Security-Team einzustellen.",
           "SALES": "Wir helfen Ihrem Vertrieb, das erste Gespräch über Sicherheit beim Kunden zu bekommen.",
           "PARTNER": "Wir helfen IT-Unternehmen, ihren Kunden mehr Cybersicherheit zu verkaufen."},
  "tool": "Unser KI-Werkzeug betrachtet ein Unternehmen mit den Augen eines Angreifers und macht daraus Belege, mit denen eine Geschäftsleitung in wenigen Minuten entscheiden kann. Auf die Systeme greifen wir dabei nicht zu.",
  "you": "Ihr Vertrieb nimmt den Bericht mit zum Kunden. Die Behebung ist Ihr Geschäft, und der Kunde bleibt Ihr Kunde.",
  "fact": "Auf Ihrer Seite habe ich gelesen: {service}. Der Bericht kann bei diesen Kunden das nächste Gespräch öffnen.",
  "ask": "Darf ich Ihnen das live zeigen, an einem Unternehmen Ihrer Wahl? 15 Minuten genügen.",
  "ask_general": "Wer betreut bei {company} die Partner? Ich zeige es gern live, an einem Unternehmen Ihrer Wahl.",
  "2": "Eine Seite sagt mehr als meine Mail: Das ist ein Beispielbericht für ein erfundenes Unternehmen.\n{link}\n\nSo etwas könnte Ihr Vertrieb vor dem nächsten Termin für einen echten Kunden haben. Bei welchem Kunden würden Sie anfangen?",
  "3": "Vielleicht habe ich der falschen Person geschrieben. Wer entscheidet bei {company}, was Ihr Team im Bereich Sicherheit anbietet?\n\nWenn das für Sie kein Thema ist, genügt ein kurzes Nein, und ich schließe es ab.",
  "q": "Darf ich Ihnen Informationen über ein Werkzeug schicken, mit dem IT-Partner Cybersicherheit verkaufen? Bitte antworten Sie mit Ja oder Nein. Ohne ein Ja schreibe ich nicht wieder.",
  "s_q": "Eine Frage",
  "yes": "Sie haben uns um Informationen gebeten, vielen Dank. {tool}\n\n{you}\n\nDarf ich Ihnen das live zeigen, an einem Unternehmen Ihrer Wahl? 15 Minuten genügen.",
  "foot": "{what} habe ich hier gefunden: {source}. Wenn Sie nichts mehr von mir hören möchten, antworten Sie einfach mit Nein oder klicken Sie hier: {stop}\n{address} | " + SITE + "/privacy",
  "your_name": "Ihren Namen", "your_company": "Ihr Unternehmen",
  "note": "Guten Tag {first}, wir helfen IT-Partnern, Cybersicherheit zu verkaufen: ein Kundenbericht in Minuten, die Behebung ist Ihr Geschäft. Darf ich es zeigen? {me}",
  "note_plain": "Guten Tag {first}, wir arbeiten beide mit IT-Partnern im Bereich Sicherheit. Ich würde mich gern vernetzen. {me}",
  "friend": "Hallo {first},\n\n{year}Ich hoffe, es geht dir gut.\n\nIch suche ein paar gute Partner. Wir helfen IT-Unternehmen, mehr Cybersicherheit zu verkaufen: Unser KI-Werkzeug betrachtet ein Unternehmen mit den Augen eines Angreifers und macht daraus Belege, mit denen eine Geschäftsleitung in wenigen Minuten entscheiden kann. Auf die Systeme greifen wir dabei nicht zu. Du nimmst den Bericht mit zum Kunden und verkaufst die Behebung.\n\nWürde das zu {company} passen? Und wenn ein Kollege über Partner entscheidet: Kannst du mich vorstellen?\n\nIch zeige es dir gern in 15 Minuten, an einem Unternehmen deiner Wahl.\n\nViele Grüße\n{me}",
 },
 "fr": {
  "hello": "Bonjour %s,", "hello0": "Bonjour,", "year": "bonne année ! ", "bye": "Cordialement",
  "s1": "Partenaires pour {year}", "s_general": "Qui s'occupe des partenaires chez {company} ?",
  "lead": {"OWNER": "Nous aidons les entreprises informatiques à vendre de la cybersécurité sans recruter une équipe de sécurité.",
           "SALES": "Nous aidons votre équipe à obtenir le premier rendez-vous sur la sécurité chez un client.",
           "PARTNER": "Nous aidons les entreprises informatiques à vendre plus de cybersécurité à leurs clients."},
  "tool": "Notre outil d'IA regarde une organisation avec les yeux d'un attaquant et en tire des preuves sur lesquelles un dirigeant peut décider en quelques minutes, sans accéder à ses systèmes.",
  "you": "Vos commerciaux présentent le rapport au client. Vous vendez la réparation, et le client reste le vôtre.",
  "fact": "J'ai lu sur votre site : {service}. Le rapport peut ouvrir la prochaine discussion avec ces clients.",
  "ask": "Puis-je vous le montrer en direct, sur une entreprise de votre choix ? 15 minutes suffisent.",
  "ask_general": "Qui s'occupe des partenaires chez {company} ? Je peux le montrer en direct, sur une entreprise de votre choix.",
  "2": "Une page en dit plus que mon message : voici un exemple de rapport pour une entreprise inventée.\n{link}\n\nVotre commercial pourrait avoir cela pour un vrai client avant le prochain rendez-vous. Par quel client commenceriez-vous ?",
  "3": "J'ai peut-être écrit à la mauvaise personne. Qui décide chez {company} de votre offre de sécurité ?\n\nSi le sujet ne vous concerne pas, un simple non suffit et je n'insiste pas.",
  "q": "Puis-je vous envoyer des informations sur un outil qui aide les partenaires informatiques à vendre de la cybersécurité ? Répondez par oui ou non. Sans un oui, je ne vous écrirai plus.",
  "s_q": "Une question",
  "yes": "Vous nous avez demandé des informations, merci. {tool}\n\n{you}\n\nPuis-je vous le montrer en direct, sur une entreprise de votre choix ? 15 minutes suffisent.",
  "foot": "J'ai trouvé {what} ici : {source}. Si vous ne voulez plus de message de ma part, répondez non ou cliquez ici : {stop}\n{address} | " + SITE + "/privacy",
  "your_name": "votre nom", "your_company": "votre entreprise",
  "note": "Bonjour {first}, nous aidons les partenaires IT à vendre de la cybersécurité : un rapport client en minutes, la réparation est pour vous. Je vous montre ? {me}",
  "note_plain": "Bonjour {first}, nous travaillons tous les deux avec des partenaires IT en sécurité. Je serais heureux d'échanger avec vous. {me}",
  "friend": "Bonjour {first},\n\n{year}J'espère que tout va bien.\n\nJe cherche quelques bons partenaires. Nous aidons les entreprises informatiques à vendre plus de cybersécurité : notre outil d'IA regarde une organisation avec les yeux d'un attaquant et en tire des preuves sur lesquelles un dirigeant peut décider en quelques minutes, sans accéder à ses systèmes. Vous le présentez au client et vous vendez la réparation.\n\nEst-ce que cela irait à {company} ? Et si un collègue décide des partenaires, pouvez-vous me présenter ?\n\nJe peux le montrer en 15 minutes, sur l'entreprise de votre choix.\n\nBien à vous\n{me}",
 },
 "pt": {
  "hello": "Bom dia %s,", "hello0": "Bom dia,", "year": "feliz Ano Novo! ", "bye": "Com os melhores cumprimentos",
  "s1": "Parceiros para {year}", "s_general": "Quem trata dos parceiros na {company}?",
  "lead": {"OWNER": "Ajudamos empresas de TI a vender cibersegurança sem contratar uma equipa de segurança.",
           "SALES": "Ajudamos a sua equipa a conseguir a primeira reunião sobre segurança com um cliente.",
           "PARTNER": "Ajudamos empresas de TI a vender mais cibersegurança aos clientes que já têm."},
  "tool": "A nossa ferramenta de IA olha para uma organização com os olhos de um atacante e transforma isso em provas com que a direção pode decidir em minutos, sem aceder aos seus sistemas.",
  "you": "Os seus comerciais levam o relatório ao cliente. A reparação é negócio vosso, e o cliente continua a ser vosso.",
  "fact": "Li no vosso site: {service}. O relatório pode abrir a próxima conversa com estes clientes.",
  "ask": "Posso mostrar-lhe ao vivo, com uma empresa à sua escolha? 15 minutos chegam.",
  "ask_general": "Quem trata dos parceiros na {company}? Posso mostrar ao vivo, com uma empresa à vossa escolha.",
  "2": "Uma página diz mais do que a minha mensagem: este é um relatório de exemplo de uma empresa inventada.\n{link}\n\nO seu comercial poderia ter isto para um cliente real antes da próxima reunião. Com que cliente começaria?",
  "3": "Talvez tenha escrito à pessoa errada. Quem decide na {company} o que a vossa equipa oferece em segurança?\n\nSe o tema não lhe interessa, basta um não e eu encerro o assunto.",
  "q": "Posso enviar-lhe informação sobre uma ferramenta que ajuda parceiros de TI a vender cibersegurança? Responda sim ou não, por favor. Sem um sim não volto a escrever.",
  "s_q": "Uma pergunta",
  "yes": "Pediu-nos informação, muito obrigado. {tool}\n\n{you}\n\nPosso mostrar-lhe ao vivo, com uma empresa à sua escolha? 15 minutos chegam.",
  "foot": "Encontrei {what} aqui: {source}. Se não quiser receber mais mensagens minhas, responda não ou clique aqui: {stop}\n{address} | " + SITE + "/privacy",
  "your_name": "o seu nome", "your_company": "a sua empresa",
  "note": "Bom dia {first}, ajudamos parceiros de TI a vender cibersegurança: um relatório em minutos, a reparação é negócio seu. Posso mostrar? {me}",
  "note_plain": "Bom dia {first}, trabalhamos ambos com parceiros de TI em segurança. Gostava de o ter na minha rede. {me}",
  "friend": "Olá {first},\n\n{year}Espero que esteja tudo bem.\n\nProcuro alguns bons parceiros. Ajudamos empresas de TI a vender mais cibersegurança: a nossa ferramenta de IA olha para uma organização com os olhos de um atacante e transforma isso em provas com que a direção pode decidir em minutos, sem aceder aos seus sistemas. Leva o relatório ao cliente e vende a reparação.\n\nIsto servia à {company}? E se for um colega a decidir sobre parceiros, pode apresentar-me?\n\nPosso mostrar em 15 minutos, com a empresa que quiser.\n\nUm abraço\n{me}",
 },
}
DEMO = SITE + "/demo"


def new_year(now=None):
    t = time.gmtime(now or time.time())
    return (t.tm_mon == 1 and t.tm_mday <= 24) or (t.tm_mon == 12 and t.tm_mday >= 29)


def the_year(now=None):
    t = time.gmtime(now or time.time())
    return str(t.tm_year + (1 if t.tm_mon == 12 else 0))


def _up(s):
    return s[:1].upper() + s[1:]


def first_name(name):
    return (str(name or "").split() or [""])[0]


def mail(template, step, company, person, facts, lang, me, source, stop, address, now=None):
    """-> {subject, body}. `person` None = the general address. template: person | general | ask | yes"""
    t = T.get(lang) or T["en"]
    company = " ".join(str(company or "").split())[:60]
    hello = t["hello"] % person["name"] if person and lang == "de" else \
        t["hello"] % first_name(person["name"]) if person else t["hello0"]
    wish = t["year"] if new_year(now) and step == 0 and template in ("person", "general") else ""
    slot = person["slot"] if person and person.get("slot") in t["lead"] else "PARTNER"
    year = the_year(now)
    if template == "ask":
        subject, paras = t["s_q"], [t["q"]]
    elif template == "yes":
        subject, paras = t["s1"], [t["yes"].format(tool=t["tool"], you=t["you"])]
    elif step == 0:
        lead = t["lead"][slot]
        fact = " " + t["fact"].format(company=company, service=facts["service"]) if (facts or {}).get("service") else ""
        paras = [wish + (lead if not wish else _up(lead)), t["tool"], t["you"] + fact,
                 (t["ask"] if person else t["ask_general"]).format(company=company)]
        subject = t["s1"] if person else t["s_general"]
    else:
        subject = "Re: " + (t["s1"] if person else t["s_general"])
        paras = [t[str(step + 1)].format(company=company, link=DEMO)]
    if not person and step == 0 and template == "general":
        paras = [paras[0], paras[1], paras[3]]
    subject = subject.format(year=year, company=company)
    body = "\n\n".join([hello] + paras + [t["bye"] + "\n" + me + ", S4Biz Group"])
    foot = t["foot"].format(what=t["your_name"] if person else t["your_company"], source=source, stop=stop, address=address)
    return {"subject": subject, "body": body + "\n\n" + _up(foot)}


def note(person, me, plain, lang):
    """The invitation on LinkedIn. `plain` = a country where a stranger gets no offer."""
    t = T.get(lang) or T["en"]
    who = person["name"] if lang == "de" else first_name(person["name"])
    for m in (me, first_name(me)):
        s = t["note_plain" if plain else "note"].format(first=who, me=m)
        if len(s) <= NOTE_MAX:
            return s
    s = T["en"]["note_plain"].format(first=first_name(person["name"])[:30], me=first_name(me))
    return s[:NOTE_MAX]


def friend(person, company, me, lang, now=None):
    t = T.get(lang) or T["en"]
    s = t["friend"].format(first=first_name(person["name"]), company=company, me=first_name(me), year=_up(t["year"]) if new_year(now) else "")
    return s


def answer(kind, name, lang, me):
    """A draft for an answer that a PERSON sends. Only for the simple cases."""
    en = {
        "yes": "Hello %s,\n\nthank you, I am glad. Would Thursday at 10:00 or Friday at 14:00 work for you? Please tell me one company "
               "you would like to see, and I will show you the report live.\n\nKind regards\n%s",
        "wrong": "Hello %s,\n\nthank you for telling me. Who is the right person, and may I say that you sent me?\n\nKind regards\n%s",
        "notnow": "Hello %s,\n\nthank you for your answer. I will write again when you said. If it fits earlier, one short line is enough."
                  "\n\nKind regards\n%s",
    }
    return en[kind] % (first_name(name) or "", me) if kind in en else ""


# ---------------------------------------------------------------- the check of a text
_THREAT = re.compile(r"\b(we (found|detected|discovered)|your (weakness|vulnerabilit|hole|breach|risk score)|you are (exposed|at risk|"
                     r"vulnerable)|wir haben .{0,20}(gefunden|entdeckt)|ihre (schwachstelle|sicherheitsl)|nous avons (trouv|d[ée]tect)|"
                     r"vos (vuln|faille)|encontr[aá]mos|as suas vulnerab)\w*", re.I)
_LINK = re.compile(r"https?://[^\s,|]+")


def check(m, sender, stop, address):
    """-> [] when the text may go, else the reasons. Asked again directly before sending, so a text a
    person changed by hand is held to the same rules."""
    if m.get("template") == "notice":
        from . import notice
        return notice.wrong(m, sender, stop, address)
    body, bad = str(m.get("body") or ""), []
    main = body.split("\n\n")
    text = "\n\n".join(main[:-1]) if len(main) > 1 else body
    foot = main[-1] if len(main) > 1 else ""
    n = len(re.findall(r"\S+", text))
    if n > WORDS_MAX + 10:
        bad.append("%d words, at most %d" % (n, WORDS_MAX))
    if len(_LINK.findall(text)) > 1:
        bad.append("more than one link")
    if stop not in foot:
        bad.append("the way to say no is missing")
    if address not in foot or not address:
        bad.append("the postal address is missing")
    if not sender or sender not in text:
        bad.append("no person signs it")
    if _THREAT.search(text):
        bad.append("it speaks of weaknesses of the receiver")
    if re.search(r"[{}]|%s|\bNone\b|\[[a-z ]+\]", text):
        bad.append("a placeholder is still in it")
    if re.search(r"<\s*(img|script|a)\b", body, re.I):
        bad.append("no HTML, no pictures")
    if not str(m.get("subject") or "").strip() or re.search(r"[\r\n]", str(m.get("subject"))):
        bad.append("no proper subject")
    if "\u2014" in body or "\u2014" in str(m.get("subject")):
        bad.append("a long dash")
    return bad
