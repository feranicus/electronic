#!/usr/bin/env python3
"""build_newcognito_mom_pricing.py - minutes of the two 9 Dec 2026 New Cognito calls, plus the
Perseus agentic SOC pricing for Africa, on the S4biz template.

    python marketing/build_newcognito_mom_pricing.py [--out PATH]

Reuses the investor deck's layout vocabulary (line, rule, labelled, bigstat, rows2) and the same
template, so the S4biz look has one implementation.

EVERY PRICE IS DERIVED, NEVER TYPED (cybergod partnership/aisoc_pack/_src/FACTS.md s.14, the
European list effective 17 Sep 2026, and _pack_src/FACTS.md for the EUR 50,000 in-country NRC):

    SHIELD 1,200 / CITADEL 2,900 per month, extra protected application 90, one assessment run 100,
    onboarding SHIELD 2,500 / CITADEL 6,500 spread over a 12-month term, Platinum discount 40 %.

    S = 1,200 + 1 x 100 + 2,500/12          = 1,508.33 -> list 1,500
    M = 2,900 + 2 x 100 + 6,500/12          = 3,641.67 -> list 3,650
    L = 2,900 + 15 x 90 + 4 x 100 + 6,500/12 = 5,191.67 -> list 5,200

`TIERS` below holds the inputs; the list price is computed and rounded to the nearest EUR 50, and
the build refuses if a rounded price drifts more than 1 % from its derivation.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_consensus_deck import (BODY, CYAN, Deck, DISPLAY, GREEN, INDIGO, LINE, MONO,  # noqa
                                  MUTED, TEXT, VIOLET, WHITE, _rect, _tb)
from build_investor_deck import X, W, BODY_TOP, line, rule, labelled, bigstat, rows2   # noqa
from deck_chrome import X3, W3, assert_layout, guarded                                  # noqa

FOOT = "S4BIZ GROUP · NEW COGNITO · CONFIDENTIAL · 9 DECEMBER 2026"

# ---- the European list (aisoc_pack FACTS s.14) and the partner ladder -------------------------
SHIELD, CITADEL, EXTRA_APP, RUN = 1200, 2900, 90, 100
ONB_SHIELD, ONB_CITADEL, TERM_MONTHS = 2500, 6500, 12
PLATINUM = 0.40
NRC_IN_COUNTRY = 50000
FLOOR_TENANTS = 10

TIERS = [  # name, staff guide, base, protected apps, extra apps, runs/month, onboarding
    ("S", "up to 100 staff", SHIELD, 10, 0, 1, ONB_SHIELD),
    ("M", "101 to 500 staff", CITADEL, 25, 0, 2, ONB_CITADEL),
    ("L", "501 to 1,000 staff", CITADEL, 40, 15, 4, ONB_CITADEL),
]


def priced():
    out = []
    for name, guide, base, apps, extra, runs, onb in TIERS:
        exact = base + extra * EXTRA_APP + runs * RUN + onb / float(TERM_MONTHS)
        lst = int(round(exact / 50.0) * 50)
        if abs(lst - exact) / exact > 0.01:
            raise SystemExit("[X] tier %s rounds %d from %.2f, more than 1%%" % (name, lst, exact))
        out.append(dict(name=name, guide=guide, apps=apps, runs=runs, exact=exact, list=lst,
                        partner=int(round(lst * (1 - PLATINUM))),
                        base="SHIELD" if base == SHIELD else "CITADEL"))
    return out


def eur(n):
    return "EUR {:,}".format(int(n))


def build(template, out):
    d = guarded(Deck(template), tail=VIOLET)
    t = priced()

    # ============================================================= 01 COVER
    s = d.slide("S4biz Group · New Cognito · 9 December 2026",
                [("NEW COGNITO.", WHITE), ("MINUTES AND", WHITE), ("AGENTIC SOC PRICING.", VIOLET)],
                footer=FOOT, hero=True)
    rule(s, 4.62, w=4.20, col=VIOLET)
    line(s, 4.92, "Two calls on 9 December 2026  ·  Perseus pricing for Angola and the region",
         16, BODY, h=0.50)

    # ============================================================= 02 MOM 1
    s = d.slide("MINUTES 1 · PARTNERSHIP NEXT STEPS · 08:56, 67 MIN", "NEW COGNITO WANTS",
                " BOTH PRODUCTS.",
                "João Pedro Lourenço, New Cognito CTO and head of cyber · Dima Diall · Evgeny "
                "Vainshtein", FOOT)
    labelled(s, X3[0], BODY_TOP, W3, "NDA",
             "Fully signed by both New Cognito signatories after the call. Valid from the CEO's "
             "signature (Sergio Lopez).", CYAN, tsize=13, h=1.50)
    labelled(s, X3[1], BODY_TOP, W3, "Perseus, agentic SOC",
             "Part of their SOC transformation. Selection in H1 2027, selling from H2 2027. IBM "
             "QRadar licence renewal and Cortex are on the same table.", VIOLET, tsize=13, h=1.50)
    labelled(s, X3[2], BODY_TOP, W3, "Herkos, risk assessment",
             "No implementation, usable within 24 hours. Pilot: 5 free runs, logins and one hour "
             "of training for their sales team.", GREEN, tsize=13, h=1.50)
    rule(s, 4.40, col=LINE, th=0.012)
    _tb(s, X, 4.62, W, 0.26, "WHAT THEY REQUIRE", 10, MUTED, MONO, True)
    rows2(s, X, 4.98, W, None, [
        ("IN COUNTRY", "Angolan law: the SOC and its data stay in Angola. Their compute, our "
                       "containers.", WHITE),
        ("PORTUGUESE", "Reports in European Portuguese. Many readers will not open an English "
                       "report.", WHITE),
        ("SIMPLE PRICE", "A flat fee per customer that their sales team can say in one sentence.",
         WHITE)], rh=0.46, size=12, lw=2.30)

    # ============================================================= 03 MOM 1 actions
    s = d.slide("MINUTES 1 · ACTIONS", "WHO DOES", " WHAT NEXT.",
                "Agreed at the end of the call. Dates are the ones said in the room.", FOOT)
    rows2(s, X, BODY_TOP, W, ("Owner", "Action"), [
        ("S4BIZ", "Send the collector's technical requirements for an in-house Perseus POC on "
                  "New Cognito's own environment.", CYAN),
        ("S4BIZ", "Answer the pricing metric question in writing (slides 5 to 7).", CYAN),
        ("S4BIZ", "Deep demo of both products with the analysts who will run the POC.", CYAN),
        ("S4BIZ", "Herkos pilot: logins for 5 segment account managers, one-hour training, one "
                  "report each.", CYAN),
        ("S4BIZ", "Angolan compliance mapping, started now the NDA is signed.", CYAN),
        ("DONE", "NDA second signature completed by New Cognito after the call.", GREEN),
        ("NEW COGNITO", "Define the POC success factors with the head of cyber.", VIOLET)],
          rh=0.56, size=12.5, lw=2.60)

    # ============================================================= 04 MOM 2
    s = d.slide("MINUTES 2 · INTERNAL SYNC · 11:41, 29 MIN", "AROUND EUR 4,000",
                " DID NOT SHOCK THEM.",
                "Assad Kondakji · Dima Diall · Evgeny Vainshtein", FOOT)
    rows2(s, X, BODY_TOP, W, ("Topic", "What was said"), [
        ("PRICE ANCHOR", "About 4 million kwanza, roughly EUR 4,000 a month per customer, raised "
                         "with New Cognito: not a shock. Their market cannot afford Palo Alto.",
         CYAN),
        ("CURRENCY", "Priced and paid in EUR. New Cognito carries the FX, also for Zambia and Ivory "
                     "Coast.", CYAN),
        ("SHAPE", "Three all-inclusive tiers by company size, sized in Angolan terms. Up to "
                  "1,000 seats covers most of the market.", VIOLET),
        ("SETUP", "Instead of a setup fee: a committed minimum of customers they pay for from "
                  "day one. It motivates them to sell.", VIOLET),
        ("CROSS-SELL", "With an Angolan cyber insurer: the Herkos report feeds the premium, "
                       "Perseus lowers it.", GREEN),
        ("PIPELINE", "KPMG Portugal banking partner (Dima, next week). Axians. A healthcare "
                     "provider in Israel.", GREEN)], rh=0.60, size=12, lw=2.40)
    line(s, 6.25, "Also asked for: reference pilot customers under NDA, and one internal price "
                  "list covering every product.", 12, MUTED, h=0.45)

    # ============================================================= 05 HOW WE COUNT
    s = d.slide("PERSEUS PRICING 1 OF 3 · THE UNIT", "WE COUNT PROTECTED", " APPLICATIONS.",
                "Not nodes, not endpoints, not events. The customer is told a size; the contract "
                "counts what Perseus actually protects.", FOOT)
    for i, (head, text, col) in enumerate([
            ("Billed: applications",
             "Internet-facing websites, portals and APIs Perseus sits in front of. Perseus "
             "installs nothing on an endpoint, so pricing per endpoint charges for work it does "
             "not do.", CYAN),
            ("Said to the customer: size",
             "S, M or L by staff count, as New Cognito asked. Staff is the label on the tier, "
             "never the meter.", VIOLET),
            ("Included: investigations",
             "Each tier includes 360 autonomous investigations a month, the loop at its ceiling "
             "of 12 a day. Above that, EUR 8 each.", GREEN)]):
        labelled(s, X3[i], BODY_TOP, W3, head, text, col, tsize=13, h=2.10)
    rule(s, 4.85, col=LINE, th=0.012)
    line(s, 5.10, "Why not events: a variable meter is what the customer asked us to remove. Why "
                  "not nodes: the compute is New Cognito's, in Angola, and sized by them.",
         13, WHITE, h=0.80, space=1.32)

    # ============================================================= 06 THE TIERS
    s = d.slide("PERSEUS PRICING 2 OF 3 · THE TIERS", "THREE SIZES,", " ALL INCLUSIVE.",
                "EUR per month per end customer, excluding VAT and withholding. 12-month term.",
                FOOT)
    for i, r in enumerate(t):
        x = X3[i]
        bigstat(s, x, BODY_TOP, W3, eur(r["list"]), "TIER %s · %s · list" % (r["name"],
                r["guide"]), (CYAN, VIOLET, GREEN)[i], vsize=34)
        _tb(s, x, BODY_TOP + 1.30, W3, 0.34, "New Cognito buys at %s" % eur(r["partner"]),
            13, WHITE, TEXT, True)
        _tb(s, x, BODY_TOP + 1.78, W3, 1.60,
            "%d protected applications\nAutonomous enforcement\n360 investigations\n%d Herkos "
            "assessment run%s a month\nTelegram, WhatsApp, email digests\nOnboarding included"
            % (r["apps"], r["runs"], "" if r["runs"] == 1 else "s"), 12, BODY, TEXT, space=1.30)
    rule(s, 5.95, col=LINE, th=0.012)
    line(s, 6.12, "Each price is the European list it rests on, plus its runs and its onboarding "
                  "spread over 12 months. New Cognito's price is the Platinum 40 % from the "
                  "partner contract. Above 1,000 staff: quoted.", 11, MUTED, h=0.70, space=1.30)

    # ============================================================= 07 TERMS
    s = d.slide("PERSEUS PRICING 3 OF 3 · DEPLOYMENT AND TERMS", "IN ANGOLA,", " PAID IN EUR.",
                "How the in-country deployment is paid for, and the rules around it.", FOOT)
    labelled(s, X, BODY_TOP, 5.70, "Option A · one-off setup",
             "%s to stand Perseus up in New Cognito's Angolan data centre, then customers billed "
             "as they are sold." % eur(NRC_IN_COUNTRY), CYAN, tsize=13, h=1.20)
    floor = FLOOR_TENANTS * t[0]["partner"]
    labelled(s, 6.95, BODY_TOP, 5.83, "Option B · committed minimum, no setup fee",
             "%d customers paid from the first month, any tier mix, so a floor of %s a month. "
             "The faster they sell, the sooner the floor is covered." % (FLOOR_TENANTS, eur(floor)),
             VIOLET, tsize=13, h=1.20)
    rule(s, 4.05, col=LINE, th=0.012)
    rows2(s, X, 4.25, W, None, [
        ("CURRENCY", "Invoiced in EUR. New Cognito, as partner of record, bills in kwanza and "
                     "carries the FX.", WHITE),
        ("OVERAGE", "Extra application EUR 90 list (54 to New Cognito). Extra investigation "
                    "EUR 8 list.", WHITE),
        ("PILOTS", "Perseus 30 days detection only, free. Herkos 5 runs, free.", WHITE),
        ("ANGOLA RULE", "Payments abroad above USD 25,000 a year per supplier need BNA licensing: "
                        "fixed term, no auto-renewal.", WHITE)], rh=0.50, size=12, lw=2.30)

    assert_layout(d)
    return d.save(out), t


DEFAULT_OUT = os.path.join(os.path.expanduser("~"), "Downloads", "cybergod partnership",
                           "S4biz_NewCognito_MOM_and_Perseus_Africa_Pricing_EN.pptx")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--template", default=os.path.join(
        here, "S4biz_Sovereign_Cyber_Cloud_Capability_Brief.pptx"))
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args()
    p, t = build(a.template, a.out)
    for r in t:
        print("tier %s  exact %.2f  list %d  partner %d" % (r["name"], r["exact"], r["list"],
                                                           r["partner"]))
    print("built: %s" % p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
