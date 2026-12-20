"""Regenerate .impeccable/design.json from DESIGN.md:  python docs/design-system/build_sidecar.py docs/design-system"""
import json, re, math, datetime, sys
from pathlib import Path
D = Path(sys.argv[1]); md = (D/"DESIGN.md").read_text(encoding="utf-8")
fm, body = md.split("---", 2)[1], md.split("---", 2)[2]
colors = dict(re.findall(r'^  ([a-z0-9-]+): "(#[0-9A-Fa-f]{6})"', fm.split("typography:")[0], re.M))

def srgb2lin(c): return c/12.92 if c <= .04045 else ((c+.055)/1.055)**2.4
def lin2srgb(c): return 12.92*c if c <= .0031308 else 1.055*c**(1/2.4)-.055
def to_oklch(h):
    r,g,b=[srgb2lin(int(h[i:i+2],16)/255) for i in (1,3,5)]
    l=.4122214708*r+.5363325363*g+.0514459929*b; m=.2119034982*r+.6806995451*g+.1073969566*b; s=.0883024619*r+.2817188376*g+.6299787005*b
    l,m,s=[x**(1/3) for x in (l,m,s)]
    L=.2104542553*l+.7936177850*m-.0040720468*s; A=1.9779984951*l-2.4285922050*m+.4505937099*s; B=.0259040371*l+.7827717662*m-.8086757660*s
    return L, math.hypot(A,B), math.degrees(math.atan2(B,A))%360
def from_oklch(L,C,H):
    A=C*math.cos(math.radians(H)); B=C*math.sin(math.radians(H))
    l=(L+.3963377774*A+.2158037573*B)**3; m=(L-.1055613458*A-.0638541728*B)**3; s=(L-.0894841775*A-1.2914855480*B)**3
    rgb=[4.0767416621*l-3.3077115913*m+.2309699292*s, -1.2684380046*l+2.6097574011*m-.3413193965*s, -.0041960863*l-.7034186147*m+1.7076147010*s]
    return "#"+"".join(f"{round(max(0,min(1,lin2srgb(max(0,c)))) *255):02X}" for c in rgb)
def ramp(h):
    L,C,H=to_oklch(h); out=[]
    for i in range(8):
        t=.15+i*(.80/7); k=1-abs(t-L)*1.1; out.append(from_oklch(t, C*max(.25,min(1,k)), H))
    return out
assert from_oklch(*to_oklch("#4F46E5")) == "#4F46E5", from_oklch(*to_oklch("#4F46E5"))

css_var = {"canvas":"--navy","raised":"--navy2","panel":"--card","hairline":"--line","edge":"--line2","ink":"--ink","slate-body":"--body","slate-muted":"--mut","action-indigo":"--cta","action-indigo-deep":"--cta-d","action-indigo-wash":"--cta-l","signal-teal":"--teal","signal-teal-wash":"--teal-l","verdict-violet":"--purple","verdict-violet-wash":"--purple-l","deck-cyan":"--cyan-br","amber-text":"--gold","amber-fill":"--gold-f","amber-wash":"--gold-l","green-text":"--green","green-fill":"--green-f","green-wash":"--green-l","red-text":"--red","red-fill":"--red-f","red-wash":"--red-l","evidence-canvas":"--d-canvas","evidence-surface":"--d-surface","evidence-line":"--d-line","evidence-ink":"--d-ink","evidence-muted":"--d-mut"}
role = lambda k: "primary" if k.startswith("action") else "secondary" if "teal" in k else "tertiary" if ("violet" in k or k=="deck-cyan") else "semantic" if k.split("-")[0] in ("amber","green","red") else "neutral"
colorMeta = {k: {"role": role(k), "displayName": k.replace("-"," ").title(), "canonical": v, "cssVar": css_var[k], "tonalRamp": ramp(v)} for k,v in colors.items()}
assert set(colors) == set(css_var), set(colors) ^ set(css_var)
# DESIGN.md is a copy of styles.css; fail loudly the moment the two disagree.
from build_boards import CSS, T  # one parser for styles.css :root
live = {"--"+k: v for k, v in T.items()}
drift = [f"{k} ({css_var[k]}): DESIGN.md {v} vs styles.css {live.get(css_var[k])}" for k, v in colors.items() if live.get(css_var[k]) != v.upper()]
assert not drift, "token drift:\n  " + "\n  ".join(drift)

