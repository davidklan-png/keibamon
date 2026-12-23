// ============================================================================
// NomineeList — the field before the draw (ADR-0020).
//
// Horses are nominated days before they get a number, so rows are keyed by name
// and show no 馬番. Form lookup and marks work (both are keyed by horse name, and
// marks carry over once the numbered card lands); ticket building does not.
// ============================================================================
import { useMemo, useState } from "react";
import { useI18n } from "../i18n";
import type { LiveNominee } from "../api";
import { getImpression, type ImpressionMap } from "../lib/impressions";
import { fmt } from "../lib/format";
import { winProbs } from "../lib/fairvalue";
import { MarketShape } from "../components/MarketShape";
import { OddsAndChance, RunnerTableHead } from "../components/RunnerRow";
import { FormPanel } from "./FormPanel";
import { RunnerMark } from "./RunnerMark";

export interface NomineeListProps {
  raceId: string;
  nominees: LiveNominee[];
  impressions: ImpressionMap;
  onSetImpressions: (next: ImpressionMap) => void;
  oddsSnapshotAt: string | null;
}

export function NomineeList(props: NomineeListProps) {
  const { t } = useI18n();
  const { raceId, nominees, impressions, onSetImpressions, oddsSnapshotAt } = props;
  const [openName, setOpenName] = useState<string | null>(null);
  const [openMark, setOpenMark] = useState<string | null>(null);
  const open = nominees.find((n) => n.name === openName) ?? null;
  const p = useMemo(
    () => winProbs(nominees.map((n) => ({ uma: n.name, odds: n.win_odds_est ?? 0 }))).p,
    [nominees],
  );
  const maxChance = Math.max(0, ...Object.values(p));

  return (
    <>
      {open && (
        <FormPanel
          raceId={raceId}
          horse={{
            umaban: null,
            name: open.name,
            jockeyId: open.jockey_id ?? null,
            jockeyName: open.jockey_name ?? null,
          }}
          currentOdds={open.win_odds_est ?? null}
          impressions={impressions}
          onSetImpressions={onSetImpressions}
          oddsSnapshotAt={oddsSnapshotAt}
          onClose={() => setOpenName(null)}
        />
      )}
      <MarketShape
        forecast
        chances={nominees.map((n) => ({ key: n.name, label: n.name, p: p[n.name] ?? 0 }))}
      />
      <RunnerTableHead forecast numbered={false} />
      <div className="runners">
        {nominees.map((n) => {
          const mark = getImpression(impressions, raceId, n.name)?.mark ?? null;
          const isOpen = openName === n.name;
          return (
            <div
              key={n.name}
              className={`runner-row${mark === "anchor" ? " is-anchor" : ""}${mark ? " has-mark" : ""}`}
            >
              <button
                type="button"
                className={`runner runner-tappable runner-nominee ${isOpen ? "on" : ""}`}
                onClick={() => setOpenName(isOpen ? null : n.name)}
                aria-pressed={isOpen}
              >
                <span className="runner-id">
                  <span className="nm">{n.name}</span>
                  <span className="runner-jockey">
                    {n.jockey_name || t("race.jockeyUndecided")}
                    {n.carried_weight_kg ? <span>{fmt(n.carried_weight_kg, 1)}kg</span> : null}
                  </span>
                </span>
                <OddsAndChance odds={n.win_odds_est} chance={p[n.name]} maxChance={maxChance} />
              </button>
              <RunnerMark
                raceId={raceId}
                horseName={n.name}
                umaban={null}
                rowKey={n.name}
                odds={n.win_odds_est ?? null}
                oddsSnapshotAt={oddsSnapshotAt}
                impressions={impressions}
                onSetImpressions={onSetImpressions}
                isOpen={openMark === n.name}
                onOpenChange={setOpenMark}
              />
            </div>
          );
        })}
      </div>
    </>
  );
}
