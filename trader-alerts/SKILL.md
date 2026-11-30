---
name: trader-alerts
description: >-
  Price Alerts for NSE. Rings when a price, a stop or the opening bell hits.
  Turns the trade plan into three alerts in one go (the stop, the target and
  "flat by" at 3:10 PM IST, before Zerodha's auto square-off), plus above /
  below / stop / target levels, percent moves from the previous close, any
  time of day, and the NSE opening bell at 9:15, each ringing once so you
  are not spammed. On Kite the target of an intraday trade is this alert,
  not a resting order. Knows NSE hours and the 2026 trading holidays, works
  out India time itself, fetches free delayed quotes (Yahoo chart JSON for
  <SYMBOL>.NS) one symbol at a time, and writes trader/prices.json for
  sizing and the risk check. Use when the user says "alert me when", "tell
  me if RELIANCE hits", "watch my stop", "watch my trade", "remind me to
  close by 3:10", "is the market open", "is NSE open today", "when does the
  market open", "get me a price", or right after /trader-exit writes a plan.
argument-hint: "[symbol] [price]"
---

# trader-alerts

Price Alerts watches the numbers so the user does not have to stare at a
chart. An alert is information, never an order: when a stop alert rings,
nothing is sold by this skill. On Zerodha the SL-M stop-loss rests at the
broker and does the stopping. Kite has no OCO order for intraday, so the
target is NOT at the broker: this alert is the target, and when it rings the
user cancels the stop-loss and sells (trader-broker `flatten`). In paper mode
the stop alert is the paper stop.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/alerts.py" clock                          # NSE open or closed, next open
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --from-plan                # stop, target, flat by from trader/plan.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --opening-bell
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol RELIANCE --stop 1396.00
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol RELIANCE --target 1409.20
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --at 15:10 --label "flat by"
python3 "${CLAUDE_SKILL_DIR}/alerts.py" add --symbol INFY --pct 3
python3 "${CLAUDE_SKILL_DIR}/alerts.py" check                          # exit 0 = something rang
python3 "${CLAUDE_SKILL_DIR}/alerts.py" quote RELIANCE --write         # -> trader/prices.json
python3 "${CLAUDE_SKILL_DIR}/alerts.py" quote --holdings --write       # portfolio + plan symbols
python3 "${CLAUDE_SKILL_DIR}/alerts.py" list
python3 "${CLAUDE_SKILL_DIR}/alerts.py" reset reliance-plan-stop
```

`check --now "2026-10-19 15:10"` pins the clock (India time); `check
--offline DIR` reads saved quote files instead of the network.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/plan.json` | the trade from trader-exit, for `add --from-plan` |
| `trader/alerts.json` | the rules (`alerts.example.json` in this folder) |
| `trader/state/alerts.json` | which rules rang and when, so each rings once |
| `trader/prices.json` | the latest quotes, merged in, for trader-budget and trader-risk |
| `trader/portfolio.json` | the symbols held, for `quote --holdings` |

## Rule types

| type | rings when | rings again |
| --- | --- | --- |
| `above` / `target` | price at or above `price` | after `reset`, or on its own if `"rearm": true` and the price fell back |
| `below` / `stop` | price at or below `price` | same |
| `pct_move` | moved `pct` percent from the previous close (or `ref`), optional `direction` up or down | once per day at most |
| `time` | the India clock passed `at` ("15:10") on a trading day | once per trading day |
| `opening_bell` | NSE is open (9:15 AM IST) | once per trading day |

A rule with `"date"` is watched on that India date only; `--from-plan` rules
carry the plan's date, so yesterday's stop never rings today.

## Quotes

- Yahoo: `query2.finance.yahoo.com/v8/finance/chart/<SYMBOL>.NS`, an
  unofficial free JSON endpoint, one request per symbol, half a second apart.
  On a 429 it waits and tries once more; on a 429 or a 5xx after that it
  tries `query1`. Symbols are NSE's (`RELIANCE`, `M&M`); the tool adds `.NS`.
- Free quotes are unofficial, delayed and can lag. They are fine for alerts
  and for checking a size, not for timing an order. The price Kite fills at is
  the one that counts. Each price in `trader/prices.json` keeps its quote
  time, and trader-risk only uses one under 15 minutes old.
- If Yahoo is down, read the price from Kite (`get_ltp` or `get_quotes`, read
  only) or from NSE's official MCP server (`cm_get_stock_quote`, if connected:
  `https://mcp.nseindia.in/cmmkt/mcp`, no key) and write it into
  `trader/prices.json` as
  `{"as_of": "...Z", "prices": {"RELIANCE": 1402.60}}`.

