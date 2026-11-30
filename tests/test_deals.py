import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import FIX, load

deals = load("trader-deals", "deals")
SNAP = os.path.join(FIX, "trader-deals", "largedeal-2026-11-27.json")
NOW = "2026-11-27T13:00:00+00:00"  # 6:30 PM IST, after the close


def snapshot():
    with open(SNAP) as fh:
        return json.load(fh)


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = deals.main(args)
    return code, out.getvalue(), err.getvalue()


class Parse(unittest.TestCase):
    def setUp(self):
        self.as_of, self.rows = deals.parse_snapshot(snapshot())

    def test_rows(self):
        self.assertEqual(self.as_of, "2026-11-27")
        kinds = [r["kind"] for r in self.rows]
        self.assertEqual((kinds.count("bulk"), kinds.count("block"), kinds.count("short")), (7, 5, 2))
        ob = [r for r in self.rows if r["client"] == "OLD BRIDGE MUTUAL FUND"][0]
        self.assertEqual(ob["kind"], "block")
        self.assertEqual(ob["symbol"], "IGIL")
        self.assertEqual(ob["side"], "buy")
        self.assertEqual(ob["qty"], 2400000)
        self.assertEqual(ob["price"], 417.0)
        self.assertEqual(ob["value"], 1000800000.0)     # Rs 100.08 crore
        self.assertTrue(ob["institution"])
        short = [r for r in self.rows if r["kind"] == "short"][0]
        self.assertIsNone(short["client"])
        self.assertIsNone(short["value"])
        self.assertEqual(short["qty"], 105)

    def test_every_block_deal_is_at_least_25_crore(self):
        for r in self.rows:
            if r["kind"] == "block":
                self.assertGreaterEqual(r["value"], 25 * deals.CRORE)

    def test_institution_is_a_name_guess(self):
        by = {r["client"]: r["institution"] for r in self.rows if r["client"]}
        self.assertTrue(by["MORGAN STANLEY ASIA SINGAPORE PTE"])
        self.assertTrue(by["CRAFT EMERGING MARKET FUND PCC- ELITE CAPITAL FUND"])
        self.assertFalse(by["THAKKAR NILESHKUMAR FARSHURAM HUF"])
        self.assertFalse(by["IRAGE BROKING SERVICES LLP"])

    def test_ids_are_stable_and_distinct(self):
        _, again = deals.parse_snapshot(snapshot())
        self.assertEqual([r["id"] for r in self.rows], [r["id"] for r in again])
        self.assertEqual(len({r["id"] for r in self.rows}), len(self.rows))

    def test_not_a_snapshot(self):
        with self.assertRaises(deals.DealsError):
            deals.parse_snapshot({"data": []})

    def test_summary(self):
        by = {s["symbol"]: s for s in deals.summarise(self.rows)}
        self.assertEqual(by["IGIL"]["buy_qty"], 5397085)
        self.assertEqual(by["IGIL"]["buy_value"], 2250584445.0)
        agi = by["AGIIL"]
        self.assertEqual((agi["buy_qty"], agi["sell_qty"], agi["net_qty"]), (1150000, 1094339, 55661))
        self.assertEqual(agi["same_client_both_sides"], [])
        self.assertNotIn("ABCAPITAL", by)  # short sales have no side
        self.assertEqual(list(by)[0], "IGIL")  # biggest first

    def test_same_client_both_sides(self):
        doc = snapshot()
        doc["BULK_DEALS_DATA"].append(dict(doc["BULK_DEALS_DATA"][0], buySell="SELL", qty="1149000"))
        _, rows = deals.parse_snapshot(doc)
        agi = [s for s in deals.summarise(rows) if s["symbol"] == "AGIIL"][0]
        self.assertEqual(agi["same_client_both_sides"], ["THAKKAR NILESHKUMAR FARSHURAM HUF"])
        text = deals.render("2026-11-27", rows, deals.summarise(rows), {})
        self.assertIn("on both sides: a trade in and out, not a stake change", text)

    def test_rupees(self):
        self.assertEqual(deals.rupees(1000800000), "Rs 100.08 cr")
        self.assertEqual(deals.rupees(1010000), "Rs 10.10 lakh")
        self.assertEqual(deals.rupees(9500), "Rs 9,500")
        self.assertEqual(deals.rupees(123456 * deals.CRORE), "Rs 1,23,456 cr")
        self.assertEqual(deals.inr_group(5397085), "53,97,085")


