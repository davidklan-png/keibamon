"""Realtime import + silver build, verified against real captured O1/O2 records."""
import gzip
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "jravan"))
from import_realtime import run_import  # noqa: E402

from keibamon_core.ingestion.jravan_silver import build_jravan_odds_timeseries  # noqa: E402
from keibamon_core.ingestion.odds import ODDS_TABLE  # noqa: E402
from keibamon_core.lake import write_parquet  # noqa: E402
from keibamon_core.paths import LakePaths  # noqa: E402

# Real JV-Link realtime 0B30 records (Takarazuka R11, 13:39 JST snapshot).
O1_RAW = "O112026061420260614090304110614133918007773010075050200600303205317040566100500240106032207072240180804670909041408101762151107561212117314130698111411521315017306160056021700650418196316                                                                                010018002502020022003105030252038816040070010510050013001601060052007908070263040517080053008009090050007607100171026315110084012712120108016513130072010811140112017014150034005006160018002603170020002904180273042118                                                                                                                        110021208120065320130003901140064519150048312160061417170019707180005603221254036230054516240298032250238229260282431270110824280073621330053415340048713350038609360039110370014204380004002441188435450238028460241630470114125480061718550794934560185927570103123580045911660477033670099622680052014770116826780015305880018906000087052500000449525100003051740"
O2_RAW = "O21202606142026061409030411061413391800701020001890050103012181094010400133203101050000770020106001196027010701178009101080009730230109000850020011000603307101110023490460112004791064011300227704301140040140580115000498015011600019800701170002070080118018318108020301026208502040015560360205000077002020600119702802070090380800208001338032020900116402502100056990670211003000051021200451806102130024900470214003385054021500058801802160002330110217000195006021801404609903040288721270305004561062030602196511503070370221320308021725114030902811312403100537061440311046723138031206314414803130510021410314062318146031502292811603160119010920317014484100031809736315204050006010190406008026077040702667212104080059850700409006504075041002340711704110149551020412020324111041301007308304140124830960415002276042041600168603704170020830390418052205142050600051201605070047820630508000455014050900045001305100023370450511001143024051200208003805130008630210514001405033051500021901005160000750010517000099004051800584706906070248291190608005740068060900550006606100202341100611010300086061202070411306130104180870614010189084061500316405306160014210340617001444035061805073014007080238111180709029317128071004134613607110437801370712049646139071303947813407140533751430715017484107071601080308807170136080970718099918153080900520106508100203501120811011689090081201571510308130064500740814014883101081500225004108160011810260817001296029081804104313509100161771050911009622082091201241109509130111480890914017306106091500232504409160009240220917001331030091803867613310110252111201012033063131101302768012310140284071261015011931093101600420105910170062270721018082514151111200950908111130201951091114028122125111500727907611160027480481117003119052111806119614512130271821221214031964130121500829007912160028950501217004324060121807837115013140160631041315003439055131600220404013170027750491318062563147141500644207314160035140561417003946057141807766814915160004210121517000516017151802944412916170002170091618008287078171801388009800012286703"


def _wrap(rid, raw, ch):
    ts = "2026-06-14T04:40:07.587695Z"
    return {"source_name": "jravan_rt", "source_record_id": f"{rid}:{ch}",
            "raw_uri": "2026061409030411", "content_hash": ch, "ingested_at": ts,
            "published_time": ts, "available_at": ts, "record_id": rid,
            "spec": f"RT_{rid}", "raw": raw, "race_key": "2026061409030411",
            "captured_at": ts, "seconds_to_post": -7193, "pool": "0B30",
            "record_type": rid}


def _wrap_current(rid, raw, ch, *, date="20260621", racekey="02010401"):
    """Post-rescue capture-PC shape (no race_key; raw_uri is the JV-Data filename).

    Regression for 2026-06-21 weekend ingest: producer dropped `race_key`,
    `record_type`, `pool`, `captured_at`, `seconds_to_post` and now emits
    `raw_uri="0B30YYYYMMDD<jyo><race>.rtd"` (date at byte offset 4). Without
    `_extract_date`'s offset-4 fallback these records landed in rt-unknown.
    """
    ts = f"{date}T001510356385Z"
    return {"source_name": "jravan_rt", "source_record_id": f"{rid}:{ch}",
            "raw_uri": f"0B30{date}{racekey}.rtd", "content_hash": ch,
            "ingested_at": "2026-06-21T00:15:10.356385Z",
            "published_time": ts, "available_at": ts, "record_id": rid,
            "spec": "0B30", "raw": raw}


def _make_usb(root: Path):
    d = root / "incoming" / "realtime" / "20260614" / "2026061409030411"
    d.mkdir(parents=True)
    with gzip.open(d / "20260614T044007Z.ndjson.gz", "wt", encoding="utf-8") as fh:
        fh.write(json.dumps(_wrap("O1", O1_RAW, "hashO1")) + "\n")
        fh.write(json.dumps(_wrap("O2", O2_RAW, "hashO2")) + "\n")


def test_realtime_import_is_idempotent_and_lands_bronze(tmp_path):
    usb, lake_root = tmp_path / "xfer", tmp_path / "lake"
    _make_usb(usb)
    out = run_import(usb, lake_root)
    assert out["written"] == 2 and out["dates"] == ["20260614"]
    o1 = lake_root / "raw" / "jravan_rt" / "rt-20260614" / "O1.rt-20260614.ndjson.gz"
    assert o1.exists()
    # re-run: nothing new, nothing duplicated
    out2 = run_import(usb, lake_root)
    assert out2["written"] == 0 and out2["skipped"] == 2
    with gzip.open(o1, "rt", encoding="utf-8") as fh:
        assert sum(1 for line in fh if line.strip()) == 1  # still one O1 record


