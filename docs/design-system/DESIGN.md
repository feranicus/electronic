---
name: Herkos
description: Attacker's-view cyber-risk evidence, readable in daylight, with one unmistakable action.
colors:
  canvas: "#F6F8FC"
  raised: "#FBFCFE"
  panel: "#FFFFFF"
  hairline: "#E3E9F2"
  edge: "#D3DCEA"
  ink: "#0C1428"
  slate-body: "#3A4863"
  slate-muted: "#5C6B85"
  action-indigo: "#4F46E5"
  action-indigo-deep: "#4338CA"
  action-indigo-wash: "#EEF0FE"
  signal-teal: "#0E7490"
  signal-teal-wash: "#E6F7FB"
  verdict-violet: "#7C3AED"
  verdict-violet-wash: "#F3EEFE"
  deck-cyan: "#22D3EE"
  amber-text: "#B45309"
  amber-fill: "#F59E0B"
  amber-wash: "#FEF6E7"
  green-text: "#047857"
  green-fill: "#10B981"
  green-wash: "#E7F7F1"
  red-text: "#BE123C"
  red-fill: "#F43F5E"
  red-wash: "#FEECF0"
  evidence-canvas: "#0E1230"
  evidence-surface: "#171B3D"
  evidence-line: "#2C3168"
  evidence-ink: "#EEF1FF"
  evidence-muted: "#A6ADD8"
typography:
  display:
    fontFamily: "Space Grotesk, Segoe UI, sans-serif"
    fontSize: "clamp(32px, 6vw, 60px)"
    fontWeight: 800
    lineHeight: 1.05
  headline:
    fontFamily: "Space Grotesk, Segoe UI, sans-serif"
    fontSize: "clamp(24px, 3.6vw, 36px)"
    fontWeight: 800
    lineHeight: 1.6
  title:
    fontFamily: "Space Grotesk, Segoe UI, sans-serif"
    fontSize: "26px"
    fontWeight: 800
    lineHeight: 1.6
  card-title:
    fontFamily: "Space Grotesk, Segoe UI, sans-serif"
    fontSize: "19px"
    fontWeight: 700
    lineHeight: 1.6
  lede:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "18px"
    fontWeight: 400
    lineHeight: 1.6
  body:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.6
  small:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.5
  button:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 800
    lineHeight: 1
  button-small:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 800
    lineHeight: 1
  kicker:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 700
    lineHeight: 1.6
    letterSpacing: "2px"
  label:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "12px"
    fontWeight: 700
    lineHeight: 1.6
    letterSpacing: "0.05em"
  eyebrow-mono:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace"
    fontSize: "10.5px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "0.16em"
  figure:
    fontFamily: "Manrope, Segoe UI, system-ui, Arial, sans-serif"
    fontSize: "34px"
    fontWeight: 900
    lineHeight: 1.1
    letterSpacing: "-0.5px"
    fontFeature: "tnum"
rounded:
  code: "5px"
  tag: "8px"
  notice: "10px"
  field: "12px"
  tile: "14px"
  panel: "16px"
  article: "18px"
  hero-card: "20px"
  pill: "999px"
spacing:
  hair: "6px"
  xs: "8px"
  sm: "10px"
  md: "12px"
  lg: "14px"
  xl: "16px"
  2xl: "22px"
  3xl: "26px"
  4xl: "34px"
  section: "52px"
  container: "1180px"