class Cli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, "state", "deals.json")
        none = os.path.join(self.tmp.name, "none.json")
        self.base = ["--offline", SNAP, "--state", self.state, "--now", NOW,
                     "--portfolio", none, "--watchlist", none, "--plan", none]

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_rows_once(self):
        code, out, err = run(self.base)
        self.assertEqual(code, 0, err)
        self.assertIn("NSE large deals for 2026-11-27 (new since the last check).", out)
        self.assertIn("IGIL         BUY     24,00,000 @ Rs 417.00    Rs 100.08 cr    "
                      "OLD BRIDGE MUTUAL FUND  [institution]", out)
        self.assertIn("IGIL: bought 53,97,085 shares (Rs 225.06 cr)", out)
        self.assertIn("AGIIL: bought 11,50,000 shares (Rs 35.39 cr), sold 10,94,339 shares "
                      "(Rs 33.49 cr); net 55,661", out)
        self.assertIn("ADANIGREEN   2,400 shares sold short", out)
        self.assertIn("Not financial advice", out)
        self.assertNotIn(chr(0x2014), out)
        self.assertNotIn("$", out)
        code, out, _ = run(self.base)
        self.assertEqual(code, 1)
        self.assertIn("Nothing new.", out)
        code, out, _ = run(self.base + ["--all"])
        self.assertIn("OLD BRIDGE", out)

    def test_filters(self):
        code, out, err = run(self.base + ["--json", "--dry-run", "--client", "mutual fund"])
        self.assertEqual(code, 0, err)
        rows = json.loads(out)["rows"]
        self.assertEqual([r["client"] for r in rows], ["OLD BRIDGE MUTUAL FUND"])
        code, out, _ = run(self.base + ["--json", "--dry-run", "--min-cr", "30"])
        self.assertEqual(sorted(r["symbol"] for r in json.loads(out)["rows"]), ["AGIIL", "AGIIL", "IGIL", "IGIL"])
        code, out, _ = run(self.base + ["--json", "--dry-run", "--symbol", "bcpl.ns", "--kind", "bulk"])
        self.assertEqual(len(json.loads(out)["rows"]), 2)
        self.assertFalse(os.path.exists(self.state))

    def test_your_stocks_are_flagged(self):
        pf = os.path.join(self.tmp.name, "portfolio.json")
        with open(pf, "w") as fh:
            json.dump({"positions": [{"ticker": "DHAMPURSUG", "qty": 10}]}, fh)
        args = list(self.base)
        args[args.index("--portfolio") + 1] = pf
        code, out, err = run(args + ["--dry-run"])
        self.assertEqual(code, 0, err)
        self.assertIn("* DHAMPURSUG", out)
        self.assertIn("* touches your stocks: DHAMPURSUG (held)", out)
        code, out, _ = run(args + ["--dry-run", "--mine", "--json"])
        self.assertEqual({r["symbol"] for r in json.loads(out)["rows"]}, {"DHAMPURSUG"})

    def test_mine_without_files_is_an_error(self):
        code, _, err = run(self.base + ["--mine"])
        self.assertEqual(code, 2)
        self.assertIn("--mine", err)

    def test_bad_file(self):
        bad = os.path.join(self.tmp.name, "bad.json")
        with open(bad, "w") as fh:
            fh.write("<html>Access Denied</html>")
        code, _, err = run(["--offline", bad, "--state", self.state])
        self.assertEqual(code, 2)
        self.assertIn("deals:", err)

    def test_state_forgets_after_30_days(self):
        state = {"seen": {"old": "2026-10-01T00:00:00+00:00"}}
        import datetime
        now = datetime.datetime(2026, 11, 27, 13, tzinfo=datetime.timezone.utc)
        deals.remember([], state, now)
        self.assertNotIn("old", state["seen"])


class NseWayIn(unittest.TestCase):
    def test_snapshot_through_curl_when_python_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            curl = os.path.join(t, "curl")
            with open(curl, "w") as fh:
                fh.write("#!/bin/sh\nfor last; do :; done\n"
                         "case \"$last\" in */api/*) cat %s ;; esac\n" % SNAP)
            os.chmod(curl, 0o755)
            sess = deals.NseSession(pause=0, curl=curl)
            sess._urllib = lambda host, path, warm: (_ for _ in ()).throw(deals.NseRefused("HTTP 403"))
            as_of, rows = deals.parse_snapshot(deals.fetch_snapshot(sess))
            self.assertEqual(as_of, "2026-11-27")
            self.assertEqual(len(rows), 14)


if __name__ == "__main__":
    unittest.main()
