import datetime
import io
import json
import os
import shutil
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout, redirect_stderr

from _load import load, FIX

scan = load("trader-scanner", "scan")

SDIR = os.path.join(FIX, "trader-scanner")
# The engine fixtures are the upstream repo's real US bars moved onto the NSE clock by
# tests/retime_fixtures.py (9:30 ET -> 9:15 IST, Tue Oct 20 -> Wed Oct 21); prices unchanged.
WALL = os.path.join(SDIR, "wall5m-2026-10-19.json.gz")       # 234 5-min charts, Oct 19 2026
DAILY = os.path.join(SDIR, "daily-spark-2026-10-19.json")    # 19 daily charts as one spark answer
LIVE = os.path.join(SDIR, "spark-3mo-live-2026-10-21.json")  # a 20-symbol spark answer
EQUITY = os.path.join(FIX, "nse", "EQUITY_L-sample.csv")    # NSE's equity list, in its real format
RELIANCE = os.path.join(FIX, "nse", "RELIANCE-2026-11-27-5m.json")  # real NSE bars, Fri Nov 27 2026
SPARK5 = os.path.join(SDIR, "spark-5m-live-2026-10-21-0946.json")  # "fetched" 9:46:47 AM IST Oct 21
TSLA5 = os.path.join(SDIR, "TSLA-5m-live-2026-10-21-0946.json")    # the v8 chart fetched with it
DT = datetime.datetime
D = datetime.date


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = scan.main(argv)
    return code, out.getvalue(), err.getvalue()


def ts(ist_text):
    """India wall-clock text -> unix seconds."""
    utc = scan.ist_to_utc(DT.strptime(ist_text, "%Y-%m-%d %H:%M:%S" if ist_text.count(":") == 2
                                      else "%Y-%m-%d %H:%M"))
    return int((utc - DT(1970, 1, 1)).total_seconds())


def bars_series(day, closes, highs=None, lows=None, start="09:15", extra=None):
    """A v8-like series of 5-min bars from `start` on `day` (YYYY-MM-DD)."""
    t0 = DT.strptime(day + " " + start, "%Y-%m-%d %H:%M")
    t = [ts((t0 + datetime.timedelta(minutes=5 * i)).strftime("%Y-%m-%d %H:%M")) for i in range(len(closes))]
    s = {"t": t, "c": list(closes), "h": list(highs or [c + 0.1 if c is not None else None for c in closes]),
         "l": list(lows or [c - 0.1 if c is not None else None for c in closes]), "o": None,
         "v": [1000] * len(closes), "meta": {}}
    for when, c in (extra or []):
        s["t"].append(ts(when))
        for k in ("c", "h", "l"):
            s[k].append(c)
        s["v"].append(10)
    return s


class Universe(unittest.TestCase):
    def setUp(self):
        with open(EQUITY, encoding="utf-8") as fh:
            self.text = fh.read()
        self.kept, self.counts = scan.build_universe(self.text)

    def test_the_kept_list(self):
        self.assertEqual([s for s, _ in self.kept],
                         ["BAJAJ-AUTO", "HDFCBANK", "INFY", "M&M", "RELIANCE", "TCS"])
        self.assertEqual(self.counts["rows"], 8)
        self.assertEqual(self.counts["series BE"], 1)   # trade-for-trade: delivery only, no intraday
        self.assertEqual(self.counts["series BZ"], 1)
        self.assertEqual(dict(self.kept)["M&M"], "Mahindra & Mahindra Limited")

    def test_rules(self):
        self.assertEqual(scan.classify({"SYMBOL": "RELIANCE", "SERIES": "EQ"}), "keep")
        self.assertEqual(scan.classify({"SYMBOL": "BAJAJ-AUTO", "SERIES": " EQ "}), "keep")
        self.assertEqual(scan.classify({"SYMBOL": "20MICRONS", "SERIES": "BE"}), "series BE")
        self.assertEqual(scan.classify({"SYMBOL": "NIFTY 50", "SERIES": "EQ"}), "not a plain symbol")
        self.assertEqual(scan.classify({"SYMBOL": "X", "SERIES": ""}), "series blank")

    def test_header_with_spaces_and_bom(self):
        rows = scan.parse_equity_list("\ufeffSYMBOL, NAME OF COMPANY , SERIES\r\nINFY,Infosys Limited,EQ\r\n\r\n")
        self.assertEqual(rows, [{"SYMBOL": "INFY", "NAME OF COMPANY": "Infosys Limited", "SERIES": "EQ"}])

    def test_not_an_equity_list(self):
        with self.assertRaises(scan.ScanError):
            scan.parse_equity_list("<html>maintenance</html>")
        with self.assertRaises(scan.ScanError):
            scan.parse_equity_list("")


class Time(unittest.TestCase):
    def test_ist_and_clock(self):
        self.assertEqual(scan.ts_to_ist(1792416600 - 9 * 3600 - 45 * 60), DT(2026, 10, 19, 9, 15))  # TSLA's first bar
        self.assertEqual(scan.ts_to_ist(ts("2026-12-01 09:15")), DT(2026, 12, 1, 9, 15))
        self.assertEqual(scan.parse_now("2026-10-19 10:00"), DT(2026, 10, 19, 4, 30))
        self.assertEqual(scan.parse_now("2026-12-01 10:00"), DT(2026, 12, 1, 4, 30))   # no DST in India
        self.assertEqual(scan.parse_now("2026-10-19T04:30:00Z"), DT(2026, 10, 19, 4, 30))
        self.assertEqual(scan.parse_now("2026-10-19T10:00:00+05:30"), DT(2026, 10, 19, 4, 30))
        self.assertEqual(scan.clock_label(DT(2026, 10, 19, 10, 15)), "10:15 AM")
        self.assertEqual(scan.clock_label(datetime.time(12, 5)), "12:05 PM")
        with self.assertRaises(scan.ScanError):
            scan.parse_now("tomorrow")
        with self.assertRaises(scan.ScanError):
            scan.parse_hhmm("25:00")

    def test_nse_calendar(self):
        self.assertEqual(scan.trading_day(D(2026, 10, 20)), (False, "NSE holiday: Dussehra"))
        self.assertEqual(scan.trading_day(D(2026, 11, 10))[0], False)       # Diwali-Balipratipada
        self.assertEqual(scan.trading_day(D(2026, 11, 26)), (True, ""))     # US Thanksgiving: NSE is open
        self.assertEqual(scan.session(D(2026, 10, 19)), (datetime.time(9, 15), datetime.time(15, 15)))


