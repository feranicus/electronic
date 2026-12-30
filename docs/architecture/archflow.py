"""archflow.py - the business process on the architecture picture: what happens to one customer, and to one assessment.

Taken from jobhuntwow-app/docs/build_architecture_svg.py (its band "THE BUSINESS PROCESS"), 30 Dec 2026: a reader first
wants to know what happens and who decides; which container does it comes second.

The STAGES are not written here. They are read from pipeline.STAGES_BY_TRACK, which carries the commercial process map word
for word. The steps below say which part of the platform works at which stage; every file they name must exist
(tests/test_architecture_docs.py). One home: the diagram and section 1.2 of the white paper are both made from this file.
"""
import ast
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
B1, E1 = "<!-- PROCESS:BEGIN -->", "<!-- PROCESS:END -->"
APP, ENG = "webapp/backend/app/", "hermes-skills/shodan-assessment/scripts/"

# (title, plain lines, what the AI does, who decides, colour, files that do it)
CUSTOMER = ("THE BUSINESS PROCESS - what happens to one customer",
            "from a company that never heard of us to a paying customer, left to right. The stages under it are the commercial "
            "process map, read from pipeline.py", [
    ("1 FIND PARTNERS", ["Sales campaign: own LinkedIn contacts, web search, public list of networks", "one company = up to 100 "
     "points; owner, head of sales, head of partners", "or warn companies: one flaw of the CVE Radar, who shows it in a country"], "models read the web (Exa) and must quote the sentence",
     "code: no quote on the company's own page, no points", "biz", [APP + "campaign/finder.py", APP + "campaign/people.py", APP + "campaign/notice.py"]),
    ("2 WRITE", ["up to 4 emails from a colleague's own mailbox, LinkedIn text ready to send", "each country has its own rule: "
     "email, or only after a yes"], "no AI writes the letter: fixed words plus one fact from their page",
     "a person approves the first texts and presses Send on LinkedIn", "biz",
     [APP + "campaign/writer.py", APP + "campaign/mailer.py", APP + "campaign/rules.py"]),
    ("3 MEET", ["a meeting is booked: one card in the Pipeline", "the minutes (MOM deck) become tasks on tasks.herkos.net "
     "(Kaneo) every hour", "contacts and mails: crm.herkos.net (warpdrive)"], "no AI", "a person", "biz",
     ["momtasks.py", APP + "mom_tasks.py", "deploy/tasks/agent.py", "deploy/crm/agent.py"]),
    ("4 SIGN THE NDA", ["DOCUMENSO, sign.herkos.net: upload the PDF, both sides sign online", "it wakes up when somebody opens "
     "the link; the signed PDF goes to everybody"], "no AI", "the two people who sign; then a person moves the card", "sign",
     ["deploy/sign/agent.py", "deploy/sign/compose.yml"]),
    ("5 REGISTER THE DEAL", ["a partner registers one opportunity: price protection, discount, support", "emails find their deal "
     "by themselves"], "4 models only flag a possible double", "code: same customer, country and product = double", "biz",
     [APP + "pipeline.py", APP + "dealreg.py", APP + "dealreg_panel.py", APP + "dealmatch.py"]),
    ("6 ASSESS WITH HERKOS", ["name or domain in, decks out: the row below", "on the page or in Telegram; White Label puts the "
     "partner's name on it"], "writes the text", "code: whose server it is and how bad", "engine",
     [ENG + "run_assessment.py", APP + "brand.py", "assess-bot/bot.py"]),
    ("7 PROVE IT", ["Herkos: proof of concept, then a pilot", "Perseus: 30 days, it only watches; report of attacks"],
     "4 models propose a protection rule", "code: 24 h of watching and no harm to real visitors before a rule may block",
     "edge", ["perseus/hub.py", "perseus/vet.py", "perseus/ruleset.py"]),
    ("8 CONTRACT + MONEY", ["letter of intent, contract, data agreement: DOCUMENSO again", "invoice and payment happen outside "
     "Herkos; the card shows the stage"], "no AI", "both parties sign; a person moves the card", "sign",
     ["deploy/sign/agent.py", APP + "pipeline.py"]),
    ("9 RUN + GROW", ["Perseus learns every day, watches every 10 minutes and warns by Telegram and email", "a new assessment "
     "shows what changed; renewal or more"], "models explain an attack", "code blocks; a person renews", "edge",
     ["perseus/incident.py", APP + "alerts.py", ENG + "build_deltas_deck.js"]),
])

