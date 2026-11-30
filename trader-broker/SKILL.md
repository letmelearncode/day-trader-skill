---
name: trader-broker
description: >-
  Order Executor for Zerodha Kite. Sends approved orders to your broker,
  paper trading by default, never without your yes. Shows each order as a
  plain ticket (an intraday entry on NSE, its SL-M stop-loss, the target as
  an alert, and the max loss at the stop with charges) plus the exact
  arguments for the Kite MCP server's place_order, records your yes word for
  word, then Claude's own Allow once / Deny card asks again. In paper mode
  (Zerodha has no paper account) nothing is sent: it records a paper fill.
  Builds the sell ticket that closes a day trade by your flat-by time,
  before Zerodha's auto square-off, records fills, and logs each trade's max
  loss so trader-risk can hold the daily limit. Covers connecting Kite's MCP
  server in Claude Desktop (keys in the config file, never in chat) and
  setting order tools to "Needs approval". Use when the user says "place the
  order", "buy it", "execute", "send it to Zerodha", "send it to Kite",
  "close my position", "flatten", "get me out", "connect Zerodha", "connect
  Kite", "set up paper trading", or after /trader-risk passes.
argument-hint: "[order number]"
---

# trader-broker

The Order Executor is the only skill in this pack that can lead to a real
order, so it is the strictest. An order reaches the market only after three
separate gates, every time, for every order:

1. **trader-risk passed this exact order today** (matched by fingerprint).
2. **The user typed an explicit yes for this one order** in the chat.
3. **The user clicked Allow once** on Claude's own permission card, which
   appears because the Kite order tool is set to "Needs approval".

Two yeses from the user, one PASS from the rules. No yes, no order. In paper
mode the third gate never comes up: nothing is sent.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/ticket.py" show                     # every ticket, READY or not
python3 "${CLAUDE_SKILL_DIR}/ticket.py" approve --index 1 --reply "yes"
python3 "${CLAUDE_SKILL_DIR}/ticket.py" result --index 1 --status paper --filled-qty 7 --filled-price 364.20
python3 "${CLAUDE_SKILL_DIR}/ticket.py" result --index 1 --status placed --broker-id 261019000123456 --filled-qty 7 --filled-price 364.20
python3 "${CLAUDE_SKILL_DIR}/ticket.py" fill --symbol RELIANCE --side sell --qty 7 --price 1409.20
python3 "${CLAUDE_SKILL_DIR}/ticket.py" flatten --symbol RELIANCE --qty 7
python3 "${CLAUDE_SKILL_DIR}/ticket.py" log
```

`ticket.py` never talks to a broker. It renders tickets, checks that a reply
is a real yes for that order, builds the flatten ticket, and keeps the log in
`trader/state/broker.json`. `--now "2026-10-19 10:00"` pins the clock (India
time).

## What it reads and writes

| file | what |
| --- | --- |
| `trader/orders.json` | the proposed orders (trader-budget writes it; `flatten` replaces it) |
| `trader/state/risk.json` | trader-risk's verdicts; only a PASS from today is READY |
| `trader/state/broker.json` | every yes, no, paper, placed, failed and filled, with each entry's max loss |
| `trader/portfolio.json` | cash and shares, updated by `fill` and by `result --filled-qty` |
| `trader/plan.json` | the flat-by time for `flatten` |
| `trader/config.json` | `paper` (true by default) and `broker` ("zerodha") |

## How an NSE day trade maps onto Kite

Kite has no bracket order for equity and no OCO (one-cancels-other) for
intraday, so one ticket becomes:

1. **The entry**: `place_order` with `product` MIS (intraday), `order_type`
   MARKET or LIMIT, `validity` DAY.
2. **The stop-loss**, right after the entry fills: a SELL with `order_type`
   SL-M and the stop as `trigger_price`, also MIS and DAY. It rests at Zerodha.
3. **The target** is an alert (trader-alerts), not a resting order. Two
   resting exits could both fill and leave the user short. When the target
   rings: cancel the stop-loss (`cancel_order`), then sell with a flatten
   ticket.

Zerodha squares open MIS positions off itself at 3:25 PM (it can change this;
it was 3:20 until 26 Dec 2025), charges Rs 50 + GST for each order it squares
off, and takes no new MIS orders after that. The plan's flat-by (3:10 PM)
gets out first.

## Paper trading (the default)

Zerodha has no paper or sandbox account. With `"paper": true` Claude never
calls `place_order`: the ticket shows the exact call it would make, the user
still says yes, and Claude records a paper fill at the price the user would
have got (`result --status paper --filled-qty Q --filled-price P`). trader-risk
counts paper fills like real ones, so the daily limits behave the same.
trader-alerts rings when the paper stop or target would have filled; record
those with `ticket.py fill`.

## Setup: Kite MCP in Claude Desktop

Zerodha publishes an MCP server for Kite: github.com/zerodha/kite-mcp-server.

**Read only, hosted.** The hosted server at `https://mcp.kite.trade/mcp`
needs no keys. Per its README it "excludes potentially destructive trading
operations", so it is for holdings, positions, orders and quotes, not for
placing orders. In Claude Desktop: Settings > Developer > Edit Config opens
`claude_desktop_config.json`; add the `kite` block from
`claude_desktop_config.example.json` here (it uses `npx mcp-remote`, so
Node.js must be installed), restart Claude Desktop, then ask Claude to log in
to Kite: the `login` tool gives a link the user opens in their own browser.
Kite sessions end every day, so this repeats each morning.

