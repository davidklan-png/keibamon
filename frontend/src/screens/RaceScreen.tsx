// ============================================================================
// Race Screen — extracted from App.tsx (ADR-0007 Phase 5).
// Behavior-preserving move; no logic changes. Lists the live card, lets the
// user pick a race, seeds runners, and offers standard/refine CTAs.
// ============================================================================
import { useMemo, useState } from "react";
import { useI18n } from "../i18n";
import { winProbs, type Runner } from "../lib/fairvalue";
import type { Ticket } from "../lib/types";
import type { ImpressionMap } from "../lib/impressions";
import { impressionsByRace } from "../lib/impressions";
import { normalizeName } from "../lib/normalizeName";
import type { LiveSnapshot, LiveRace, LiveNominee } from "../api";
import { raceHasLiveOdds } from "../lib/mytickets-view";
import { FormPanel } from "./FormPanel";
import { TicketStudio } from "./TicketStudio";
import { RunnerMark } from "./RunnerMark";
import { NomineeList } from "./NomineeList";
import { RunnerRow } from "../components/RunnerRow";
import { BracketStripe } from "../components/BracketStripe";

// ---------------------------------------------------------------------------
// Grade ladder — one source for both the badge render and the popularScore
// sort key. Normalizes defensively: full-width → half-width (NFKC), uppercase,
// trim, then accept "G1"/"GI" (and the JRA roman Ⅰ/Ⅱ/Ⅲ that NFKC folds to
// I/II/III). Returns null for ungraded ("OP", "Listed", "") and for the dirt
// Jpn grades (JpnI/JpnII/JpnIII) — those are a different system and must not
// wear a turf-G badge.
//
// Casing: returns the CANONICAL "G1"/"G2"/"G3" form so it slots directly into
// the shared `.grade-chip grade-G1/G2/G3` CSS (same convention the roundup
// ReferenceScreen uses — single grade-chip system app-wide).
// ---------------------------------------------------------------------------
export function gradeClass(
  gradeLabel: string | null | undefined,
): "G1" | "G2" | "G3" | null {
  if (!gradeLabel) return null;
  const g = gradeLabel.normalize("NFKC").toUpperCase().trim();
  if (g === "G1" || g === "GI") return "G1";
  if (g === "G2" || g === "GII") return "G2";
  if (g === "G3" || g === "GIII") return "G3";
  return null;
}

export interface RaceScreenProps {
  runners: Runner[];
  /** The selected race's nominated horses, before numbers are drawn. */
  nominees?: LiveNominee[];
  raceLabel: string;
  snap: LiveSnapshot | null;
  snapError: string;
  selectedRaceDate: string;
  selectedRaceKey: string;
  onApplyRace: (r: LiveRace, fallbackDate?: string) => void;
  onStandard: () => void;
  raceStatus: string;
  /**
   * ADR-0011 Phase 2: the parent (App) owns the full impression store;
   * RaceScreen threads it + the store setter through to FormPanel, whose
   * HorseDrillView reads/writes marks directly. The drift chip uses the
   * open runner's current odds against the stored odds_when_marked.
   */
  raceId: string;
  impressions: ImpressionMap;
  /** Snapshot's heartbeat, stamped into each impression at mark time. */
  oddsSnapshotAt: string | null;
  /** App-level setter — FormPanel's HorseDrillView writes marks through this. */
  onSetImpressions: (next: ImpressionMap) => void;
  /**
   * ADR-0011 Phase 3a: per-point stake for the structural box views. Defaults
   * to 100 when absent (no stake-chooser UI in 3a). App passes style.unit.
   */
  unitStake?: number;
  /** Friend Interactions Phase 3 — Save/Share a structural ticket from the
   *  TicketStudio/FillGuide (threaded from App, which owns the race context). */
  onSaveTicket?: (ticket: Ticket) => void;
  onShareTicket?: (ticket: Ticket) => void;
}

