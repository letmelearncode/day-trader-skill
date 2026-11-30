---
name: trader-budget
description: >-
  Budget Manager for NSE day trades. Sizes every position to your budget and
  your max loss per trade, in rupees, with Zerodha's intraday charges counted
  in the loss. Reads the trade plan from trader-exit (entry, stop, target),
  finds the whole shares that fit inside four limits (max loss per trade
  with charges, position cap, max order, cash after your buffer), says which
  limit decided it, and writes ONE intraday (MIS) order with its stop-loss
  and target to trader/orders.json for trader-risk and trader-broker. A stop
  too far away for your max loss is a plain refusal, not a smaller order.
  Nothing is placed. Use when the user says "how many shares", "size this
  trade", "how much should I buy", "I have Rs 50,000", "I only want to risk
  Rs 500 a trade", "set my rules", "keep 10% in cash", "what are the
  charges", or after /trader-exit writes a plan.
argument-hint: "[budget in rupees]"
---

# trader-budget

The Budget Manager turns a plan ("buy at 364.18, stop 358.30") into an exact
order ("buy 7 shares"), inside rules the user sets once. The stop decides the
size: the further away the stop, the fewer shares. It writes a proposal only.
trader-risk checks it and trader-broker asks the user yes or no. Day trading
loses most people money. Sizing to a max loss keeps each loss small; it does
not make a trade win.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/size.py"                        # trader/plan.json + trader/config.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --write                # write trader/orders.json
python3 "${CLAUDE_SKILL_DIR}/size.py" --limit --write        # a limit order at the plan's entry
python3 "${CLAUDE_SKILL_DIR}/size.py" --limit 364.00 --json  # a limit order at 364.00
python3 "${CLAUDE_SKILL_DIR}/size.py" --targets my-weights.json --prices trader/prices.json  # weights mode, below
```

`--now "2026-10-19 10:00"` pins the clock (India time). A plan for another
day is refused: make a new one with trader-exit.

## What it reads and writes

| file | what |
| --- | --- |
| `trader/config.json` | the rules (start from `config.example.json` in this folder) |
| `trader/plan.json` | the trade: entry, stop, target, setup, flat-by time (trader-exit writes it) |
| `trader/prices.json` | optional: a fresh price above the plan's entry means a bigger risk (trader-alerts writes it) |
| `trader/portfolio.json` | optional: its cash caps the size (trader-broker keeps it) |
| `trader/orders.json` | the one proposed order it writes with `--write` |

## Step 1: set the rules once

If `trader/config.json` does not exist, copy `config.example.json` into
`trader/config.json` and ask the user for each value in plain words. All
money is in rupees; all times are India time.

- **budget**: how much money this is for. Only money they can afford to lose.
- **cash_buffer_pct**: how much always stays in cash (default 10).
- **max_loss_per_trade_inr**: the most one trade may lose if the stop fills at the stop,
  charges included (the example says 50: a paper-trading number; set your own).
- **max_position_pct**, **max_order_inr**, **min_order_inr**: the biggest position (75% of the
  budget), the biggest order and the smallest order.
- The day limits trader-risk enforces: **max_daily_loss_inr**, **max_trades_per_day** (3),
  **min_reward_risk** (1.0), **require_stop** (true), **no_entries_before** /
  **no_entries_after** ("09:30" / "14:45") and **flat_by** ("15:10").
- **broker** ("zerodha") and **include_charges** (true). For another broker, put its rates in
  **charges** (keys: `brokerage_pct`, `brokerage_cap`, `stt_sell_pct`, `txn_pct`,
  `sebi_per_crore`, `stamp_buy_pct`, `gst_pct`).
- **blocked**: symbols they never want to trade.
- Keep **paper** true until they have watched it work. Zerodha has no paper account: in paper
  mode trader-broker records the order instead of sending it.

The example config's numbers (a Rs 5,000 budget, Rs 50 max loss) match the
test fixtures. They are not advice on how much to trade.

## Step 2: size the trade

```bash
python3 "${CLAUDE_SKILL_DIR}/size.py" --write
```

Whole shares only: NSE equity has no fractional shares. The size is the
smallest of four limits:

| limit | shares |
| --- | --- |
| max loss | the most shares whose loss at the stop plus the round trip's charges fits `max_loss_per_trade_inr` |
| position cap | budget x `max_position_pct` / entry |
| max order | `max_order_inr` / entry |
| cash | (budget minus the cash buffer) / entry, never more than the cash in `trader/portfolio.json` |

The entry it sizes at: the limit price with `--limit`. For a market order, the
plan's entry, or the price in `trader/prices.json` if it is fresh (under 15
minutes old) and higher. A price that ran up since the plan means a bigger
loss at the same stop, so fewer shares. A lower price never shrinks the risk.

**Charges** (Zerodha equity intraday, read from zerodha.com/charges in Nov
2026): brokerage 0.03% or Rs 20 an order, whichever is lower; STT 0.025% on
the sell; NSE transaction charges 0.00307%; SEBI fees Rs 10 a crore; stamp
duty 0.003% on the buy; GST 18% on brokerage and fees. They are estimated for
a round trip that ends at the stop. Brokers change rates; check yours.

It refuses, and writes no order, when: the size is zero shares, the order is
under the minimum, reward:risk is under `min_reward_risk`, the stop is not
below the entry, the target is not above it (the move already happened), the
plan is for another day, the symbol is blocked, or the plan is a short. Say
the reason to the user in one line.

## Step 3: show the user

Show the four limits, which one decided the size, the shares, the rupees, the
max loss at the stop and the charges. Say plainly that a stop is an order,
not a promise: in a fast market, a gap or a circuit it can fill below the
stop. Then hand over to `/trader-risk`.

## Example: the reel, on the NSE clock

The repo's test fixture (the original reel's TSLA plan on the NSE clock,
labelled in rupees; not Indian market data). Opening-range breakout: entry
364.18 at 10:00 AM, stop 358.30 (the opening-range midpoint on the Rs 0.05
tick), target 370.10 (1R). Risk 5.88 a share. The example config: Rs 5,000
budget, 10% cash buffer, Rs 50 max loss.

```
Limits (whole shares; the smallest one wins):
  max loss      Rs 50 max loss / 5.88 risk a share, less charges             7 shares  <- binds
  position cap  75% of Rs 5,000 = Rs 3,750 / 364.18                         10 shares
  max order     Rs 4,000 / 364.18                                           10 shares
  cash          budget Rs 5,000 minus the Rs 500 cash buffer = Rs 4,500 / 364.18  12 shares

