// ============================================================================
// RunnerRow — the shared runner-row presentation used by BOTH RaceScreen and
// the manual-builder matrix (Phase 3b). One component, two layouts:
//
//   layout="race"   — one line of the race card (ADR-0021): number on its
//                     bracket colour, name over jockey, odds, implied chance.
//   layout="matrix" — the builder's 2-line cell: name on top (CSS ellipsis, full
//                     cell width so realistic names fit), umaban + odds + a
//                     read-only mark glyph on the meta line.
//
// Presentation ONLY: it renders umaban / name / odds / an optional read-only
// glyph. It writes nothing and toggles nothing — mark-setting stays on
// RaceScreen (RunnerMark / ADR-0016 inline-mark).
//
// bracketStripe is a HOOK for the bracket (waku/枠) colour stripe. gate IS
// carried on /api/live once entries finalise (netkeiba_entries._extract_wakuban
// → snapshot.py build_runner → LiveRunner.gate) — the earlier "gate absent on
// /api/live" note was wrong, built on a stale comment without checking the
// producer. The slot renders only when a stripe node is provided; null gate
// (pre-entries) → no stripe.
// ============================================================================
import type { ReactNode } from "react";
import { useI18n } from "../i18n";
import { fmt } from "../lib/format";
import type { IntuitionState } from "../lib/types";
import { RunnerMarkGlyph } from "./RunnerMarkGlyph";

export interface RunnerRowProps {
  umaban: string;
  name: string | null;
  odds: number;
  /** Jockey, shown under the name. race only. */
  jockey?: string | null;
  /** Win chance the odds imply (0..1), and the field's highest, which sets the
   *  bar scale. race only. */
  chance?: number | null;
  maxChance?: number;
  /** Read-only mark glyph (matrix only). race omits it — RaceScreen renders the
   *  full RunnerMark chip strip beside the row. null/absent → "—" placeholder. */
  mark?: IntuitionState | null;
  layout: "race" | "matrix";
  /** Hook for the bracket colour stripe (a React node). Rendered when provided;
   *  null/undefined → no stripe (e.g. a pre-entries race with no gate yet). */
  bracketStripe?: ReactNode;
}

/** The two figure columns of a race-card line, shared with the pre-draw list. */
export function OddsAndChance({
  odds,
  chance,
  maxChance,
}: {
  odds: number | null | undefined;
  chance?: number | null;
  maxChance?: number;
}) {
  return (
    <>
      <span className="odds-value">{odds && odds > 0 ? fmt(odds, 1) : "–"}</span>
      <span className="runner-chance">
        {chance ? (
          <>
            {chance < 0.01 ? "<1%" : `${Math.round(chance * 100)}%`}
            <i style={{ width: `${(chance / (maxChance || chance)) * 100}%` }} />
          </>
        ) : null}
      </span>
    </>
  );
}

/** Column headings for the race card. `forecast` renames odds to say so. */
export function RunnerTableHead({ forecast, numbered }: { forecast: boolean; numbered: boolean }) {
  const { t } = useI18n();
  return (
    <div className={`runner-head${numbered ? "" : " no-number"}`} aria-hidden="true">
      {numbered && <span>{t("race.colNumber")}</span>}
      <span>{t("race.colHorse")}</span>
      <span>{t(forecast ? "race.colForecast" : "race.colOdds")}</span>
      <span>{t("race.colChance")}</span>
      <span>{t("race.colMark")}</span>
    </div>
  );
}

export function RunnerRow(props: RunnerRowProps) {
  const { umaban, name, odds, jockey, chance, maxChance, mark, layout, bracketStripe } = props;

  if (layout === "race") {
    return (
      <>
        {bracketStripe}
        <span className="uma">{umaban}</span>
        <span className="runner-id">
          <span className="nm">{name || `#${umaban}`}</span>
          {jockey && <span className="runner-jockey">{jockey}</span>}
        </span>
        <OddsAndChance odds={odds} chance={chance} maxChance={maxChance} />
      </>
    );
  }

  // matrix: the builder's 2-line runner cell.
  return (
    <span className="mt-matrix-runner">
      {bracketStripe}
      <span className="mt-matrix-runner-name">{name || `#${umaban}`}</span>
      <span className="mt-matrix-runner-meta">
        <span className="mt-manual-horse-num">{umaban}</span>
        <span className="mt-manual-horse-odds">{odds > 0 ? `${odds.toFixed(1)}×` : "—"}</span>
        <RunnerMarkGlyph mark={mark ?? null} />
      </span>
    </span>
  );
}