class Spark(unittest.TestCase):
    def test_a_real_spark_answer(self):
        with open(LIVE, encoding="utf-8") as fh:
            text = fh.read()
        wanted = {s: s for s in ["AAPL", "TSLA", "BRK-B", "ZZZZQX"]}
        data = scan.parse_spark(text, wanted)
        self.assertEqual(len(data), 19)            # 20 asked; Yahoo silently drops the made-up ZZZZQX
        self.assertNotIn("ZZZZQX", data)
        self.assertIn("BRK-B", data)               # BRK-B.NS comes back as ours
        t = data["TSLA"]
        self.assertEqual(len(t["t"]), 65)
        self.assertIsNone(t["h"])                  # spark is closes only
        self.assertEqual(t["c"][-1], 368.06)
        self.assertEqual(t["meta"]["regularMarketVolume"], 38651173)
        self.assertEqual(data["AMC"]["meta"]["regularMarketPrice"], 2.98)
        closes = scan.daily_closes(t, scan.parse_now("2026-10-21 09:00"))
        self.assertEqual(closes[-1], (D(2026, 10, 19), 368.06))
        # the same answer read during Monday's session: Monday's bar is still in progress
        closes = scan.daily_closes(t, scan.parse_now("2026-10-19 12:00"))
        self.assertEqual(closes[-1][0], D(2026, 10, 16))

    def test_spark_errors(self):
        too_many = '{"spark":{"result":null,"error":{"code":"Bad Request",' \
                   '"description":"Number of symbols needs to be less than or equal to 20"}}}'
        with self.assertRaises(scan.ScanError) as cm:
            scan.parse_spark(too_many)
        self.assertIn("less than or equal to 20", str(cm.exception))
        self.assertEqual(scan.parse_spark('{"spark":{"result":[],"error":null}}'), {})
        with self.assertRaises(scan.ScanError):
            scan.parse_spark('{"chart":{}}')

    def test_urls(self):
        self.assertEqual(scan.spark_path(["BAJAJ-AUTO", "reliance", "M&M"], "3mo", "1d"),
                         "/v7/finance/spark?symbols=BAJAJ-AUTO.NS,RELIANCE.NS,M%26M.NS&range=3mo&interval=1d")
        self.assertEqual(scan.chart_path("TSLA", "1d", "5m"), "/v8/finance/chart/TSLA.NS?range=1d&interval=5m")
        self.assertEqual(scan.chart_path("RELIANCE.NS", "1d", "5m"), "/v8/finance/chart/RELIANCE.NS?range=1d&interval=5m")
        self.assertEqual(scan.nse_symbol("M%26M.NS"), "M&M")
        self.assertEqual(scan.nse_symbol("infy.bo"), "INFY")


class Network(unittest.TestCase):
    """429s and 5xx without the network."""

    def setUp(self):
        self.calls, self.sleeps = [], []
        self._get, self._sleep = scan.http_get, scan.SLEEP
        scan.SLEEP = self.sleeps.append
        with open(LIVE, encoding="utf-8") as fh:
            self.body = fh.read()

    def tearDown(self):
        scan.http_get, scan.SLEEP = self._get, self._sleep

    def answers(self, codes):
        codes = list(codes)

        def fake(url, timeout=20):
            self.calls.append(url.split("/v")[0])
            code = codes.pop(0) if codes else 200
            if code != 200:
                raise urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(b""))
            return self.body
        scan.http_get = fake

    def test_429_falls_back_then_waits_once(self):
        self.answers([429, 429, 200])
        text = scan.yahoo_get("/v7/finance/spark?symbols=TSLA&range=3mo&interval=1d")
        self.assertEqual(text, self.body)
        self.assertEqual(self.calls, ["https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com",
                                      "https://query2.finance.yahoo.com"])
        self.assertEqual(self.sleeps, [scan.BACKOFF])

    def test_5xx_goes_to_query1_without_waiting(self):
        self.answers([503, 200])
        scan.yahoo_get("/v8/finance/chart/TSLA?range=1d&interval=5m")
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.sleeps, [])

    def test_429_for_good_is_reported_as_partial(self):
        self.answers([200] + [429] * 10)
        syms = ["AAPL", "TSLA", "NVDA", "BRK-B", "AMC", "ZZZZQX", "MSFT", "AMZN", "META", "GOOGL", "PLTR", "AMD",
                "INTC", "F", "BAC", "KO", "PLUG", "SOFI", "RIVN", "LCID"] + ["X%02d" % i for i in range(20)]
        data, failed = scan.fetch_spark(syms, "3mo", "1d", 0.3)
        self.assertEqual(len(data), 19)
        self.assertEqual(failed["ZZZZQX"], "no data from Yahoo")
        self.assertEqual(len(failed), 21)
        self.assertIn("HTTP 429", failed["X00"])
        self.assertEqual(self.sleeps, [0.3, scan.BACKOFF])  # a pause between batches, one backoff
        hits, counts, _ = scan.scan_daily(data, syms, scan.parse_now("2026-10-21 09:00"), 5, 1000000)
        self.assertEqual(counts["requested"], 40)
        self.assertEqual(counts["fetched"], 19)

    def test_a_404_is_final(self):
        self.answers([404])
        with self.assertRaises(scan.ScanError):
            scan.yahoo_get("/v8/finance/chart/NOPE?range=1d&interval=5m")
        self.assertEqual(len(self.calls), 1)