ASSESSMENT = ("STEP 6 IN DETAIL - what happens to one assessment",
              "the first result takes 3 to 7 minutes, the deep pass 30 to 60. No scan, no login, no attack", [
    ("1 ASK", ["a name, a domain, a network number, companies they bought", "anything unclear is asked back", "under attack right now? then it does not start"], "no AI",
     "the person who starts it", "app", [ENG + "seedparse.py", ENG + "clarify.py", APP + "leaks.py"]),
    ("2 DISCOVER", ["Shodan, certificates, DNS, network registries: public sources only"], "no AI",
     "code, with a time limit", "engine", [ENG + "shodan_recon.py", ENG + "cert_intel.py", ENG + "asn_sources.py"]),
    ("3 WHOSE IS IT?", ["confirmed, owner to confirm, or not theirs", "nearness asks, a name proves"], "no AI",
     "code; a doubt becomes a question", "engine", [ENG + "attribution.py", ENG + "shodan_recon.py"]),
    ("4 HOW BAD?", ["severity from what was seen, and from the CISA list of exploited flaws", "CVE Radar: which of the world's 30 current flaws show here"], "no AI", "code", "engine",
     [ENG + "kev.py", ENG + "radar.py", ENG + "products.py"]),
    ("5 WRITE", ["risk, meaning and repair for each finding"], "{models}", "code refuses text that does not fit its finding",
     "ext", [ENG + "enrich.py", ENG + "enrich_parallel.py"]),
    ("6 CHECK", ["each claim against the evidence", "no reader answered: the cover says NOT AUDITED"],
     "another model reads; Jev says yes or no", "code: flags are signals", "ext",
     [ENG + "claims.py", ENG + "audit_fp.py", ENG + "jev.py"]),
    ("7 VERSION 1", ["findings, changes, compliance, geopolitics, post-quantum: decks on the page"], "no AI", "code builds",
     "app", [ENG + "build_findings_deck.js", ENG + "build_compliance_deck.js", ENG + "build_quantum_deck.js"]),
    ("8 DEEP PASS", ["starts by itself: the web, then ten times the time for the sources", "steps: {deep}"],
     "DeepSeek + Exa ask the web, Jev reads doubts", "code proves every quote", "engine",
     [APP + "deep/graph.py", APP + "deep/research.py", APP + "deep/runner.py"]),
    ("9 VERSION 2", ["better decks and the open questions; an email with a link to the person who started it"], "no AI",
     "the person decides what the customer gets", "app", [APP + "deep/runner.py", APP + "notify.py"]),
])
BANDS = (CUSTOMER, ASSESSMENT)
_PAPER = re.compile(r"\b(NDA|DPA|LOI|MPA|Agreement|report|Schedules)\b[^:;]*\bsigned\b|countersigned|signed by both", re.I)


def signs(stage):
    """A stage that cannot be entered or left without a signature: there Documenso works."""
    return bool(_PAPER.search(stage[3]) or _PAPER.search(stage[4]))