components:
  button-primary:
    backgroundColor: "{colors.action-indigo}"
    textColor: "{colors.panel}"
    typography: "{typography.button}"
    rounded: "{rounded.pill}"
    padding: "12px 20px"
  button-primary-hover:
    backgroundColor: "{colors.action-indigo-deep}"
  button-ghost:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.button}"
    rounded: "{rounded.pill}"
    padding: "12px 20px"
  button-ghost-hover:
    backgroundColor: "{colors.action-indigo-wash}"
    textColor: "{colors.action-indigo}"
  button-gold:
    backgroundColor: "{colors.amber-fill}"
    textColor: "#3B2708"
    typography: "{typography.button}"
    rounded: "{rounded.pill}"
    padding: "12px 20px"
  button-small:
    typography: "{typography.button-small}"
    rounded: "{rounded.pill}"
    padding: "8px 14px"
  button-stop:
    backgroundColor: "transparent"
    textColor: "{colors.red-text}"
    rounded: "{rounded.pill}"
    padding: "12px 20px"
  input:
    backgroundColor: "{colors.panel}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.field}"
    padding: "12px 14px"
  panel:
    backgroundColor: "{colors.panel}"
    rounded: "{rounded.panel}"
    padding: "22px"
  tag:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.signal-teal}"
    rounded: "{rounded.tag}"
    padding: "5px 10px"
  chip:
    backgroundColor: "{colors.raised}"
    textColor: "{colors.ink}"
    rounded: "{rounded.pill}"
    padding: "6px 13px"
  notice-warn:
    backgroundColor: "{colors.amber-wash}"
    textColor: "{colors.amber-text}"
    rounded: "{rounded.notice}"
    padding: "10px 12px"
  notice-error:
    backgroundColor: "{colors.red-wash}"
    textColor: "{colors.red-text}"
    rounded: "{rounded.notice}"
    padding: "10px 12px"
  notice-ok:
    backgroundColor: "{colors.green-wash}"
    textColor: "{colors.green-text}"
    rounded: "{rounded.notice}"
    padding: "10px 12px"
  nav-item:
    textColor: "{colors.slate-muted}"
    rounded: "11px"
    padding: "11px 12px"
  nav-item-active:
    backgroundColor: "{colors.action-indigo-wash}"
    textColor: "{colors.action-indigo}"
  evidence-log:
    backgroundColor: "{colors.evidence-canvas}"
    textColor: "{colors.evidence-ink}"
    rounded: "{rounded.field}"
    padding: "14px 16px"
---

<!-- Source of truth: electronic/webapp/frontend/src/styles.css (:root and component rules), measured 2026-12-20.
     Token slugs here are descriptive; the CSS keeps legacy names (--navy, --teal...). Mapping is in the Colors section.
     Human-oriented reference with boards: ../07-herkos-design-system.md -->

# Design System: Herkos

## Overview

**Creative North Star: "The Daylight Dossier"**

Herkos turns an attacker's view of a company into evidence a board can act on, and the people who carry that evidence are partner sellers reading on a phone between meetings, often outdoors. The system is built for that scene. Paper-light surfaces, near-black ink and a measured slate scale keep every line readable when sunlight takes half the screen's contrast away. Nothing on the page is decorative enough to compete with the facts.

The dossier has exactly one thing to press. Indigo is the action and only the action, so the primary button is always the most distinct object on the screen. Everything else speaks in quieter registers: teal for signposts, violet for verdicts and figures, amber for "read this before you go on", red only when something really broke. The machine stays visible but contained: log streams, code and the architecture map sit in small dark evidence blocks, framed like exhibits clipped into the file.

The look rejects the genre it sells into. No black hacker canvas, no neon glow, no scan-line theatre, no fear-red dashboards. The previous dark teal palette was another company's and was retired on 8 Aug 2026; it survives only as a list of things not to bring back.

**Key Characteristics:**
- Light, high-contrast reading surfaces, every text pair measured at WCAG AA or better.
- One reserved action colour; buttons are pills, everything else is quieter.
- Softly lifted panels: hairline borders with faint ambient shadow, lift only on the thing you can press.
- Dark used only for machine evidence, never for reading.
- The brand gradient is app chrome on phones, never body decoration on desktop.
- Phone rules are first-class: ink body text, 16px fields, safe-area-aware fixed bars.

## Colors

A cool paper-and-ink palette with one saturated action indigo, two quiet accents and three semantic triads. The CSS variable names are legacy and deliberately unchanged; the descriptive name below is what the colour does.

