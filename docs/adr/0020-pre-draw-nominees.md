# ADR-0020: Show the card before the draw, as nominees without numbers

- **Status:** Accepted
- **Date:** 2026-12-22
- **Deciders:** David Klan
- **Builds on:** [[ADR-0006]] (registration feed), [[ADR-0004]] (netkeiba only).

## Context

On Tuesday 2026-12-22 the app still showed the Dec 20 results, while netkeiba
already listed Arima Kinen (Dec 27) with 21 nominated horses. Four causes:

1. The register window opened on Thursday and Friday only.
2. Before the draw, the parser took netkeiba's row id (`mark_N`) as the horse
   number. It is an internal slot in `horse_id` order. In finished race
   202606050611, slot 14 ran as number 1 and slot 5 as number 2. A ticket built
   on such a card names the wrong horses.
3. netkeiba's forecast odds (`status: "yoso"`) were read as live prices, which
   would have flipped a pre-draw race to `open`.
4. Tapping a date whose races had no runners did nothing.

## Decision

1. **A nominee is not a runner.** Before the draw a race publishes `nominees[]`
   (name, jockey, weight, forecast odds) and an empty `runners[]`. Nominees have
   no `umaban` field. Ticket building and settlement read `runners`, so they
   cannot use a nominee, and app builds that predate the field show the race as
   "entries pending".
2. **Forecast odds are estimates.** They go to `win_odds_est` and never open a
   race. They are attached only when every odds key in the payload exists on the
   page, so a forecast still keyed by pre-draw slots cannot land on a numbered
   card.
3. **Race days come from the card, not the weekday.** `plan_cycle` reads
   `race_card_max`. JRA races on Mon 2027-01-04 and Tue 2027-01-05; the old rule
   covered neither.
4. **Missing data keeps what is up.** A failed page fetch keeps that race's
   field; an index that returns nothing keeps that date's card.

## Consequences

- The next card appears from Monday noon (results stay up until then), refreshed
  about every 3 hours, then every 30 minutes from two days before the first race.
- Marks work on nominees. They are keyed by race and horse name, so they carry
  over when numbers arrive; `Impression.umaban` may now be null.
- Nominated is not declared: the list can exceed the field limit and will shrink.
  The app says so.
- If a race date is cancelled outright, its last card stays up until the date
  passes. Preferred over a failed fetch blanking a race day.

## Open item

Confirm on Thu/Fri that the forecast payload switches to padded keys ("07") with
the draw. If it lags, numbered cards show no estimate until sales open, by design.