def stages(root=ROOT):
    """-> [(key, label, [(key, code, label, gate, exit)])], read from pipeline.py without importing it."""
    with open(os.path.join(root, APP, "pipeline.py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    got = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in ("TRACKS", "STAGES_BY_TRACK"):
            got[n.targets[0].id] = ast.literal_eval(n.value)
    return [(k, lab, got["STAGES_BY_TRACK"][k]) for k, lab, _ in got["TRACKS"]]


def fill(text, f):
    return text.replace("{models}", "in turn: " + ", ".join(f["models"])).replace("{deep}", ", ".join(f["deep_steps"]))


def draw(cv, W, y, f, C, wrap):
    """Both rows and the stages, full width. -> the y below them."""
    col = dict(C, sign="#c2185b")
    x0, wide = 20, W - 40
    for title, sub, steps in BANDS:
        gap, n = 26, len(steps)
        bw = (wide - 24 - gap * (n - 1)) / float(n)
        chars = int((bw - 18) / 6.3)
        rows = []
        for t, lines, ai, who, c, files in steps:
            body = [(ln, False) for raw in lines for ln in wrap(fill(raw, f), chars)]
            body += [(ln, True) for ln in wrap("AI: " + fill(ai, f), chars - 3)]
            body += [(ln, True) for ln in wrap("Decides: " + who, chars - 3)]
            rows.append((t, body, c))
        high = 28 + 15 * max(len(b) for _, b, _ in rows) + 8

        def boxes(yy, rows=rows, high=high, bw=bw, first=(steps is CUSTOMER[2])):
            for i, (t, body, c) in enumerate(rows):
                x = x0 + 12 + i * (bw + gap)
                cv.rect(x, yy, bw, high, fill="#fff0f6" if c == "sign" else "#f7f9fc", stroke=col[c],
                        sw=3 if c == "sign" else 1.5)
                cv.text(x + 9, yy + 19, t, 13, True, C["ink"])
                for k, (ln, bold) in enumerate(body):
                    cv.text(x + 9, yy + 37 + 15 * k, ln, 11, bold, C["body"])
                if i:
                    cv.el.append("<path d='M%.1f,%.1f L%.1f,%.1f' stroke='%s' stroke-width='2.5' fill='none' "
                                 "marker-end='url(#ah)'/>" % (x - gap + 2, yy + high / 2, x - 2, yy + high / 2, C["arrow"]))
            yy += high + 14
            return _stages(cv, x0 + 12, yy, wide - 24, C, col, wrap) if first else yy
        y = cv.panel("p_" + title[:6], x0, y, wide, title, sub, C["people"], boxes)
    return y


def _stages(cv, x0, y, wide, C, col, wrap):
    cv.text(x0, y + 12, "WHERE A DEAL STANDS - the stages of the Pipeline board, three roads. Pink = a signature opens or closes "
            "this stage (Documenso). A person moves the card, never a model and never a mail.", 12, True, C["ink"])
    y += 22
    for _, lab, st in stages():
        head, gap = 170, 8
        bw = (wide - head - gap * len(st)) / float(len(st))
        texts = [wrap("%s %s" % (s[1], s[2]), int((bw - 12) / 7.0)) for s in st]
        h = 10 + 14 * max(len(t) for t in texts)
        cv.text(x0, y + h / 2 + 4, lab, 12, True, C["ink"])
        for i, s in enumerate(st):
            x = x0 + head + i * (bw + gap)
            pink = signs(s)
            cv.rect(x, y, bw, h, fill="#ffd6e7" if pink else "#eef4f9", stroke=col["sign"] if pink else "#5b7ea6", sw=1.2, rx=4)
            for k, ln in enumerate(texts[i]):
                cv.text(x + 6, y + 16 + 14 * k, ln, 11, False, C["ink"])
        y += h + 8
    return y + 4


def md(f):
    """The same steps as text, for the white paper."""
    L = [B1, "", "*Made from `docs/architecture/archflow.py` and `pipeline.STAGES_BY_TRACK`. Do not edit by hand.*", ""]
    for title, sub, steps in BANDS:
        L += ["#### " + title[0] + title[1:].lower().replace("herkos", "Herkos"), "", sub[0].upper() + sub[1:] + ".", "",
              "| Step | What happens | AI | Who decides | Files |", "|---|---|---|---|---|"]
        for t, lines, ai, who, _, files in steps:
            L.append("| **%s** | %s | %s | %s | %s |" % (t, ". ".join(fill(x, f) for x in lines), fill(ai, f), who,
                                                         ", ".join("`%s`" % os.path.basename(p) for p in files)))
        L.append("")
    L += ["#### Where a deal stands", "", "The stages of the Pipeline board. **S** = a signature opens or closes the stage, "
          "and there Documenso (sign.herkos.net) works. A person moves the card.", ""]
    for _, lab, st in stages():
        L += ["- **%s:** %s" % (lab, " -> ".join("%s %s%s" % (s[1], s[2], " **S**" if signs(s) else "") for s in st))]
    return "\n".join(L + ["", E1])