Size: 7 shares of TSLA = Rs 2,549.26 at 364.18. Max loss at the stop: 7 x 5.88 = Rs 41.16.
Charges, estimated for the round trip at the stop: Rs 2.68 (brokerage Rs 1.52, STT Rs 0.63, exchange Rs 0.16, GST Rs 0.30, stamp Rs 0.08). Loss at the stop with them: Rs 43.84.
```

Without charges it would be 8 shares (8 x 5.88 = Rs 47.04); with them, 8
shares would lose Rs 50.11 at the stop, over the limit. It writes:

```json
{"symbol": "TSLA", "side": "buy", "qty": "7", "type": "market", "time_in_force": "day",
 "order_class": "bracket", "take_profit_limit_price": "370.10", "stop_loss_stop_price": "358.30",
 "exchange": "NSE", "product": "MIS",
 "why": "opening-range breakout on TSLA: 7 shares, bound by your Rs 50 max loss per trade (7 x 5.88 = Rs 41.16 at the stop, Rs 43.84 with charges)",
 "plan": {"entry": 364.18, "stop": 358.3, "target": 370.1, "risk_per_share": 5.88, "max_loss": 41.16,
          "setup": "orb", "entry_time": "10:00 AM", "flat_by": "15:10", "charges": 2.68}}
```

`order_class: bracket` here means "an entry with a stop and a target", the
shape trader-risk checks. Kite has no bracket order for equity, so
trader-broker turns it into an MIS entry, then an SL-M stop-loss once it
fills, and a price alert for the target. `why` and `plan` are notes for
trader-risk and trader-broker; they are never sent to Kite. With the stop at
300.00 instead, one share would risk 64.18, more than the Rs 50 max loss: no
order. At 10:40, with the 10:37 quote of 366.48, the same plan's reward:risk
falls to 0.44: refused, because the move it was waiting for has mostly
happened.

## Weights mode (kept from v1)

`--weights HDFCBANK=30,RELIANCE=25` or `--targets FILE` (`targets.example.json`
here shows the format; its weights are made up) splits a budget across a list
by weight: the cash buffer comes off the top, weights are renormalised to
100, any stock over `max_position_pct` is pinned at the cap and its excess
shared out, slices under the minimum order are dropped, and whole shares are
bought at the prices in `--prices` (NSE has no fractional shares), with what
does not divide evenly reported as left idle. These are delivery (CNC) buys
with no stop: trader-risk blocks them while `require_stop` is true and counts
each one against `max_trades_per_day`. Use a separate config (`--config`) for
a long-term split.

## Rules

- Proposals only. This skill never calls a broker tool.
- Never size money the user has not said is for this. Ask for the budget and the max loss.
- Every number comes from the config, the plan or the prices. Nothing is guessed.
- No projections: never say what a trade will make. A target is a plan, not a forecast.
- Free Yahoo prices are unofficial and can lag. The price Kite fills at is the one that counts.
- Gains from intraday trading are taxed in India as speculative business income; losses can only
  be set off against speculative income. A tax adviser knows the user's case; this skill does not.

## What it never does

It never places, approves or schedules an order, never raises a limit on its
own, never shrinks a stop to fit more shares, and never sizes F&O, margin
(MTF) or short positions.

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
