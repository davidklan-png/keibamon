# ADR-0021: Race-card visual system

- **Status:** Accepted
- **Date:** 2026-12-22
- **Deciders:** David Klan
- **Builds on:** [[ADR-0012]] (tab bar clearance), [[ADR-0016]] (inline marks),
  [[ADR-0017]] (race context bar), [[ADR-0020]] (nominees).

## Context

The structure of the app was sound but the surface read as a toy: rounded type,
pills, gradients and tracked-out capitals on every label. Some of it was broken:
the active tab was dark green text on a dark green block, the race status covered
the race name, and the font subset lacked most kanji, so 有馬記念 rendered in two
typefaces.

## Decision

1. **The race card is the model.** One runner per line: number on its bracket
   colour, name over jockey, odds, implied chance, mark. Numbered fields and
   pre-draw nominees use the same columns.
2. **One bold element.** The race masthead is solid turf at headline size.
   Everything else is white, ruled and flat. Shadows are only for things that
   float.
3. **Colour is information.** Turf is the brand and the action colour, brass is
   money returned, rust is caution. Bracket colours follow 枠, grade colours
   follow JRA (G1 blue, G2 red, G3 green). All live in `:root`; `--soft` is a
   text colour and must not be used as a fill.
4. **Type:** Barlow for Latin and figures, the device's Japanese gothic for
   Japanese. No Japanese webfont.
5. **Three charts, each answering one question:** how concentrated is the
   betting (`MarketShape`), where did the horse finish in its recent fields
   (`FinishChart`), how often does it win or place by condition (`RateBars`).
   Each sits beside its exact values. They restate data; none rates a horse.

## Consequences

- Text is 12px or larger apart from the tab labels and count badges, and meets
  4.5:1 on its ground.
- The build buttons stay above the tab bar while a card scrolls.
- Every visual baseline changes. Regenerate them with the visual workflow's
  manual run; do not commit baselines made on a Mac.
- Percentages in the card come from `winProbs`, so they carry its simple
  normalisation and will understate the known longshot bias.