## The NSE clock

Regular session 9:15 AM to 3:30 PM India time (IST, UTC+5:30, no daylight
saving), weekdays, closed on the 2026 trading holidays from NSE's circular
FAOP71777: Jan 26 (Republic Day), Mar 3 (Holi), Mar 26 (Shri Ram Navami),
Mar 31 (Shri Mahavir Jayanti), Apr 3 (Good Friday), Apr 14 (Dr. Baba Saheb
Ambedkar Jayanti), May 1 (Maharashtra Day), May 28 (Bakri Id), Jun 26
(Muharram), Sep 14 (Ganesh Chaturthi), Oct 2 (Mahatma Gandhi Jayanti), Oct 20
(Dussehra), Nov 10 (Diwali-Balipratipada), Nov 24 (Prakash Gurpurb Sri Guru
Nanak Dev), Dec 25 (Christmas).

The 9:00 to 9:08 pre-open auction is not trading in this pack's sense, and
Muhurat trading (a short evening session on Diwali) is not covered. NSE
publishes next year's list in December; until it is added, the clock says
the holiday list is unknown for 2027 dates. The tool works out India time
itself, so it needs no time zone files and ignores the computer's own zone.

## Steps

1. Right after trader-exit writes the plan, run `add --from-plan`. Confirm
   the three alerts back to the user: the stop, the target and the flat-by time.
2. Run `check` while the trade is open: every few minutes from a Claude
   scheduled task or `/loop`. Each run fetches only the symbols in today's
   rules and rings each alert once. A check reads the latest delayed quote;
   it is not a live feed, and a price can pass a level between two checks.
3. Tell the user what rang in one line each. A stop alert means the SL-M has
   probably filled: check Kite's `get_positions` and record the fill with
   trader-broker. A target alert means it is time to take it: cancel the
   stop-loss and sell, through trader-broker `flatten`, then trader-risk,
   then the user's yes. "Flat by" means close anything still open the same
   way, before Zerodha squares it off at 3:25 PM and charges for it. Never act
   for them.

## Example: the reel, on the NSE clock

The repo's test fixture (the reel's TSLA plan on the NSE clock, labelled in
rupees; not Indian market data): entry 364.18 at 10:00 AM, stop 358.30,
target 370.10, flat by 15:10. `add --from-plan` writes `tsla-plan-stop`,
`tsla-plan-target` and `tsla-flat-by` for that day. A `check` at 10:41 reads
the 10:37 quote, 366.48, between the stop and the target:

```
NSE OPEN (2026-10-19 10:41 IST, regular session).
Nothing hit. 3 rule(s) watched today, TSLA Rs 366.48.
```

At 3:10 PM:

```
ALERT Flat by (before Zerodha's auto square-off): it is 15:10 IST (set for 15:10), the market closes at 15:30. If TSLA is still open, close it before Zerodha squares it off: trader-broker flatten --symbol TSLA builds the sell ticket, then trader-risk and your yes.
```

It rings once. The next day (Tue Oct 20, Dussehra) NSE is closed, so `clock`
says so and gives the next open, Wed Oct 21 at 9:15; the plan's three alerts
are no longer watched.

## Rules

- An alert is a fact about a price or the clock. Say it as a fact.
- Never present a quote as live. Free quotes are delayed and unofficial.
- Confirm every new rule back to the user: symbol, type, level, day.

## What it never does

It never places, cancels or changes an order, never claims a quote is
live, and never predicts where a price is going.

## Safety

- Education and tooling, not financial advice. A PASS is a rules check, not a recommendation.
- Paper trading by default (`"paper": true`). Zerodha has no paper account, so in paper mode nothing
  is sent to Kite: the ticket is recorded as a paper fill. Going live is the user's own decision, in
  their own config.
- Nothing in this pack places an order except trader-broker, and only when all three hold: trader-risk
  passed that exact order today, the user typed an explicit yes for that one order in the chat, and the
  user clicked Allow once on Claude's own card because the Kite order tool is set to "Needs approval"
  (Customize > Connectors > tool permissions). Never set an order tool to "Always allow".
- No F&O, margin (MTF), short selling or leverage unless the config allows it and the user confirms.
  Intraday (MIS) positions are planned flat by 3:10 PM, before Zerodha squares them off at 3:25 PM.
- Kite API keys and access tokens live in environment variables or the Claude Desktop config, never in
  the chat.
- SEBI's July 2024 study: 7 in 10 individual intraday traders in the cash segment lost money in FY23.