typo = re.findall(r'^  ([a-z-]+):\n    fontFamily', fm.split("typography:")[1].split("rounded:")[0], re.M)
purpose = {"display":"Hero headline only.","headline":"Landing section heads.","title":"App page titles.","card-title":"Card and demo headings.","lede":"Sentence under a heading, muted.","body":"All running text; ink on phones.","small":"Hints, meta, tables, notices.","button":"Button labels.","button-small":"Small button labels: header, table rows.","kicker":"Uppercase teal line above a section heading.","label":"Form labels and table headers.","eyebrow-mono":"Article eyebrows and rail titles; machine-owned identifiers.","figure":"Big numbers with tabular numerals."}
typographyMeta = {k: {"displayName": k.replace("-"," ").title(), "purpose": purpose[k]} for k in typo}

# narrative, verbatim from DESIGN.md
ov = body.split("## Overview",1)[1].split("## Colors",1)[0]
north = re.search(r'Creative North Star: "([^"]+)"', ov).group(1)
paras = [x.strip() for x in ov.split("**Key Characteristics:**")[0].split("\n\n") if x.strip() and not x.strip().startswith("**Creative")]
keys = re.findall(r'^- (.+)$', ov.split("**Key Characteristics:**")[1], re.M)
rules=[]; sec=None
for line in body.splitlines():
    m=re.match(r'^## (.+)', line)
    if m: sec={"Colors":"colors","Typography":"typography","Elevation & Depth":"elevation","Layout":"layout","Shapes":"shapes"}.get(m.group(1), m.group(1).lower())
    m=re.match(r'^\*\*(The .+? Rule\.)\*\* (.+)', line)
    if m: rules.append({"name": m.group(1).rstrip("."), "body": m.group(2), "section": sec})
dd = body.split("## Do's and Don'ts",1)[1]
dos = re.findall(r'^- (\*\*Do\*\* .+)$', dd, re.M); donts = re.findall(r"^- (\*\*Don't\*\* .+)$", dd, re.M)