class Daily(unittest.TestCase):
    # Hand-checked from the closes (see the numbers in the comments): through Fri Oct 16 2026.
    EXPECT = {
        "BLK": ["breakout_20d"],    # 1134.38 > 1120.78, the best close of the 20 before
        "CI": ["breakout_20d"],     # 302.30 > 298.81
        "XOM": ["breakout_20d"],    # 178.98 > 177.01
        "HD": ["breakout_20d"],     # 309.63 > 308.24
        "KO": ["breakout_20d"],     # 93.90 > 92.00 (a closing high; its intraday high was not taken out)
        "CCL": ["bull_flag"],       # up 18.4 % over the 10 sessions, last 5 closes in a 3.2 % range
        "RCL": ["bull_flag"],       # up 16.3 %, 2.6 % range
        "F": ["reclaim_ma20"],      # 12.31 under 12.41, then 12.43 over 12.37
        "JPM": ["reclaim_ma20"],    # 335.53 under 336.15, then 339.72 over 335.65
        "GE": ["reclaim_ma20"],     # 312.00 under 312.90, then 313.83 over 312.88
        "BAC": ["oversold"],        # RSI 24.0
        "PLUG": ["oversold"],       # RSI 21.0
        "MS": ["oversold"],         # RSI 25.5
        "RIVN": ["oversold"],       # RSI 22.7
        "PNC": ["oversold_bounce"],  # RSI 27.1 on Thursday, closed up Friday (214.94 -> 217.39), RSI 34.0
    }
    # The reel's refs/scan.py tags for the same charts (it used highs and lows): all reproduced.
    REEL = {"BLK": "breakout_20d", "CI": "breakout_20d", "XOM": "breakout_20d", "HD": "breakout_20d",
            "CCL": "bull_flag", "F": "reclaim_ma20", "JPM": "reclaim_ma20", "GE": "reclaim_ma20",
            "BAC": "oversold", "PLUG": "oversold", "MS": "oversold", "RIVN": "oversold"}

    def setUp(self):
        self.data, self.errors = scan.load_offline(DAILY)
        self.syms = sorted(self.data)

    def test_setups_before_the_open(self):
        self.assertEqual(len(self.syms), 19)
        hits, counts, last = scan.scan_daily(self.data, self.syms, scan.parse_now("2026-10-19 09:00"), 0, 0)
        self.assertEqual({h["symbol"]: h["setups"] for h in hits}, self.EXPECT)
        self.assertEqual(last, D(2026, 10, 16))
        self.assertEqual(counts, {"requested": 19, "fetched": 19, "illiquid": 0, "short": 0, "scanned": 19,
                                  "hits": 15})
        for sym, tag in self.REEL.items():
            self.assertIn(tag, self.EXPECT[sym], sym)
        blk = [h for h in hits if h["symbol"] == "BLK"][0]
        self.assertEqual((blk["price"], blk["rsi"], blk["close_date"]), (1134.38, 63.7, "2026-10-16"))

    def test_the_in_progress_bar_is_dropped(self):
        before = scan.scan_daily(self.data, self.syms, scan.parse_now("2026-10-19 09:00"), 0, 0)
        during = scan.scan_daily(self.data, self.syms, scan.parse_now("2026-10-19 10:35"), 0, 0)
        self.assertEqual(before, during)
        bars = scan.daily_closes(self.data["TSLA"], scan.parse_now("2026-10-19 15:44"))
        self.assertEqual(bars[-1], (D(2026, 10, 16), 354.7200012207031))
        bars = scan.daily_closes(self.data["TSLA"], scan.parse_now("2026-10-19 15:45"))
        self.assertEqual(bars[-1], (D(2026, 10, 19), 365.7950134277344))

    def test_todays_bar_counts_once_the_close_is_set(self):
        # NSE closes at 3:30 PM and its closing price lands after: today's bar counts from 3:45
        s = {"t": [ts("2026-11-26 09:15"), ts("2026-11-27 09:15")], "c": [10.0, 11.0], "meta": {}}
        self.assertEqual(len(scan.daily_closes(s, scan.parse_now("2026-11-27 15:30"))), 1)
        self.assertEqual(len(scan.daily_closes(s, scan.parse_now("2026-11-27 15:45"))), 2)
        # a holiday: the last bar is complete all day
        s = {"t": [ts("2026-11-09 09:15")], "c": [10.0], "meta": {}}
        self.assertEqual(len(scan.daily_closes(s, scan.parse_now("2026-11-10 11:00"))), 1)

    def test_liquidity_filter(self):
        # meta is Yahoo's as of 10:35 AM Monday, so the volume is the day's so far
        hits, counts, _ = scan.scan_daily(self.data, self.syms, scan.parse_now("2026-10-19 10:35"), 5, 1000000)
        self.assertEqual(sorted(h["symbol"] for h in hits), ["BAC", "CCL", "F", "JPM", "KO", "RIVN", "XOM"])
        self.assertEqual(counts["illiquid"], 8)     # PLUG under 5; BLK, CI, HD, RCL, GE, MS, PNC under 1M so far
        self.assertEqual(counts["scanned"], 11)

    def test_short_and_empty_charts(self):
        s = {"t": [ts("2026-10-%02d 09:15" % d) for d in range(1, 11)], "c": [10.0] * 10,
             "meta": {"regularMarketPrice": 10, "regularMarketVolume": 5000000}}
        hits, counts, last = scan.scan_daily({"X": s, "E": {"t": [], "c": [], "meta": {}}}, ["X", "E", "GONE"],
                                             scan.parse_now("2026-10-20 09:00"), 5, 1000000)
        self.assertEqual(hits, [])
        self.assertEqual((counts["fetched"], counts["short"], counts["illiquid"], counts["scanned"]), (2, 1, 1, 0))
        self.assertIsNone(last)

    def test_rsi_matches_the_reel_math(self):
        self.assertIsNone(scan.rsi([1.0] * 10))
        self.assertEqual(scan.rsi([float(x) for x in range(1, 40)]), 100.0)
        closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61,
                  46.28, 46.28]
        self.assertAlmostEqual(scan.rsi(closes), 70.46, places=1)  # Wilder's textbook example


