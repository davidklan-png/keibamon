"""expose_live.py -- publish registered races to the app the moment they exist.

ADR-0006. Near-real-time registration-exposure feed (Mac-only, scrape-sourced).

Each cycle:
  1. discover the day's registered races (one polite GET of the day index);
  2. for each, scrape entries (carrying opportunistic estimated odds) and the
     live win-odds API (empty until the pool opens);
  3. merge + assemble the live_snapshot document (per-race status: registered ->
     open -> result);
  4. upsert it into Cloudflare D1 (key='current') so the app shows the race
     immediately -- grayed with estimated odds until live odds post.

Run on the Mac (the stationary capture host per ADR-0004); needs CF_* env vars:

    PYTHONPATH=src ./venv64/bin/python tools/jravan/expose_live.py --interval 30

Polite-fetch is enforced inside netkeiba_http (rate floor); --interval is the
floor between discovery cycles, not a license to hammer. Ctrl-C to stop.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))  # for publish_d1

from keibamon_core.adapters import netkeiba_http  # noqa: E402
from keibamon_core.adapters.netkeiba_discovery import discover_card  # noqa: E402
from keibamon_core.adapters.netkeiba_entries import (  # noqa: E402
    parse_entries_payload,
    parse_nominees_payload,
    parse_race_condition,
)
from keibamon_core.adapters.netkeiba_payouts import parse_payouts_payload  # noqa: E402
from keibamon_core.adapters.netkeiba_results import parse_results_payload  # noqa: E402
from keibamon_core.live.result import build_result  # noqa: E402
from keibamon_core.live.snapshot import (  # noqa: E402
    build_live_snapshot,
    merge_entries_and_odds,
)
from keibamon_core.polling.netkeiba import (  # noqa: E402
    fetch_odds_payload,
    parse_win_odds_by_key,
)
from publish_d1 import (  # noqa: E402
    fetch_race_card_max,
    fetch_snapshot,
    push_to_d1,
    upsert_race_card_max,
)

_JST = ZoneInfo("Asia/Tokyo")

# JRA track code (positions 5-6 of the netkeiba id) -> display name.
VENUE_NAMES = {
    "01": "Sapporo", "02": "Hakodate", "03": "Fukushima", "04": "Niigata",
    "05": "Tokyo", "06": "Nakayama", "07": "Chukyo", "08": "Kyoto",
    "09": "Hanshin", "10": "Kokura",
}


def _today_jst() -> str:
    return datetime.now(_JST).strftime("%Y%m%d")


# How far ahead the register window looks. netkeiba lists a card about a week out.
HORIZON_DAYS = 7
# Mon-Wed the only news is a nomination or a jockey change, so don't re-scrape
# ~50 pages every 30 min for it. From FRESH_LEAD_DAYS before a card (declaration
# + draw) every fire counts.
FRESH_LEAD_DAYS = 2
EARLY_REFRESH = timedelta(hours=3)


def _day(now_jst: datetime, offset: int = 0) -> str:
    return (now_jst + timedelta(days=offset)).strftime("%Y%m%d")


def plan_cycle(
    now_jst: datetime, window: str, known_dates: set[str]
) -> tuple[list[str] | None, str]:
    """Which dates should this fire work on? ``(None, reason)`` = do nothing.

    ``known_dates`` are the race dates we have already published (from
    ``race_card_max``). Race days come from that data, NOT from the weekday: JRA
    also races on holiday Mondays and right after New Year (2027-01-04 Mon and
    2027-01-05 Tue), which the old Sat/Sun rule never published at all.

      register : any day that is not a race day. Returns today..today+7 as
                 candidates; the caller drops the ones without a card. The
                 morning after a race day is left alone so the results stay up.
      race     : race days 09:00-18:59 JST. The hours after ~16:30 catch a late
                 確定 (ADR-0007 R2). Includes the next two days when they are also
                 race days, so Saturday keeps Sunday (and a holiday Monday) up.
      any      : today, no gate (manual use).

    The two scheduled windows never both own a known race day, so they cannot
    overwrite each other's snapshot with a different set of dates.
    """
    today = _day(now_jst)
    if window == "race":
        ahead = {d for d in known_dates if d >= today}
        # Nothing recorded (first run, or the D1 read failed): assume the normal
        # weekend rather than lose a race day.
        assumed = not ahead and now_jst.weekday() in (5, 6)
        if today not in known_dates and not assumed:
            return None, "not a race day"
        if not 9 <= now_jst.hour < 19:
            return None, "outside race hours"
        if assumed:
            return ([today, _day(now_jst, 1)] if now_jst.weekday() == 5 else [today]), ""
        return [today] + [d for d in (_day(now_jst, 1), _day(now_jst, 2)) if d in ahead], ""
    if window == "register":
        if today in known_dates:
            return None, "race day (race window owns it)"
        if _day(now_jst, -1) in known_dates and now_jst.hour < 12:
            return None, "keeping yesterday's results up until noon"
        return [_day(now_jst, n) for n in range(HORIZON_DAYS + 1)], ""
    return [today], ""


def _snapshot_dates(snap: dict | None) -> set[str]:
    return {str(r["date"]) for r in (snap or {}).get("races", []) if r.get("date")}


def register_refresh_due(existing: dict | None, now_jst: datetime) -> bool:
    """Is a register-window cycle worth its ~50 fetches right now?"""
    upcoming = sorted(d for d in _snapshot_dates(existing) if d >= _day(now_jst))
    if not upcoming or upcoming[0] <= _day(now_jst, FRESH_LEAD_DAYS):
        return True
    try:
        published = datetime.fromisoformat(
            existing["meta"]["published_at"].replace("Z", "+00:00")
        )
        return now_jst - published >= EARLY_REFRESH
    except (KeyError, TypeError, ValueError, AttributeError):
        return True


def dates_with_cards(candidates: list[str], trusted: set[str]) -> list[str]:
    """Drop candidate dates that have no card. One GET per unknown date; dates we
    already know about are kept without asking (the full discovery re-reads them)."""
    out = []
    for d in candidates:
        if d in trusted:
            out.append(d)
            continue
        try:
            if discover_card(d, attempts=1):
                out.append(d)
        except Exception as exc:  # noqa: BLE001 - next fire retries this date
            print(f"  {d}: card probe failed ({exc!r})")
    return out


def _win_odds_for(nk_id: str, race_id: str) -> tuple[bool, dict[str, float]]:
    """Best-effort ``(is_forecast, {odds_key: win_odds})``. Empty pre-open (or on
    error) -- a missing pool must never kill the cycle."""
    try:
        return parse_win_odds_by_key(fetch_odds_payload(nk_id, "1"))
    except Exception as exc:  # noqa: BLE001 - one race must not kill the loop
        print(f"  {race_id}: odds fetch skipped ({exc!r})")
        return False, {}


def _with_forecast(rows: list[dict], forecast: dict[str, float]) -> list[dict]:
    """Attach netkeiba's forecast odds as ``est_odds``.

    All-or-nothing on the page's own odds keys. Those are unpadded slots before
    the draw ("7") and padded umaban after ("07"), so a forecast still keyed by
    the old slots cannot land on a freshly numbered card's wrong horses: any key
    the page doesn't have rejects the lot, and the app shows no estimate.
    """
    if not forecast or not set(forecast) <= {r.get("odds_key") for r in rows}:
        return rows
    return [{**r, "est_odds": forecast.get(r["odds_key"], r.get("est_odds"))} for r in rows]


def _entries_for(nk_id: str) -> tuple[list[dict], list[dict], dict | None] | None:
    """Scrape one shutuba page -> (numbered runners, nominees, race condition).

    At most one of the two lists is non-empty: nominees until the draw, runners
    after it. Both are empty when no horses are listed yet. The condition is
    ``None`` until JRA posts it race-morning. Returns ``None`` when the fetch
    itself failed, so the caller can tell "no horses" from "don't know".
    """
    try:
        url = f"https://race.netkeiba.com/race/shutuba.html?race_id={nk_id}"
        body, _ = netkeiba_http.fetch_payload(url)
        return (
            parse_entries_payload(body, nk_id),
            parse_nominees_payload(body),
            parse_race_condition(body),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"  {nk_id}: entries fetch failed ({exc!r}); keeping the previous field")
        return None


def _parse_surface_distance(
    distance: str | None,
) -> tuple[str | None, int | None]:
    """Parse netkeiba's RaceList_ItemLong cell (e.g. "芝1800m" / "ダ1400m")
    into (surface, distance_m).

    Surface: 芝→"turf", ダ→"dirt" (ダート abbreviated to ダ on the index page).
    Distance_m: the integer before the trailing 'm'. Returns (None, None) on
    any miss — never fabricates. Source: discover_card already extracts this
    field from the day-index page; no extra fetch needed here.
    """
    if not distance:
        return None, None
    s = distance.strip()
    surface: str | None = None
    if s.startswith("芝"):
        surface = "turf"
    elif s.startswith("ダ"):
        surface = "dirt"
    # Distance: first run of digits anywhere in the cell. tolerate missing
    # trailing 'm' and surrounding whitespace.
    m = re.search(r"(\d+)\s*m?", s)
    dist_m = int(m.group(1)) if m else None
    return surface, dist_m


def _maybe_result(
    nk_id: str,
    race_id: str,
    *,
    post_time_jst: str | None,
    now_jst: datetime,
    race_date_yyyymmdd: str | None = None,
) -> dict | None:
    """Best-effort: fetch result.html -> build_result -> resolver block.

    Returns ``None`` (race stays ``open``) when:

      - the race hasn't started (post_time in the future);
      - the fetch fails (offline / rate-limited / malformed page);
      - the page parses but no placings could be derived (race still
        running, under 審議, or pre-result).

    A successful return means the race is OFFICIAL enough for the resolver:
    placings are present, payouts are present (or the resolver falls back to
    the commit-time estimate). Failure NEVER kills the publish cycle --
    the race dict is emitted without a ``result`` key and ``snapshot.build_race``
    leaves status at ``open``.

    Provenance / PIT: the result block carries only data scraped FROM the
    official result page, never anything pre-race. We do NOT attach a result
    block while ``post_time`` is in the future, even if result.html is
    reachable (e.g. a stale page from a prior running of the same race_no).

    ``race_date_yyyymmdd`` (R4 fix): the SCHEDULED race date, so the
    "hasn't started" gate can be evaluated against the race's actual post
    time (race_date + post_time), not today's calendar day at the post
    hour. Without this, re-publishing a past race day (e.g. verifying the
    Saturday card on Monday) incorrectly computed ``post_at = today at
    HH:MM`` -- which is in the future -- and gated out every result fetch,
    producing a 36-race snapshot with zero result blocks. The original
    race-day-cycle path (same-day publish) is unaffected.
    """
    if post_time_jst:
        try:
            hh, mm = post_time_jst.split(":")[:2]
            if race_date_yyyymmdd:
                # R4: pin post_at to the SCHEDULED race date + post time.
                # now_jst < post_at then correctly evaluates "has the race
                # started" for past-day re-publishes.
                d = datetime.strptime(race_date_yyyymmdd, "%Y%m%d")
                post_at = datetime(
                    d.year, d.month, d.day, int(hh), int(mm), tzinfo=_JST
                )
            else:
                # Legacy same-day path: today at HH:MM. Equivalent to the
                # pre-R4 behavior when race_date is unknown.
                post_at = now_jst.replace(
                    hour=int(hh), minute=int(mm), second=0, microsecond=0
                )
            if now_jst < post_at:
                return None  # race hasn't started -- don't risk a stale page
        except (ValueError, TypeError):
            pass  # unparseable post_time -- fall through and try the fetch
    try:
        url = f"https://race.netkeiba.com/race/result.html?race_id={nk_id}"
        body, _ = netkeiba_http.fetch_payload(url)
    except Exception as exc:  # noqa: BLE001
        print(f"  {race_id}: result fetch skipped ({exc!r})")
        return None
    finishers = parse_results_payload(body, nk_id)
    payouts = parse_payouts_payload(body, nk_id)
    block = build_result(finishers, payouts)
    if not block:
        return None
    return block


def _races_for_date(
    date_yyyymmdd: str,
    *,
    prior_by_race_id: dict[str, dict] | None = None,
) -> list[dict]:
    """Discover + scrape one race date; return raw race dicts for snapshot assembly.

    ``prior_by_race_id`` (R4 fix): map of race_id -> prior captured race dict
    (typically from the currently-deployed snapshot). When a fresh result fetch
    returns None (the page is gone, network blip, parser hiccup), the prior
    result block is carried forward instead of being lost. This is defense-
    in-depth against buggy re-publishes: a result that was OFFICIALLY captured
    once stays in the snapshot until a NEW official result replaces it. The
    alternative -- silently dropping the result -- is exactly the failure that
    bit the verification pass: a Monday re-publish of Saturday's card produced
    a 36-race snapshot with zero result blocks because netkeiba's result.html
    momentarily parsed empty for every race.
    """
    discovered = discover_card(date_yyyymmdd)
    now_jst = datetime.now(_JST)
    prior_by_race_id = prior_by_race_id or {}
    races = []
    for d in discovered:
        prior_race = prior_by_race_id.get(d.canonical_race_id) or {}
        page = _entries_for(d.numeric_id)
        if page is None:
            entries = [
                {**r, "est_odds": r.get("win_odds_est")} for r in prior_race.get("runners") or []
            ]
            nominees = prior_race.get("nominees") or []
            condition = {"going": prior_race.get("going")}
        else:
            entries, nominees, condition = page
        live: dict[int, float] = {}
        if entries or nominees:
            is_forecast, odds = _win_odds_for(d.numeric_id, d.canonical_race_id)
            if is_forecast:
                entries = _with_forecast(entries, odds)
                nominees = _with_forecast(nominees, odds)
            elif entries:
                live = {int(k): v for k, v in odds.items()}
        runners = merge_entries_and_odds(entries, live)
        surface, distance_m = _parse_surface_distance(d.distance)
        race: dict = {
            "date": d.date_yyyymmdd,
            "race_no": d.race_no,
            "race_id": d.canonical_race_id,
            "name": d.race_name or f"Race {d.race_no}",
            "grade_label": d.grade_label,
            "post_time_jst": d.post_time_jst,
            "venue": VENUE_NAMES.get(d.venue_code, d.venue_code),
            "surface": surface,
            "distance_m": distance_m,
            # Track condition (馬場状態) from the shutuba page — None until
            # JRA posts it race-morning. Normalized to firm/good/soft/heavy.
            "going": condition.get("going") if condition else None,
            "runners": runners,
            "nominees": nominees,
        }
        # ADR-0007 R1: best-effort attach a `result` block for finished races.
        # snapshot.build_race flips status to "result" when the key is present;
        # the app's auto-settle + the social Worker's cron sweep then resolve
        # OPEN tickets on this race. Failure (no result / fetch error / under
        # 審議) leaves the key absent and the race stays "open".
        result = _maybe_result(
            d.numeric_id,
            d.canonical_race_id,
            post_time_jst=d.post_time_jst,
            now_jst=now_jst,
            race_date_yyyymmdd=date_yyyymmdd,
        )
        if result is not None:
            race["result"] = result
        else:
            # R4: carry forward a prior captured result so a transient fetch
            # miss or post-time gate doesn't drop already-official results.
            prior_result = prior_race.get("result")
            if prior_result:
                race["result"] = prior_result
                race["result_source"] = "prior"  # provenance for the audit trail
        races.append(race)
    return races


def build_once(date_yyyymmdd: str) -> dict:
    """Discover + scrape + assemble one snapshot document for the date."""
    races = _races_for_date(date_yyyymmdd)
    return build_live_snapshot(races, date=date_yyyymmdd, source="netkeiba-live")


def build_dates(
    dates_yyyymmdd: list[str],
    *,
    prior_snapshot: dict | None = None,
) -> dict:
    """Discover + scrape + assemble one snapshot across one or more race dates.

    ``prior_snapshot`` (R4 fix): if provided, whatever can't be freshly fetched
    (a result block, one race's field, or a whole date's card) is carried
    forward from it. See ``_races_for_date`` for the rationale. The per-venue
    guard only compares venues that ARE in the new snapshot, so without the
    whole-date case a failed index fetch would silently drop, say, all of Sunday.
    """
    prior_by_race_id: dict[str, dict] = {}
    if prior_snapshot:
        for r in prior_snapshot.get("races", []):
            rid = r.get("race_id")
            if rid:
                prior_by_race_id[rid] = r
    races: list[dict] = []
    for date in dates_yyyymmdd:
        prior_card = [r for r in prior_by_race_id.values() if r.get("date") == date]
        try:
            card = _races_for_date(date, prior_by_race_id=prior_by_race_id)
        except Exception as exc:  # noqa: BLE001
            if not prior_card:
                raise
            print(f"  {date}: discovery failed ({exc!r})")
            card = []
        if not card and prior_card:
            print(f"  {date}: no card returned; keeping the {len(prior_card)} races already up")
            card = prior_card
        races.extend(card)
    meta_date = dates_yyyymmdd[0] if len(dates_yyyymmdd) == 1 else ",".join(dates_yyyymmdd)
    return build_live_snapshot(races, date=meta_date, source="netkeiba-live")


def _race_counts_by_date(snap: dict | None) -> dict[str, int]:
    """Per-date race counts in a snapshot. Falls back to ``meta.date`` when a
    race dict doesn't carry its own ``date`` (the legacy single-date shape)."""
    if not snap:
        return {}
    fallback = (snap.get("meta") or {}).get("date") or ""
    counts: dict[str, int] = {}
    for r in snap.get("races", []):
        d = r.get("date") or fallback or ""
        counts[d] = counts.get(d, 0) + 1
    return counts


