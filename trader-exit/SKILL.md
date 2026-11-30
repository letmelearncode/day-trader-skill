---
name: trader-exit
description: >-
  Exit Planner for NSE day trades. Sets your stop and your target before you
  enter, so you know when to get out. Reads the entry from trader-entry (or a
  price you give), puts the stop at the opening-range midpoint by default (or
  the range low, your price, a percent, or a multiple of the ATR), rounds it
  down onto NSE's tick grid, and sets the target at 2R (or 1R, or your price)
  rounded up onto the grid. Refuses a stop at or above the entry, a target at
  or below it, or a stop too tight to survive the spread, and says why.
  Plans to be flat by 3:10 PM IST, before the broker squares intraday
  positions off. Writes trader/plan.json for the Time Machine, the Budget
  Manager and Price Alerts. Long side only. Use when the user says "where's
  my stop", "set my stop and target", "plan the exit", "when do I get out",
  "stop loss", "what's my R", "risk reward", or right after /trader-entry
  triggers, before /trader-timemachine.
argument-hint: "[--stop or-mid|or-low|price:X|pct:X|atr:K] [--target 2R|1R|price:X]"
---

# trader-exit

The Exit Planner decides how a trade ends before it starts. The stop is where
the setup has failed. The target is where you take what you came for. Both
are set BEFORE the entry, written down and handed on, so nobody has to decide
anything in the middle of a fast move. A stop is a plan, not a guarantee: a
gap, a fast market or a circuit freeze can fill past it. Day trading loses
most people money, and a neat plan does not change that.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan                          # trader/entry.json: midpoint stop, 2R target
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop or-mid --target 1R --write
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --stop atr:1.5           # needs the session's bars (Yahoo or --offline)
python3 "${CLAUDE_SKILL_DIR}/exit.py" plan --symbol RELIANCE --entry 1402.60 --or-high 1401.00 --or-low 1391.20
python3 "${CLAUDE_SKILL_DIR}/exit.py" show                          # the current trader/plan.json
```

Other flags: `--flat-by 15:05`, `--json`, `--now "2026-10-19 10:00"` (India
time), `--entry PRICE` with a waiting entry.json to plan ahead, `--setup
level`, `--offline FILE` (a saved Yahoo chart JSON for an ATR stop).

## What it reads and writes

| file | what |
| --- | --- |
| `trader/entry.json` | the trigger from trader-entry: symbol, entry price, time, bar, opening range |
| `trader/config.json` | `flat_by` (15:10) and `min_reward_risk` (1.0: a note here, trader-risk enforces it) |
| Yahoo chart API | only for an `atr:K` stop: the session's bars for `<SYMBOL>.NS` up to the entry bar, free and unofficial |
| `trader/plan.json` | with `--write`: entry, stop and its rule, target and its R, risk a share, reward:risk, flat by. trader-timemachine, trader-budget and trader-alerts read it |

## Stops and targets

| stop | where it goes |
| --- | --- |
| `or-mid` | the opening-range midpoint (the default for an opening-range breakout) |
| `or-low` | the opening-range low: wider, so fewer shares for the same max loss |
| `price:X` | your price |
| `pct:X` | X percent under the entry |
| `atr:K` | K times the 14-bar ATR under the entry, on the session's bars up to the entry bar. With fewer than 14 bars by then it averages all of them and says so |

A level setup has no opening range to lean on, so it needs a stop you name.

- **The tick.** NSE prices move in steps that depend on the price: Rs 0.01
  under Rs 250, 0.05 up to Rs 1,000, 0.10 up to Rs 5,000, 0.50 up to Rs
  10,000, 1 up to Rs 20,000, then 5 (circular NSE/CMTR/67133). Kite rejects a
  price off that grid.
- **Rounding.** The stop rounds AWAY from the entry onto the tick (down, for
  a long). Risk = entry minus stop. Target = entry + R x risk, rounded UP onto
  the tick, so the reward is never less than the R you asked for. `2R` by
  default; `1R`, `1.5R` or `price:X` also work.
- **Refused, with the reason.** A stop at or above the entry. A target at or
  below it. A risk under 0.05% of the price: too tight to survive the
  spread, normal wiggle would stop you out. An entry.json that has not
  triggered (unless you give `--entry`). A short: this pack plans longs only.
- **Flat by.** 3:10 PM IST by default (or `flat_by` in the config). Out by
  then, win or lose, no overnight hold. Brokers square intraday (MIS)
  positions off themselves from about 3:15 PM (Zerodha: 3:25 PM) and charge
  for it (Zerodha: Rs 50 + GST an order); after that time no new MIS orders
  are allowed either. An entry at or after the flat-by time is refused.

## Steps

1. Run it right after `/trader-entry` triggers. Before that, `--entry PRICE`
   plans ahead at the level you expect.
2. Use the default stop for an opening-range breakout unless the user names
   another. A level setup needs one: ask.
3. Run `exit.py plan --write`. Read back the entry, the stop and its rule,
   the target and its rule, the risk a share, reward:risk and flat by.
4. If it refuses, say the reason and the fix (a wider stop, a farther
   target). Never loosen anything on your own.
5. Say once that the stop is a plan, not a guarantee.
6. Hand off to `/trader-timemachine` to replay the plan, then `/trader-budget`
   to size it to the max loss per trade. Offer `/trader-alerts` for the stop,
   the target and the flat-by time. Claude can keep `entry.py watch` running
   in the background or on a `/loop` until a setup triggers, then come here.

## Example: the reel, on the NSE clock

The repo's test fixture: the original reel's TSLA bars moved onto the NSE
clock and labelled in rupees (logic checks with hand-checked numbers, not
Indian market data). Monday 2026-10-19. The entry is Rs 364.18 at 10:00 AM
(the 9:55 bar, bar 8) and the opening range is 354.47 to 362.18. `exit.py
plan --stop or-mid --target 1R --write`:

```
Exit plan: TSLA long, Mon 2026-10-19, opening-range breakout on 5-minute bars
  Entry         Rs 364.18 at 10:00 AM (bar 8)
  Stop          Rs 358.30  opening-range midpoint: (Rs 362.18 + Rs 354.47) / 2 = Rs 358.325, rounded down to the Rs 0.05 tick
  Target        Rs 370.10  1R (one times the risk)
  Risk a share  Rs 5.88 (1.61% of the entry)
  Reward:risk   1.01
  Flat by       15:10 IST, win or lose: no overnight hold
```

The stop lands on 358.30, not 358.32, because a stock near Rs 364 moves in
Rs 0.05 steps. The default 2R target would be 364.18 + 2 x 5.88 = 375.94,
rounded up to 375.95. trader-budget then sizes it: a Rs 50 max loss per trade
with Zerodha's charges buys 7 shares (7 x 5.88 = Rs 41.16 at the stop, Rs
43.84 with charges).

## Rules

- The stop and the target are set before the entry, never after.
- Never move a stop further from the entry once the trade is on.
- Plain numbers only: entry, stop, target, risk a share, reward:risk. It
  never prints a P&L or a return.
- Nothing here promises winning trades or money. A 1R target is not a
  prediction that the price gets there.
- Long side only. This pack plans longs only.

## What it never does

It never places an order, never sizes a position, never widens a stop to
make a plan pass, and never calls a stop a guarantee.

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
