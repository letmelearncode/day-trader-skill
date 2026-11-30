import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

from _load import load, ROOT, FIX

ticket = load("trader-broker", "ticket")
check = load("trader-risk", "check")

CFG_PATH = os.path.join(ROOT, "trader-budget", "config.example.json")
ORDERS_PATH = os.path.join(FIX, "trader-risk", "orders-tsla.json")
PLAN_PATH = os.path.join(FIX, "trader-budget", "plan-tsla.json")
NOW = "2026-10-19 10:00"
TODAY = "2026-10-19"
AAPL = {"symbol": "AAPL", "side": "buy", "qty": "3", "type": "market", "time_in_force": "day",
        "exchange": "NSE", "product": "CNC"}
BATCH = ["AAPL", "AXP", "GOOGL", "KO", "BAC"]
# the order as trader-budget writes it, without why and plan
TSLA_ORDER = {"symbol": "TSLA", "side": "buy", "qty": "7", "type": "market", "time_in_force": "day",
              "order_class": "bracket", "take_profit_limit_price": "370.10", "stop_loss_stop_price": "358.30",
              "exchange": "NSE", "product": "MIS"}
# the Kite MCP place_order calls: the entry, then the stop-loss once it fills
TSLA_CALL = {"variety": "regular", "exchange": "NSE", "tradingsymbol": "TSLA", "transaction_type": "BUY",
             "quantity": 7, "product": "MIS", "order_type": "MARKET", "validity": "DAY", "tag": "dts"}
TSLA_STOP = {"variety": "regular", "exchange": "NSE", "tradingsymbol": "TSLA", "transaction_type": "SELL",
             "quantity": 7, "product": "MIS", "order_type": "SL-M", "trigger_price": 358.3, "validity": "DAY",
             "tag": "dts-stop"}
TSLA_PLAIN = ("BUY 7 TSLA on NSE, intraday (MIS), market, good for today / stop-loss 358.30 (an SL-M order, placed "
              "as soon as the buy fills) / target 370.10 (an alert, not an order: Kite has no OCO for intraday) / "
              "max loss about Rs 43.84 if the stop fills at 358.30, charges included (it can fill worse in a fast "
              "market)")


def tsla(**over):
    with open(ORDERS_PATH) as fh:
        o = json.load(fh)["orders"][0]
    o.update(over)
    return o


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ticket.main(argv)
    return code, out.getvalue(), err.getvalue()


class ExplicitYes(unittest.TestCase):
    def yes(self, reply, order=AAPL, batch=BATCH):
        return ticket.parse_yes(reply, order, batch)[0]

    def test_plain_yes_counts(self):
        for r in ("yes", "Yes.", "YES", "y", "yes place it", "Yes, buy it", "yes AAPL", "yes 3 AAPL",
                  "yes 3"):
            self.assertTrue(self.yes(r), r)

    def test_anything_else_does_not(self):
        for r in ("", "sure", "ok", "okay", "go", "do it", "yeah", "yep", "absolutely", "send it",
                  "yes to all", "yes, all of them", "yes to the rest", "yes both",
                  "yes AXP", "yes 1000", "yes but make it 4", "yes?", "no", "not yes",
                  "yes, wait", "yes if it is under 340"):
            self.assertFalse(self.yes(r), r)

    def test_amount_must_match_this_order(self):
        sell = {"symbol": "KO", "side": "sell", "qty": "3", "type": "market", "time_in_force": "day"}
        self.assertTrue(self.yes("yes sell 3 KO", sell))
        self.assertFalse(self.yes("yes sell 4", sell))

    def test_a_bracket_yes(self):
        o = tsla()
        for r in ("yes", "yes 7 TSLA", "yes 358.30", "yes max loss Rs 43.84", "yes target 370.10"):
            self.assertTrue(self.yes(r, o, ["TSLA"]), r)
        for r in ("yes 9", "yes 10 TSLA", "yes but stop at 357", "yes, stop 358.30", "yes AAPL", "sure"):
            self.assertFalse(self.yes(r, o, ["TSLA", "AAPL"]), r)

    def test_nse_symbols_in_a_reply(self):
        mm = {"symbol": "M&M", "side": "buy", "qty": "2", "type": "market", "time_in_force": "day"}
        self.assertTrue(self.yes("yes 2 M&M", mm, ["M&M", "BAJAJ-AUTO"]))
        self.assertFalse(self.yes("yes BAJAJ-AUTO", mm, ["M&M", "BAJAJ-AUTO"]))


