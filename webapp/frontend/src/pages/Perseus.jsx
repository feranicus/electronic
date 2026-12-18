import { Link } from "react-router-dom";
import SiteHeader from "../components/SiteHeader.jsx";
import TabBar from "../components/TabBar.jsx";
import WhatsAppFab from "../components/WhatsAppFab.jsx";
import { useT } from "../i18n";

// /perseus: the product page for Perseus, written the way the investor intro call advised
// (18 Dec 2026): lead with WHO we help and WHAT they get ("we help you sell cybersecurity, every
// month"), and only then the technology, as the "how". The content follows the Perseus partner
// deck slide for slide, with one deliberate omission: NO PRICES AND NO MARGIN PERCENTAGES on a
// public page. Plans and partner levels are a conversation; the page asks for that conversation.
//
// Every claim here is backed by the code or by a measurement we own:
//   - time-boxed blocks that expire, fail-open, no firewall change: webapp/backend/app/shield.py
//   - four vendors review, plain code decides: perseus/vet.py + ruleset.can_promote()
//   - hashed visitor addresses for GDPR: PERSEUS_HASH_IPS in perseus/client.py
//   - the three traffic numbers: our own site's logs, as published in the partner deck.

const STEPS = [["ps.w1k", "ps.w1h", "ps.w1b"], ["ps.w2k", "ps.w2h", "ps.w2b"], ["ps.w3k", "ps.w3h", "ps.w3b"]];
const PAINS = [["ps.p1h", "ps.p1b"], ["ps.p2h", "ps.p2b"], ["ps.p3h", "ps.p3b"]];
const OBJ = ["1", "2", "3", "4", "5", "6"];
const PLAY = [["ps.d1k", "ps.d1h", "ps.d1b"], ["ps.d2k", "ps.d2h", "ps.d2b"],
              ["ps.d3k", "ps.d3h", "ps.d3b"], ["ps.d4k", "ps.d4h", "ps.d4b"]];
const NEXT = [["1", "ps.n1h", "ps.n1b"], ["2", "ps.n2h", "ps.n2b"], ["3", "ps.n3h", "ps.n3b"]];

export default function Perseus() {
  const [, , t] = useT();
  return (
    <div id="pg-perseus">
      <WhatsAppFab />
      <SiteHeader />

      <section className="hero"><div className="wrap">
        <div className="kick">{t("ps.kick")}</div>
        <h1>{t("ps.h1a")} <span className="g">{t("ps.h1b")}</span></h1>
        <p className="sub">{t("ps.sub")}</p>
        <div className="cta-row">
          <Link className="btn" to="/contact">{t("ps.cta1")}</Link>
          <Link className="btn ghost" to="/partners">{t("ps.cta2")}</Link>
        </div>
        <div className="ps-facts">
          <div><b>{t("ps.f1n")}</b><span>{t("ps.f1")}</span></div>
          <div><b>0</b><span>{t("ps.f2")}</span></div>
          <div><b>24/7</b><span>{t("ps.f3")}</span></div>
        </div>
      </div></section>

      <section className="lp"><div className="wrap">
        <div className="kick2">{t("ps.probK")}</div>
        <h2>{t("ps.probH")}</h2>
        <p className="lede">{t("ps.probL")}</p>
        <div className="tri">
          {PAINS.map(([h, b]) => (
            <div className="tric" key={h}><div className="tt" style={{ fontSize: 19 }}>{t(h)}</div><p>{t(b)}</p></div>
          ))}
        </div>
        <p className="ps-line">{t("ps.probNeed")}</p>
      </div></section>

      <section className="lp"><div className="wrap">
        <div className="kick2">{t("ps.momK")}</div>
        <h2>{t("ps.momH")}</h2>
        <p className="lede">{t("ps.momL")}</p>
        <div className="ps-nums">
          <div><b>156,511</b><span>{t("ps.m1")}</span></div>
          <div><b>604</b><span>{t("ps.m2")}</span></div>
          <div><b>42,369</b><span>{t("ps.m3")}</span></div>
        </div>
        <p className="ps-line">{t("ps.momUse")}</p>
      </div></section>

      <section className="lp"><div className="wrap">
        <div className="kick2">{t("ps.howK")}</div>
        <h2>{t("ps.howH")}</h2>
        <p className="lede">{t("ps.howL")}</p>
        <div className="tri sfg">
          {STEPS.map(([k, h, b]) => (
            <div className="tric" key={k}>
              <div className="sfg-k">{t(k)}</div>
              <div className="tt" style={{ fontSize: 19 }}>{t(h)}</div>
              <p>{t(b)}</p>
            </div>
          ))}
        </div>
        <p className="ps-line">{t("ps.howNote")}</p>
      </div></section>

      <section className="lp"><div className="wrap">
        <div className="kick2">{t("ps.objK")}</div>
        <h2>{t("ps.objH")}</h2>
        <p className="lede">{t("ps.objL")}</p>
        <div className="ps-obj">
          {OBJ.map((n) => (
            <div className="tric" key={n}>
              <div className="tt" style={{ fontSize: 17 }}>{t("ps.q" + n)}</div>
              <p>{t("ps.a" + n)}</p>
            </div>
          ))}
        </div>
      </div></section>

      <section className="lp"><div className="wrap">
        <div className="kick2">{t("ps.playK")}</div>
        <h2>{t("ps.playH")}</h2>
        <p className="lede">{t("ps.playL")}</p>
        <div className="plays">
          {PLAY.map(([k, h, b]) => (
            <div className="play" key={k}><span className="pn">{t(k)}</span><b>{t(h)}</b><p>{t(b)}</p></div>
          ))}
        </div>
        <p className="ps-line">{t("ps.playNote")}</p>
      </div></section>

      <section className="lp"><div className="wrap">
        <div className="kick2">{t("ps.fitK")}</div>
        <h2>{t("ps.fitH")}</h2>
        <p className="lede">{t("ps.fitL")}</p>
        <div className="tri">
          {[["ps.fit1h", ["ps.fit1a", "ps.fit1b", "ps.fit1c", "ps.fit1d"]],
            ["ps.fit2h", ["ps.fit2a", "ps.fit2b", "ps.fit2c", "ps.fit2d"]],
            ["ps.fit3h", ["ps.fit3a", "ps.fit3b", "ps.fit3c"]]].map(([h, items]) => (
            <div className="tric" key={h}>
              <div className="tt" style={{ fontSize: 19 }}>{t(h)}</div>
              <ul className="ps-ul">{items.map((i) => <li key={i}>{t(i)}</li>)}</ul>
            </div>
          ))}
        </div>
      </div></section>

      <section className="lp"><div className="wrap">
        <div className="kick2">{t("ps.nextK")}</div>
        <h2>{t("ps.nextH")}</h2>
        <div className="tri">
          {NEXT.map(([n, h, b]) => (
            <div className="tric" key={n}>
              <div className="ps-n">{n}</div>
              <div className="tt" style={{ fontSize: 19 }}>{t(h)}</div>
              <p>{t(b)}</p>
            </div>
          ))}
        </div>
        <p className="ps-line">{t("ps.nextNote")}</p>
        <div className="cta-row" style={{ justifyContent: "center" }}>
          <Link className="btn" to="/contact">{t("ps.cta1")}</Link>
          <Link className="btn ghost" to="/demo">{t("ps.ctaDemo")}</Link>
        </div>
      </div></section>

      <TabBar />
    </div>
  );
}