export function RaceScreen(props: RaceScreenProps) {
  const { t, tFmt, lang } = useI18n();
  const {
    runners,
    nominees = [],
    raceLabel,
    snap,
    snapError,
    selectedRaceDate,
    selectedRaceKey,
    onApplyRace,
    onStandard,
    raceStatus,
    raceId,
    impressions,
    oddsSnapshotAt,
    onSetImpressions,
    unitStake,
    onSaveTicket,
    onShareTicket,
  } = props;

  // Milestone 4: which runner's form panel is open. null = closed.
  const [openUma, setOpenUma] = useState<string | null>(null);
  const openRunner = openUma ? runners.find((r) => r.uma === openUma) ?? null : null;

  // ADR-0016: which runner's inline mark strip is open. null = all closed.
  // Lifted to RaceScreen (not inside RunnerMark) so at most ONE row expands
  // at a time — the NetKeiba muscle-memory rhythm of tap-badge → pick mark →
  // strip collapses → next row.
  const [openMarkUma, setOpenMarkUma] = useState<string | null>(null);

  // ADR-0011 Phase 3a/3b: structural ticket-studio modal. `boxOpen` mounts the
  // shared TicketStudio (SetFamilyView + FormationView + WheelView + FillGuide).
  // The marked set + anchor are derived from the impression store: horses
  // carrying anchor/like/priceHorse marks form the set; the anchor mark is the
  // wheel axis (WheelView omitted when no anchor exists).
  const [boxOpen, setBoxOpen] = useState(false);
  const stake = unitStake ?? 100;

  // Derive the marked set + anchor from the impression store for the active
  // race. Mirrors App.deriveIntuitionRecord: normalize runner name → horse_key
  // → look up the mark. Only the "include" marks (anchor/like/priceHorse) form
  // the set; avoid/distrust are excluded by design.
  const { markedSet, anchorUma } = useMemo(() => {
    if (!raceId) return { markedSet: [] as string[], anchorUma: null as string | null };
    const byHorseKey = impressionsByRace(impressions, raceId);
    const out: string[] = [];
    let anchor: string | null = null;
    for (const r of runners) {
      const hk = normalizeName(r.name);
      if (!hk) continue;
      const imp = byHorseKey[hk];
      if (!imp) continue;
      if (
        imp.mark === "anchor" ||
        imp.mark === "like" ||
        imp.mark === "priceHorse"
      ) {
        out.push(r.uma);
        if (imp.mark === "anchor") anchor = r.uma;
      }
    }
    return { markedSet: out, anchorUma: anchor };
  }, [raceId, impressions, runners]);

  // De-vigged probs + full uma list for the box views. Derived locally so the
  // SetFamilyView doesn't depend on App's lifted state.
  const { p } = useMemo(() => winProbs(runners), [runners]);
  const allUmas = useMemo(() => runners.map((r) => r.uma), [runners]);
  const hasMarket = runners.some((r) => r.odds > 0);

  // Race-first UX: list EVERY race in the snapshot, including registered races
  // that haven't finalized entries. A 0-runner registered race is OPENABLE
  // (tapping it sets it as the selected race and surfaces a "roster pending"
  // state in the runners section) but stays visually gray + "not yet
  // playable" — the build-tickets CTAs stay disabled at <2 runners. This
  // replaces the earlier "dead tile" behavior (disabled + non-tappable).
  const cardRaces = snap?.races || [];
  const isBlank = (r: LiveRace) =>
    (r.runners || []).length === 0 && (r.nominees || []).length === 0;
  const fallbackDate = snap?.meta?.date ?? "";
  const dateFor = (race: LiveRace) => race.date ?? fallbackDate;
  const keyFor = (race: LiveRace) =>
    `${dateFor(race)}|${race.venue ?? ""}|${race.race_no}|${race.name ?? ""}`;
  const dateOptions = Array.from(new Set(cardRaces.map(dateFor)));
  const activeDate = dateOptions.includes(selectedRaceDate)
    ? selectedRaceDate
    : dateOptions[0] || "";
  const racesForDate = cardRaces.filter((r) => dateFor(r) === activeDate);
  const activeRaceKey = racesForDate.some((r) => keyFor(r) === selectedRaceKey)
    ? selectedRaceKey
    : racesForDate.length > 0
      ? keyFor(racesForDate[0])
      : "";
  const popularRaces = [...racesForDate]
    .sort((a, b) => popularScore(b) - popularScore(a))
    .slice(0, Math.min(4, racesForDate.length));
  const racesByVenue = racesForDate.reduce<Map<string, LiveRace[]>>((acc, r) => {
    const venue = r.venue || "-";
    const list = acc.get(venue) || [];
    list.push(r);
    acc.set(venue, list);
    return acc;
  }, new Map());
  const pending = raceStatus === "registered";
  const preDraw = runners.length === 0 && nominees.length > 0;

  function dateLabel(date: string): string {
    if (!date) return t("race.raceDay");
    const normalized = /^\d{8}$/.test(date)
      ? `${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6, 8)}`
      : date;
    const parsed = new Date(`${normalized}T00:00:00`);
    if (Number.isNaN(parsed.getTime())) return date;
    return new Intl.DateTimeFormat(lang === "ja" ? "ja-JP" : "en-US", {
      month: "short",
      day: "numeric",
      weekday: "short",
    }).format(parsed);
  }

  function statusLabel(race: LiveRace): string {
    const status = race.status ?? (raceHasLiveOdds(race) ? "open" : "registered");
    if (status === "result") return t("race.statusResult");
    if (status === "open") return t("race.statusOpen");
    return t("race.statusRegistered");
  }

  function popularScore(race: LiveRace): number {
    const name = race.name || "";
    const gc = gradeClass(race.grade_label);
    const gradeLike =
      /(g1|g2|g3|gⅠ|gⅡ|gⅢ|gi|gii|giii|ＧⅠ|ＧⅡ|ＧⅢ|重賞|ステークス|カップ|杯|賞|記念|derby|oaks|cup|stakes|kinen|sho|hai|takarazuka|arima|yasuda|tenno|japan cup)/i.test(
        name,
      );
    return (
      (gc === "G1" ? 300 : gc === "G2" ? 240 : gc === "G3" ? 220 : 0) +
      (gradeLike ? 100 : 0) +
      (race.race_no >= 10 ? 30 : 0) +
      (raceHasLiveOdds(race) ? 10 : 0) +
      Math.min(race.race_no, 12)
    );
  }

  function raceTitle(race: LiveRace): string {
    return race.name || `Race ${race.race_no}`;
  }

  function RaceMeta({ race }: { race: LiveRace }) {
    const runnerCount = race.runners?.length || 0;
    const nomineeCount = race.nominees?.length || 0;
    const surfDist =
      race.surface || race.distance_m
        ? `${race.surface ?? "-"}${race.distance_m ? ` ${race.distance_m}m` : ""}`
        : null;
    return (
      <span className="race-meta">
        {race.venue || "-"} · R{race.race_no}
        {surfDist ? ` · ${surfDist}` : ""} ·{" "}
        {runnerCount > 0 ? (
          tFmt("race.runnersCount", { count: runnerCount })
        ) : nomineeCount > 0 ? (
          tFmt("race.nomineesCount", { count: nomineeCount })
        ) : (
          <span className="entries-pending-chip">{t("race.entriesPending")}</span>
        )}
      </span>
    );
  }

  function GradeBadge({ race }: { race: LiveRace }) {
    const gc = gradeClass(race.grade_label);
    if (!gc) return null;
    return <span className={`grade-chip grade-${gc}`}>{gc}</span>;
  }

  return (
    <>
      <section className="section">
        <div className="section-title">
          <h2>{t("race.title")}</h2>
          <small>{t("race.hint")}</small>
        </div>
        {cardRaces.length > 0 ? (
          <div className="race-selector">
            <div className="selector-block">
              <div className="selector-label">{t("race.date")}</div>
              <div className="date-chips" role="listbox" aria-label={t("race.date")}>
                {dateOptions.map((date) => {
                  const firstForDate = [...cardRaces]
                    .filter((r) => dateFor(r) === date)
                    .sort((a, b) => popularScore(b) - popularScore(a))[0];
                  return (
                    <button
                      key={date || "race-day"}
                      className={`date-chip ${activeDate === date ? "on" : ""}`}
                      onClick={() => {
                        // Always apply: the active date follows the selected
                        // race, so skipping a race without runners made the
                        // whole date unreachable until its draw.
                        if (firstForDate) onApplyRace(firstForDate, fallbackDate);
                      }}
                      role="option"
                      aria-selected={activeDate === date}
                    >
                      {dateLabel(date)}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="selector-block">
              <div className="selector-label">{t("race.popular")}</div>
              <div className="popular-races">
                {popularRaces.map((r) => {
                  const selected = keyFor(r) === activeRaceKey;
                  const pending = isBlank(r);
                  return (
                    <button
                      key={keyFor(r)}
                      className={`race-card ${selected ? "on" : ""} ${pending ? "is-pending" : ""}`}
                      onClick={() => onApplyRace(r, fallbackDate)}
                    >
                      <span className="race-card-top">
                        <span className="race-card-id">
                          <GradeBadge race={r} />
                          R{r.race_no}
                        </span>
                        <span>{statusLabel(r)}</span>
                      </span>
                      <strong>{raceTitle(r)}</strong>
                      <RaceMeta race={r} />
                    </button>
                  );
                })}
              </div>
            </div>

            <details className="all-races">
              <summary>{t("race.allRaces")}</summary>
              <div className="venue-groups">
                {Array.from(racesByVenue.entries()).map(([venue, races]) => (
                  <div className="venue-group" key={venue}>
                    <div className="venue-name">{venue}</div>
                    <div className="race-list">
                      {[...races]
                        .sort((a, b) => a.race_no - b.race_no)
                        .map((r) => {
                          const pending = isBlank(r);
                          return (
                            <button
                              key={keyFor(r)}
                              className={`race-row ${keyFor(r) === activeRaceKey ? "on" : ""} ${pending ? "is-pending" : ""}`}
                              onClick={() => onApplyRace(r, fallbackDate)}
                            >
                              <span className="race-row-no">
                                <GradeBadge race={r} />
                                R{r.race_no}
                              </span>
                              <span className="race-row-name">{raceTitle(r)}</span>
                              <span className="race-row-status">{statusLabel(r)}</span>
                            </button>
                          );
                        })}
                    </div>
                  </div>
                ))}
              </div>
            </details>
          </div>
        ) : (
          <p className="empty live-empty">{t("race.noLive")}</p>
        )}
        <div className="race-actions">
          <div className="selected-race">
            <span>{t("race.selected")}</span>
            <strong>{raceLabel}</strong>
          </div>
        </div>
        {snapError && (
          <p className="hint" style={{ color: "var(--warn)" }}>
            {t("race.liveUnavailable")}
          </p>
        )}
      </section>

      {pending && (
        <p className="pending-banner">
          {t(preDraw ? "race.preDrawBanner" : "race.pendingBanner")}
        </p>
      )}

      <section className={`section ${pending && !preDraw ? "is-pending" : ""}`}>
        <div className="section-title">
          <h2>{t(preDraw ? "race.nominees" : "race.runners")}</h2>
          <small>
            {t(preDraw ? "race.forecastOdds" : "race.oddsLabel")}
            {(preDraw || runners.length > 0) && ` · ${t("form.tapHint")}`}
          </small>
        </div>
        {preDraw ? (
          <NomineeList
            key={raceId}
            raceId={raceId}
            nominees={nominees}
            impressions={impressions}
            onSetImpressions={onSetImpressions}
            oddsSnapshotAt={oddsSnapshotAt}
          />
        ) : runners.length === 0 ? (
          // 0-runner state: a registered race with entries not yet declared
          // shows the "roster pending" copy; manual entry mode shows the
          // "add runners" hint. Both are non-fatal — the user lands on a
          // meaningful next step instead of an unexplained blank panel.
          <p className="empty">
            {pending ? t("race.rosterPending") : t("tickets.noRunners")}
          </p>
        ) : (
          <>
            {openRunner && (
              <FormPanel
                raceId={raceId}
                horse={{
                  umaban: Number(openRunner.uma),
                  name: openRunner.name ?? "",
                  jockeyId: openRunner.jockey_id ?? null,
                  jockeyName: openRunner.jockey_name ?? null,
                }}
                // currentOdds feeds the drift chip: the runner's live win_odds
                // (or est when registered) compared against the stored
                // odds_when_marked. HorseDrillView writes marks directly into
                // the store via onSetImpressions, stamping umaban + odds context.
                currentOdds={openRunner.odds > 0 ? openRunner.odds : null}
                impressions={impressions}
                onSetImpressions={onSetImpressions}
                oddsSnapshotAt={oddsSnapshotAt}
                onClose={() => setOpenUma(null)}
                onReturnToTickets={() => {
                  // Close the panel AND route to tickets so the
                  // research→tickets return path is explicit. onStandard
                  // generates default tickets and setSteps to "tickets".
                  setOpenUma(null);
                  onStandard();
                }}
              />
            )}
            <div className="runners">
              {runners.map((r) => {
                const isOpen = openUma === r.uma;
                // ADR-0016: derive this row's mark for the at-a-glance
                // highlight (anchor wears a subtle row tint). Same lookup
                // path RunnerMark uses internally.
                const byHorseKey = impressionsByRace(impressions, raceId);
                const hk = normalizeName(r.name);
                const rowMark = hk ? byHorseKey[hk]?.mark ?? null : null;
                const rowCls = `runner-row${rowMark === "anchor" ? " is-anchor" : ""}${
                  rowMark ? ` has-mark` : ""
                }`;
                return (
                  <div key={r.uma} className={rowCls}>
                    <button
                      type="button"
                      className={`runner runner-tappable ${isOpen ? "on" : ""}`}
                      onClick={() => setOpenUma(isOpen ? null : r.uma)}
                      aria-pressed={isOpen}
                    >
                      <RunnerRow
                        layout="race"
                        umaban={r.uma}
                        name={r.name ?? null}
                        odds={r.odds}
                        oddsPending={pending}
                        bracketStripe={<BracketStripe gate={r.gate} />}
                      />
                    </button>
                    <RunnerMark
                      raceId={raceId}
                      horseName={r.name ?? ""}
                      umaban={Number(r.uma)}
                      odds={r.odds > 0 ? r.odds : null}
                      oddsSnapshotAt={oddsSnapshotAt}
                      impressions={impressions}
                      onSetImpressions={onSetImpressions}
                      isOpen={openMarkUma === r.uma}
                      onOpenChange={setOpenMarkUma}
                    />
                  </div>
                );
              })}
            </div>
          </>
        )}
      </section>

      <button
        className="btn primary"
        style={{ width: "100%" }}
        disabled={runners.length < 2}
        onClick={onStandard}
      >
        {t("race.standardCta")}
      </button>
      <p className="hint" style={{ textAlign: "center", marginTop: 8 }}>
        {t(preDraw ? "race.preDrawHint" : "race.standardHint")}
      </p>
      {/* ADR-0011 Phase 3a: "Box these N horses" — appears only when the user
          has marked ≥2 include horses (anchor/like/priceHorse) AND a market
          exists. Opens the SetFamilyView modal (Option A); tapping a box row
          opens the FillGuide (Option B) as a second layer. */}
      {markedSet.length >= 2 && hasMarket && (
        <button
          className="btn gold"
          data-testid="studio-cta"
          style={{ width: "100%", marginTop: 8 }}
          onClick={() => setBoxOpen(true)}
        >
          {tFmt("setFamily.boxThese", { n: markedSet.length })}
        </button>
      )}

      {/* TicketStudio modal — shared surface (SetFamilyView + FormationView +
          WheelView + FillGuide). A second layer (FillGuide) mounts inside the
          studio when a row is tapped. */}
      {boxOpen && (
        <TicketStudio
          markedSet={markedSet}
          anchorUma={anchorUma}
          runners={runners}
          p={p}
          allUmas={allUmas}
          unitStake={stake}
          title={tFmt("setFamily.boxThese", { n: markedSet.length })}
          onClose={() => setBoxOpen(false)}
          onSave={onSaveTicket}
          onShare={onShareTicket}
        />
      )}
    </>
  );
}