def _venue_code_for(venue_name: str | None) -> str:
    """Inverse of VENUE_NAMES — display name back to the 2-digit JRA code so
    we can join against race_card_max (keyed on venue_code). Unknown display
    names pass through verbatim; that's fine for the guard's lookup (it just
    won't find a max for that key, treated as no prior floor)."""
    if not venue_name:
        return ""
    for code, name in VENUE_NAMES.items():
        if name == venue_name:
            return code
    return venue_name


def _race_counts_by_date_venue(snap: dict | None) -> dict[tuple[str, str], int]:
    """Per-(date, venue_code) race counts in a snapshot. The guard's primary
    signal: a truncated card shows up as one venue's count below its prior
    high-water mark even when the date-level total looks fine (e.g. Tokyo
    dropping 12 -> 8 while Hakodate and Hanshin stay at 12 — total 36 -> 32
    is visible at the date level too, but per-venue pins WHICH venue
    regressed)."""
    if not snap:
        return {}
    fallback_date = (snap.get("meta") or {}).get("date") or ""
    counts: dict[tuple[str, str], int] = {}
    for r in snap.get("races", []):
        d = str(r.get("date") or fallback_date or "")
        v = _venue_code_for(r.get("venue"))
        if not v:
            continue
        counts[(d, v)] = counts.get((d, v), 0) + 1
    return counts


