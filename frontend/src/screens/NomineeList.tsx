// ============================================================================
// NomineeList — the field before the draw (ADR-0020).
//
// Horses are nominated days before they get a number, so rows are keyed by name
// and show no 馬番. Form lookup and marks work (both are keyed by horse name, and
// marks carry over once the numbered card lands); ticket building does not.
// ============================================================================
import { useState } from "react";
import { useI18n } from "../i18n";
import type { LiveNominee } from "../api";
import { getImpression, type ImpressionMap } from "../lib/impressions";
import { fmt } from "../lib/format";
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
                <span>
                  <span className="nm">{n.name}</span>
                  <span className="nominee-jockey">
                    {n.jockey_name || t("race.jockeyUndecided")}
                    {n.carried_weight_kg ? ` · ${fmt(n.carried_weight_kg, 1)}kg` : ""}
                  </span>
                  {n.win_odds_est ? (
                    <span className="odds-line">
                      <span className="odds-value">{fmt(n.win_odds_est, 1)}</span>
                      <span className="pc">{t("race.estOdds")}</span>
                    </span>
                  ) : null}
                </span>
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