class TicketShape(unittest.TestCase):
    def test_tool_input_is_the_kite_place_order_call(self):
        o = dict(AAPL, why="from a list")
        self.assertEqual(ticket.tool_input(o), {"variety": "regular", "exchange": "NSE", "tradingsymbol": "AAPL",
                                                "transaction_type": "BUY", "quantity": 3, "product": "CNC",
                                                "order_type": "MARKET", "validity": "DAY", "tag": "dts"})
        self.assertEqual(ticket.tool_input({"symbol": "M&M", "side": "sell", "qty": 3, "type": "limit",
                                            "limit_price": "3483.90", "time_in_force": "day", "product": "MIS"}),
                         {"variety": "regular", "exchange": "NSE", "tradingsymbol": "M&M", "transaction_type": "SELL",
                          "quantity": 3, "product": "MIS", "order_type": "LIMIT", "validity": "DAY",
                          "price": 3483.9, "tag": "dts"})
        stop = ticket.tool_input({"symbol": "INFY.NS", "side": "sell", "qty": "5", "type": "stop", "stop_price": "1550",
                                  "time_in_force": "day"})
        self.assertEqual((stop["tradingsymbol"], stop["order_type"], stop["trigger_price"]), ("INFY", "SL-M", 1550.0))

    def test_the_entry_and_its_stop_leave_out_why_and_plan(self):
        self.assertEqual(ticket.tool_input(tsla()), TSLA_CALL)
        self.assertEqual(ticket.protect_input(tsla()), TSLA_STOP)
        self.assertIsNone(ticket.protect_input(AAPL))
        self.assertEqual(ticket.fingerprint(tsla()), ticket.fingerprint(TSLA_ORDER))

    def test_plain_english(self):
        self.assertEqual(ticket.plain(AAPL), "BUY 3 shares of AAPL on NSE, delivery (CNC), market order, good for today")
        self.assertEqual(ticket.plain({"symbol": "KO", "side": "sell", "qty": "1", "type": "limit",
                                       "limit_price": "95", "time_in_force": "day"}),
                         "SELL 1 share of KO on NSE, delivery (CNC), limit order at Rs 95, good for today")
        self.assertEqual(ticket.plain(tsla()), TSLA_PLAIN)
        lim = tsla(type="limit", limit_price="364.00")
        self.assertEqual(ticket.plain(lim).split(" / ")[0], "BUY 7 TSLA on NSE, intraday (MIS), limit 364.00, good for today")
        self.assertEqual(ticket.max_loss(lim), (round(7 * 5.70 + 2.68, 2), 358.3))
        no_plan = dict(TSLA_ORDER)
        self.assertEqual(ticket.max_loss(no_plan), (None, 358.3))


class DesktopConfig(unittest.TestCase):
    def test_example_has_kite_with_placeholder_keys(self):
        with open(os.path.join(ROOT, "trader-broker", "claude_desktop_config.example.json")) as fh:
            servers = json.load(fh)["mcpServers"]
        self.assertEqual((servers["kite"]["command"], servers["kite"]["args"]),
                         ("npx", ["mcp-remote", "https://mcp.kite.trade/mcp"]))
        env = servers["kite-orders"]["env"]
        self.assertEqual(env["APP_MODE"], "stdio")
        for k in ("KITE_API_KEY", "KITE_API_SECRET"):
            self.assertIn("NEVER_IN_CHAT", env[k])


