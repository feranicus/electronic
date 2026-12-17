#!/usr/bin/env python3
"""build_newcognito_mom_2.py - minutes of the 14 Dec 2026 call (Assad Kondakji, Evgeny
Vainshtein): the New Cognito next steps, the three Perseus POC deployment models and the Herkos
partner pricing, on the S4biz template.

    python marketing/build_newcognito_mom_2.py [--out PATH]

Same layout vocabulary as build_newcognito_mom_pricing.py (9 Dec minutes). Only what was said on
the call is on the slides; the non-business parts of the conversation are left out on purpose.
Figures are the ones spoken: Herkos EUR 100 to 60 per run by package, EUR 200 recommended resale,
50 % partner discount, packages from 50 to 1,000 runs; a GPU mini PC at about EUR 4,000 to 5,000.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from build_consensus_deck import (BODY, CYAN, Deck, GREEN, LINE, MONO, MUTED, TEXT, VIOLET,  # noqa
                                  WHITE, _tb)
from build_investor_deck import X, W, BODY_TOP, line, rule, labelled, bigstat, rows2   # noqa
from deck_chrome import X3, W3, assert_layout, guarded                                  # noqa

FOOT = "S4BIZ GROUP · NEW COGNITO · CONFIDENTIAL · 14 DECEMBER 2026"


def build(template, out):
    d = guarded(Deck(template), tail=VIOLET)

    # ============================================================= 01 COVER
    s = d.slide("S4biz Group · New Cognito · 14 December 2026",
                [("NEW COGNITO.", WHITE), ("NEXT STEPS,", WHITE), ("POC AND PRICING.", VIOLET)],
                footer=FOOT, hero=True)
    rule(s, 4.62, w=4.20, col=VIOLET)
    line(s, 4.92, "Assad Kondakji · Evgeny Vainshtein  ·  14 December 2026, 49 minutes",
         16, BODY, h=0.50)

    # ============================================================= 02 DECISIONS
    s = d.slide("MINUTES · WHAT WAS DECIDED", "PRICING GOES OUT", " TODAY.",
                "Review of the 9 December actions, and what changes.", FOOT)
    rows2(s, X, BODY_TOP, W, ("Topic", "Decision"), [
        ("PRICING", "Perseus and Herkos partner pricing agreed. Assad sends both as one PDF to "
                    "New Cognito today, with a short next-steps email and these minutes.", CYAN),
        ("HERKOS", "No further demo. Assad gives New Cognito's account managers a sales "
                   "training, then one run on each of their 5 segments. Live in January.", CYAN),
        ("PERSEUS", "The deep demo and the POC are for Perseus only. Success factors are "
                    "defined for Perseus only.", VIOLET),
        ("POC MODEL", "Three deployment models offered (next slide). The pilot starts on the "
                      "API model, on our environment, until a contract is signed.", VIOLET),
        ("HARDWARE", "We specify hardware; we never supply or ship it.", GREEN),
        ("BRAND", "Herkos and Perseus only from now on. The cybergod name is retired.", GREEN)],
          rh=0.60, size=12, lw=2.40)

    # ============================================================= 03 POC MODELS
    s = d.slide("PERSEUS POC · THREE DEPLOYMENT MODELS", "START ON THE API,",
                " MOVE IN-COUNTRY.",
                "New Cognito can start on one model and move to another. The trade-off is "
                "security against investment.", FOOT)
    models = [
        ("Model 1 · API", CYAN,
         "Collector on any local server or laptop. The AI runs in our cloud over an API.",
         "Ready in 1 to 2 days. Our environment, code protected. Recommended for the pilot."),
        ("Model 2 · local device", VIOLET,
         "A GPU mini PC on New Cognito's site, about EUR 4,000 to 5,000, serving one or "
         "several customers.",
         "Best fit for their security requirement: the work stays in Angola."),
        ("Model 3 · own data centre", GREEN,
         "GPU servers in New Cognito's Angolan data centre, built to our specification.",
         "Most secure, most complex and most costly for them."),
    ]
    for i, (head, col, what, verdict) in enumerate(models):
        labelled(s, X3[i], BODY_TOP, W3, head, what, col, tsize=13, h=1.40)
        _tb(s, X3[i], BODY_TOP + 1.85, W3, 1.00, verdict, 12.5, WHITE, TEXT, True, space=1.30)
    rule(s, 5.25, col=LINE, th=0.012)
    line(s, 5.45, "Not an option today: a rented GPU server inside Angola, because no provider "
                  "offers one. The nearest is South Africa. Open question for New Cognito: do "
                  "they already run GPU servers in their data centre?", 12, MUTED, h=0.90,
         space=1.32)

    # ============================================================= 04 HERKOS PRICING
    s = d.slide("HERKOS · PARTNER PRICING, AGREED", "THEY BUY RUNS", " IN PACKAGES.",
                "Assad's pricing document, reviewed and agreed on the call.", FOOT)
    for i, (val, cap, col) in enumerate([
            ("EUR 100 to 60", "per run, falling with\nthe package size", CYAN),
            ("EUR 200", "recommended resale\nper run", VIOLET),
            ("50 to 1,000", "runs per package,\nstarting at 50", GREEN)]):
        bigstat(s, X3[i], BODY_TOP, W3, val, cap, col, vsize=28)
    rule(s, 3.85, col=LINE, th=0.012)
    rows2(s, X, 4.05, W, None, [
        ("MARGIN", "A 50 % partner discount on the EUR 200 resale: New Cognito doubles its cost.",
         WHITE),
        ("DELIVERY", "From the findings stage on, New Cognito sells and delivers on its own.",
         WHITE),
        ("SUPPORT", "Optional, on request, at the partner price list. Remote in English; on site "
                    "one day plus travel and accommodation at agreed rates.", WHITE),
        ("IF IT PINCHES", "If the market only bears EUR 100 a run, we look at it together.",
         WHITE)], rh=0.50, size=12, lw=2.30)

    # ============================================================= 05 ACTIONS
    s = d.slide("MINUTES · ACTIONS", "WHO DOES", " WHAT NEXT.",
                "Agreed at the end of the call.", FOOT)
    rows2(s, X, BODY_TOP, W, ("Owner", "Action"), [
        ("EVGENY", "Send these minutes and the transcript to Assad. Today.", CYAN),
        ("ASSAD", "One PDF with Perseus and Herkos pricing, the minutes and a next-steps email "
                  "to New Cognito, with apologies for the delay. Today.", VIOLET),
        ("EVGENY", "Visual Perseus POC slides: the three models and the steps. Within 2 days.",
         CYAN),
        ("EVGENY", "Hardware specification for models 2 and 3.", CYAN),
        ("ASSAD", "Herkos sales training for New Cognito's account managers, then 5 runs on 5 "
                  "segments.", VIOLET),
        ("ASSAD", "Keep the New Cognito meetings going, and the proposal for another company "
                  "in the same group.", VIOLET),
        ("NEW COGNITO", "Answer: GPU servers available? Name the 5 domains. Agree the Perseus "
                        "POC success factors.", GREEN)], rh=0.58, size=12, lw=2.60)

    assert_layout(d)
    return d.save(out)


DEFAULT_OUT = os.path.join(os.path.expanduser("~"), "Downloads", "cybergod partnership",
                           "S4biz_NewCognito_MOM_2026-12-14_EN.pptx")


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--template", default=os.path.join(
        here, "S4biz_Sovereign_Cyber_Cloud_Capability_Brief.pptx"))
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args()
    print("built: %s" % build(a.template, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
