// ============================================================================
// FormCharts — a horse's recent finishes and its rates by condition (ADR-0021).
//
// FinishChart: one column per run, oldest to newest. The pale track is the size
// of the field and the dot is where the horse finished in it, so 5th of 18 and
// 5th of 7 stop looking alike. The list under the chart holds the exact values.
//
// RateBars: win and top-three rate per condition as one bar on a 0-100% scale.
// ============================================================================
import { useI18n } from "../i18n";
import type { FormRecentFinish, FormSplit } from "../api";

const W = 340;
const TOP = 18; // room for the finish label above a winner's dot
const PLOT = 92;
const AXIS = 32;

export function FinishChart({
  finishes,
  formatDate,
}: {
  /** Newest first, as the API returns them. */
  finishes: FormRecentFinish[];
  formatDate: (s: string | null | undefined) => string;
}) {
  const { t, tFmt } = useI18n();
  const runs = finishes
    .filter((f) => (f.finish_position ?? 0) > 0)
    .slice(0, 8)
    .reverse();
  if (runs.length < 2) return null;

  const deepest = Math.max(...runs.map((r) => Math.max(r.field_size ?? 0, r.finish_position ?? 0)));
  const col = W / runs.length;
  const x = (i: number) => col * (i + 0.5);
  const y = (pos: number) => TOP + ((pos - 1) / Math.max(deepest - 1, 1)) * PLOT;
  const line = runs.map((r, i) => `${i ? "L" : "M"}${x(i)} ${y(r.finish_position as number)}`).join(" ");
  const summary = runs
    .map((r) =>
      tFmt("form.finishAria", {
        date: formatDate(r.race_date || r.available_at),
        pos: r.finish_position as number,
        field: r.field_size ?? "-",
      }),
    )
    .join(", ");

  return (
    <figure className="finish-chart">
      <svg viewBox={`0 0 ${W} ${TOP + PLOT + AXIS}`} role="img" aria-label={summary}>
        {runs.map((r, i) =>
          r.field_size ? (
            <line key={i} className="fc-field" x1={x(i)} x2={x(i)} y1={y(1)} y2={y(r.field_size)} />
          ) : null,
        )}
        <path className="fc-line" d={line} />
        {runs.map((r, i) => {
          const pos = r.finish_position as number;
          return (
            <g key={i}>
              <circle className={pos <= 3 ? "fc-dot placed" : "fc-dot"} cx={x(i)} cy={y(pos)} r={5} />
              <text className="fc-pos" x={x(i)} y={y(pos) - 9}>
                {pos}
              </text>
              <text className="fc-date" x={x(i)} y={TOP + PLOT + 17}>
                {formatDate(r.race_date || r.available_at)}
              </text>
              {r.grade_label && (
                <text className="fc-grade" x={x(i)} y={TOP + PLOT + 30}>
                  {r.grade_label}
                </text>
              )}
            </g>
          );
        })}
      </svg>
      <figcaption>{t("form.finishNote")}</figcaption>
    </figure>
  );
}

export function RateBars({ rows }: { rows: { key: string; label: string; split: FormSplit }[] }) {
  const { t, tFmt } = useI18n();
  const shown = rows.filter((r) => r.split?.starts);
  if (shown.length === 0) return null;
  return (
    <div className="rate-bars">
      <div className="rate-legend" aria-hidden="true">
        <span className="win">{t("form.rateWin")}</span>
        <span className="placed">{t("form.ratePlaced")}</span>
      </div>
      {shown.map(({ key, label, split }) => {
        const win = (split.wins / split.starts) * 100;
        const top3 = (split.top3 / split.starts) * 100;
        return (
          <div className="rate-row" key={key}>
            <span className="rate-label">{label}</span>
            <span className="rate-track" aria-hidden="true">
              <i className="win" style={{ width: `${win}%` }} />
              <i className="placed" style={{ width: `${top3 - win}%` }} />
            </span>
            <span className="rate-value">
              {tFmt("form.recordChip", { wins: split.wins, starts: split.starts })}
              <span className="sr-only"> · {tFmt("form.rateAria", { win: Math.round(win), top3: Math.round(top3) })}</span>
            </span>
          </div>
        );
      })}
    </div>
  );
}
