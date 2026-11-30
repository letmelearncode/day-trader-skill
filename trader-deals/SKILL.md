---
name: trader-deals
description: >-
  The Big Money Tracker for NSE. Reads NSE's daily large-deal snapshot (bulk
  deals, block deals and disclosed short sales) and shows only the rows that
  are new since the last check: who bought or sold, how many shares, at what
  price, and what it came to in rupees crore or lakh. Sums each stock's buys
  and sells, flags a client on both sides of the same stock (a trade in and
  out, not a stake change), marks names that look like institutions (mutual
  funds, insurers, foreign funds), and flags stocks you hold, plan or watch.
  Use when the user says "any block deals today", "bulk deals", "who bought
  IGIL", "did any mutual fund buy", "big money moves", "what are FIIs
  buying", "track large deals", "did anyone dump my stock", or after the
  close on a trading day. It replaces the original pack's US-only Congress
  tracker.
argument-hint: "[--symbol SYMBOL] [--client NAME] [--min-cr N]"
---

# trader-deals

NSE publishes every large trade of the day after the close: bulk deals,
block deals and the short sales institutions disclosed. They are the closest
thing the Indian market has to seeing what big money did. This skill reads
that list, notices what is new, and lays it out in rupees.

It is fast. It is not early. Bulk and block deals are published after the
close, so by the time anyone reads them the trade is done and the price has
already moved on it. There is no inside information here: only a public
record, read quickly. Say that every time.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/deals.py"                         # new rows in today's snapshot
python3 "${CLAUDE_SKILL_DIR}/deals.py" --all                   # every row, seen or not
python3 "${CLAUDE_SKILL_DIR}/deals.py" --symbol IGIL --symbol RELIANCE
python3 "${CLAUDE_SKILL_DIR}/deals.py" --client "mutual fund"
python3 "${CLAUDE_SKILL_DIR}/deals.py" --min-cr 25 --kind block
python3 "${CLAUDE_SKILL_DIR}/deals.py" --mine                  # only what you hold, plan or watch
python3 "${CLAUDE_SKILL_DIR}/deals.py" --json
```

Exit code 0 when something new is shown, 1 when nothing is new, 2 when the
snapshot could not be read.

## What it reads and writes

| file / feed | what |
| --- | --- |
| `https://www.nseindia.in/api/snapshot-capital-market-largedeal` | NSE's large-deal snapshot for the latest trading day (NSE moved its site to nseindia.in; nseindia.com is tried too). The tool visits NSE's pages first for cookies, sends browser headers, and if Python is refused tries the computer's `curl`. If every way is refused: the user opens that link in their browser, saves the page, and Claude runs `deals.py --offline FILE`. NSE's official MCP server has no deals feed |
| `trader/portfolio.json`, `trader/plan.json`, `trader/watchlist.json` | your symbols, flagged with `*` |
| `trader/state/deals.json` | the rows already shown (30 days), so each shows once |

## What the three kinds are

SEBI's rules (block deals as revised by the circular of 8 Oct 2025, in force
from 7 Dec 2025):

| kind | what it means |
| --- | --- |
| **bulk** | one client traded more than 0.5% of the company's listed shares in a day, in the normal market. The broker reports it the same day. Often small companies; often a trader in and out |
| **block** | a single trade of Rs 25 crore or more in a block-deal window: 8:45 to 9:00 AM at yesterday's close, or 2:05 to 2:20 PM at the 1:45 to 2:00 PM VWAP, within 3% either way. Delivered, never squared off. Usually funds and promoters moving stakes |
| **short** | the short sales institutions disclosed, totalled per stock for the day. No names |

## The rules

- **Quote the exchange.** Every row comes from NSE's list, with its date. A
  newspaper's "FII buys X" is a lead; the list is the record.
- **Rupees, not adjectives.** Rs 100.08 crore, 24,00,000 shares at Rs 417.
  The tool works the value out as shares x price.
- **One side is not the story.** A buyer in a block deal has a seller; a bulk
  buyer who also sold the same day (the tool says "on both sides") made a
  trade, not an investment.
- **"[institution]" is a guess from the name** (MUTUAL FUND, INSURANCE, PTE,
  PLC, FUND, TRUST, a known bank). Say it as a guess. A family office or an
  HUF can be just as big.
- **No copying.** A deal says what someone already did, not what they will
  do next, and not why. It is a reason to look at a chart, never a setup.

## Steps

1. After the close (the snapshot covers the latest trading day), run
   `deals.py`. For one stock, `--symbol`; for the user's own list, `--mine`.
2. Tell the user, per stock that matters: the kind, who, which side, the
   shares, the price and the rupee value, and the per-stock total line. Lead
   with anything marked `*` (their stocks) and with block deals.
3. Say the caveat once: published after the close, the trade is done.
4. If the user wants to act on it, it goes the long way: `/trader-news` for
   the story, `/trader-scanner` and `/trader-entry` to see if there is a
   setup tomorrow, then `/trader-exit`, `/trader-budget`, `/trader-risk`, and
   `/trader-broker` only after their yes.

A scheduled task after 6 PM on trading days, or `/loop` once an evening, is
plenty: the list changes once a day.

## Example: Friday 27 Nov 2026

The repo's fixture: NSE's real snapshot for 27 Nov 2026, trimmed to a few
rows of each kind.

```
NSE large deals for 2026-11-27 (new since the last check).

Block deals (Rs 25 crore and up, in the block windows):
  IGIL         BUY      5,99,521 @ Rs 417.00    Rs 25.00 cr     MORGAN STANLEY ASIA SINGAPORE PTE  [institution]
  IGIL         BUY     24,00,000 @ Rs 417.00    Rs 100.08 cr    OLD BRIDGE MUTUAL FUND  [institution]
  ...
Bulk deals (over 0.5% of the company's shares in a day):
  AGIIL        BUY     11,50,000 @ Rs 307.77    Rs 35.39 cr     THAKKAR NILESHKUMAR FARSHURAM HUF
  AGIIL        SELL    10,94,339 @ Rs 306.00    Rs 33.49 cr     CRAFT EMERGING MARKET FUND PCC- ELITE CAPITAL FUND  [institution]
  ...
By stock (the rows above only):
  IGIL: bought 53,97,085 shares (Rs 225.06 cr)
  AGIIL: bought 11,50,000 shares (Rs 35.39 cr), sold 10,94,339 shares (Rs 33.49 cr); net 55,661
```

What to say: "Five buyers, including Old Bridge Mutual Fund (Rs 100 crore)
and Morgan Stanley's Singapore arm, took Rs 225 crore of International
Gemological Institute in block deals at Rs 417. (The fixture is trimmed to
the buyers; a live snapshot lists the seller's rows too.) In Agi Infra, one fund sold about the same number of shares that one
family bought. This was published after Friday's close; it says what they
did, not what anyone will do next."

## What it never does

- Never says or implies anyone has inside information, or that following
  big money beats the market. No return claims.
- Never presents a guessed "[institution]" as a fact, or a deal as a reason
  to buy.
- Never places, sizes or checks an order.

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
