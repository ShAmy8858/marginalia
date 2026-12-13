# Design

## Direction

**Product.** Answers questions from a company's own documents and shows, beside each sentence, the passage it came from.

**Character.** Scholarly, exact, unhurried.

**World.** A well-set book with notes in the margin: cream stock, black text, a red-brown ink for references, a reader's highlighter, ruled lines. The answer is body text; the sources are margin notes. It should feel like reading, not chatting.

**Moments.**

1. The margin. Notes sit level with the sentences they support and fade in as each sentence completes. Hovering a sentence draws a thin leader line to its note.
2. The source drawer. The original passage, in its page, with a highlighter stroke drawn across the exact words the answer used.
3. The evaluation chart: every question's best retrieval score on one line, with the refusal threshold drawn through it.

**Signature.** The leader line from sentence to margin note, and the highlighter stroke. Nothing else in the interface uses the highlighter colour.

**Template test.** Warm cream with a serif is one of the three looks generated interfaces default to. Here it is the product's world: the PRD's idea is a printed book, and the margin is the product. What keeps it from the template is the margin itself (notes level with their sentences, leader lines, the highlighter), oxblood instead of terracotta, and the absence of every chat convention.

**Avoided, from the PRD.** Chat bubbles, a dark "AI" theme, source chips stacked under the answer. The night theme is a reading theme (warm, low contrast glare), not a dark "AI" look.

## Tokens

Defined once in `web/src/styles/globals.css` as CSS variables in OKLCH, exposed to Tailwind through `@theme`. Components never use raw hex values.

| Token | Light | Dark (night reading) | Use |
|---|---|---|---|
| `--paper` | `#FAF7F0` cream | `#1B1916` | page |
| `--raised` | `#F3EEE3` | `#24211D` | drawer, input, table stripes |
| `--ink` | `#22201C` | `#ECE5D8` | body text |
| `--graphite` | `#6B665E` | `#A8A094` | notes, secondary text |
| `--oxblood` | `#7A1F2B` | `#E3949C` | citation numbers, links, the primary action |
| `--highlight` | `#F2D64B` | `#E9CC4A` | the cited words only; text on it is always `#22201C` |
| `--rule` | `#E3DDCF` | `#36312A` | hairlines, the margin rule |
| `--line` | `#8C857A` | `#7A7368` | input and button borders (3:1 for components) |

Contrast, computed from these values: ink on paper 15.2 (dark 14.0), graphite on paper 5.3 (6.8), graphite on raised 4.9 (6.2), oxblood on paper 9.5 (7.5), ink on highlighter 11.2 (10.2), border line on paper 3.4 (3.7). All pass WCAG AA.

Spacing is the Tailwind 4 px scale. Radius: `--radius` 6 px for inputs and buttons, 10 px for the drawer, none on text. Shadows: one soft neutral shadow for the drawer in light mode; in dark mode the drawer is a raised surface with no shadow.

## Type

| Family | Use | Notes |
|---|---|---|
| Newsreader (variable, optical size) | Answers, headings, the question as it is set above its answer | Body at 19 px desktop and 18 px phone, line height 1.6, measure about 66 characters |
| IBM Plex Sans | Interface: navigation, buttons, labels, notes' titles | 14 to 16 px |
| IBM Plex Mono | Citation numbers, file names, scores | Tabular figures |

All three are self-hosted through `next/font`. Headings use `text-wrap: balance` and sentence case. Numbers in tables and the eval page use `tabular-nums`.

## Layout

A single measured column with a wide right margin. The margin is a real column with a 1 px rule on its left edge, like a printed book.

Desktop, 1440 px:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ [mark] Marginalia                         Handbook   Your PDF   Evaluation   │
├──────────────────────────────────────────────────────────────────────────────┤
│              │                                         │                     │
│              │  How many weeks of parental leave?      │                     │
│              │  ─────────────────────────────────      │                     │
│              │  GitLab provides 16 weeks of paid       │ 1  Leave Types      │
│              │  parental leave.¹─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─│─ ─ GitLab Parental  │
│              │  It can be taken all at once or split   │    Leave            │
│              │  into up to three segments.¹            │                     │
│              │                                         │                     │
│              │  ┌───────────────────────────────────┐  │                     │
│              │  │ Ask a follow-up                   │  │                     │
│              │  └───────────────────────────────────┘  │                     │
│   (empty)    │          66ch column                    │   margin ~18rem     │
└──────────────────────────────────────────────────────────────────────────────┘
```

Superscript numbers stay on desktop as well as phones. They are the buttons that open the drawer, so the margin note and the number are two ways in, and a keyboard user tabs through the numbers in reading order.

Opening a note slides the source drawer in from the right, over the margin:

```
                                       ┌───────────────────────────────────────┐
                                       │ Leave Types                        ×  │
                                       │ Leave Types › GitLab Parental Leave   │
                                       │───────────────────────────────────────│
                                       │ ...text before, in graphite...        │
                                       │ GitLab provides 16 weeks of paid      │
                                       │ █████████████████████████████████     │
                                       │ Parental Leave, which must be used    │
                                       │ before the child's first birthday...  │
                                       │ split it into up to three segments.   │
                                       │ ██████████████████████████████████    │
                                       │ ...text after...                      │
                                       │───────────────────────────────────────│
                                       │ Open the original page ↗              │
                                       │ GitLab Handbook, CC BY-SA 4.0         │
                                       └───────────────────────────────────────┘
