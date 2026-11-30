import datetime
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from _load import FIX, load

facts = load("trader-analyst", "facts")
DIR = os.path.join(FIX, "trader-analyst")


def fundamentals(sym="RELIANCE"):
    with open(os.path.join(DIR, "fundamentals-%s.json" % sym)) as fh:
        return json.load(fh)


def run(args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = facts.main(args)
    return code, out.getvalue(), err.getvalue()


class Reliance(unittest.TestCase):
    """Yahoo's real consolidated numbers for RELIANCE.NS, as served on 30 Nov 2026."""

    def setUp(self):
        self.r = facts.analyse(fundamentals(), quarters=8, name="Reliance Industries Limited")

    def test_latest_quarter(self):
        q = self.r["rows"][0]
        self.assertEqual(q["end"], "2026-09-30")
        self.assertEqual(q["fiscal"], "Q2 FY27")
        self.assertEqual(q["revenue"], 3306010000000)    # Rs 3,30,601 crore
        self.assertEqual(q["net_income"], 255480000000)
        self.assertEqual(q["eps_diluted"], 18.88)
        self.assertEqual(q["gross_margin"], 27.1)
        self.assertEqual(q["operating_margin"], 12.5)
        self.assertEqual(q["net_margin"], 7.7)
        # Yahoo skipped the Sep 2025 quarter: no growth figure, and the tool says why
        self.assertIsNone(q["revenue_yoy"])
        self.assertEqual(self.r["missing"], [{"quarter": "2026-09-30", "year_before": "2025-09-30"}])

    def test_year_on_year_where_both_quarters_exist(self):
        q1 = [r for r in self.r["rows"] if r["end"] == "2026-06-30"][0]
        self.assertEqual(q1["fiscal"], "Q1 FY27")
        self.assertEqual(q1["revenue_yoy"], 27.0)        # 3,09,468 vs 2,43,632
        self.assertEqual(q1["net_income_yoy"], -22.4)    # 20,946 vs 26,994
        self.assertEqual(q1["eps_yoy"], -22.4)           # 15.48 vs 19.95

    def test_ttm(self):
        t = self.r["ttm"]
        self.assertEqual(t["revenue"], 11990330000000)
        self.assertEqual(t["net_income"], 821100000000)
        self.assertEqual(t["eps_diluted"], 60.68)
        self.assertEqual(self.r["currency"], "INR")

    def test_changes(self):
        lines = facts.changes(self.r)
        self.assertTrue(lines[0].startswith("Quarter ending 2026-09-30 (Q2 FY27): revenue Rs 3,30,601 cr"))
        self.assertIn("diluted EPS Rs 18.88", lines[0])
        self.assertIn("missing the quarter ending 2025-09-30", lines[1])
        self.assertIn("Operating margin 12.5% (+2.0 points vs the quarter before).", lines)

    def test_render(self):
        out = facts.render("RELIANCE", self.r, datetime.date(2026, 11, 30))
        self.assertIn("Reliance Industries Limited (RELIANCE), NSE. Rs crore except EPS.", out)
        self.assertIn("2026-06-30  Q1 FY27    3,09,468   +27.0%", out)
        self.assertIn("Last 4 quarters: revenue Rs 11,99,033 cr, net profit Rs 82,110 cr, "
                      "diluted EPS Rs 60.68.", out)
        self.assertIn("corporate-filings-financial-results?symbol=RELIANCE", out)
        self.assertNotIn("NOTE:", out)
        self.assertNotIn("$", out)
        self.assertNotIn(chr(0x2014), out)


class Rules(unittest.TestCase):
    def test_fiscal_labels(self):
        self.assertEqual(facts.fiscal_label("2026-06-30"), "Q1 FY27")
        self.assertEqual(facts.fiscal_label("2026-12-31"), "Q3 FY27")
        self.assertEqual(facts.fiscal_label("2027-03-31"), "Q4 FY27")
        self.assertEqual(facts.fiscal_label("2026-03-31"), "Q4 FY26")

    def test_results_due_dates(self):
        r = facts.analyse(fundamentals())
        self.assertIsNone(facts.stale_note(r, "RELIANCE", datetime.date(2027, 2, 14)))
        note = facts.stale_note(r, "RELIANCE", datetime.date(2027, 2, 15))
        self.assertIn("quarter ending 2026-12-31 were due by 2027-02-14", note)
        self.assertEqual(facts.next_quarter_end("2026-12-31"), datetime.date(2027, 3, 31))
        self.assertEqual(facts.next_quarter_end("2026-03-31"), datetime.date(2026, 6, 30))
        # Q4 results get 60 days
        doc = fundamentals()
        for block in doc["timeseries"]["result"]:
            t = block["meta"]["type"][0]
            block[t] = [e for e in block[t] if e["asOfDate"] <= "2026-03-31"]
        r = facts.analyse(doc)
        self.assertIsNone(facts.stale_note(r, "RELIANCE", datetime.date(2026, 8, 14)))
        self.assertIsNotNone(facts.stale_note(r, "RELIANCE", datetime.date(2026, 8, 15)))

    def test_net_profit_above_operating_profit_is_flagged(self):
        doc = fundamentals()
        for block in doc["timeseries"]["result"]:
            if block["meta"]["type"][0] == "quarterlyNetIncome":
                block["quarterlyNetIncome"][-1]["reportedValue"]["raw"] = 500000000000
        lines = facts.changes(facts.analyse(doc))
        self.assertTrue(any("above operating profit" in l for l in lines))

    def test_symbols_and_grouping(self):
        self.assertEqual(facts.yahoo_symbol("M&M"), "M%26M.NS")
        self.assertEqual(facts.nse_symbol("tcs.ns"), "TCS")
        self.assertEqual(facts.inr_group(1234567), "12,34,567")
        self.assertEqual(facts.inr_group(-25548), "-25,548")
        self.assertEqual(facts.inr_group(999), "999")

    def test_bad_replies(self):
        with self.assertRaises(facts.FactsError):
            facts.analyse({"chart": {}})
        with self.assertRaises(facts.FactsError):
            facts.analyse({"timeseries": {"result": [], "error": None}})


class Cli(unittest.TestCase):
    def test_offline_run_and_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            m = os.path.join(tmp, "out", "metrics.json")
            code, out, err = run(["RELIANCE", "--offline", DIR, "--today", "2026-11-30",
                                  "--universe", os.path.join(tmp, "none.txt"), "--metrics", m])
            self.assertEqual(code, 0, err)
            self.assertIn("RELIANCE, NSE.", out)
            self.assertIn("wrote %s (1 companies)" % m, out)
            with open(m) as fh:
                row = json.load(fh)["companies"][0]
            self.assertEqual(row["ticker"], "RELIANCE")
            self.assertEqual(row["eps_ttm"], 60.68)
            self.assertEqual(row["fiscal"], "Q2 FY27")
            self.assertEqual(row["exchange"], "NSE")

    def test_json_and_a_missing_symbol(self):
        code, out, err = run(["RELIANCE", "NOSUCH", "--offline", DIR, "--json", "--today", "2027-03-01"])
        self.assertEqual(code, 1)
        self.assertIn("NOSUCH", err)
        data = json.loads(out)
        self.assertEqual(data[0]["ticker"], "RELIANCE")
        self.assertIn("were due by", data[0]["note"])

    def test_no_symbols(self):
        code, _, _ = run([])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