# Per-(date, venue) floor below which a publish is REFUSED. JRA cards at a
# single venue on a race day are typically 10-12 races; 8 is an extreme
# outlier (typhoon cancellations, single-digit cards at small tracks). A
# venue below this floor on a date we've never seen before can't be detected
# by the race_card_max check alone (no prior high-water to compare), so this
# structural prior is the backstop for the "first publish for a date was
# already truncated" hole. Set conservatively low — it's a tripwire, not a
# predictor.
STRUCTURAL_VENUE_FLOOR = 6


def should_skip_publish(
    new: dict | None,
    existing: dict | None,
    card_max: dict[tuple[str, str], int] | None = None,
) -> tuple[bool, str]:
    """Completeness guard. Return ``(skip, reason)``.

    The rule: a publish must NOT overwrite ``key='current'`` when the new
    snapshot regresses ANY (date, venue) below the high-water mark we've
    previously published. Two independent baselines:

    1. ``card_max`` (from race_card_max in D1): the historical max per
       (date, venue). A publish that would lower it is REFUSED — the existing
       snapshot keeps the better view. This survives across publishes, so a
       transient discover_card miss can't lower the bar over time.
    2. ``existing`` snapshot's per-(date, venue) counts: an additional floor
       for the very first publish after deploy (when race_card_max is empty).
       The prior publish's actual counts stand in for the missing max.

    A structural floor (``STRUCTURAL_VENUE_FLOOR``) catches the residual hole:
    a FIRST-EVER publish for a date where the producer misses late races on
    every fetch -- no prior max, no existing snapshot, but a venue at e.g.
    4 races is obviously broken. We flag (don't refuse) below the floor so
    the dashboard still gets SOMETHING, but the meta carries a ``partial``
    marker and the operator is paged.

    Returns ``(True, reason)`` to refuse; ``(False, "")`` to allow.

    Note: this is a one-shot fetch-then-write -- not atomic against concurrent
    publishers. The Mac publisher is single-threaded per cycle (one launchd
    fire -> one process -> one write), so the race window doesn't exist in
    production.
    """
    new_counts = _race_counts_by_date_venue(new)
    if not new_counts:
        return False, ""  # empty new snapshot -- let --skip-empty handle it
    card_max = card_max or {}

    # If we have an existing snapshot, derive per-(date, venue) counts from it
    # as an additional floor (covers first-publish-after-deploy when
    # race_card_max hasn't accumulated yet).
    existing_counts = _race_counts_by_date_venue(existing) if existing else {}

    regressed = []
    for key, n_new in sorted(new_counts.items()):
        n_prior_max = card_max.get(key)
        n_existing = existing_counts.get(key)
        n_floor: int | None = None
        for candidate in (n_prior_max, n_existing):
            if candidate is not None and (n_floor is None or candidate > n_floor):
                n_floor = candidate
        if n_floor is not None and n_new < n_floor:
            regressed.append(f"{key[0]}|{key[1]}: {n_new} < {n_floor}")

    if regressed:
        return True, "regressed venue(s): " + ", ".join(regressed)
    return False, ""


