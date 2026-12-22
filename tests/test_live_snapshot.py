"""Tests for the ADR-0006 registration-exposure feed.

Pins the contract the app renders against:
  - a race with entries but no live odds is ``registered`` (grayed), and its
    estimated odds survive into ``win_odds_est``;
  - the moment a live price exists the race flips to ``open`` and the estimate
    is dropped (the app must distinguish a real price from a guess);
  - the estimated-odds parser captures a rendered number but returns ``None``
    for netkeiba's ``---.-`` placeholder (the real captured shutuba page) -- we
    never fabricate an estimate.
"""
from __future__ import annotations

from pathlib import Path

from keibamon_core.adapters.netkeiba_entries import (
    parse_entries_payload,
    parse_nominees_payload,
    parse_race_condition,
)
from keibamon_core.live.snapshot import (
    build_live_snapshot,
    build_race,
    build_runner,
    merge_entries_and_odds,
)
from keibamon_core.polling.netkeiba import parse_win_odds_by_key

FIXTURES = Path(__file__).parent / "fixtures" / "netkeiba"


def _load_expose_live():
    """tools/ is not a package -- load expose_live by path (same pattern as
    test_publish_d1)."""
    import importlib.util
    import sys

    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root / "tools" / "jravan"))  # for publish_d1
    spec = importlib.util.spec_from_file_location(
        "expose_live", root / "tools" / "jravan" / "expose_live.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_runner_registered_keeps_estimate_only():
    r = build_runner({"umaban": 3, "name": "X", "est_odds": 4.2})
    assert r["win_odds"] is None
    assert r["win_odds_est"] == 4.2
    assert r["odds_is_live"] is False


def test_runner_live_drops_estimate():
    r = build_runner({"umaban": 3, "name": "X", "win_odds": 3.1, "est_odds": 4.2})
    assert r["win_odds"] == 3.1
    assert r["win_odds_est"] is None  # never show a guess next to a real price
    assert r["odds_is_live"] is True


def test_runner_rejects_impossible_odds():
    assert build_runner({"umaban": 1, "win_odds": 0.4})["win_odds"] is None
    assert build_runner({"umaban": 1, "est_odds": "x"})["win_odds_est"] is None


def test_race_status_registered_then_open_then_result():
    reg = build_race({"race_no": 1, "runners": [{"umaban": 1, "est_odds": 5.0}]})
    assert reg["status"] == "registered"

    opened = build_race(
        {"race_no": 1, "runners": [{"umaban": 1, "win_odds": 5.0}]}
    )
    assert opened["status"] == "open"

    done = build_race(
        {"race_no": 1, "result": {"win": 1}, "runners": [{"umaban": 1, "win_odds": 5.0}]}
    )
    assert done["status"] == "result"


def test_build_race_passes_surface_and_distance_through():
    """Item 3: surface + distance_m from discover_card's RaceList_ItemLong
    cell must round-trip build_race so the app can render them on cards."""
    turf = build_race(
        {
            "race_no": 11,
            "surface": "turf",
            "distance_m": 2200,
            "runners": [{"umaban": 1, "win_odds": 5.0}],
        }
    )
    assert turf["surface"] == "turf"
    assert turf["distance_m"] == 2200

    # Absent fields degrade to None — older snapshots without these stay readable.
    legacy = build_race({"race_no": 1, "runners": [{"umaban": 1}]})
    assert legacy["surface"] is None
    assert legacy["distance_m"] is None


def test_snapshot_counts_and_sort():
    snap = build_live_snapshot(
        [
            {
                "date": "20260621",
                "race_no": 2,
                "venue": "Tokyo",
                "grade_label": "G3",
                "runners": [{"umaban": 1, "win_odds": 3.0}],
            },
            {
                "date": "20260621",
                "race_no": 1,
                "venue": "Tokyo",
                "runners": [{"umaban": 1, "est_odds": 9.0}],
            },
        ],
        date="20260621",
    )
    assert snap["meta"]["counts"]["total"] == 2
    assert snap["meta"]["counts"]["registered"] == 1
    assert snap["meta"]["counts"]["open"] == 1
    # by_venue is the partial-publish guard's signal: {date|venue: count}.
    assert snap["meta"]["counts"]["by_venue"] == {"20260621|Tokyo": 2}
    assert snap["meta"]["status"] == "live"  # at least one open
    # sorted by (venue, race_no): R1 (registered) before R2 (open)
    assert [r["race_no"] for r in snap["races"]] == [1, 2]
    assert snap["races"][1]["date"] == "20260621"
    assert snap["races"][1]["grade_label"] == "G3"


def test_empty_day_is_standby():
    snap = build_live_snapshot([], date="20260621")
    assert snap["meta"]["status"] == "standby"
    assert snap["races"] == []


def test_merge_entries_and_odds_by_umaban():
    entries = [
        {"horse_number": 1, "horse_name": "A", "est_odds": 4.0,
         "jockey_id": "05201", "jockey_name": "Takeshi"},
        {"horse_number": 2, "horse_name": "B", "est_odds": None},
    ]
    merged = merge_entries_and_odds(entries, {1: 2.8})
    # Milestone-4 form panel: jockey id + name ride along (option-a JOCKEY GAP).
    # Gate (wakuban) rides along too — None until the entries scrape parses one.
    assert merged[0] == {"umaban": 1, "name": "A", "win_odds": 2.8, "est_odds": 4.0,
                         "jockey_id": "05201", "jockey_name": "Takeshi", "gate": None}
    assert merged[1] == {"umaban": 2, "name": "B", "win_odds": None, "est_odds": None,
                         "jockey_id": None, "jockey_name": None, "gate": None}


def test_build_runner_passes_jockey_through():
    """build_runner carries jockey_id/jockey_name so the form panel can look up
    jockey history by id. None when absent (legacy/manual runners)."""
    r = build_runner({"umaban": 3, "name": "X", "jockey_id": "05201", "jockey_name": "Y"})
    assert r["jockey_id"] == "05201"
    assert r["jockey_name"] == "Y"
    bare = build_runner({"umaban": 3, "name": "X"})
    assert bare["jockey_id"] is None
    assert bare["jockey_name"] is None


def test_jockey_name_extracted_from_shutuba_row():
    """The shutuba parser pulls the jockey NAME (anchor text) alongside the id;
    it lives only in the in-memory entry dict (silver keeps jockey_id only)."""
    row = (
        '<tr class="HorseList" id="tr_1">'
        '<td class="Umaban1 Txt_C">1</td>'
        '<td class="Jockey"><a href="https://db.netkeiba.com/jockey/result/recent/05201/">武 豊</a></td>'
        "</tr>"
    )
    runners = parse_entries_payload(row, "202605030611")
    assert len(runners) == 1
    assert runners[0]["jockey_id"] == "05201"
    assert runners[0]["jockey_name"] == "武 豊"


def test_est_odds_parser_returns_none_for_placeholder():
    """The real captured shutuba page shows '---.-' placeholders pre-open."""
    html = (FIXTURES / "shutuba_202605030611.html").read_text(encoding="utf-8")
    runners = parse_entries_payload(html, "202605030611")
    assert len(runners) >= 8  # real card parsed
    assert all(r["est_odds"] is None for r in runners)  # all placeholders


def _jst(*a):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime(*a, tzinfo=ZoneInfo("Asia/Tokyo"))


def test_plan_cycle_register_runs_every_non_race_day():
    """The 2026-12-22 bug: a Tuesday showed last Sunday's results because the
    register window only opened Thu/Fri."""
    plan = _load_expose_live().plan_cycle
    dates, _ = plan(_jst(2026, 12, 22, 16), "register", {"20261220"})
    assert dates[0] == "20261222" and "20261227" in dates and len(dates) == 8


def test_plan_cycle_keeps_results_up_the_morning_after():
    plan = _load_expose_live().plan_cycle
    assert plan(_jst(2026, 12, 21, 9), "register", {"20261220"})[0] is None
    assert plan(_jst(2026, 12, 21, 12), "register", {"20261220"})[0] is not None


def test_plan_cycle_race_days_come_from_the_card_not_the_weekday():
    plan = _load_expose_live().plan_cycle
    known = {"20270104", "20270105"}  # Mon + Tue: the New Year cards
    assert plan(_jst(2027, 1, 4, 10), "race", known)[0] == ["20270104", "20270105"]
    assert plan(_jst(2027, 1, 5, 10), "race", known)[0] == ["20270105"]
    # ... and the weekend before them has no racing, so register keeps going.
    assert plan(_jst(2027, 1, 2, 10), "race", known)[0] is None
    assert "20270104" in plan(_jst(2027, 1, 2, 10), "register", known)[0]


def test_plan_cycle_windows_never_share_a_race_day():
    plan = _load_expose_live().plan_cycle
    known = {"20261226", "20261227"}
    for hour in range(24):
        now = _jst(2026, 12, 26, hour)
        assert plan(now, "register", known)[0] is None
        assert (plan(now, "race", known)[0] is not None) is (9 <= hour < 19)
    assert plan(_jst(2026, 12, 26, 10), "race", known)[0] == ["20261226", "20261227"]
    assert plan(_jst(2026, 12, 27, 10), "race", known)[0] == ["20261227"]


def test_plan_cycle_without_history_assumes_a_normal_weekend():
    plan = _load_expose_live().plan_cycle
    assert plan(_jst(2026, 6, 20, 10), "race", set())[0] == ["20260620", "20260621"]
    assert plan(_jst(2026, 6, 21, 10), "race", set())[0] == ["20260621"]
    assert plan(_jst(2026, 6, 19, 12), "race", set())[0] is None
    assert plan(_jst(2026, 6, 17, 3), "any", set())[0] == ["20260617"]


def test_register_refresh_is_slow_early_and_every_fire_near_the_draw():
    due = _load_expose_live().register_refresh_due

    def snap(date, published):
        return {"meta": {"published_at": published}, "races": [{"date": date}]}

    now = _jst(2026, 12, 22, 16)  # 07:00Z, card is 4 days out
    assert due(None, now) is True
    assert due(snap("20261220", "2026-12-22T06:59:00Z"), now) is True  # nothing upcoming
    assert due(snap("20261226", "2026-12-22T06:00:00Z"), now) is False
    assert due(snap("20261226", "2026-12-22T03:59:00Z"), now) is True
    thu = _jst(2026, 12, 24, 16)
    assert due(snap("20261226", "2026-12-24T06:59:00Z"), thu) is True


def test_parse_surface_distance_handles_index_cell_forms():
    """Item 3: _parse_surface_distance must split netkeiba's
    RaceList_ItemLong cell ("芝1800m" / "ダ1400m") into surface + distance_m
    without ever fabricating values."""
    mod = _load_expose_live()
    parse = mod._parse_surface_distance

    # Standard forms from the day-index page.
    assert parse("芝1800m") == ("turf", 1800)
    assert parse("ダ1400m") == ("dirt", 1400)
    assert parse(" 芝2200m ") == ("turf", 2200)  # tolerates whitespace

    # Absent / empty / unrecognised → (None, None). Never fabricate.
    assert parse(None) == (None, None)
    assert parse("") == (None, None)
    assert parse("—") == (None, None)


def test_est_odds_parser_captures_rendered_number():
    row = (
        '<tr class="HorseList" id="tr_1">'
        '<td class="Waku1 Txt_C"><span>1</span></td>'
        '<td class="Umaban1 Txt_C">1</td>'
        '<td class="HorseInfo"><a href="/horse/2021104999">テスト馬</a></td>'
        '<td class="Txt_R Popular"><span id="odds-1_01">3.4</span></td>'
        "</tr>"
    )
    runners = parse_entries_payload(row, "202605030611")
    assert len(runners) == 1
    assert runners[0]["est_odds"] == 3.4


def test_predraw_page_yields_nominees_and_no_horse_numbers():
    """ADR-0020. Real Arima Kinen page, Tuesday before the draw. This replaces a
    test that pinned the opposite: a umaban "recovered" from ``mark_N``."""
    html = (FIXTURES / "shutuba_predraw_202606050811.html").read_text(encoding="utf-8")
    assert parse_entries_payload(html, "202606050811") == []
    noms = parse_nominees_payload(html)
    assert len(noms) == 21
    by_name = {n["horse_name"]: n for n in noms}
    assert by_name["ダノンデサイル"]["jockey_name"] == "戸崎圭"
    assert by_name["ダノンデサイル"]["horse_id"] == "2021105143"
    assert by_name["アクアヴァーナル"]["jockey_name"] is None  # rider undecided
    assert not any("horse_number" in n or "umaban" in n for n in noms)


def test_row_slot_id_is_not_the_umaban():
    """The evidence: on a finished race netkeiba still carries the old slot ids,
    and they don't match the numbers the horses ran under."""
    import re

    html = (FIXTURES / "shutuba_postrace_202606050611.html").read_text(encoding="utf-8")
    runners = parse_entries_payload(html, "202606050611")
    slots = [int(n) for n in re.findall(r'id="mark_(\d+)"', html)]
    umaban = [r["horse_number"] for r in runners]
    assert len(slots) == len(umaban) > 0
    assert umaban == list(range(1, len(umaban) + 1))
    assert slots != umaban
    assert parse_nominees_payload(html) == []  # numbered card -> no nominees


def test_forecast_odds_are_never_live():
    text = (FIXTURES / "odds_yoso_202606050811.json").read_text(encoding="utf-8")
    is_forecast, odds = parse_win_odds_by_key(text)
    assert is_forecast is True and len(odds) == 21
    live = (FIXTURES / "odds_202605030211.json").read_text(encoding="utf-8")
    assert parse_win_odds_by_key(live)[0] is False


def test_forecast_join_rejects_a_different_page_state():
    """Between the draw and the opening of sales a forecast could still be keyed
    by the old slots. Any key the page lacks rejects the whole forecast."""
    join = _load_expose_live()._with_forecast
    predraw = [{"odds_key": "1"}, {"odds_key": "10"}]
    assert [r["est_odds"] for r in join(predraw, {"1": 3.6, "10": 9.9})] == [3.6, 9.9]
    numbered = [{"odds_key": "01"}, {"odds_key": "10"}]
    assert not any("est_odds" in r for r in join(numbered, {"1": 3.6, "10": 9.9}))


def _stub_scrape(monkeypatch, mod, *, shutuba, odds, cards):
    from keibamon_core.adapters.netkeiba_discovery import DiscoveredRace

    def discover(date, **_kw):
        if date not in cards:
            return []
        return [DiscoveredRace("202606050811", f"jra-{date}-06-11", date, "06", 11,
                               "G1", "15:40", "芝2500m", 21, "有馬記念")]

    def fetch(_url):
        if shutuba is None:
            raise OSError("boom")
        return shutuba, {}

    monkeypatch.setattr(mod, "discover_card", discover)
    monkeypatch.setattr(mod.netkeiba_http, "fetch_payload", fetch)
    monkeypatch.setattr(mod, "fetch_odds_payload", lambda *_a: odds)
    monkeypatch.setattr(mod, "_maybe_result", lambda *_a, **_k: None)


def test_arima_is_published_before_the_draw(monkeypatch):
    mod = _load_expose_live()
    _stub_scrape(
        monkeypatch, mod, cards={"20261227"},
        shutuba=(FIXTURES / "shutuba_predraw_202606050811.html").read_text(encoding="utf-8"),
        odds=(FIXTURES / "odds_yoso_202606050811.json").read_text(encoding="utf-8"),
    )
    snap = mod.build_dates(["20261227"])
    race = snap["races"][0]
    assert race["status"] == "registered"  # a forecast must not open the race
    assert race["runners"] == []
    assert len(race["nominees"]) == 21
    top = race["nominees"][0]
    assert (top["name"], top["win_odds_est"]) == ("ダノンデサイル", 3.6)
    assert "umaban" not in top and "odds_key" not in top
    assert mod.partial_flag(snap)[0] is False  # one race listed is normal this early

    # A failed entries fetch, or a whole date going missing, keeps what is up.
    _stub_scrape(monkeypatch, mod, cards={"20261227"}, shutuba=None, odds="{}")
    assert len(mod.build_dates(["20261227"], prior_snapshot=snap)["races"][0]["nominees"]) == 21
    _stub_scrape(monkeypatch, mod, cards=set(), shutuba=None, odds="{}")
    kept = mod.build_dates(["20261227"], prior_snapshot=snap)["races"]
    assert [r["race_id"] for r in kept] == ["jra-20261227-06-11"]
    assert len(kept[0]["nominees"]) == 21 and kept[0]["post_time"] == "15:40"


# ---------------------------------------------------------------------------
# ADR-0007 R3 — partial-publish guard.
#
# The publisher does INSERT OR REPLACE on key='current', so without a guard a
# partial scrape (netkeiba day-index hiccup; one track's R9–R12 missing) would
# silently clobber a previously complete card. `should_skip_publish` refuses
# the overwrite when the new snapshot has strictly fewer races than the
# existing row for any one date. Per-date so multi-date snapshots work; a new
# date always passes (no prior to clobber).
# ---------------------------------------------------------------------------


def _snap(race_nos_by_date: dict[str, int]) -> dict:
    """Build a minimal snapshot with N placeholder races per date."""
    races = []
    for d, n in race_nos_by_date.items():
        for i in range(1, n + 1):
            races.append({"date": d, "race_no": i, "venue": "Tokyo"})
    return {"meta": {"date": ",".join(race_nos_by_date)}, "races": races}


def test_should_skip_publish_allows_first_publish():
    mod = _load_expose_live()
    skip, _ = mod.should_skip_publish(_snap({"20260621": 36}), existing=None)
    assert skip is False


def test_should_skip_publish_allows_equal_or_larger_card():
    mod = _load_expose_live()
    existing = _snap({"20260621": 36})
    # same size — fine
    assert mod.should_skip_publish(_snap({"20260621": 36}), existing)[0] is False
    # larger — fine (more races are always welcome)
    assert mod.should_skip_publish(_snap({"20260621": 37}), existing)[0] is False


def test_should_skip_publish_refuses_strictly_smaller_card():
    """The regression that motivated this guard: a transient discover_card miss
    (e.g. Tokyo R9–R12 unreachable) returned 32 races for a date that already
    has 36 deployed. Without the guard, INSERT OR REPLACE would clobber the
    complete card with the partial one."""
    mod = _load_expose_live()
    existing = _snap({"20260621": 36})
    skip, reason = mod.should_skip_publish(_snap({"20260621": 32}), existing)
    assert skip is True
    assert "20260621" in reason
    assert "32 < 36" in reason


def test_should_skip_publish_refuses_when_only_one_date_shrinks():
    """Multi-date snapshot: the guard is per-date. A complete Sat + partial Sun
    is refused even if Sat grew."""
    mod = _load_expose_live()
    existing = _snap({"20260620": 12, "20260621": 12})
    # Sat grew, Sun shrank: refused (Sun's 8 < 12).
    skip, reason = mod.should_skip_publish(
        _snap({"20260620": 12, "20260621": 8}), existing
    )
    assert skip is True
    assert "20260621" in reason
    assert "20260620" not in reason


def test_should_skip_publish_allows_new_date_added():
    """First publish of Sun alongside an existing Sat card: nothing to clobber
    on the new date, so the publish goes through even though Sun's count is
    smaller than Sat's."""
    mod = _load_expose_live()
    existing = _snap({"20260620": 36})
    skip, _ = mod.should_skip_publish(
        _snap({"20260620": 36, "20260621": 12}), existing
    )
    assert skip is False


def test_should_skip_publish_ignores_empty_new_snapshot():
    """Empty new snapshot is the --skip-empty path, not the guard's concern."""
    mod = _load_expose_live()
    existing = _snap({"20260621": 36})
    skip, _ = mod.should_skip_publish({"races": []}, existing)
    assert skip is False


def test_should_skip_publish_handles_missing_race_date_field():
    """Legacy single-date snapshots omit per-race `date` and rely on meta.date.
    The guard's fallback must still count races correctly. Each race DOES carry
    a venue (production snapshots always do -- it's how the app groups cards)."""
    mod = _load_expose_live()
    existing = {
        "meta": {"date": "20260621"},
        "races": [
            {"race_no": i, "venue": "Tokyo"} for i in range(1, 13)
        ] + [
            {"race_no": i, "venue": "Hanshin"} for i in range(1, 13)
        ] + [
            {"race_no": i, "venue": "Hakodate"} for i in range(1, 13)
        ],  # 36, no per-race date
    }
    new = {
        "meta": {"date": "20260621"},
        "races": [
            {"race_no": i, "venue": "Tokyo"} for i in range(1, 9)
        ] + [
            {"race_no": i, "venue": "Hanshin"} for i in range(1, 13)
        ] + [
            {"race_no": i, "venue": "Hakodate"} for i in range(1, 13)
        ],  # 32 -- Tokyo truncated to 8
    }
    skip, reason = mod.should_skip_publish(new, existing)
    assert skip is True
    # Per-(date, venue) regression pins WHICH venue regressed (Tokyo -> code
    # "05" -- the guard keys on the JRA venue code, not the display name).
    assert "05" in reason  # Tokyo's JRA code
    assert "8 < 12" in reason


# ---------------------------------------------------------------------------
# R4 (Tokyo truncation root cause) -- strengthened guard with race_card_max.
# The R3 guard only compared per-date totals -- "32 -> 32" passed, advancing
# meta.published_at while Tokyo stayed broken. R4 gates on per-(date, venue)
# floors drawn from a separate D1 table that survives across publishes.
# ---------------------------------------------------------------------------


def _snap_r4(date: str, venue_counts: dict[str, int]) -> dict:
    """Build a snapshot with per-venue race counts. venue_counts keys are
    venue CODES (02/05/09) -- same shape the guard keys on internally."""
    races = []
    for venue_code, n in venue_counts.items():
        from keibamon_core.live.snapshot import build_live_snapshot

        # Use the venue code as the venue field directly -- the guard's
        # _venue_code_for() passes unknown strings through verbatim, so the
        # code-as-name shortcut keeps the test deterministic without depending
        # on VENUE_NAMES resolution.
        for i in range(1, n + 1):
            races.append({"date": date, "race_no": i, "venue": venue_code})
    snap = build_live_snapshot(races, date=date)
    return snap


def test_should_skip_publish_uses_card_max_to_refuse_regression():
    """The race_card_max high-water mark is the guard's INDEPENDENT baseline.
    A new snapshot that regresses ANY venue below the stored max is REFUSED --
    even if there's no existing snapshot to compare against."""
    mod = _load_expose_live()
    new = _snap_r4("20260621", {"02": 12, "05": 8, "09": 12})  # Tokyo truncated
    # race_card_max says Tokyo=12 from a prior healthy publish.
    card_max = {("20260621", "02"): 12, ("20260621", "05"): 12, ("20260621", "09"): 12}
    skip, reason = mod.should_skip_publish(new, existing=None, card_max=card_max)
    assert skip is True
    assert "05" in reason  # Tokyo regressed
    assert "8 < 12" in reason


def test_should_skip_publish_allows_meeting_card_max():
    """Publishing at-or-above the high-water mark passes and the publisher
    will then advance the mark."""
    mod = _load_expose_live()
    new = _snap_r4("20260621", {"02": 12, "05": 12, "09": 12})
    card_max = {("20260621", "02"): 12, ("20260621", "05"): 12, ("20260621", "09"): 12}
    skip, _ = mod.should_skip_publish(new, existing=None, card_max=card_max)
    assert skip is False
    # Above max -- new race added -- also fine.
    new_above = _snap_r4("20260621", {"02": 12, "05": 13, "09": 12})
    skip, _ = mod.should_skip_publish(new_above, existing=None, card_max=card_max)
    assert skip is False


def test_should_skip_publish_new_date_ignores_card_max():
    """A date not in card_max always passes -- no prior baseline means the
    first publish for a new date can't be a regression."""
    mod = _load_expose_live()
    new = _snap_r4("20260628", {"05": 8})  # new date, truncated
    card_max = {("20260621", "05"): 12}  # different date
    skip, _ = mod.should_skip_publish(new, existing=None, card_max=card_max)
    assert skip is False


def test_partial_flag_marks_venue_below_structural_floor():
    """The structural floor is the backstop for the 'first publish for a date
    was already truncated' hole -- race_card_max can't catch that (no prior
    high-water), so a venue at e.g. 4 races is flagged in meta.counts.partial.
    The publish is NOT refused (the dashboard still gets something) but the
    flag is visible to the verifier."""
    mod = _load_expose_live()
    # Tokyo=4 races -- below the structural floor (6). No card_max for this
    # date so the regression check can't see it.
    new = _snap_r4("20260628", {"05": 4, "02": 12, "09": 12})
    is_partial, warns = mod.partial_flag(new, card_max=None)
    assert is_partial is True
    assert any("05" in w and "4" in w for w in warns)
    # Only Tokyo (05) is below floor; Hakodate (02) and Hanshin (09) are
    # excluded. Match the venue-code slot after the "|" so a date like
    # "20260628" doesn't false-match "02".
    warned_venues = {w.split("|", 1)[1].split(":")[0] for w in warns}
    assert warned_venues == {"05"}


def test_partial_flag_clean_for_full_card():
    mod = _load_expose_live()
    new = _snap_r4("20260621", {"02": 12, "05": 12, "09": 12})
    is_partial, warns = mod.partial_flag(new, card_max=None)
    assert is_partial is False
    assert warns == []


# ---------------------------------------------------------------------------
# Gate (waku/枠) + going (馬場状態) enrichment.
#
# The producer parses gate from the shutuba row's Waku cell
# (`_extract_wakuban`) and going from the RaceData01 section
# (`parse_race_condition`). The snapshot builder carries both through so the
# live edition's gate_snapshot_at / condition_snapshot_at flip from "pending"
# to a real timestamp the moment a graded card actually carries the data —
# rather than stamping a fresh-looking time on empty fields.
# Tokens are pinned to firm/good/soft/heavy (matches jravan.GOING_LABELS
# + form_starts.going) so the lake and the app agree on the going vocabulary.
# ---------------------------------------------------------------------------


def test_build_runner_passes_gate_through():
    """build_runner carries gate (wakuban) alongside umaban; None when absent
    (Thursday pre-entries layout has the cell JS-filled)."""
    r = build_runner({"umaban": 3, "name": "X", "gate": 6})
    assert r["gate"] == 6
    bare = build_runner({"umaban": 3, "name": "X"})
    assert bare["gate"] is None


def test_build_race_passes_going_through():
    """build_race carries going (normalized by the adapter); None until JRA
    posts the RaceData01 section on race-morning."""
    with_going = build_race(
        {
            "race_no": 11,
            "going": "firm",
            "runners": [{"umaban": 1, "win_odds": 5.0}],
        }
    )
    assert with_going["going"] == "firm"
    legacy = build_race({"race_no": 1, "runners": [{"umaban": 1}]})
    assert legacy["going"] is None


def test_merge_entries_and_odds_passes_gate_through():
    """merge_entries_and_odds carries gate (option-a JOCKEY GAP pattern) so the
    entries-scrape gate survives into the runner-input shape build_runner
    expects. None when the entries scrape didn't parse one."""
    entries = [
        {"horse_number": 1, "horse_name": "A", "est_odds": 4.0, "gate": 5},
        {"horse_number": 2, "horse_name": "B", "est_odds": None},
    ]
    merged = merge_entries_and_odds(entries, {1: 2.8})
    assert merged[0]["gate"] == 5
    assert merged[1]["gate"] is None


def test_parse_race_condition_normalizes_each_token():
    """All four JRA going tokens normalize to the lake vocabulary. Order in the
    regex alternation matters: 稍重 and 不良 must be tried before the single-char
    重 and 良, otherwise 重 would match the second char of 稍重 and yield soft
    for a 稍重 (good) track."""
    assert parse_race_condition("馬場:良") == {"going": "firm"}
    assert parse_race_condition("馬場:稍重") == {"going": "good"}
    assert parse_race_condition("馬場:重") == {"going": "soft"}
    assert parse_race_condition("馬場:不良") == {"going": "heavy"}
    # Full-width colon tolerated (netkeiba occasionally serves one).
    assert parse_race_condition("馬場：稍重") == {"going": "good"}
    # Whitespace around the token tolerated.
    assert parse_race_condition("馬場: 稍重") == {"going": "good"}


def test_parse_race_condition_returns_none_when_absent():
    """Before race-morning the 馬場 cell isn't on the page — no fabrication."""
    assert parse_race_condition("") is None
    assert parse_race_condition("<html>no going here</html>") is None
    # An unrelated 馬場 mention without a recognized token is a non-match too.
    assert parse_race_condition("馬場:—") is None
    # The regex needs the 馬場 prefix — a bare 稍重 elsewhere on the page must
    # NOT match (it could be a jockey note or weather copy).
    assert parse_race_condition("稍重馬場の京都競馬場") is None


def test_parse_race_condition_picks_first_match_in_real_shutuba_fragment():
    """Real netkeiba RaceData02 fragment (captured 2026-06-14 Hanshin result
    page). Going sits in ``<span class="Item03">/ 馬場: TOKEN</span>`` alongside
    weather + surface/distance. The regex anchors on ``馬場:`` (half-width
    colon, no space) and tolerates the surrounding slash separators."""
    # Real RaceData02 fragment shape (trimmed from the captured fixture):
    fragment = (
        '<div class="RaceData01">\n'
        '15:40発走 /<!-- <span class="Turf"> --><span> 芝2200m</span> (右 B)\n'
        '/ 天候:雨<span class="Icon_Weather Weather03"></span>\n'
        '<span class="Item03">/ 馬場:重</span>\n'
        "</div>"
    )
    assert parse_race_condition(fragment) == {"going": "soft"}


def test_parse_race_condition_against_real_result_fixture():
    """End-to-end: the captured 202609030411 result page (2026-06-14 Hanshin,
    heavy going that day) parses to going=soft. Pre-race-day shutuba pages
    have no 馬場 cell yet → None, no fabrication."""
    result_html = (FIXTURES / "result_202609030411.html").read_text(encoding="utf-8")
    assert parse_race_condition(result_html) == {"going": "soft"}

    shutuba_html = (FIXTURES / "shutuba_202609030611.html").read_text(encoding="utf-8")
    assert parse_race_condition(shutuba_html) is None


def test_extract_wakuban_against_real_shutuba_fixture():
    """The 18-runner shutuba fixture parses gates for every row (no None) —
    confirms the Waku cell regex matches real netkeiba HTML, not just the
    trimmed test fragments. The same regex backs the entries-scrape gate that
    flows through merge_entries_and_odds → build_runner → live edition."""
    html = (FIXTURES / "shutuba_202609030611.html").read_text(encoding="utf-8")
    runners = parse_entries_payload(html, "202609030611")
    assert len(runners) == 18
    # Every runner carries a non-null gate from the Waku cell.
    assert all(r.get("gate") is not None for r in runners)
    # Gates are 1..8 (JRA bracket ladder for an 18-horse field) — sanity check
    # the parser isn't picking up the umaban or another cell by accident.
    gates = sorted(r["gate"] for r in runners)
    assert gates[0] == 1
    assert gates[-1] <= 8





def test_scheduled_register_fire_publishes_the_next_card(monkeypatch, capsys):
    """End to end through main(): Tuesday, D1 still holding Sunday's results."""
    import datetime as dt

    mod = _load_expose_live()
    _stub_scrape(
        monkeypatch, mod, cards={"20261227"},
        shutuba=(FIXTURES / "shutuba_predraw_202606050811.html").read_text(encoding="utf-8"),
        odds=(FIXTURES / "odds_yoso_202606050811.json").read_text(encoding="utf-8"),
    )

    class Tuesday(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return _jst(2026, 12, 22, 16).astimezone(tz)

    monkeypatch.setattr(mod, "datetime", Tuesday)
    for name in ("CF_ACCOUNT_ID", "CF_D1_DATABASE_ID", "CF_API_TOKEN"):
        monkeypatch.setenv(name, "x")
    d1 = {"snap": {"meta": {"published_at": "2026-12-20T10:01:54Z"},
                   "races": [{"date": "20261220", "race_id": "old", "venue": "Nakayama"}]},
          "max": {("20261220", "06"): 12}}
    monkeypatch.setattr(mod, "fetch_snapshot", lambda **_k: d1["snap"])
    monkeypatch.setattr(mod, "fetch_race_card_max",
                        lambda days: {k: v for k, v in d1["max"].items() if k[0] in days})
    monkeypatch.setattr(mod, "upsert_race_card_max", lambda c: d1["max"].update(c))
    pushed = []
    monkeypatch.setattr(mod, "push_to_d1", lambda s, key: (pushed.append(s), d1.update(snap=s)))

    argv = ["expose_live.py", "--once", "--skip-empty", "--window"]
    monkeypatch.setattr("sys.argv", argv + ["register"])
    mod.main()
    assert [r["race_id"] for r in pushed[0]["races"]] == ["jra-20261227-06-11"]
    assert ("20261227", "06") in d1["max"]

    pushed[0]["meta"]["published_at"] = "2026-12-22T06:30:00Z"  # 30 min ago
    mod.main()
    monkeypatch.setattr("sys.argv", argv + ["race"])
    mod.main()
    assert len(pushed) == 1
    out = capsys.readouterr().out
    assert "recent enough" in out and "not a race day" in out