**Placing orders, self-hosted.** Only for going live. The user creates a Kite
Connect app at developers.kite.trade (check its current pricing), builds the
server (`go build -o kite-mcp-server`), and adds the `kite-orders` block:
`APP_MODE` "stdio", the full path to the binary, and their own
`KITE_API_KEY` and `KITE_API_SECRET` typed into the config file.

- **Keys never go in the chat.** Never ask for them, never read the config
  file back into the conversation, and if the user pastes a key anyway, tell
  them to delete that message and regenerate the secret at
  developers.kite.trade.
- **Set the tool permissions.** Customize > Connectors (Settings > Connectors
  in older versions), open the Kite server, and for each tool pick Always
  allow, Needs approval or Blocked:
  - `place_order`: **Needs approval**. Never Always allow.
  - `modify_order`, `cancel_order`: Needs approval.
  - `place_gtt_order`, `modify_gtt_order`, `delete_gtt_order`: **Blocked**
    unless the user has a reason and says so (a GTT lives for a year: not a
    day-trade tool).
  - read-only tools (`get_profile`, `get_margins`, `get_holdings`,
    `get_positions`, `get_orders`, `get_order_history`, `get_trades`,
    `get_quotes`, `get_ltp`, `get_ohlc`): Always allow is fine.
  - The server's `EXCLUDED_TOOLS` setting can remove tools entirely.
- Check it: ask Claude for the Kite profile and margins (read only).

In Claude Code instead of Claude Desktop, keep the order tools on ask in
`.claude/settings.json`: `"permissions": {"ask": ["mcp__kite-orders__place_order",
"mcp__kite-orders__cancel_order", "mcp__kite-orders__modify_order"]}`, and never
put an order tool in `allow`.

Other brokers (Upstox, Angel One, Dhan, Fyers and others) have their own
APIs. Set `"broker"` in the config and their charges under `"charges"`; the
tickets still show the order in plain words, and the user places it in their
broker's app.

## Steps: the entry

1. `ticket.py show`. Only READY tickets go to the user. A ticket that is NOT
   READY or BLOCKED goes back to `/trader-risk`.
2. Show ONE ticket and ask: "Place this order? Reply yes or no." One order
   per question. Never offer "yes to all".