class Flow(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.orders = os.path.join(self.d, "orders.json")
        shutil.copy(ORDERS_PATH, self.orders)
        self.cfg = os.path.join(self.d, "config.json")
        shutil.copy(CFG_PATH, self.cfg)
        self.risk = os.path.join(self.d, "state", "risk.json")
        self.state = os.path.join(self.d, "state", "broker.json")
        self.pf = os.path.join(self.d, "portfolio.json")
        self.none = os.path.join(self.d, "none")

    def tearDown(self):
        shutil.rmtree(self.d)

    def args(self, *extra, **kw):
        return list(extra) + ["--orders", self.orders, "--config", self.cfg, "--risk", self.risk,
                              "--state", self.state, "--now", kw.get("now", NOW)]

    def run_risk(self, now=NOW):
        with redirect_stdout(io.StringIO()):
            return check.main(["--orders", self.orders, "--config", self.cfg, "--portfolio", self.pf,
                               "--prices", self.none, "--state", self.state, "--now", now, "--out", self.risk])

    def state_doc(self):
        with open(self.state) as fh:
            return json.load(fh)

    def test_nothing_is_ready_before_the_risk_check(self):
        code, text, _ = run(self.args("show"))
        self.assertEqual(code, 1)
        self.assertIn("NOT READY", text)
        self.assertNotIn("Reply \"yes\"", text)
        code, _, err = run(self.args("approve", "--index", "1", "--reply", "yes"))
        self.assertEqual(code, 1)
        self.assertIn("not ready", err)

    def live(self):
        with open(self.cfg) as fh:
            c = json.load(fh)
        c["paper"] = False
        with open(self.cfg, "w") as fh:
            json.dump(c, fh)

    def test_paper_is_the_default_and_never_calls_place_order(self):
        self.assertEqual(self.run_risk(), 0)
        code, text, _ = run(self.args("show", "--index", "1"))
        self.assertEqual(code, 0)
        self.assertIn("ORDER 1 of 1, PAPER (nothing is sent to the broker), Zerodha (Kite)", text)
        self.assertIn("Paper: the call Claude would make", text)
        self.assertIn('Reply "yes" to paper-trade this one order and its stop-loss', text)
        self.assertNotIn("Allow once", text)
        code, text, _ = run(self.args("approve", "--index", "1", "--reply", "yes"))
        self.assertEqual(code, 0)
        self.assertIn("PAPER: do NOT call place_order", text)
        self.assertIn("--status paper --filled-qty 7", text)
        code, text, _ = run(self.args("result", "--index", "1", "--status", "paper", "--filled-qty", "7",
                                      "--filled-price", "364.20", "--portfolio", self.pf, now="2026-10-19 10:01"))
        self.assertEqual(code, 0)
        self.assertEqual([r["status"] for r in self.state_doc()["orders"]], ["approved", "paper", "filled"])
        res = check.check([tsla()], {"budget": 5000}, state=self.state_doc(), now=check.parse_now("2026-10-19 10:15"))
        self.assertIn("already placed today", " ".join(res["results"][0]["reasons"]))   # a paper trade counts

    def test_the_full_two_yes_flow(self):
        self.live()
        self.assertEqual(self.run_risk(), 0)
        code, text, _ = run(self.args("show", "--index", "1"))
        self.assertEqual(code, 0)
        self.assertIn("ORDER 1 of 1, LIVE ACCOUNT, REAL MONEY, Zerodha (Kite)", text)
        for part in TSLA_PLAIN.split(" / "):
            self.assertIn("  " + part + "\n", text)
        self.assertIn("READY: trader-risk PASS", text)
        self.assertIn('"order_type": "MARKET"', text)
        self.assertIn('"order_type": "SL-M"', text)
        self.assertIn('"trigger_price": 358.3', text)
        self.assertNotIn('"plan"', text)
        self.assertNotIn('"why"', text)
        self.assertIn("Allow once", text)

        code, text, _ = run(self.args("approve", "--index", "1", "--reply", "sure"))
        self.assertEqual(code, 1)
        self.assertIn("Not recorded", text)
        self.assertFalse(os.path.exists(self.state))

        code, text, _ = run(self.args("approve", "--index", "1", "--reply", "yes"))
        self.assertEqual(code, 0)
        self.assertIn("call place_order (Kite MCP)", text)
        first = text[text.index("{"):text.index("}") + 1]
        self.assertEqual(json.loads(first), TSLA_CALL)
        second = text[text.index("{", text.index("stop-loss, with exactly")):text.rindex("}") + 1]
        self.assertEqual(json.loads(second), TSLA_STOP)
        code, _, err = run(self.args("approve", "--index", "1", "--reply", "yes"))
        self.assertEqual(code, 1)
        self.assertIn("APPROVED", err)

        code, text, _ = run(self.args("result", "--index", "1", "--status", "placed", "--broker-id", "abc123",
                                      "--filled-qty", "7", "--filled-price", "364.20", "--portfolio", self.pf,
                                      now="2026-10-19 10:01"))
        self.assertEqual(code, 0)
        st = self.state_doc()
        self.assertEqual([r["status"] for r in st["orders"]], ["approved", "placed", "filled"])
        appr, plc = st["orders"][0], st["orders"][1]
        self.assertEqual((appr["reply"], appr["kind"], appr["max_loss"], appr["date"]), ("yes", "entry", 43.84, TODAY))
        self.assertEqual(appr["at"], "2026-10-19T10:00:00+05:30")
        self.assertEqual((plc["broker_order_id"], plc["max_loss"], plc["kind"]), ("abc123", 43.84, "entry"))
        with open(self.pf) as fh:
            pf = json.load(fh)
        self.assertEqual(pf["cash"], 2450.6)
        self.assertEqual(pf["positions"][0]["shares"], 7)

        code, text, _ = run(self.args("show", "--index", "1"))
        self.assertIn("DONE: placed", text)
        code, text, _ = run(["log", "--state", self.state, "--now", NOW])
        self.assertIn("1 placed today", text)
        self.assertIn("max loss Rs 43.84", text)

        # trader-risk now counts it: a second TSLA buy today is a duplicate, and Rs 43.84 is used
        res = check.check([tsla()], {"budget": 5000}, state=st, now=check.parse_now("2026-10-19 10:15"))
        self.assertIn("already placed today", " ".join(res["results"][0]["reasons"]))
        self.assertEqual((res["today"]["entries_placed"], res["today"]["loss_at_risk"]), (1, 43.84))

    def test_flatten_by_the_flat_by_time(self):
        self.run_risk()
        run(self.args("approve", "--index", "1", "--reply", "yes"))
        run(self.args("result", "--index", "1", "--status", "paper", "--broker-id", "paper",
                      "--filled-qty", "7", "--filled-price", "364.20", "--portfolio", self.pf))
        late = "2026-10-19 15:10"
        code, text, _ = run(["flatten", "--symbol", "TSLA", "--orders", self.orders, "--portfolio", self.pf,
                             "--plan", PLAN_PATH, "--config", self.cfg, "--now", late])
        self.assertEqual(code, 0)
        self.assertIn("SELL 7 shares of TSLA on NSE, intraday (MIS), market order, good for today (flat by 15:10 IST)",
                      text)
        self.assertIn("replaced 1 earlier proposal", text)
        self.assertIn("cancel_order for the TRIGGER PENDING SL-M", text)
        with open(self.orders) as fh:
            doc = json.load(fh)
        self.assertEqual(ticket.tool_input(doc["orders"][0]),
                         {"variety": "regular", "exchange": "NSE", "tradingsymbol": "TSLA", "transaction_type": "SELL",
                          "quantity": 7, "product": "MIS", "order_type": "MARKET", "validity": "DAY", "tag": "dts"})
        self.assertEqual(self.run_risk(now=late), 0)       # after the 14:45 entry cutoff: an exit still passes
        with open(self.risk) as fh:
            self.assertEqual(json.load(fh)["results"][0]["kind"], "exit")
        code, text, _ = run(self.args("show", now=late))
        self.assertEqual(code, 0)
        self.assertIn("READY", text)
        self.assertEqual(run(self.args("approve", "--index", "1", "--reply", "yes sell 7 TSLA", now=late))[0], 0)
        code, _, _ = run(self.args("result", "--index", "1", "--status", "paper", "--filled-qty", "7",
                                   "--filled-price", "366.10", "--portfolio", self.pf, now="2026-10-19 15:11"))
        self.assertEqual(code, 0)
        with open(self.pf) as fh:
            pf = json.load(fh)
        self.assertEqual((pf["cash"], pf["positions"]), (5013.3, []))
        code, _, err = run(["flatten", "--symbol", "TSLA", "--orders", self.orders, "--portfolio", self.pf,
                            "--now", late])
        self.assertEqual(code, 1)
        self.assertIn("nothing to flatten", err)

    def test_flatten_with_the_broker_qty(self):
        code, text, _ = run(["flatten", "--symbol", "tsla", "--qty", "7", "--orders", self.orders,
                             "--portfolio", self.none, "--plan", self.none, "--config", self.cfg, "--now", NOW])
        self.assertEqual(code, 0)
        self.assertNotIn("Check it against get_positions", text)
        self.assertEqual(run(["flatten", "--symbol", "TSLA", "--qty", "0", "--orders", self.orders])[0], 1)

    def test_an_edited_order_is_not_ready(self):
        self.run_risk()
        with open(self.orders) as fh:
            doc = json.load(fh)
        doc["orders"][0]["qty"] = "9"
        with open(self.orders, "w") as fh:
            json.dump(doc, fh)
        code, text, _ = run(self.args("show", "--index", "1"))
        self.assertEqual(code, 1)
        self.assertIn("was not in the last risk check", text)

    def test_yesterdays_check_does_not_count(self):
        self.run_risk(now="2026-10-16 10:00")
        code, text, _ = run(self.args("show", "--index", "1"))
        self.assertIn("not today", text)

    def test_blocked_orders_are_never_ready(self):
        self.assertEqual(self.run_risk(now="2026-10-19 09:25"), 1)
        code, text, _ = run(self.args("show", "--index", "1", now="2026-10-19 09:25"))
        self.assertIn("BLOCKED by trader-risk: window: no new entries before 09:30", text)
        code, _, _ = run(self.args("approve", "--index", "1", "--reply", "yes", now="2026-10-19 09:25"))
        self.assertEqual(code, 1)

    def test_result_needs_an_approval_and_decline_is_logged(self):
        self.run_risk()
        code, _, err = run(self.args("result", "--index", "1", "--status", "placed"))
        self.assertEqual(code, 1)
        self.assertIn("no yes recorded", err)
        code, text, _ = run(self.args("decline", "--index", "1", "--reply", "no thanks"))
        self.assertEqual(code, 0)
        code, text, _ = run(self.args("show", "--index", "1"))
        self.assertIn("DONE: declined", text)

    def test_another_broker_gets_a_draft_not_a_kite_call(self):
        with open(self.cfg) as fh:
            c = json.load(fh)
        c["broker"] = "upstox"
        with open(self.cfg, "w") as fh:
            json.dump(c, fh)
        self.run_risk()
        code, text, _ = run(self.args("show", "--index", "1"))
        self.assertIn("ORDER 1 of 1, PAPER (nothing is sent to the broker), upstox", text)
        self.assertIn("your broker's connector", text)
        self.assertNotIn("place_order", text)

    def test_fill_sell_relieves_the_oldest_lot(self):
        pf = {"cash": 0, "positions": [{"ticker": "KO", "shares": 3, "lots": [
            {"id": "KO-1", "date": "2025-01-02", "shares": 2, "cost": 120.0},
            {"id": "KO-2", "date": "2026-01-02", "shares": 1, "cost": 70.0}]}]}
        with open(self.pf, "w") as fh:
            json.dump(pf, fh)
        code, text, _ = run(["fill", "--symbol", "KO", "--side", "sell", "--qty", "2.5", "--price", "90",
                             "--date", TODAY, "--portfolio", self.pf, "--config", self.cfg, "--state", self.state])
        self.assertEqual(code, 0)
        with open(self.pf) as fh:
            pf = json.load(fh)
        self.assertEqual(pf["cash"], 225.0)
        lots = pf["positions"][0]["lots"]
        self.assertEqual([l["id"] for l in lots], ["KO-2"])
        self.assertEqual(lots[0]["shares"], 0.5)
        self.assertEqual(lots[0]["cost"], 35.0)
        self.assertEqual(self.state_doc()["orders"][-1]["status"], "filled")
        code, _, err = run(["fill", "--symbol", "KO", "--side", "sell", "--qty", "5", "--price", "90",
                            "--portfolio", self.pf, "--config", self.cfg, "--state", self.state])
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)


if __name__ == "__main__":
    unittest.main()