def test_realtime_feeds_odds_timeseries_with_correct_odds(tmp_path):
    usb, lake_root = tmp_path / "xfer", tmp_path / "lake"
    _make_usb(usb)
    run_import(usb, lake_root)
    lake = LakePaths(root=lake_root)
    res = build_jravan_odds_timeseries(lake)
    assert res["jravan_odds_timeseries"] > 0
    ds = (lake.silver_dataset("jravan_odds_timeseries") / "**" / "*.parquet").as_posix()
    # Croix du Nord (#05) win odds 2.4, sourced from the realtime capture, PIT-stamped
    row = duckdb.execute(
        f"SELECT race_id, win_odds, source_name, available_at "
        f"FROM read_parquet('{ds}', hive_partitioning=true) "
        f"WHERE source_name='jravan_rt' AND pool='win' AND sel='05'"
    ).fetchone()
    assert row is not None
    assert row[0] == "jra-20260614-09-11"
    assert abs(row[1] - 2.4) < 1e-9
    # available_at is the wrapper PIT instant (04:40:07Z), NOT the announce minute.
    # DuckDB returns TIMESTAMPTZ in the *session* tz (JST here -> 13:40:07+09:00),
    # so compare the normalized instant, not str().
    available_utc = row[3].astimezone(timezone.utc)
    assert available_utc.replace(microsecond=0) == datetime(2026, 6, 14, 4, 40, 7, tzinfo=timezone.utc)


def test_mixed_source_write_no_timestamp_collision(tmp_path):
    """netkeiba (parquet datetime) + realtime (bronze ISO string) in one table.

    Regression for the ingested_at/published_time type collision: the realtime
    branch's string timestamps must coerce so pyarrow sees one uniform column.
    """
    usb, lake_root = tmp_path / "xfer", tmp_path / "lake"
    _make_usb(usb)
    run_import(usb, lake_root)
    lake = LakePaths(root=lake_root)
    # a netkeiba odds_snapshots row carrying real datetimes (the other side of the collision)
    dt = datetime(2026, 6, 14, 4, 40, 0, tzinfo=timezone.utc)
    write_parquet([{
        "race_id": "r-2026-0614-hanshin-11", "horse_number": 5, "win_odds": 2.1,
        "place_odds_low": 1.1, "place_odds_high": 1.3, "popularity": 1, "status": "open",
        "captured_at": dt, "available_at": dt, "source_name": "netkeiba",
        "source_record_id": "nk:1", "raw_uri": "netkeiba:x", "content_hash": "nkhash",
        "ingested_at": dt, "published_time": dt,
    }], lake.silver_table(ODDS_TABLE))

    res = build_jravan_odds_timeseries(lake)  # must not raise ArrowTypeError
    assert res["jravan_odds_timeseries"] > 0
    ds = (lake.silver_dataset("jravan_odds_timeseries") / "**" / "*.parquet").as_posix()
    srcs = {r[0] for r in duckdb.execute(
        f"SELECT DISTINCT source_name FROM read_parquet('{ds}', hive_partitioning=true)").fetchall()}
    assert {"jravan_rt", "netkeiba"} <= srcs
    types = duckdb.execute(
        f"SELECT DISTINCT typeof(ingested_at) FROM read_parquet('{ds}', hive_partitioning=true)").fetchall()
    assert len(types) == 1 and "TIMESTAMP" in types[0][0].upper()  # one uniform type


def test_current_shape_record_lands_under_correct_date(tmp_path):
    """Post-rescue capture-PC records (no race_key; raw_uri='0B30YYYYMMDD...rtd')
    must group under rt-<date>, not rt-unknown.

    Regression for the 2026-06-21 weekend ingest: 23k+ records would have
    landed in rt-unknown without _extract_date's offset-4 fallback, breaking
    the silver builder (it expects rt-<date>).
    """
    usb, lake_root = tmp_path / "xfer", tmp_path / "lake"
    d = usb / "incoming" / "realtime" / "20260621" / "2026062102010401"
    d.mkdir(parents=True)
    with gzip.open(d / "20260621T001510356385Z.ndjson.gz", "wt", encoding="utf-8") as fh:
        fh.write(json.dumps(_wrap_current("O1", O1_RAW, "hashO1new")) + "\n")
        fh.write(json.dumps(_wrap_current("O2", O2_RAW, "hashO2new")) + "\n")
    out = run_import(usb, lake_root)
    assert out["written"] == 2
    assert out["dates"] == ["20260621"]
    o1 = lake_root / "raw" / "jravan_rt" / "rt-20260621" / "O1.rt-20260621.ndjson.gz"
    assert o1.exists(), "current-shape O1 record must land in rt-20260621, not rt-unknown"
    # rt-unknown must NOT exist (the regression symptom)
    assert not (lake_root / "raw" / "jravan_rt" / "rt-unknown").exists()


def test_extract_date_falls_back_through_known_fields():
    """_extract_date tries race_key, then timestamps, then 0B30 raw_uri offset-4."""
    sys.path.insert(0, str(ROOT / "tools" / "jravan"))
    from import_realtime import _extract_date  # noqa: E402
    # legacy shape: race_key wins
    assert _extract_date({"race_key": "2026061409030411"}) == "20260614"
    # current shape: published_time wins (raw_uri also has the date)
    assert _extract_date(
        {"published_time": "20260621T001510356385Z",
         "raw_uri": "0B302026062102010401.rtd"}
    ) == "20260621"
    # current shape without published_time: raw_uri offset-4 wins
    assert _extract_date({"raw_uri": "0B302026062102010401.rtd"}) == "20260621"
    # no date anywhere
    assert _extract_date({"raw_uri": "garbage"}) == "unknown"
    assert _extract_date({}) == "unknown"
