import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import FIX, load

news = load("trader-news", "news")
DIR = os.path.join(FIX, "trader-news")
NOW = "2026-11-30T05:00:00+00:00"  # Monday 30 Nov 2026, 10:30 IST
NAMES = {"RELIANCE": "Reliance Industries Limited", "TCS": "Tata Consultancy Services Limited"}


def raw(name):
    with open(os.path.join(DIR, name), "rb") as fh:
        return fh.read()


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = news.main(args)
    return code, out.getvalue(), err.getvalue()


class Feeds(unittest.TestCase):
    def test_google_news_rss(self):
        items = news.parse_rss(raw("google-RELIANCE.xml"), "RELIANCE")
        self.assertEqual(len(items), 3)
        first = items[0]
        # Google's " - TradingView" suffix moves into the source column
        self.assertEqual(first["title"],
                         "Weekly Recap: Coal-to-gas investment pledge and positive RELIANCE outlook")
        self.assertEqual(first["source"], "TradingView")
        self.assertEqual(first["time"], datetime.datetime(2026, 11, 30, 1, 0,
                                                          tzinfo=datetime.timezone.utc))
        self.assertTrue(first["link"].startswith("https://news.google.com/"))
        self.assertTrue(first["id"].startswith("rss:"))
        self.assertNotIn("<a", first["summary"])

    def test_nse_announcements(self):
        items = news.parse_announcements(raw("announcements-RELIANCE.json"), "RELIANCE")
        self.assertEqual(len(items), 5)
        upd = items[0]
        self.assertEqual(upd["title"], "Reliance Industries told NSE: Updates")
        self.assertEqual(upd["id"], "nse:106866520")
        self.assertEqual(upd["kind"], "filing")
        self.assertTrue(upd["link"].startswith("https://nsearchives.nseindia.in/"))
        # 18:35:25 India time is 13:05:25 UTC
        self.assertEqual(upd["time"].isoformat(), "2026-11-19T13:05:25+00:00")
        self.assertFalse(upd["important"])
        by = {i["form"]: i for i in items}
        self.assertTrue(by["Outcome of Board Meeting"]["important"])
        self.assertTrue(by["Credit Rating"]["important"])
        self.assertFalse(by["Investor Presentation"]["important"])
        # NSE's {"data": [...]} wrapper and a refusal page
        wrapped = json.dumps({"data": json.loads(raw("announcements-RELIANCE.json"))[:1]})
        self.assertEqual(len(news.parse_announcements(wrapped.encode(), "RELIANCE")), 1)
        with self.assertRaises(news.NewsError):
            news.parse_announcements(b"<html>Access Denied</html>", "RELIANCE")

    def test_times(self):
        self.assertEqual(news.parse_time("Mon, 30 Nov 2026 01:00:00 GMT").hour, 1)
        self.assertEqual(news.parse_time("2026-09-01T16:30:35+05:30").hour, 11)
        self.assertIsNone(news.parse_time("soon"))
        self.assertEqual(news.ist_text_to_utc("19-Nov-2026 18:35:25").hour, 13)
        self.assertIsNone(news.ist_text_to_utc("yesterday"))

    def test_symbols(self):
        self.assertEqual(news.yahoo_symbol("M&M"), "M%26M.NS")
        self.assertEqual(news.yahoo_symbol("bajaj-auto"), "BAJAJ-AUTO.NS")
        self.assertEqual(news.nse_symbol("reliance.ns"), "RELIANCE")
        self.assertEqual(news.nse_symbol("M%26M.NS"), "M&M")

    def test_query_uses_the_company_name(self):
        q = news.news_query("RELIANCE", "Reliance Industries Limited", hours=48)
        self.assertEqual(q, "%22Reliance+Industries%22+when%3A2d")
        self.assertEqual(news.news_query("RELIANCE", None, hours=6), "%22RELIANCE%22+NSE+when%3A1d")


class Tagging(unittest.TestCase):
    def test_touches_and_tags(self):
        items = news.parse_rss(raw("google-TCS.xml"), "TCS")
        news.tag(items, dict(NAMES, INFY="Infosys Limited"))
        by = {i["title"][:12]: i for i in items}
        self.assertEqual(by["Sensex, Nift"]["touches"], ["RELIANCE", "TCS"])
        self.assertIn("macro", by["Sensex, Nift"]["tags"])
        self.assertIn("capital", by["TCS announce"]["tags"])  # buyback
        self.assertIn("analyst", by["Brokerage up"]["tags"])
        self.assertEqual(by["Brokerage up"]["touches"], ["TCS"])

    def test_a_pledge_of_money_is_not_a_share_pledge(self):
        items = news.tag(news.parse_rss(raw("google-RELIANCE.xml"), "RELIANCE"), {"RELIANCE": None})
        self.assertNotIn("risk", items[0]["tags"])
        one = [{"id": "x", "source": "s", "kind": "headline", "ticker": "ABC",
                "title": "ABC promoters' shares pledged rise to 40%", "summary": "", "link": "",
                "time": None}]
        self.assertIn("risk", news.tag(one, {"ABC": None})[0]["tags"])

    def test_results_filings_are_tagged_earnings(self):
        items = news.tag(news.parse_announcements(raw("announcements-RELIANCE.json"), "RELIANCE"),
                         {"RELIANCE": None})
        obm = [i for i in items if i["form"] == "Outcome of Board Meeting"][0]
        self.assertEqual(obm["tags"][0], "earnings")

    def test_symbol_in_capitals_only(self):
        pats = news.mention_patterns({"TCS": None, "M&M": None})
        self.assertTrue(pats["TCS"].search("TCS wins a deal"))
        self.assertFalse(pats["TCS"].search("tcs wins a deal"))
        self.assertTrue(pats["M&M"].search("NSE: M&M"))

    def test_dedupe_merges_the_same_story(self):
        a = news.parse_rss(raw("google-TCS.xml"), "TCS")
        b = news.parse_rss(raw("google-TCS.xml"), "RELIANCE")
        items = news.dedupe(news.tag(a + b, NAMES))
        self.assertEqual(len(items), 3)
        self.assertEqual(items[0]["touches"], ["RELIANCE", "TCS"])
        self.assertEqual(items[1]["touches"], ["RELIANCE", "TCS"])