class Orb(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.errors = scan.load_offline(WALL)
        cls.syms = sorted(set(cls.data) | set(cls.errors))

    def scan_at(self, now, min_price=0, syms=None, or_minutes=15):
        day, cutoff = scan.orb_window(scan.parse_now(now), None, or_minutes, datetime.time(14, 45))
        return scan.scan_orb(self.data, syms or self.syms, day, cutoff, or_minutes, min_price, 0)

    def test_the_reel_scan_at_1000(self):
        hits, counts, failed = self.scan_at("2026-10-19 10:00")
        self.assertEqual(len(self.syms), 234)
        self.assertEqual(counts["scanned"], 231)          # usable charts
        self.assertEqual(len(hits), 42)
        self.assertEqual(self.errors, {"SQ": "no data for SQ: No data found, symbol may be delisted"})
        self.assertEqual(counts["unusable"], 2)            # WBD (no bars), PARA (missing bars)
        tsla = [h for h in hits if h["symbol"] == "TSLA"][0]
        self.assertEqual(tsla, {"symbol": "TSLA", "setups": ["orb"], "price": 364.18, "at": "10:00 AM",
                                "bar_start": "09:55", "bar_index": 8, "or_high": 362.18, "or_low": 354.47,
                                "pct_over": 0.55})
        self.assertEqual(hits[0]["symbol"], "AMC")         # sorted by time, then symbol
        self.assertEqual([h["at"] for h in hits], sorted([h["at"] for h in hits], key=lambda x: scan.parse_hhmm(
            x[:-3]).hour % 12 * 60 + int(x[-5:-3])))
        self.assertEqual(sum(1 for h in hits if h["at"] == "10:00 AM"), 11)
        lly = [h for h in hits if h["symbol"] == "LLY"][0]
        self.assertEqual((lly["price"], lly["or_high"], lly["pct_over"]), (1255.0, 1254.99, 0.0))

    def test_price_floor(self):
        hits, counts, _ = self.scan_at("2026-10-19 10:00", min_price=5)
        self.assertEqual(len(hits), 41)                    # AMC at 2.97 drops out
        self.assertEqual(counts["illiquid"], 9)
        self.assertNotIn("AMC", [h["symbol"] for h in hits])

    def test_in_progress_bar_and_no_breakout_yet(self):
        hits, _, _ = self.scan_at("2026-10-19 09:59", syms=["TSLA"])
        self.assertEqual(hits, [])                         # the 9:55 bar is not done until 10:00
        hits, _, _ = self.scan_at("2026-10-19 10:00", syms=["TSLA"])
        self.assertEqual(hits[0]["at"], "10:00 AM")

    def test_the_live_tick_is_dropped(self):
        s = self.data["TSLA"]
        self.assertEqual(scan.ts_to_ist(s["t"][-1]), DT(2026, 10, 19, 10, 43, 7))   # off the grid
        bars = scan.session_bars(s, D(2026, 10, 19), DT(2026, 10, 19, 10, 44))
        self.assertEqual(len(bars), 17)                    # 9:15 to 10:35; 10:40 in progress, the tick dropped
        self.assertTrue(scan.usable(bars, D(2026, 10, 19), DT(2026, 10, 19, 10, 44), 3))
        hits, _, _ = self.scan_at("2026-10-19 10:45", syms=["TSLA"])
        self.assertEqual(hits[0]["price"], 364.18)         # still the first close above the range

    def test_stage_one_is_a_necessary_condition(self):
        day, cut = D(2026, 10, 19), DT(2026, 10, 19, 10, 0)
        for sym, s in self.data.items():
            bars = scan.session_bars(s, day, cut)
            if scan.usable(bars, day, cut, 3) and scan.orb_hit(bars, 3):
                self.assertTrue(scan.orb_candidate(bars, 3), sym)

    def test_confirm_uses_the_v8_highs(self):
        spark_like = {k: dict(v, h=None, l=None) for k, v in self.data.items()}  # closes only, like spark
        asked = []

        def confirm(sym):
            asked.append(sym)
            return self.data[sym]
        hits, counts, failed = scan.scan_orb(spark_like, self.syms, D(2026, 10, 19), DT(2026, 10, 19, 10, 0), 15,
                                             0, 0, confirm)
        self.assertEqual(len(hits), 42)
        self.assertEqual(counts["candidates"], len(asked))
        self.assertLess(len(asked), 231)                   # stage 1 skipped most charts

        def broken(sym):
            raise scan.ScanError("Yahoo answered HTTP 429 for /v8/finance/chart/%s" % sym)
        hits, counts, failed = scan.scan_orb(spark_like, ["TSLA", "KO"], D(2026, 10, 19),
                                             DT(2026, 10, 19, 10, 0), 15, 0, 0, broken)
        self.assertEqual(hits, [])
        self.assertIn("429", failed["TSLA"])

    def test_a_missing_bar_makes_a_chart_unusable(self):
        s = bars_series("2026-10-21", [10, 10.2, 10.1, None, 10.5, 10.6, 10.7, 10.8, 10.9])
        bars = scan.session_bars(s, D(2026, 10, 21), DT(2026, 10, 21, 10, 0))
        self.assertFalse(scan.usable(bars, D(2026, 10, 21), DT(2026, 10, 21, 10, 0), 3))

    def test_a_30_minute_range_and_the_315_end(self):
        closes = [100, 101, 100.5, 100.8, 101.2, 100.9, 101.5] + [101.0] * 40
        s = bars_series("2026-11-27", closes, highs=[c + 0.2 for c in closes])
        hits, counts, _ = scan.scan_orb({"X": s}, ["X"], D(2026, 11, 27), DT(2026, 11, 27, 12, 0), 30, 0, 0)
        self.assertEqual(counts["scanned"], 1)
        self.assertEqual(hits[0]["at"], "9:50 AM")         # range 9:15 to 9:45 (high 101.4), the 9:45 bar 101.5
        self.assertEqual(hits[0]["or_high"], 101.4)
        bars = scan.session_bars(s, D(2026, 11, 27), DT(2026, 11, 27, 12, 59))
        self.assertEqual(scan.ts_to_ist(s["t"][0]), DT(2026, 11, 27, 9, 15))
        self.assertEqual(len(bars), 44)                    # 9:15 to 12:50 done at 12:59
        with self.assertRaises(scan.ScanError) as cm:
            scan.orb_window(scan.parse_now("2026-11-27 15:20"), None, 15, datetime.time(14, 45))
        self.assertIn("closed at 3:15 PM", str(cm.exception))
        self.assertIn("NSE itself closes at 3:30 PM", str(cm.exception))

    def test_real_nse_day_drops_the_closing_session(self):
        # RELIANCE, Fri Nov 27 2026, as Yahoo serves NSE: a 0-volume 9:15 bar, a 3:15 stub,
        # an empty 3:20 bar and the 3:25 closing print
        with open(RELIANCE, encoding="utf-8") as fh:
            s = scan.parse_chart(fh.read(), "RELIANCE")
        self.assertEqual(s["meta"]["symbol"], "RELIANCE.NS")
        day = D(2026, 11, 27)
        bars = scan.session_bars(s, day, DT(2026, 11, 27, 15, 30))
        self.assertEqual(len(bars), 72)                    # 9:15 to 3:10, every slot
        self.assertEqual((bars[0]["start"].strftime("%H:%M"), bars[-1]["start"].strftime("%H:%M")), ("09:15", "15:10"))
        self.assertEqual(bars[0]["v"], 0)
        self.assertTrue(scan.usable(bars, day, DT(2026, 11, 27, 15, 30), 3))
        self.assertIsNone(scan.orb_hit(bars, 3))           # never closed above 1,397.90 that day
        hits, counts, _ = scan.scan_orb({"RELIANCE": s}, ["RELIANCE"], day, DT(2026, 11, 27, 10, 0), 15, 50, 0)
        self.assertEqual((hits, counts["scanned"]), ([], 1))

    def test_window_messages(self):
        until = datetime.time(14, 45)

        def msg(now, at=None, until=until):
            with self.assertRaises(scan.ScanError) as cm:
                scan.orb_window(scan.parse_now(now), at, 15, until)
            return str(cm.exception)
        self.assertIn("weekend", msg("2026-10-17 10:00"))
        self.assertIn("NSE holiday: Prakash Gurpurb", msg("2026-11-24 10:00"))
        self.assertIn("Run orb again after 9:35 AM", msg("2026-10-19 09:25"))
        self.assertIn("Run orb again after 9:35 AM", msg("2026-10-19 09:32"))
        self.assertIn("expired", msg("2026-10-19 15:00"))
        self.assertIn("expired", msg("2026-10-19 11:15", until=datetime.time(10, 45)))
        self.assertIn("closed at 3:15 PM", msg("2026-10-19 15:30"))
        self.assertIn("later than now", msg("2026-10-19 09:45", at=datetime.time(10, 0)))
        self.assertIn("after the 3:15 PM end of the trading window", msg("2026-10-19 16:00", at=datetime.time(15, 20)))
        self.assertEqual(scan.orb_window(scan.parse_now("2026-10-19 15:30"), datetime.time(10, 0), 15, until),
                         (D(2026, 10, 19), DT(2026, 10, 19, 10, 0)))
        self.assertEqual(scan.orb_window(scan.parse_now("2026-10-19 09:35"), None, 15, until)[1],
                         DT(2026, 10, 19, 9, 35))
        with self.assertRaises(scan.ScanError):
            scan.orb_window(scan.parse_now("2026-10-19 10:00"), None, 7, until)


class LiveFiveMinute(unittest.TestCase):
    """A spark 5-minute answer and TSLA's v8 chart "fetched" at 9:46:47 AM IST on Wed Oct 21 2026."""

    def setUp(self):
        with open(SPARK5, encoding="utf-8") as fh:
            self.spark = scan.parse_spark(fh.read())
        with open(TSLA5, encoding="utf-8") as fh:
            self.v8 = scan.parse_chart(fh.read(), "TSLA")
        self.now = scan.parse_now("2026-10-21T04:16:48Z")

    def test_in_progress_bar_and_live_tick_are_dropped(self):
        self.assertEqual(len(self.spark), 20)
        self.assertIn("BRK-B", self.spark)
        t = self.spark["TSLA"]
        self.assertEqual(len(t["t"]), 8)                   # 9:15 ... 9:45 (in progress) + the 9:46:47 tick
        self.assertEqual(scan.ts_to_ist(t["t"][-1]), DT(2026, 10, 21, 9, 46, 47))
        day, cut = scan.orb_window(self.now, None, 15, datetime.time(14, 45))
        self.assertEqual(cut, DT(2026, 10, 21, 9, 46))
        bars = scan.session_bars(t, day, cut)
        self.assertEqual([b["start"].strftime("%H:%M") for b in bars], ["09:15", "09:20", "09:25", "09:30",
                                                                         "09:35", "09:40"])
        self.assertEqual(len(scan.session_bars(self.v8, day, cut)), 6)

    def test_tsla_broke_its_range_at_945(self):
        day, cut = scan.orb_window(self.now, None, 15, datetime.time(14, 45))
        hits, counts, failed = scan.scan_orb(self.spark, ["TSLA", "AMC"], day, cut, 15, 5, 0, lambda s: self.v8)
        # range 9:15 to 9:30: high 370.49 (the 9:15 bar), low 363.64; the 9:40 bar closed 370.585
        self.assertEqual(hits, [{"symbol": "TSLA", "setups": ["orb"], "price": 370.58, "at": "9:45 AM",
                                 "bar_start": "09:40", "bar_index": 5, "or_high": 370.49, "or_low": 363.64,
                                 "pct_over": 0.03}])
        self.assertEqual(counts["illiquid"], 1)            # AMC under the 5 floor

    def test_stage_two_cap_takes_the_most_traded(self):
        data, _ = scan.load_offline(WALL)
        spark_like = {k: dict(v, h=None, l=None) for k, v in data.items()}
        asked = []

        def confirm(sym):
            asked.append(sym)
            return data[sym]
        day, cut = D(2026, 10, 19), DT(2026, 10, 19, 10, 0)
        hits, counts, _ = scan.scan_orb(spark_like, sorted(data), day, cut, 15, 0, 0, confirm, max_confirm=10)
        self.assertEqual((counts["confirmed"], counts["unconfirmed"]), (10, counts["candidates"] - 10))
        self.assertIn("TSLA", asked)                       # the most traded by 10:00
        self.assertLessEqual(len(hits), 10)
        hits_all, _, _ = scan.scan_orb(spark_like, sorted(data), day, cut, 15, 0, 0, confirm, max_confirm=0)
        self.assertEqual(len(hits_all), 42)
        for h in hits:
            self.assertIn(h, hits_all)


class Cli(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.t = os.path.join(self.d, "trader")
        self.wl = os.path.join(self.t, "watchlist.json")

    def tearDown(self):
        shutil.rmtree(self.d)

    def read(self, path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def test_universe_daily_orb_end_to_end(self):
        uni = os.path.join(self.t, "universe.txt")
        code, text, _ = run(["universe", "--offline", EQUITY, "--out", uni])
        self.assertEqual(code, 0)
        self.assertIn("Kept 6 EQ-series stocks", text)
        self.assertIn("Dropped: 1 series BE, 1 series BZ.", text)
        with open(uni, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        self.assertEqual(len(lines), 6)
        self.assertIn("M&M|Mahindra & Mahindra Limited", lines)
        code, _, _ = run(["universe", "--offline", os.path.dirname(EQUITY), "--no-write"])  # a folder works too
        self.assertEqual(code, 1)                          # ...when it holds EQUITY_L.csv (this one does not)

        # daily over that universe plus KO and TSLA, with the fixture charts: only those two have charts
        with open(uni, "a", encoding="utf-8") as fh:
            fh.write("KO|The Coca-Cola Company\nTSLA|Tesla, Inc.\n")
        code, text, _ = run(["daily", "--universe", uni, "--offline", DAILY, "--now", "2026-10-19 09:00",
                             "--out", self.wl, "--min-volume", "0"])
        self.assertEqual(code, 0)
        self.assertIn("Fetched 2 of 8 charts (6 failed or had no data)", text)
        doc = self.read(self.wl)
        self.assertEqual((doc["mode"], doc["universe"], doc["scanned"], doc["failed"]), ("daily", 8, 2, 6))
        self.assertEqual(doc["hits"], [{"symbol": "KO", "setups": ["breakout_20d"], "price": 93.9,
                                        "close_date": "2026-10-16", "rsi": 75.3, "volume": 3680307}])
        self.assertEqual(doc["as_of"], "2026-10-16 close")

        # the reel's scan, at 10:00 AM IST on the NSE clock
        code, text, _ = run(["orb", "--offline", WALL, "--now", "2026-10-19 10:00", "--min-price", "0",
                             "--out", self.wl])
        self.assertEqual(code, 0)
        self.assertIn("42 of 231 charts closed above their opening-range high by 10:00 AM", text)
        self.assertIn("10:00 AM  TSLA    Rs 364.18  range 354.47 to 362.18  +0.55% over", text)
        self.assertIn("not a list of stocks to buy", text)
        doc = self.read(self.wl)
        self.assertEqual({k: doc[k] for k in ("created_by", "created_at", "mode", "as_of", "universe", "scanned",
                                              "source")},
                         {"created_by": "trader-scanner", "created_at": "2026-10-19T04:30:00Z", "mode": "orb",
                          "as_of": "2026-10-19 10:00 IST", "universe": 234, "scanned": 231, "source": "yahoo"})
        self.assertEqual(len(doc["hits"]), 42)
        self.assertIn({"symbol": "TSLA", "setups": ["orb"], "price": 364.18, "at": "10:00 AM", "bar_start": "09:55",
                       "bar_index": 8, "or_high": 362.18, "or_low": 354.47, "pct_over": 0.55}, doc["hits"])

        # the hits read back as a watchlist, with --at instead of --now
        code, text, _ = run(["orb", "--offline", WALL, "--at", "10:00", "--watchlist", self.wl, "--min-price", "0",
                             "--json", "--no-write"])
        self.assertEqual(code, 0)
        out = json.loads(text)
        self.assertEqual((out["universe"], out["scanned"], len(out["hits"])), (42, 42, 42))

    def test_partial_stage_two_is_said(self):
        """The networked path with a fake Yahoo that answers from the Oct 19 bundle."""
        bundle = json.loads(scan._read_maybe_gz(WALL))
        calls = []

        def get(path):
            calls.append(path)
            if path.startswith("/v7/finance/spark"):
                res = []
                for y in path.split("symbols=")[1].split("&")[0].split(","):
                    r = ((bundle.get(scan.nse_symbol(y)) or {}).get("chart") or {}).get("result")
                    if r:
                        closes = r[0]["indicators"]["quote"][0].get("close", [])
                        res.append({"symbol": y, "response": [dict(r[0], indicators={"quote": [{"close": closes}]})]})
                return json.dumps({"spark": {"result": res, "error": None}})
            return json.dumps(bundle[scan.nse_symbol(path.split("/chart/")[1].split("?")[0])])
        old_get, old_sleep, real_now = scan.yahoo_get, scan.SLEEP, scan.parse_now
        scan.yahoo_get, scan.SLEEP = get, (lambda s: None)
        scan.parse_now = lambda text: real_now(text or "2026-10-19 10:05")  # the machine clock, pinned
        uni = os.path.join(self.d, "u.txt")
        with open(uni, "w") as fh:
            fh.write("\n".join(sorted(bundle)) + "\n")
        try:
            code, text, _ = run(["orb", "--universe", uni, "--now", "2026-10-19 10:00", "--min-price", "0",
                                 "--max-confirm", "10", "--no-write"])
        finally:
            scan.yahoo_get, scan.SLEEP, scan.parse_now = old_get, old_sleep, real_now
        self.assertEqual(code, 0)
        self.assertIn("231 usable; 95 candidates, 10 confirmed", text)
        self.assertIn("PARTIAL: 85 more candidates were not checked", text)
        self.assertIn("5 of the 10 checked charts closed above their opening-range high by 10:00 AM", text)
        self.assertEqual(sum(1 for c in calls if c.startswith("/v8/")), 10)
        self.assertEqual(sum(1 for c in calls if c.startswith("/v7/")), 12)   # 234 symbols, 20 a request
        self.assertTrue(all("range=1d&interval=5m" in c for c in calls))

    def test_plain_messages_and_exit_codes(self):
        code, _, err = run(["orb", "--offline", WALL, "--now", "2026-10-17 10:00", "--out", self.wl])
        self.assertEqual(code, 1)
        self.assertIn("No session on Sat 2026-10-17 (weekend)", err)
        self.assertNotIn("Traceback", err)
        self.assertFalse(os.path.exists(self.wl))
        code, _, err = run(["orb", "--offline", WALL, "--now", "2026-10-19 09:29", "--out", self.wl])
        self.assertIn("after 9:35 AM", err)
        cfg = os.path.join(self.t, "config.json")
        os.makedirs(self.t)
        with open(cfg, "w") as fh:
            json.dump({"no_entries_after": "09:45"}, fh)
        code, _, err = run(["orb", "--offline", WALL, "--now", "2026-10-19 10:00", "--config", cfg])
        self.assertEqual(code, 1)
        self.assertIn("expired", err)
        code, _, err = run(["orb", "--offline", WALL])
        self.assertIn("--at HH:MM", err)
        code, text, _ = run(["orb", "--offline", WALL, "--now", "2026-10-19 09:55", "--symbols", "TSLA",
                             "--out", self.wl])
        self.assertEqual(code, 1)                          # no breakout yet, but the empty list is written
        self.assertIn("No chart closed above its opening-range high by 9:55 AM", text)
        self.assertEqual(self.read(self.wl)["hits"], [])
        code, _, err = run(["daily", "--universe", os.path.join(self.d, "nope.txt")])
        self.assertEqual(code, 1)
        self.assertIn("scan.py universe", err)
        code, _, err = run(["daily", "--offline", os.path.join(self.d, "nothing-here")])
        self.assertIn("no offline file", err)
        empty = os.path.join(self.d, "empty.json")
        with open(empty, "w") as fh:
            fh.write("{}")
        code, _, err = run(["daily", "--offline", empty])
        self.assertEqual(code, 1)
        self.assertIn("no symbols to scan", err)

    def test_offline_folder_of_v8_files(self):
        folder = os.path.join(self.d, "charts")
        os.makedirs(folder)
        data, _ = scan.load_offline(WALL)
        bundle = json.loads(scan._read_maybe_gz(WALL))
        for sym in ("TSLA", "AAPL", "KO", "SQ"):
            with open(os.path.join(folder, sym + ".json"), "w") as fh:
                json.dump(bundle[sym], fh)
        code, text, _ = run(["orb", "--offline", folder, "--now", "2026-10-19 10:00", "--no-write", "--json"])
        out = json.loads(text)
        self.assertEqual((out["universe"], out["scanned"], out["failed"]), (4, 3, 1))
        self.assertEqual([h["symbol"] for h in out["hits"]], ["AAPL", "TSLA"])
        self.assertEqual(code, 0)

    def test_symbol_lists(self):
        txt = os.path.join(self.d, "list.txt")
        with open(txt, "w") as fh:
            fh.write("# my list\nTSLA|Tesla, Inc. - Common Stock\nko\n\nTSLA\n")
        self.assertEqual(scan.symbols_from_file(txt), ["TSLA", "KO", "TSLA"])
        js = os.path.join(self.d, "wl.json")
        with open(js, "w") as fh:
            json.dump({"hits": [{"symbol": "tsla"}, {"symbol": "KO"}]}, fh)
        self.assertEqual(scan.symbols_from_file(js), ["TSLA", "KO"])
        code, text, _ = run(["daily", "--offline", DAILY, "--watchlist", txt, "--now", "2026-10-19 09:00",
                             "--json", "--no-write", "--min-volume", "0"])
        out = json.loads(text)
        self.assertEqual((out["universe"], out["scanned"]), (2, 2))
        code, text, _ = run(["daily", "--offline", DAILY, "--limit", "3", "--now", "2026-10-19 09:00", "--json",
                             "--no-write", "--min-volume", "0"])
        self.assertEqual(json.loads(text)["universe"], 3)

    def test_daily_json(self):
        code, text, _ = run(["daily", "--offline", DAILY, "--now", "2026-10-19 09:00", "--json", "--no-write",
                             "--min-volume", "0", "--min-price", "0"])
        self.assertEqual(code, 0)
        out = json.loads(text)
        self.assertEqual(len(out["hits"]), 15)
        self.assertEqual(out["note"], "A scan is a list of charts that match a rule, not a list of stocks to buy.")


class LiquidUniverse(unittest.TestCase):
    """--index / --index-file / --exclude: the universe cut down to a liquid list."""
    LISTS = os.path.join(SDIR, "nse-lists")   # hand-written in NSE's formats, under NSE's file names

    def setUp(self):
        self.t = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.t)

    def test_index_csv_and_fno_file(self):
        with open(os.path.join(self.LISTS, "ind_nifty100list.csv"), encoding="utf-8") as fh:
            self.assertEqual(scan.parse_symbol_list(fh.read()),
                             {"BAJAJ-AUTO", "HDFCBANK", "ITC", "INFY", "M&M", "RELIANCE", "TCS"})
        with open(os.path.join(self.LISTS, "fo_mktlots.csv"), encoding="utf-8") as fh:
            fno = scan.parse_symbol_list(fh.read())
        # padded cells trimmed, the repeated header row skipped, index rows kept (they fall out later)
        self.assertEqual(fno, {"NIFTY", "BANKNIFTY", "BAJAJ-AUTO", "HDFCBANK", "M&M", "RELIANCE"})

    def test_plain_lists(self):
        self.assertEqual(scan.parse_symbol_list("# my list\nreliance\nM&M|Mahindra\n\nTCS, extra\n"),
                         {"RELIANCE", "M&M", "TCS"})
        self.assertEqual(scan.parse_symbol_list(""), set())

    def test_build_universe_with_a_list(self):
        with open(EQUITY, encoding="utf-8") as fh:
            text = fh.read()
        kept, counts = scan.build_universe(text, only={"RELIANCE", "TCS", "20MICRONS", "ITC"},
                                           exclude={"TCS"}, only_label="the Nifty 100")
        self.assertEqual([s for s, _ in kept], ["RELIANCE"])
        self.assertEqual(counts["not in the Nifty 100"], 4)    # BAJAJ-AUTO, HDFCBANK, INFY, M&M
        self.assertEqual(counts["on your exclude list"], 1)
        self.assertEqual(counts["series BE"], 1)               # 20MICRONS: on the list, but delivery only
        self.assertEqual(counts["list_missing"], ["20MICRONS", "ITC"])

    def test_cli_nifty100_offline(self):
        out = os.path.join(self.t, "universe.txt")
        code, text, err = run(["universe", "--offline", self.LISTS, "--index", "nifty100", "--out", out])
        self.assertEqual(code, 0, err)
        self.assertIn("Kept 6 EQ-series stocks in the Nifty 100 (7 symbols on that list).", text)
        self.assertIn("not EQ series on NSE's equity list", text)
        self.assertIn("ITC", text)
        with open(out, encoding="utf-8") as fh:
            self.assertEqual([l.split("|")[0] for l in fh.read().splitlines()],
                             ["BAJAJ-AUTO", "HDFCBANK", "INFY", "M&M", "RELIANCE", "TCS"])

    def test_cli_fno_with_exclude(self):
        ex = os.path.join(self.t, "asm.txt")
        with open(ex, "w") as fh:
            fh.write("# saved from NSE's ASM page\nM&M\n")
        code, text, err = run(["universe", "--offline", self.LISTS, "--index", "fno", "--exclude", ex,
                               "--no-write", "--json"])
        self.assertEqual(code, 0, err)
        doc = json.loads(text)
        self.assertEqual(doc["count"], 3)                       # BAJAJ-AUTO, HDFCBANK, RELIANCE
        self.assertEqual(doc["not_eq"], ["BANKNIFTY", "NIFTY"])
        self.assertEqual(doc["excluded"], ["M&M"])
        self.assertEqual(doc["dropped"]["not in the F&O stock list"], 2)   # INFY, TCS

    def test_index_file_wins_and_missing_files_say_so(self):
        mine = os.path.join(self.t, "mine.txt")
        with open(mine, "w") as fh:
            fh.write("INFY\nTCS\n")
        code, text, err = run(["universe", "--offline", self.LISTS, "--index-file", mine, "--no-write"])
        self.assertEqual(code, 0, err)
        self.assertIn("Kept 2 EQ-series stocks in mine.txt", text)
        code, _, err = run(["universe", "--offline", self.LISTS, "--index", "nifty50", "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("ind_nifty50list.csv", err)
        empty = os.path.join(self.t, "empty.txt")
        open(empty, "w").close()
        code, _, err = run(["universe", "--offline", self.LISTS, "--index-file", empty, "--no-write"])
        self.assertEqual(code, 1)
        self.assertIn("no symbols", err)


class NseArchives(unittest.TestCase):
    def test_hosts_then_curl(self):
        t = tempfile.mkdtemp()
        try:
            curl = os.path.join(t, "curl")
            with open(curl, "w") as fh:
                fh.write("#!/bin/sh\nprintf 'SYMBOL,NAME OF COMPANY, SERIES\\nINFY,Infosys Limited,EQ\\n'\n")
            os.chmod(curl, 0o755)
            seen = []

            def refuse(req, timeout=None):
                seen.append(req.full_url)
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, None)
            old = scan.urllib.request.urlopen
            scan.urllib.request.urlopen = refuse
            try:
                text = scan.fetch_nse_csv(scan.EQUITY_URL, "EQUITY_L.csv", curl=curl)
            finally:
                scan.urllib.request.urlopen = old
            self.assertIn("INFY,Infosys Limited,EQ", text)
            self.assertEqual(seen, ["https://nsearchives.nseindia.in/content/equities/EQUITY_L.csv",
                                    "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"])
        finally:
            shutil.rmtree(t)


if __name__ == "__main__":
    unittest.main()