```

Phone, 390 px: the margin collapses. Each sentence ends with a superscript number in oxblood; tapping it opens a bottom sheet with the note and the passage.

```
┌──────────────────────────────┐
│ [mark] Marginalia  Handbook… │
├──────────────────────────────┤
│ How many weeks of parental   │
│ leave?                       │
│ ──────────────────────────── │
│ GitLab provides 16 weeks of  │
│ paid parental leave.¹ It can │
│ be taken all at once or      │
│ split into up to three       │
│ segments.¹                   │
│                              │
│ ┌──────────────────────────┐ │
│ │ Ask a follow-up          │ │
│ └──────────────────────────┘ │
├──────────────────────────────┤
│ ▔▔▔▔ bottom sheet ▔▔▔▔        │
│ 1  Leave Types               │
│ passage with highlight...    │
└──────────────────────────────┘
```

Breakpoint for the margin: 1024 px. Below it, superscripts and the sheet.

**Refusal.** A plain paragraph in the same column: what Marginalia looked for, that the handbook does not cover it, then "Nearest pages" as a short list of three headings with their documents, then the handoff form set as an ordinary form, not a card.

**Empty state of the reading view.** The headline, the question field, four questions to try, and a specimen answer built from a real handbook passage (16 weeks of parental leave, split into up to three segments) with three margin notes that explain how to read it, sitting level with the lines they describe.

## Motion

One language, application surface rules (functional motion only). Tokens in `globals.css`:

```css
--ease-out: cubic-bezier(0.16, 1, 0.3, 1);
--ease-in-out: cubic-bezier(0.65, 0, 0.35, 1);
--dur-press: 120ms;
--dur-hover: 240ms;
--dur-reveal: 480ms;
```

| Where | What | Reduced motion |
|---|---|---|
| Answer | Accepted sentences reveal word by word at a steady reading pace (about 16 words a second), catching up when the queue grows long so the text never lags the server by more than a few seconds | Whole sentences appear at once |
| Margin notes | Fade in with a 4 px rise when their sentence finishes revealing, `--dur-reveal` | Appear at once |
| Leader line | Drawn left to right (stroke-dashoffset) on sentence hover or note focus, `--dur-hover` | Appears without drawing |
| Highlighter | Stroke grows left to right across each span when the drawer opens, 600 ms, staggered 80 ms | Static highlight |
| Drawer and sheet | Slide 24 px and fade, `--dur-reveal` in, faster out | Fade only |
| Primary buttons | The fill button recipe from the skill: fill floods from two corners on hover, darkens on press | Instant colour change |

No skeleton shimmer, no bouncing, no typewriter cursor, no ambient motion. Loading states are plain text with honest numbers (seconds waited, pages read).

## Components

Owned code in `web/src/components/ui/` on Radix primitives (Dialog for the drawer and the sheet). Icons are Lucide at one size (16 px) and 1.5 stroke, coloured as their text. No third-party component libraries are copied in.

## Copy

- Headline: "Answers from the GitLab Handbook, with every sentence cited in the margin" (no full stop: headings, labels and buttons never end in one).
- Buttons say what happens: "Ask", "Upload PDF", "Send to a person", "Delete my file now".
- Refusals say what was searched and what was not found. No apology paragraphs.
- Demo content is labelled: the corpus line names the handbook subset, its licence and the ingest date.

## The evaluation chart

One row of dots per kind of question (should answer, should refuse), each dot a question placed by its best retrieval score, with the gate drawn through both rows as a dashed line. The form answers one question: which side of the gate does each question land on.

Colour does one job, emphasis. A dot on the side its question expects is `--line` grey; a dot on the wrong side is oxblood. Position already says which side it is on, and the legend and the table below say it in words, so colour is never the only signal. The pair was checked with the dataviz skill's validator: colour-blind separation ΔE 22.3 in light and 15.3 in dark, normal vision 25.7 and 21.0, contrast passing on both surfaces. Graphite was tried first and failed in dark mode (ΔE 1.2 against oxblood under protanopia), so the context grey is `--line`.

It is plain SVG, measured to its container, with nearest-dot hover inside 16 px, arrow-key navigation with a live readout, and the full table of fifty questions under it as the table view. No chart library: one strip of fifty dots did not justify shipping ECharts to every visitor of the page.