class Check(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state", "news.json")
        uni = os.path.join(self.tmp.name, "universe.txt")
        with open(uni, "w") as fh:
            fh.write("".join("%s|%s\n" % kv for kv in sorted(NAMES.items())))
        none = os.path.join(self.tmp.name, "none.json")
        self.base = ["--offline", DIR, "--state", self.state, "--now", NOW, "--universe", uni,
                     "--portfolio", none, "--watchlist", none, "--plan", none]

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_items_once_newest_first(self):
        code, out, err = run(["--tickers", "RELIANCE", "TCS", "--hours", "48", "--json"] + self.base)
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        times = [i["time"] for i in data["items"]]
        self.assertEqual(times, sorted(times, reverse=True))
        self.assertEqual(len(data["items"]), 5)  # 2 Reliance + 3 TCS headlines; the rest is older
        self.assertEqual(data["notes"], [])
        code, out, _ = run(["--tickers", "RELIANCE", "TCS", "--hours", "48"] + self.base)
        self.assertEqual(code, 1)
        self.assertIn("Nothing new.", out)

    def test_filings_show_in_a_wider_window(self):
        code, out, err = run(["--tickers", "RELIANCE", "--hours", "1000", "--no-moves"] + self.base)
        self.assertEqual(code, 0, err)
        self.assertIn("! 2026-10-30 19:40 IST  RELIANCE    NSE filing", out)
        self.assertIn("told NSE: Outcome of Board Meeting", out)
        self.assertIn("Not financial advice", out)
        self.assertIn("Checked 2026-11-30 10:30 IST", out)
        self.assertNotIn(chr(0x2014), out)

    def test_headlines_only(self):
        code, out, err = run(["--tickers", "RELIANCE", "--hours", "1000", "--no-nse", "--dry-run"]
                             + self.base)
        self.assertEqual(code, 0, err)
        self.assertNotIn("NSE filing", out)
        self.assertIn("Reliance Industries old story", out)

    def test_tickers_from_watchlist_and_plan(self):
        wl = os.path.join(self.tmp.name, "watchlist.json")
        with open(wl, "w") as fh:
            json.dump({"created_by": "trader-scanner", "hits": [{"symbol": "TCS", "setups": ["orb"]}]}, fh)
        plan = os.path.join(self.tmp.name, "plan.json")
        with open(plan, "w") as fh:
            json.dump({"created_by": "trader-exit", "symbol": "RELIANCE.NS"}, fh)
        self.assertEqual(sorted(news.watch_from_files("/nonexistent.json", wl, plan)), ["RELIANCE", "TCS"])
        args = list(self.base)
        args[args.index("--watchlist") + 1] = wl
        code, out, err = run(["--json", "--dry-run", "--hours", "48", "--no-moves"] + args)
        self.assertEqual(code, 0, err)
        items = json.loads(out)["items"]
        self.assertEqual({t for i in items for t in i["touches"]}, {"TCS"})  # the plan file was not passed
        args[args.index("--plan") + 1] = plan
        code, out, err = run(["--json", "--dry-run", "--hours", "48", "--no-moves"] + args)
        items = json.loads(out)["items"]
        self.assertEqual({t for i in items for t in i["touches"]}, {"RELIANCE", "TCS"})
        self.assertFalse(os.path.exists(self.state))

    def test_no_tickers_is_an_error(self):
        code, _, err = run(self.base)
        self.assertEqual(code, 2)
        self.assertIn("no symbols", err)

    def test_window_respects_a_pinned_clock(self):
        # at 05:00 IST on 30 Nov, the 06:30 IST TradingView story has not happened yet
        code, out, err = run(["--tickers", "RELIANCE", "--hours", "12", "--no-nse", "--no-moves",
                              "--now", "2026-11-30T05:00:00+05:30"] + self.base[:4])
        self.assertEqual(code, 0, err)
        self.assertIn("2026-11-30 04:00 IST  RELIANCE", out)
        self.assertNotIn("06:30 IST", out)
        self.assertNotIn("old story", out)

    def test_moves(self):
        m = news.parse_chart(raw("chart-RELIANCE.json"), "RELIANCE")
        self.assertEqual(m["prev_close"], 1396.2)
        self.assertEqual(m["price"], 1382.6)
        self.assertEqual(m["pct"], -0.97)
        self.assertEqual(news.to_ist(m["time"]).strftime("%H:%M"), "15:30")
        line = news.render_moves([m])[0]
        self.assertIn("Rs 1,382.60 -0.97% vs yesterday's close Rs 1,396.20 at 15:30 IST", line)
        self.assertNotIn("MOVING", line)
        self.assertIn("MOVING", news.render_moves([m], move_pct=0.5)[0])
        with self.assertRaises(news.NewsError):
            news.parse_chart(b'{"chart": {"result": null}}', "ZZZZ")
        # no chart file offline: no move line, no error note
        code, out, _ = run(["--tickers", "TCS", "--hours", "48", "--dry-run"] + self.base)
        self.assertNotIn("vs yesterday's close", out)
        self.assertNotIn("note:", out)

    def test_india_time_has_no_daylight_saving(self):
        for month in (1, 7, 11):
            utc = datetime.datetime(2026, month, 15, 3, 45, tzinfo=datetime.timezone.utc)
            self.assertEqual(news.to_ist(utc).strftime("%H:%M"), "09:15")

    def test_day_trading_tags(self):
        items = [{"id": "x", "source": "s", "kind": "headline", "ticker": "ABC",
                  "title": "ABC hits upper circuit after SEBI nod; Nifty futures rise before RBI policy",
                  "summary": "", "link": "", "time": None}]
        tags = news.tag(items, {"ABC": None})[0]["tags"]
        for t in ("halt", "regulatory", "macro"):
            self.assertIn(t, tags)

    def test_state_forgets_after_30_days(self):
        state = {"seen": {"old": "2026-10-01T00:00:00+00:00"}}
        now = news.parse_time(NOW)
        news.remember([], state, now)
        self.assertNotIn("old", state["seen"])
        self.assertEqual(state["last_check"], now.isoformat())


class NseWayIn(unittest.TestCase):
    """NSE refuses scripts behind bot protection: hosts .in then .com, then the computer's curl."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.tmp.name, "calls.txt")

    def tearDown(self):
        self.tmp.cleanup()

    def fake_curl(self, body):
        path = os.path.join(self.tmp.name, "curl")
        with open(path, "w") as fh:
            fh.write("#!/bin/sh\nfor last; do :; done\necho \"$last\" >> %s\n"
                     "case \"$last\" in */api/*) printf '%%s' '%s' ;; esac\n" % (self.log, body))
        os.chmod(path, 0o755)
        return path

    def test_python_refused_then_curl_gets_it(self):
        sess = news.NseSession(pause=0, curl=self.fake_curl('[{"symbol": "JPL", "sm_name": "Jio Platforms Limited"}]'))
        tried = []

        def refuse(host, path, warm):
            tried.append(host)
            raise news.NseRefused("%s%s: HTTP 403" % (host, path))
        sess._urllib = refuse
        doc = sess.get_json(news.NSE_ANN % "JPL", news.NSE_ANN_PAGE)
        sess.close()
        self.assertEqual(doc[0]["sm_name"], "Jio Platforms Limited")
        self.assertEqual(tried, ["https://www.nseindia.in", "https://www.nseindia.com"])
        self.assertIn("(curl)", sess.via)
        with open(self.log) as fh:
            calls = fh.read().split()
        # the cookie visits first (home, then the announcements page), then the API on nseindia.in
        self.assertEqual(calls, ["https://www.nseindia.in/",
                                 "https://www.nseindia.in/companies-listing/corporate-filings-announcements",
                                 "https://www.nseindia.in/api/corporate-announcements?index=equities&symbol=JPL"])

    def test_refused_every_way_says_each_one(self):
        sess = news.NseSession(pause=0, curl=self.fake_curl("<html>Access Denied</html>"))
        sess._urllib = lambda host, path, warm: (_ for _ in ()).throw(news.NseRefused(host + ": HTTP 403"))
        with self.assertRaises(news.NseRefused) as cm:
            sess.get_json("/api/x")
        sess.close()
        msg = str(cm.exception)
        self.assertIn("www.nseindia.in: HTTP 403", msg)
        self.assertIn("not JSON (NSE refused the script)", msg)
        self.assertEqual(msg.count("via curl"), 2)

    def test_the_company_name_comes_from_nse(self):
        watch = {"RELIANCE": None}
        f = news.Fetcher(offline=DIR)
        items = news.collect(f, watch, hours=1000)
        self.assertEqual(watch["RELIANCE"], "Reliance Industries Limited")
        self.assertTrue(any(i["source"] == "NSE filing" for i in items))
        self.assertEqual(news.news_query("RELIANCE", watch["RELIANCE"], 48), "%22Reliance+Industries%22+when%3A2d")


if __name__ == "__main__":
    unittest.main()