### Primary
- **Action Indigo** (#4F46E5, `--cta`): the fill of `.btn`, `.tour` and the active language toggle. White on it is 6.29:1.
- **Action Indigo Deep** (#4338CA, `--cta-d`): hover and pressed state of the primary button.
- **Action Indigo Wash** (#EEF0FE, `--cta-l`): the "you are here" pill in navigation, ghost-button hover, focus wash.

### Secondary
- **Signal Teal** (#0E7490, `--teal`): links, kickers, eyebrows, step numbers, list bullets. The signpost colour, 5.4:1 on white.
- **Signal Teal Wash** (#E6F7FB, `--teal-l`): defined but not yet used; it is the intended replacement for the legacy `rgba(0,178,169,…)` tints on answer rows and selected chips.

### Tertiary
- **Verdict Violet** (#7C3AED, `--purple`): the user's own chat bubble, Perseus figures, the "Fix" step of See / Fix / Guard.
- **Verdict Violet Wash** (#F3EEFE, `--purple-l`): defined but not yet used; the intended tint for the violet article accent.
- **Deck Cyan** (#22D3EE, `--cyan-br`): the brand chevron and icon mark, and only on the gradient or dark evidence surfaces.

### Semantic
- **Amber** (text #B45309, fill #F59E0B, wash #FEF6E7; `--gold*`): warnings, a stopped run, a scope refusal, the honesty notice, the CTA tab.
- **Green** (text #047857, fill #10B981, wash #E7F7F1; `--green*`): success, closed risk, the "Guard" step.
- **Red** (text #BE123C, fill #F43F5E, wash #FEECF0; `--red*`): errors, new risk, destructive actions.

### Neutral
- **Canvas** (#F6F8FC, `--navy`): the page and the PWA splash.
- **Raised** (#FBFCFE, `--navy2`): chips, deck cards, summaries, inner tiles.
- **Panel** (#FFFFFF, `--card`): panels, inputs, cards.
- **Hairline** (#E3E9F2, `--line`) and **Edge** (#D3DCEA, `--line2`): default borders, and the stronger edge of ghost buttons and toggles.
- **Ink** (#0C1428, `--ink`), **Slate Body** (#3A4863, `--body`), **Slate Muted** (#5C6B85, `--mut`): headings, desktop body text, secondary text. 18.3, 9.2 and 5.4 to 1 on white.
- **Evidence set** (#0E1230 canvas, #171B3D surface, #2C3168 line, #EEF1FF ink, #A6ADD8 muted; `--d-*`): log stream, code, map, demo hero.

### Named Rules
**The One Action Rule.** Action Indigo as a solid fill appears only on a control. Never on a heading, link, border or inert block. `tools/contrast_gate.mjs` fails the build otherwise, and it also fails if `.btn` ever loses it.

**The Amber Is Not Red Rule.** A refusal, a cancelled run or a disclaimer is guidance, so it is amber and carries a next step. Red is reserved for something that broke.

**The Exhibit Rule.** Dark surfaces exist only to frame machine output. If a reader has to read more than a few lines of prose on it, it belongs on a light surface.

**The Measured Pair Rule.** No text colour ships without a measured ratio against every surface it can land on (4.5:1 body, 3:1 large text and component edges). A colour picked by eye on a good monitor is not measured.

## Typography

**Display Font:** Space Grotesk (500/600/700, fallback Segoe UI). A geometric grotesk with technical, slightly mechanical character, used for headings and the wordmark only.
**Body Font:** Manrope (400 to 800, fallback Segoe UI, system-ui, Arial). Warm, open and highly legible at small sizes; it carries all UI text and buttons at weight 800.
**Label/Mono Font:** ui-monospace, SFMono-Regular, Menlo. Marks identifiers the machine owns: eyebrows, stage codes, passwords, file names, log lines.

### Hierarchy
- **Display** (800, clamp 32 to 60px, line-height 1.05): hero headline only; may carry the brand gradient as text with a solid indigo fallback.
- **Headline** (800, clamp 24 to 36px): landing section heads.
- **Title** (800, 26px; 22px on phones): app page titles.
- **Card Title** (700, 19 to 22px): card and demo headings.
- **Lede** (400, 18px, Slate Muted; 14.5px on phones): the sentence under a heading, max 820 to 860px wide.
- **Body** (400, 16px, line-height 1.6): Slate Body on desktop, Ink on phones.
- **Small** (400, 13 to 14.5px): hints, meta, tables, notices.
- **Kicker** (700, 13px, uppercase, 2px tracking, Signal Teal; Amber for the partner variant): the line above a section heading.
- **Label** (700, 12px, uppercase, 0.05em, Slate Muted): form labels and table headers.
- **Eyebrow Mono** (600, 10 to 12px, uppercase, 0.13 to 0.16em): article eyebrows and rail titles.
- **Figure** (900, 26 to 38px, negative tracking, tabular numerals): big numbers in fact rows and countdowns.

### Named Rules
**The Two Voices Rule.** Space Grotesk speaks in headings, Manrope speaks in everything else. Mono is not a third voice; it only labels things the machine produced.

**The Daylight Body Rule.** Under 720px body text is Ink, not Slate. Sunlight takes the contrast; the type gives it back.

## Layout

Single-column reading with generous margins on public pages, a 236px sidebar plus fluid main area in the app. The content container is 1180px with 22px side padding (16px on phones); the app main area caps at 1150px, legal pages at 980px, prose at 800 to 860px.

Spacing is not a formal scale in the code, but values cluster tightly, and new work should stay on them: 6, 8, 10, 12, 14, 16, 22, 26, 34px, with 52px between landing sections (34px on phones). Card grids prefer `repeat(auto-fit, minmax(220 to 280px, 1fr))` so they need no breakpoint; the older fixed two- and three-column grids collapse to one column at 860 to 900px.

Breakpoints: 1000px (header drops section anchors), 920px (partners rail becomes chips), 900 and 860px (grids to one column), **720px (the phone switch: tab bar, gradient chrome, ink body, 16px fields)**, 380 and 360px (tiny phones), and landscape under 480px height (slim bars).

### Named Rules
**The Row Is Arithmetic Rule.** A horizontal row of controls is added up in its longest language (German and Polish overflow first) before it ships. `tools/header_layout.mjs` measures the header at 360px.

**The Fixed Bar Pays Rent Rule.** A fixed bar takes no space in the flow, so every page it covers pads its bottom by tab-bar height plus the safe-area inset plus 24px.

## Elevation & Depth

Softly lifted. Depth comes first from tonal layering (Canvas, then Raised, then Panel) and a hairline border; a faint ambient shadow then lifts panels just off the page. Shadows are cool and low-alpha, tinted toward the ink, with the larger one carrying a trace of indigo.

**Shadow Vocabulary:**
- **Ambient** (`0 1px 2px rgba(12,20,40,.05), 0 8px 24px rgba(12,20,40,.06)`, `--sh`): panels and the scrolled header.
- **Lifted** (`0 2px 4px rgba(12,20,40,.06), 0 18px 44px rgba(79,70,229,.10)`, `--sh-l`): the login card, menus, the phone mock and the film frame.
- **Action glow** (`0 2px 6px rgba(79,70,229,.22)` at rest, `0 8px 22px rgba(79,70,229,.30)` on hover): primary button only.

### Named Rules
**The Only The Pressable Lifts Rule.** On hover, only controls move (1 to 3px up, with a stronger shadow). Inert panels never animate their elevation.

## Shapes

Rounded and friendly, never sharp, with radius growing with the size of the object: code 5px, tag and menu item 8px, notice 10px, nav item 11px, field 12px, tile and row 14px, panel and card 16px, partners article 18px, login card and map 20px, and the full pill (999px) for every button, chip, toggle and status pill. Borders are 1px Hairline by default; the ghost button uses a 1.5px Edge. Accent edges are a 3px top or left rule in the accent colour (See / Fix / Guard cards, quotes, clarify panels), never a full coloured border.

### Named Rules
**The Pill Means Press Rule.** The full pill radius belongs to things you can press or toggle, and to status pills. Containers are never pills.

## Components

### Buttons
**Character: a confident pill that is the loudest object on the screen.**
- **Primary** (`.btn`): Action Indigo fill, white Manrope 800 at 15px, 12px by 20px padding, pill radius, action glow. Hover: Action Indigo Deep, 1px lift, stronger glow. Disabled: 50% opacity, no lift, no glow.
- **Ghost** (`.btn.ghost`): Panel fill, Ink text, 1.5px Edge border, no shadow. Hover: Action Indigo Wash fill, indigo border and text, no lift.
- **Gold** (`.btn.gold`): Amber fill with dark brown text (#3B2708), for the warm booking action.
- **Small** (`.btn.sm`): 8px by 14px, 13px text, for headers and table rows.
- **Stop** (`.btn-stop`) and **Danger** (`.btn.danger`): transparent or ghost with red text and a pink border, so a destructive or stopping action never reads as primary.
- On phones, buttons in a form or CTA row go full width at 48 to 50px tall. On the gradient bar they become translucent white pills; the header's primary turns white with indigo text.

### Inputs
**Character: plain white fields with a strong, sunlight-proof focus.**
Panel fill, 1px Hairline border, 12px radius, 12px by 14px padding, 15px text (16px under 720px). Focus: indigo border plus a 3px `rgba(79,70,229,.16)` ring. Placeholder is Slate Muted. Selects use a CSS-drawn chevron and a fixed width. Hints under a field are positioned absolutely on desktop so they never change the row height. Errors appear as a notice below the row, not as a red field border.

### Notices
**Character: a tinted slip with a 1px border in the same family.**
10px radius, 10px by 12px padding, 14px text: OK in green, Warn in amber, Error in red. **Refused** is a larger amber panel with a bold title, a body and an override button. **Issued** (a one-time password) uses an indigo border on Action Indigo Wash because it must not be missed.

### Tags, Chips and Status Pills
- **Tag**: 8px radius, 12px bold Signal Teal on Raised, with ok, warn, off, admin and muted variants drawn from the semantic triads.
- **Chip**: pill, 13px Ink on Raised with a Hairline border; hover turns the border teal. Inside a clarify panel a chip is a checkbox and its selected state is a teal border on teal wash.
- **Status pill** (fleet): pill, 12px bold. Silent is the loudest of the three states on purpose.

### Cards and Panels
**Character: white sheets with hairline edges, lifted just enough to separate from the canvas.**
Panel fill, 1px Hairline, 16px radius, 22px padding (14px on phones), Ambient shadow. Inner tiles (deck cards, summaries, article tiles) step down to Raised with a 12 to 14px radius and no shadow. Never nest a shadowed panel inside another shadowed panel.

### Navigation
- **Public header**: a sticky 58px glass bar (canvas at 72% with 10px blur) that turns white with the Ambient shadow after scroll. On phones it becomes the brand gradient with a cyan chevron; section anchors and the header CTA drop out.
- **App sidebar**: 236px white column; items are 11px-radius rows in Slate Muted, active is Action Indigo on Action Indigo Wash.
- **Phone tab bar**: fixed, white at 94 to 97% with blur, 64px plus safe area. The active item has a wash pill behind its icon, so position never relies on colour alone. The last public tab is the call to action and is always amber.
- **Menus** (language, More): gradient panels with white items at least 38px tall (42 to 46px on phones), anchored under their trigger and portalled out of the sticky header.

### Signature Component: the Evidence Log
**Character: an exhibit clipped into the dossier.**
Evidence Canvas fill, 1px Evidence Line border, 12px radius, 14px by 16px padding, monospace 13px Evidence Ink lines separated by dashed rules, new lines fade in. Paired above it, the progress track: 8px Hairline track, teal-to-violet fill with a moving sheen (off under reduced motion), tabular-numeral meta.

## Do's and Don'ts

### Do:
- **Do** use Action Indigo (#4F46E5) as a solid fill only on buttons and active toggles.
- **Do** measure every new text colour against Canvas (#F6F8FC), Raised (#FBFCFE) and Panel (#FFFFFF) before shipping; 4.5:1 for body text.
- **Do** set body text to Ink (#0C1428) under 720px and fields to at least 16px.
- **Do** use amber (#B45309 on #FEF6E7) with a next step for refusals, stopped runs and disclaimers.
- **Do** keep dark (#0E1230) for logs, code, the map and the demo hero only.
- **Do** reuse the existing tokens through `var(--…)`; a variable that is used must be defined in `:root`.
- **Do** give every looping animation a `prefers-reduced-motion` exit.
- **Do** pad pages under fixed bars by `calc(var(--tabbar) + var(--sab) + 24px)` and use `100dvh`, never `100vh`.

### Don't:
- **Don't** use Action Indigo for a heading, link, border or inert block.
- **Don't** bring back the retired dark teal palette (#0A1526, #00B2A9, `rgba(0,178,169,…)`) or dark-theme reds (#FF5C74, #FF6B83).
- **Don't** put white or faint-white text and overlays on a light surface; translucent white belongs only on the gradient and dark blocks.
- **Don't** use Deck Cyan (#22D3EE) on a light surface.
- **Don't** style a refusal or cancellation like an error.
- **Don't** spread the brand gradient across desktop chrome or body sections; it is phone chrome, menus, the login panel and the icon.
- **Don't** use a black canvas, neon glow or scan-line effects to signal "security".
- **Don't** add a z-index fix to a popover inside the sticky header; portal it.