3. Run `ticket.py approve --index N --reply "<the user's reply, word for word>"`.
   If it prints "Not recorded", the reply was not an explicit yes for this
   order (for example "sure", "yes to all", or a yes that names a different
   stock or amount). Ask again. Never turn a reply into a yes yourself.
4. Paper: record the paper fill and stop there. Live, only after "Recorded
   your yes": call `place_order` with exactly the entry the ticket printed.
   Claude's card appears: Allow once or Deny. When `get_order_history` shows
   it filled, place the SL-M stop-loss the ticket printed (its own card).
5. Record what happened: `ticket.py result --index N --status placed
   --broker-id <order id> --filled-qty Q --filled-price P`, or `--status
   paper`, `--status denied`, or `--status failed` with `--note`. A failed
   order is not retried without a new check and a new yes. The log keeps the
   entry's max loss for trader-risk's daily limit.

## Steps: while it is open, and out by the close

- trader-alerts watches the stop, the target and the flat-by time
  (`alerts.py add --from-plan`). The SL-M order does the stopping.
- When the stop-loss fills, record it: `ticket.py fill --symbol SYMBOL --side
  sell --qty Q --price P`.
- When the target rings, or by `flat_by` (3:10 PM IST), anything still open
  gets closed:
  1. Ask Kite how many shares are held: `get_positions` (read only).
  2. `ticket.py flatten --symbol SYMBOL --qty Q` writes a market sell (MIS)
     for those shares to `trader/orders.json`.
  3. `/trader-risk`. A sell that only closes what the user holds is never
     blocked by the daily limits or the entry window.
  4. `ticket.py show`, then the user's yes for that one order, as above.
  5. Cancel the resting SL-M first (`get_orders` shows it; `cancel_order`,
     Needs approval), or both sells could fill. Then `place_order` with the
     ticket, then `result`.

## Example: the reel, on the NSE clock

The repo's test fixture (the reel's TSLA plan on the NSE clock, labelled in
rupees; TSLA is not an NSE stock, the fixture only checks the logic). Paper
mode, at 10:00 AM:

```
ORDER 1 of 1, PAPER (nothing is sent to the broker), Zerodha (Kite)
  BUY 7 TSLA on NSE, intraday (MIS), market, good for today
  stop-loss 358.30 (an SL-M order, placed as soon as the buy fills)
  target 370.10 (an alert, not an order: Kite has no OCO for intraday)
  max loss about Rs 43.84 if the stop fills at 358.30, charges included (it can fill worse in a fast market)
  READY: trader-risk PASS, waiting for your yes
  Paper: the call Claude would make, place_order (Kite MCP) with exactly:
    {"variety": "regular", "exchange": "NSE", "tradingsymbol": "TSLA", "transaction_type": "BUY",
     "quantity": 7, "product": "MIS", "order_type": "MARKET", "validity": "DAY", "tag": "dts"}
  then, once the entry has filled, the stop-loss:
    {"variety": "regular", "exchange": "NSE", "tradingsymbol": "TSLA", "transaction_type": "SELL",
     "quantity": 7, "product": "MIS", "order_type": "SL-M", "trigger_price": 358.3,
     "validity": "DAY", "tag": "dts-stop"}
```

The user replies "yes". In paper mode Claude records the yes and the paper
fill (`result --index 1 --status paper --filled-qty 7 --filled-price
364.20`) and calls nothing. Live, Claude would call `place_order`, and the
card would show that JSON with two buttons: Allow once, Deny. The `why` and
the plan stay in the file; they are never sent.

## What it never does

- Never places an order without all three gates, and never two orders on one yes.
- Never calls `place_order` while `"paper"` is true.
- Never places orders from a scheduled or background task: nobody is there to say yes.
- Never asks for, reads, stores or repeats API keys, secrets, access tokens, passwords or TOTP codes.
- Never switches `"paper"` to false. The user does that themselves.
- Never places GTT, F&O (NFO) or CNC-to-MIS conversion orders on its own.
- Never promises a fill price: a market order and a stop fill at whatever the market gives.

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
