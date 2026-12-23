// ADR-0021 charts: what they claim must match the numbers they are given.
import { beforeEach, describe, expect, it } from "vitest";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { setLang } from "../i18n";
import { MarketShape } from "./MarketShape";
import { FinishChart, RateBars } from "./FormCharts";
import { OddsAndChance } from "./RunnerRow";
import type { FormRecentFinish } from "../api";

beforeEach(() => setLang("en"));
const chances = (ps: number[]) => ps.map((p, i) => ({ key: String(i), label: `H${i}`, p }));
const run = (finish_position: number | null, field_size: number | null, race_date: string) =>
  ({ finish_position, field_size, race_date }) as FormRecentFinish;

describe("MarketShape", () => {
  it("states the top-three share whatever order the runners come in", () => {
    const html = renderToStaticMarkup(<MarketShape chances={chances([0.05, 0.3, 0.1, 0.25, 0.2, 0.1])} />);
    expect(html).toContain("Top three hold 75% of the market");
    expect(html.match(/class="top /g)).toHaveLength(3);
  });
  it("says forecast when the odds are one", () => {
    const html = renderToStaticMarkup(<MarketShape forecast chances={chances([0.2, 0.2, 0.2, 0.2, 0.2])} />);
    expect(html).toContain("of the forecast");
  });
  it("draws nothing without enough priced runners", () => {
    expect(renderToStaticMarkup(<MarketShape chances={chances([0.6, 0.4, 0, 0, 0, 0])} />)).toBe("");
  });
});

describe("FinishChart", () => {
  it("runs oldest to newest and skips runs with no finish", () => {
    const html = renderToStaticMarkup(
      <FinishChart
        finishes={[run(2, 18, "2026-11-29"), run(null, 16, "2026-11-01"), run(9, 12, "2026-06-14")]}
        formatDate={(s) => s ?? ""}
      />,
    );
    expect(html).toContain('aria-label="2026-06-14: 9 of 12, 2026-11-29: 2 of 18"');
    expect(html.match(/<circle/g)).toHaveLength(2);
    expect(html.match(/fc-dot placed/g)).toHaveLength(1);
  });
});

describe("RateBars", () => {
  it("splits the bar into wins and second-or-third, out of all starts", () => {
    const html = renderToStaticMarkup(
      <RateBars
        rows={[
          { key: "t", label: "turf", split: { starts: 10, wins: 2, top3: 5, win_pct: 0.2, top3_pct: 0.5 } },
          { key: "d", label: "dirt", split: { starts: 0, wins: 0, top3: 0, win_pct: null, top3_pct: null } },
        ]}
      />,
    );
    expect(html).toContain('class="win" style="width:20%"');
    expect(html).toContain('class="placed" style="width:30%"');
    expect(html).not.toContain("dirt");
  });
});

describe("OddsAndChance", () => {
  it("scales the bar to the favourite and never prints 0%", () => {
    expect(renderToStaticMarkup(<OddsAndChance odds={8} chance={0.1} maxChance={0.2} />)).toContain("width:50%");
    expect(renderToStaticMarkup(<OddsAndChance odds={300} chance={0.002} maxChance={0.2} />)).toContain("&lt;1%");
    expect(renderToStaticMarkup(<OddsAndChance odds={0} />)).toContain("–");
  });
});
