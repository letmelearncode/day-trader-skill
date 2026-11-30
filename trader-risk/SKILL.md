---
name: trader-risk
description: >-
  Risk Manager for NSE day trades. Checks every trade against your limits
  and stops anything over them, before it can reach Zerodha. For a day
  trade: a stop is required, the loss at the stop plus the round trip's
  charges must fit your max loss per trade (measured from the higher of the
  plan's entry and a fresh price), reward:risk must meet your minimum, the
  day's total risk must fit your daily loss limit, no more than your trades
  per day, and no new entries outside your entry window or when NSE is
  closed (weekends and the NSE holiday list, India time). It also keeps the
  basics: blocked symbols, order size, position cap, cash buffer, margin,
  short sales, F&O contracts, whole shares only, prices on NSE's tick grid,
  malformed orders, duplicates and a daily order limit. Getting out is never
  blocked by a day limit. Prints PASS or BLOCK with the reason and records
  the verdicts so trader-broker only shows an order that passed. Use when
  the user says "check my order", "is this safe", "risk check", "does this
  break my rules", "can I take this trade", "how much have I risked today",
  or before /trader-broker, always.
argument-hint: "[path to orders.json]"
---

# trader-risk

The Risk Manager is the gate between a proposal and the broker. Every order
written by trader-budget or trader-broker's flatten passes through it. A
BLOCK is final for that order: it does not go to the user for a yes, and it
does not go to Zerodha. Most people who day trade lose money. These limits
keep each loss and each day's losses small. They do not make a trade win.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/check.py"                           # trader/ files; writes trader/state/risk.json
python3 "${CLAUDE_SKILL_DIR}/check.py" --json
python3 "${CLAUDE_SKILL_DIR}/check.py" --no-write                # look without recording
python3 "${CLAUDE_SKILL_DIR}/check.py" --now "2026-10-19 10:15"  # pin the clock (India time)
```

## What it reads and writes

| file | what |
| --- | --- |
| `trader/orders.json` | the proposed orders (trader-budget, or trader-broker's flatten) |
| `trader/config.json` | the limits in rupees (trader-budget ships `config.example.json`) |
| `trader/portfolio.json` | cash and holdings; if missing, a fresh account funded with the budget |
| `trader/prices.json` | a fresh price raises the entry it measures risk from; also values holdings |
| `trader/state/broker.json` | what was placed (or paper-filled) today: duplicates, trades per day, daily loss |
| `trader/state/risk.json` | the verdicts it writes, with a fingerprint of each exact order |

## Entries and exits

An **entry** opens or adds to a position: a buy, or a sell that would go
short. An **exit** only reduces what you already hold. Getting out must
always be possible, so an exit is checked for format, asset and short sales
only. Every other rule (day limits, entry window, loss, reward:risk, blocked
list, size, duplicates) turns into a warning for an exit, never a BLOCK.

## The checks

Orders are checked in file order, as if each passed order had filled, so a
batch that is fine order by order but breaks a limit together is caught.

| check | blocks when |
| --- | --- |
| format | no symbol, side not buy or sell, no whole-share `qty` (NSE equity has no rupee-amount or fractional orders), a limit order with no limit price, `extended_hours` (NSE has no such session for these orders), a price off NSE's tick grid; an order with a stop and a target that is not `day` or misses one of them |
| asset | an F&O contract (`NIFTY26DEC24000CE`, `RELIANCE26DECFUT`) while `allow_options` is false; anything that is not an NSE stock or ETF symbol |
| short | a sell of more than you hold (`allow_short` false) |
| blocked | (entries) the symbol is on the `blocked` list |
| size | (entries) under `min_order_inr` or over `max_order_inr` |
| position | (entries) the stock would be over `max_position_pct` of the account |
| cash | (entries) the buy would leave less than the cash buffer, or need margin |
| stop | (entries) no stop while `require_stop` is true (the order's `stop_loss_stop_price`, or its plan stop); a stop on the wrong side of the entry |
| loss | (entries) qty x (entry minus stop) plus the round trip's charges over `max_loss_per_trade_inr` |
| reward:risk | (entries) (target minus entry) / (entry minus stop) under `min_reward_risk` |
| daily loss | (entries) the max losses at the stops of today's entries, plus this one, over `max_daily_loss_inr` |
| trades | (entries) `max_trades_per_day` entries already placed today |
| window | (entries) before `no_entries_before` or after `no_entries_after`, or NSE is closed |
| duplicate | (entries) the same symbol and side twice in one batch, or already placed today |
| daily limit | (entries) `max_orders_per_day` orders already placed today |

How the numbers work:

- **The entry it measures from**: the limit price for a limit order. For a
  market order, the HIGHER of the plan's entry and a fresh price from
  `trader/prices.json` (under 15 minutes old). A plan written at 10:00 cannot
  understate the risk at 10:40 after the price ran up. An older price is not
  used, and it says so.
- **Charges** (`"include_charges": true`, the default) are Zerodha's equity
  intraday rates for a round trip that ends at the stop: brokerage (0.03% or
  Rs 20 an order, whichever is lower), STT on the sell, exchange and SEBI
  fees, stamp duty on the buy, and GST. Set `"charges"` in the config for
  another broker. On a small trade they are a real share of the loss.
- **Daily loss** counts the full max loss of every entry placed today, win or
  lose, as trader-broker logged it (paper fills included). Three full-size
  trades use up a Rs 150 day.
- **The window** is India time (UTC+5:30, no daylight saving), worked out in
  the tool, never from the computer's clock zone. Weekends and the 2026 NSE
  holiday list (circular FAOP71777) are closed; for 2027 dates it warns until
  the list is updated. The tools trade 9:15 AM to 3:15 PM; NSE itself closes
  at 3:30. Muhurat trading on Diwali is not covered. Set both `no_entries_*`
  to null to switch the window off.
- **Ticks**: NSE prices move in steps that depend on the price (0.01 under Rs
  250, 0.05 up to Rs 1,000, 0.10 up to Rs 5,000, 0.50 up to Rs 10,000, 1 up to
  Rs 20,000, then 5). Kite rejects a price off that grid, so this check does
  too. trader-exit already rounds its stop and target onto it.

Warnings do not block, but say them to the user: a LIVE account, a number
sent as a number instead of a string, a stop that lives only in the plan and
not at the broker, a price too old to use, a date past the holiday list.

## Steps

1. If the price may have moved since the plan, refresh it first
   (trader-alerts: `alerts.py quote RELIANCE --write`).
2. Run `check.py`. Exit code 0 means every order passed, 1 means at least one
   was blocked.
3. Tell the user the result in plain words, order by order: the max loss at
   the stop with charges, reward:risk, and how much of today's limits it uses.
   For a BLOCK, give the reason and the fix (fewer shares, a closer stop from
   trader-exit, wait for the window, or skip the trade). Never change a
   limit yourself.
4. If the order changes in any way, run the check again. trader-broker matches
   each order to its verdict by fingerprint, so an edited order is not ready
   until it passes again, and a verdict from yesterday does not count today.

## Example: the reel, on the NSE clock

The repo's test fixture: the original reel's TSLA bars moved onto the NSE
clock (9:30 ET becomes 9:15 IST) and labelled in rupees. It exercises the
logic with hand-checked numbers; it is not Indian market data. The bracket
from trader-budget at 10:00 AM on Monday 2026-10-19, on a fresh Rs 5,000
paper account with the example config:

```
PASS  #1 buy TSLA 7 shares, entry
          entry 364.18 (the plan's entry), stop 358.30, target 370.10: risk 5.88 a share
          max loss Rs 43.84 (limit Rs 50), reward:risk 1.01 (min 1)
          today before this: 0 of 3 trades, Rs 0 of Rs 150 daily loss

1 passed, 0 blocked at 2026-10-19 10:00 IST. Cash after the passed orders: Rs 2,450.74 (paper account).
```

One more share and the charges tip it over:

```
BLOCK #1 buy TSLA 8 shares, entry
          entry 364.18 (the plan's entry), stop 358.30, target 370.10: risk 5.88 a share
          max loss Rs 50.11 (limit Rs 50), reward:risk 1.01 (min 1)
          today before this: 0 of 3 trades, Rs 0 of Rs 150 daily loss
        - loss: 8 shares x 5.88 risk a share + Rs 3.07 charges = Rs 50.11 at the stop, over your Rs 50 max loss per trade
```

The same 7 shares checked at 10:40 with the 10:37 quote (366.48) in
`trader/prices.json` are blocked twice: 7 x 8.18 plus Rs 2.69 charges is Rs
59.95 at the stop, and reward:risk is 0.44. At 9:25 they are blocked by the
window (no new entries before 9:30). The 3:10 PM sell that closes the
position passes, even though it is after the 2:45 entry cutoff: it is an
exit.

## Rules

- A PASS only means the order is allowed to be shown to the user. It is not a yes.
- Every number comes from the config, the order, the portfolio, the prices or the broker log.
- Free Yahoo prices are unofficial and can lag; the price Kite fills at is the one that counts,
  and a stop can fill worse than its price in a fast market or a gap.
- An upper or lower circuit can freeze a stock: no one may be on the other side, and a stop
  cannot fill until it trades again.

## What it never does

It never places an order, never edits an order to make it pass, never
loosens a limit, never blocks a sell that only gets the user out, and never
treats a PASS as the user's yes.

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