def partial_flag(
    new: dict | None,
    card_max: dict[tuple[str, str], int] | None = None,
) -> tuple[bool, list[str]]:
    """Return ``(is_partial, warnings)`` for a snapshot that's about to publish.

    A "partial" snapshot is one where a venue is below the STRUCTURAL floor
    (a JRA card almost never has < 6 races at a venue on a normal race day)
    -- the guard's race_card_max check can't catch this for a FIRST-EVER
    publish for the date (no prior high-water), so this is the backstop.

    Returns ``(False, [])`` for a healthy publish. The publisher writes
    ``meta.counts.partial`` from the boolean and surfaces ``warnings`` in the
    cycle log so an operator sees the flag at publish time.
    """
    new_counts = _race_counts_by_date_venue(new)
    # Before the draw netkeiba lists only part of the card, so a short venue is
    # normal, not a truncated scrape.
    early = {r.get("date") for r in (new or {}).get("races", []) if r.get("nominees")}
    warnings = []
    for (date, venue), n in sorted(new_counts.items()):
        if n < STRUCTURAL_VENUE_FLOOR and date not in early:
            warnings.append(f"{date}|{venue}: {n} races (below floor {STRUCTURAL_VENUE_FLOOR})")
    return bool(warnings), warnings


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--date", default=None, help="YYYYMMDD (default: today JST)")
    ap.add_argument("--dates", default=None, help="comma-separated YYYYMMDD dates")
    ap.add_argument("--interval", type=int, default=30, help="seconds between cycles")
    ap.add_argument("--key", default="current", help="D1 live_snapshot key")
    ap.add_argument("--once", action="store_true", help="one cycle then exit")
    ap.add_argument(
        "--skip-empty",
        action="store_true",
        help="don't publish (or overwrite) when no races are registered yet -- "
        "use for scheduled fires that may land outside a race window",
    )
    ap.add_argument(
        "--window",
        default="any",
        choices=["any", "race", "register"],
        help="only act inside this JST publish window; exit fast otherwise",
    )
    ap.add_argument(
        "--dry-run",
        metavar="FILE",
        help="scrape one cycle and write the snapshot to FILE; never touches D1",
    )
    args = ap.parse_args()
    explicit = args.dates or args.date
    explicit_dates = [d.strip() for d in explicit.split(",") if d.strip()] if explicit else None

    if args.dry_run:
        now_jst = datetime.now(_JST)
        planned, reason = plan_cycle(now_jst, args.window, set())
        if not explicit_dates and planned is None:
            sys.exit(f"nothing to do: {reason}")
        snap = build_dates(explicit_dates or dates_with_cards(planned, set()))
        Path(args.dry_run).write_text(json.dumps(snap, ensure_ascii=False, indent=1), "utf-8")
        print(f"dry run: {snap['meta']['counts']} -> {args.dry_run}")
        return

    # Fail fast if creds are missing -- push_to_d1 reads CF_* via os.environ and
    # would otherwise fail silently every cycle (the cross-shell trap in CLAUDE.md).
    missing = [k for k in ("CF_ACCOUNT_ID", "CF_D1_DATABASE_ID", "CF_API_TOKEN") if not os.environ.get(k)]
    if missing:
        sys.exit(f"missing required env vars: {', '.join(missing)}")

    print(f"expose_live: publishing registered races every {args.interval}s (Ctrl-C to stop)")
    while True:
        now_jst = datetime.now(_JST)
        # Tiny D1 read: which nearby dates are race days? Runs on every fire, so
        # it must stay cheap -- the full snapshot is only fetched once we act.
        known: set[str] = set()
        if args.window in ("race", "register"):
            try:
                near = [_day(now_jst, n) for n in range(-1, HORIZON_DAYS + 1)]
                known = {d for d, _venue in fetch_race_card_max(near)}
            except Exception as known_exc:  # noqa: BLE001 - plan_cycle has a fallback
                print(f"  race-day lookup failed ({known_exc!r}); assuming a normal week")
        dates, reason = plan_cycle(now_jst, args.window, known)
        if dates is None:
            print(f"[{now_jst:%a %H:%M} JST] {args.window} window: {reason} — skip")
            if args.once:
                break
            time.sleep(max(5, args.interval))
            continue
        try:
            # Fetch the existing snapshot ONCE per cycle -- used by both the
            # completeness guard (per-venue floor) and the result-carry-forward
            # merge (so a buggy re-publish can't drop official results).
            try:
                existing = fetch_snapshot(key=args.key)
            except Exception as fetch_exc:  # noqa: BLE001
                print(
                    f"[{datetime.now(timezone.utc):%H:%M:%S}Z] existing-snapshot fetch failed "
                    f"({fetch_exc!r}); guard and result-merge will run without prior"
                )
                existing = None
            if explicit_dates:
                dates = explicit_dates
            elif args.window == "register":
                if not register_refresh_due(existing, now_jst):
                    print(f"[{now_jst:%a %H:%M} JST] register: early card is recent enough — skip")
                    if args.once:
                        break
                    time.sleep(max(5, args.interval))
                    continue
                dates = dates_with_cards(dates, known | _snapshot_dates(existing))
            snap = build_dates(dates, prior_snapshot=existing)
            c = snap["meta"]["counts"]
            if args.skip_empty and c["total"] == 0:
                print(f"[{datetime.now(timezone.utc):%H:%M:%S}Z] no races registered — skip")
            else:
                # Completeness guard (ADR-0007 R4 -- Tokyo truncation
                # root cause): refuse to overwrite 'current' when ANY
                # (date, venue) in the new snapshot is below the historical
                # high-water mark (race_card_max) OR the existing snapshot's
                # counts. The R3 guard compared only per-date totals -- a
                # 32->32 re-publish passed, advancing the timestamp while
                # the card stayed broken. R4 gates on per-(date, venue)
                # floors drawn from a separate D1 table that survives across
                # publishes; a transient discover_card miss can't lower it.
                try:
                    card_max = fetch_race_card_max(dates)
                except Exception as guard_exc:  # noqa: BLE001
                    print(
                        f"[{datetime.now(timezone.utc):%H:%M:%S}Z] card_max fetch failed "
                        f"({guard_exc!r}); guard will use existing snapshot only"
                    )
                    card_max = {}
                skip, reason = should_skip_publish(snap, existing, card_max)
                # Backstop: even if the per-venue max check passes, a venue
                # below the STRUCTURAL floor on a first-ever publish for the
                # date is flagged in meta.counts.partial so the deployed JSON
                # is self-describing.
                is_partial, partial_warns = partial_flag(snap, card_max)
                if is_partial:
                    snap["meta"]["counts"]["partial"] = True
                    snap["meta"]["counts"]["partial_reasons"] = partial_warns
                else:
                    snap["meta"]["counts"]["partial"] = False
                if skip:
                    print(
                        f"[{datetime.now(timezone.utc):%H:%M:%S}Z] REFUSED regressed publish "
                        f"({reason}); keeping existing snapshot"
                    )
                else:
                    push_to_d1(snap, key=args.key)
                    # Advance the high-water mark so the next cycle's guard
                    # sees this publish as the new floor. Idempotent --
                    # equal-or-smaller counts are no-ops.
                    new_counts = _race_counts_by_date_venue(snap)
                    try:
                        upsert_race_card_max(new_counts)
                    except Exception as upsert_exc:  # noqa: BLE001
                        print(
                            f"[{datetime.now(timezone.utc):%H:%M:%S}Z] card_max upsert failed "
                            f"({upsert_exc!r}); next-cycle guard will lag"
                        )
                    partial_note = " [PARTIAL]" if is_partial else ""
                    by_venue_str = ", ".join(
                        f"{v}={n}" for (_, v), n in sorted(new_counts.items())
                    )
                    print(
                        f"[{datetime.now(timezone.utc):%H:%M:%S}Z] published {c['total']} races "
                        f"({c['registered']} registered, {c['open']} open) "
                        f"by_venue[{by_venue_str}]{partial_note}"
                    )
                    if partial_warns:
                        for w in partial_warns:
                            print(f"  PARTIAL: {w}")
        except Exception as exc:  # noqa: BLE001 - loud, but keep the loop alive
            print(f"cycle failed: {exc!r}")
        if args.once:
            break
        time.sleep(max(5, args.interval))


if __name__ == "__main__":
    main()
