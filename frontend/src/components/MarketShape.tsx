// ============================================================================
// MarketShape — how concentrated the betting is, in one bar (ADR-0021).
//
// One segment per runner, widest first, sized by the win chance the odds imply
// once takeout is removed (winProbs). The top three are shaded; everyone else
// is neutral. It answers "is this race open or not?" before the user reads a
// single price. The runner list below is the exact-values view.
//
// Descriptive only: it restates the market, it does not rate the runners.
// ============================================================================
import { useI18n } from "../i18n";

export interface MarketShapeProps {
  /** De-vigged win chances (0..1), any order. */
  chances: { key: string; label: string; p: number }[];
  /** True when the odds are a forecast rather than live prices. */
  forecast?: boolean;
}

export function MarketShape({ chances, forecast = false }: MarketShapeProps) {
  const { t, tFmt } = useI18n();
  const ranked = chances.filter((c) => c.p > 0).sort((a, b) => b.p - a.p);
  // With four or fewer priced runners a "top three" share says nothing.
  if (ranked.length < 5) return null;
  const top3 = Math.round(ranked.slice(0, 3).reduce((s, c) => s + c.p, 0) * 100);
  const headline = tFmt(forecast ? "race.shapeForecast" : "race.shapeMarket", { pct: top3 });

  return (
    <figure className="market-shape">
      <figcaption>
        <strong>{headline}</strong>
        <span>{t("race.shapeNote")}</span>
      </figcaption>
      <div className="market-shape-bar" role="img" aria-label={headline}>
        {ranked.map((c, i) => (
          <span
            key={c.key}
            className={i < 3 ? `top top-${i + 1}` : ""}
            style={{ flexGrow: c.p }}
            title={`${c.label} ${Math.round(c.p * 100)}%`}
          />
        ))}
      </div>
    </figure>
  );
}