F = "font-family:Manrope,'Segoe UI',system-ui,Arial,sans-serif;"
comps = [
 ("Primary Button","button","button-primary","The single action on a view.",'<button class="ds-btn">Run assessment</button>',
  ".ds-btn{display:inline-flex;align-items:center;gap:8px;border:0;border-radius:999px;padding:12px 20px;"+F+"font-weight:800;font-size:15px;cursor:pointer;background:#4F46E5;color:#fff;box-shadow:0 2px 6px rgba(79,70,229,.22);transition:.18s}.ds-btn:hover{background:#4338CA;transform:translateY(-1px);box-shadow:0 8px 22px rgba(79,70,229,.30)}.ds-btn:active{transform:none}.ds-btn:focus-visible{outline:3px solid rgba(79,70,229,.35);outline-offset:2px}.ds-btn:disabled{opacity:.5;cursor:not-allowed;transform:none;box-shadow:none}"),
 ("Ghost Button","button","button-ghost","Secondary action: Demo, Log out, Cancel.",'<button class="ds-btn-ghost">See the demo</button>',
  ".ds-btn-ghost{display:inline-flex;align-items:center;border-radius:999px;padding:12px 20px;"+F+"font-weight:800;font-size:15px;cursor:pointer;background:#fff;color:#0C1428;border:1.5px solid #D3DCEA;transition:.18s}.ds-btn-ghost:hover{background:#EEF0FE;border-color:#4F46E5;color:#4F46E5}.ds-btn-ghost:focus-visible{outline:3px solid rgba(79,70,229,.35);outline-offset:2px}.ds-btn-ghost:active{background:#EEF0FE}"),
 ("Gold Button","button","button-gold","The warm booking action.",'<button class="ds-btn-gold">Book a call</button>',
  ".ds-btn-gold{border:0;border-radius:999px;padding:12px 20px;"+F+"font-weight:800;font-size:15px;cursor:pointer;background:#F59E0B;color:#3B2708;box-shadow:0 2px 6px rgba(245,158,11,.24);transition:.18s}.ds-btn-gold:hover{background:#E08E06}.ds-btn-gold:focus-visible{outline:3px solid rgba(180,83,9,.35);outline-offset:2px}.ds-btn-gold:active{background:#E08E06}"),
 ("Text Input","input","input","Form field with label and sunlight-proof focus ring.",'<label class="ds-label" for="ds-co">Company or domain</label><input id="ds-co" class="ds-input" placeholder="e.g. caixabank.es">',
  ".ds-label{display:block;"+F+"font-size:12px;font-weight:700;color:#5C6B85;text-transform:uppercase;letter-spacing:.05em;margin:0 0 6px}.ds-input{width:100%;box-sizing:border-box;border:1px solid #E3E9F2;border-radius:12px;padding:12px 14px;font-size:15px;"+F+"background:#fff;color:#0C1428;outline:none;transition:.15s}.ds-input::placeholder{color:#5C6B85}.ds-input:hover{border-color:#D3DCEA}.ds-input:focus-visible,.ds-input:focus{border-color:#4F46E5;box-shadow:0 0 0 3px rgba(79,70,229,.16)}"),
 ("Notice set","custom","notice-warn","OK, warn and error slips; amber is guidance, red is failure.",'<div class="ds-n ds-ok">Saved. The account can sign in now.</div><div class="ds-n ds-warn">Run stopped. The server restarted; nothing was lost.</div><div class="ds-n ds-err">The request failed: 502 from the engine.</div>',
  ".ds-n{"+F+"font-size:14px;border-radius:10px;padding:10px 12px;margin-top:10px;border:1px solid}.ds-ok{color:#047857;background:#E7F7F1;border-color:#B7E4D3}.ds-warn{color:#B45309;background:#FEF6E7;border-color:#F5DFB4}.ds-err{color:#BE123C;background:#FEECF0;border-color:#F6C7D2}"),
 ("Tag and chip","chip","tag","Teal tag for metadata, pill chip for choices.",'<span class="ds-tag">PPTX</span> <button class="ds-chip">NIS2</button>',
  ".ds-tag{"+F+"font-size:12px;background:#FBFCFE;border:1px solid #E3E9F2;border-radius:8px;padding:5px 10px;color:#0E7490;font-weight:700}.ds-chip{"+F+"background:#FBFCFE;border:1px solid #E3E9F2;border-radius:999px;padding:6px 13px;font-size:13px;color:#0C1428;cursor:pointer;transition:.2s}.ds-chip:hover{border-color:#0E7490;transform:translateY(-2px)}.ds-chip:focus-visible{outline:3px solid rgba(14,116,144,.35);outline-offset:2px}.ds-chip:active{transform:none}"),
 ("Panel","card","panel","White sheet, hairline edge, ambient lift.",'<section class="ds-panel"><h3>Mapping the estate</h3><p>Phase 3 of 5 · 1:12 elapsed</p></section>',
  ".ds-panel{background:#fff;border:1px solid #E3E9F2;border-radius:16px;padding:22px;box-shadow:0 1px 2px rgba(12,20,40,.05),0 8px 24px rgba(12,20,40,.06);"+F+"color:#3A4863}.ds-panel h3{margin:0 0 6px;font:700 19px 'Space Grotesk','Segoe UI',sans-serif;color:#0C1428}.ds-panel p{margin:0;font-size:14px;color:#5C6B85;font-variant-numeric:tabular-nums}"),
 ("Sidebar navigation","nav","nav-item","App sidebar; active item on indigo wash.",'<nav class="ds-nav"><a class="on" href="#">Assess</a><a href="#">History</a><a href="#">Compliance</a></nav>',
  ".ds-nav{width:236px;background:#fff;border:1px solid #E3E9F2;border-radius:16px;padding:14px}.ds-nav a{display:flex;padding:11px 12px;border-radius:11px;color:#5C6B85;font:600 14px Manrope,'Segoe UI',system-ui,sans-serif;text-decoration:none;margin-bottom:3px}.ds-nav a:hover,.ds-nav a.on{background:#EEF0FE;color:#4F46E5}.ds-nav a:focus-visible{outline:3px solid rgba(79,70,229,.35);outline-offset:1px}.ds-nav a:active{background:#EEF0FE}"),
 ("Evidence Log","custom","evidence-log","Signature exhibit: machine output on the dark evidence set, with progress above it.",'<div class="ds-prog"><i style="width:60%"></i></div><div class="ds-log"><div>shodan: 41 services on AS37517</div><div>ripestat: 3 prefixes owned</div><div>enrich: 4 models, 38 s</div></div>',
  ".ds-prog{height:8px;border-radius:999px;background:#E3E9F2;overflow:hidden;margin-bottom:12px}.ds-prog i{display:block;height:100%;border-radius:999px;background:linear-gradient(90deg,#0E7490,#7C3AED)}.ds-log{background:#0E1230;border:1px solid #2C3168;border-radius:12px;color:#A6ADD8;padding:14px 16px;font:13px ui-monospace,SFMono-Regular,Menlo,monospace}.ds-log div{color:#EEF1FF;padding:2px 0;border-bottom:1px dashed rgba(44,49,104,.7)}.ds-log div:last-child{border-bottom:0}"),
]
side = {"schemaVersion":2, "generatedAt": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
 "title":"Design System: Herkos",
 "extensions":{"colorMeta":colorMeta, "typographyMeta":typographyMeta,
  "gradients":[{"name":"brand","value":"linear-gradient(135deg,#4F46E5 0%,#7C3AED 55%,#C026D3 100%)","purpose":"Phone chrome, menus, login brand panel, ContentGuard, icon."},
               {"name":"progress","value":"linear-gradient(90deg,#0E7490,#7C3AED)","purpose":"Progress fill and the animated pill."}],
  "shadows":[{"name":"ambient","value":"0 1px 2px rgba(12,20,40,.05), 0 8px 24px rgba(12,20,40,.06)","purpose":"Panels, scrolled header (--sh)."},
             {"name":"lifted","value":"0 2px 4px rgba(12,20,40,.06), 0 18px 44px rgba(79,70,229,.10)","purpose":"Login card, menus, phone mock, film (--sh-l)."},
             {"name":"action-glow","value":"0 2px 6px rgba(79,70,229,.22)","purpose":"Primary button at rest; 0 8px 22px rgba(79,70,229,.30) on hover."}],
  "focus":[{"name":"field-ring","value":"0 0 0 3px rgba(79,70,229,.16)","purpose":"Input focus, with an indigo border."}],
  "motion":[{"name":"ease","value":"cubic-bezier(.2,.7,.2,1)","purpose":"Reveals, messages, tab transitions (--ease)."},
            {"name":"control","value":"150ms-200ms","purpose":"Hover and state changes on controls."},
            {"name":"reveal","value":"800ms","purpose":"Scroll reveal: opacity plus 38px rise."},
            {"name":"progress","value":"450ms cubic-bezier(.4,0,.2,1)","purpose":"Progress width changes."}],
  "breakpoints":[{"name":"tiny","value":"380px"},{"name":"phone","value":"720px"},{"name":"grid-collapse","value":"860px"},{"name":"rail","value":"920px"},{"name":"header","value":"1000px"},{"name":"landscape-short","value":"max-height 480px"}]},
 "components":[{"name":n,"kind":k,"refersTo":r,"description":d,"html":h,"css":c} for n,k,r,d,h,c in comps],
 "narrative":{"northStar":north,"overview":"\n\n".join(paras),"keyCharacteristics":keys,"rules":rules,"dos":dos,"donts":donts}}
css_hex = {h.upper() for h in re.findall(r"#[0-9A-Fa-f]{6}\b", re.sub(r"/\*.*?\*/", "", CSS, flags=re.S))}  # comments name retired colours
# token values only, plus the few literal colours the snippets copy from styles.css rules (while it still has them)
allowed = set(live.values()) | ({"#3B2708", "#B7E4D3", "#E08E06", "#F5DFB4", "#F6C7D2"} & css_hex)
stale = sorted({h.upper() for c in comps for h in re.findall(r"#[0-9A-Fa-f]{6}\b", c[5])} - allowed)
assert not stale, f"component snippets use colours that are not current styles.css tokens: {stale}"
out = D/".impeccable"/"design.json"
if out.exists():  # keep the old timestamp when nothing else changed, so a rebuild leaves no diff
    prev = json.loads(out.read_text(encoding="utf-8"))
    if {**prev, "generatedAt": None} == {**side, "generatedAt": None}: side["generatedAt"] = prev["generatedAt"]
out.write_text(json.dumps(side, indent=2, ensure_ascii=False)+"\n", encoding="utf-8")
print(len(colorMeta),"colors",len(typographyMeta),"type",len(rules),"rules",len(dos),"dos",len(donts),"donts", colorMeta["action-indigo"]["tonalRamp"])
