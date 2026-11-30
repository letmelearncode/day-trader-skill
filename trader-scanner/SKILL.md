---
name: trader-scanner
description: >-
  Chart Scanner for NSE. Scans thousands of charts for setups:
  opening-range breakouts, flags, oversold bounces. Builds the list of NSE
  equities you can trade intraday (the EQ series of NSE's own equity list),
  runs a pre-market scan of daily closes (20-day closing-high breakout, bull
  flag, reclaimed the 20-day average, oversold, oversold bounce) and an
  intraday opening-range breakout scan on 5-minute bars after the 9:15 AM IST
  open, then writes trader/watchlist.json for trader-news and trader-entry.
  Free Yahoo data for <SYMBOL>.NS, bar by bar, prices in rupees. Use when the
  user says "scan the market", "scan NSE", "find me setups", "what is
  breaking out", "opening range breakouts", "scan for bull flags", "oversold
  stocks", "pre-market scan", "build my watchlist", "what should I look at
  today", or at the start of a trading day before /trader-news.
argument-hint: "[universe | daily | orb] [--at HH:MM]"
---

# trader-scanner

The Chart Scanner is the first step of a day trade. It reads thousands of
free charts and lists the ones that match a rule. That is all it does. A scan
is a list of charts that match a rule, not a list of stocks to buy, and a
setup on a chart is not a prediction. Most people who day trade lose money;
the scanner does not change that. It only saves you from flipping through
2,000 charts by hand.

`${CLAUDE_SKILL_DIR}` below is this skill's folder (where this SKILL.md lives).

```bash
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe --index fno           # liquid stocks only -> trader/universe.txt
python3 "${CLAUDE_SKILL_DIR}/scan.py" universe                       # every EQ stock (about 2,000)
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily                          # before the open -> trader/watchlist.json
python3 "${CLAUDE_SKILL_DIR}/scan.py" daily --symbols RELIANCE,INFY,M\&M  # or --watchlist FILE, --limit 200
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb                            # after 9:35 AM IST -> trader/watchlist.json
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb --at 10:00                 # cut the clock at 10:00 AM IST
python3 "${CLAUDE_SKILL_DIR}/scan.py" orb --watchlist trader/watchlist.json --json
```

Flags: `--min-price 50` (rupees) and `--min-volume` (daily 500,000 shares,
orb 0), `--or-minutes 15`, `--max-confirm 200` (orb stage 2), `--now
"2026-10-19 10:00"` (India time) to pin the clock, `--offline PATH` to read
saved files, `--no-write`, `--show N`, `--json`. Exit code 0 when the scan
found something, 1 when it found nothing or could not run (the reason is one
plain line).

## What it reads and writes

| file | what |
| --- | --- |
| `trader/universe.txt` | written by `universe`: one `SYMBOL\|Name` a line, read by `daily`, `orb`, trader-news and trader-analyst (for company names) |
| `trader/watchlist.json` | written by `daily` and `orb`: `mode`, `as_of`, `universe`, `scanned`, `failed`, `hits[]`. trader-news and trader-entry read `hits[].symbol` |
| `trader/config.json` | read by `orb`: `no_entries_after` (default 14:45) |

## The universe

`universe` downloads NSE's "Securities available for Equity segment" list,
`https://nsearchives.nseindia.in/content/equities/EQUITY_L.csv` (the `.com`
archive host is tried too, then the computer's `curl`), and keeps
a row when:

1. Its series is **EQ**: rolling settlement, the stocks you can buy and sell
   the same day. BE and BZ (trade-for-trade: delivery only, no intraday) and
   every other series are dropped. The counts it prints say how many of each.
2. The symbol is plain: capitals, digits, `&` and `-`, up to 20 characters
   (`M&M`, `BAJAJ-AUTO` and `20MICRONS` are fine).

### A liquid universe (recommended for day trading)

For intraday trading the question is less "which company" than "which stock
can I get in and out of at the price I planned": heavy volume, a tight
spread, no surveillance flags. `--index` cuts the universe down to a liquid
list before any scan runs:

| `--index` | keeps | source |
| --- | --- | --- |
| `nifty50` | the Nifty 50 | `nsearchives.nseindia.in/content/indices/ind_nifty50list.csv` |
| `nifty100` | the Nifty 100 (Nifty 50 + Nifty Next 50) | `.../indices/ind_nifty100list.csv` |
| `nifty200` | the Nifty 200 | `.../indices/ind_nifty200list.csv` |
| `nifty500` | the Nifty 500 | `.../indices/ind_nifty500list.csv` |
| `fno` | stocks with F&O contracts: NSE picks them on market cap and traded value | `.../content/fo/fo_mktlots.csv` |

Every list is still checked against `EQUITY_L.csv`: a stock on the list that
is not in the EQ series (or an index row like NIFTY in the F&O file) is
dropped and named. `--index-file FILE` takes your own list (an index CSV,
the F&O file, or one symbol a line). `--exclude FILE` leaves symbols out:
NSE's ASM and GSM surveillance lists (search nseindia.com for "ASM" and
"GSM") are the usual ones, saved from the browser, because a stock
under surveillance can face higher margins and price bands. A smaller
universe also scans faster: the Nifty 100 is 5 spark requests, not 100.

The index lists change twice a year and the F&O list a few times a year, so
re-run `universe` every week or so; NSE also moves stocks between series (a
stock under surveillance can go to BE). NSE sometimes refuses a script: then open
the CSV link in a browser, save it, and run `scan.py universe --offline
EQUITY_L.csv`.

## The daily scan (before the open)

Yahoo's spark endpoint returns closes for 20 symbols a request, so a couple
of thousand symbols take about a hundred requests with a polite pause (0.3
s). Liquidity comes from the spark meta: last price at least `--min-price`
(Rs 50) and last session's volume at least `--min-volume` (500,000 shares).
Run it before the 9:15 open or after the close: during the session the volume
is the day's so far, and today's daily bar is left out until 3:45 PM IST
(NSE sets the closing price from the last half hour, and it lands after
3:30).

The setups are computed from daily closes only (spark has no highs or lows):

| setup | the rule on closes |
| --- | --- |
| `breakout_20d` | the last close is above every close of the 20 sessions before it |
| `bull_flag` | up more than 10 % over the 10 sessions before the last 5, then the last 5 closes inside a 5 % range |
| `reclaim_ma20` | the close before was under its 20-day average, the last close is above it |
| `oversold` | RSI 14 (Wilder) under 30 |
| `oversold_bounce` | RSI 14 was under 30 yesterday and today closed up |

A closing-high breakout fires more often than an intraday-high one. Hits are
listed most traded first (price times volume).

## The opening-range breakout scan (during the session)

The opening range is the first `--or-minutes` (15) of the session: the 9:15,
9:20 and 9:25 five-minute bars. A hit is the first completed 5-minute bar to
CLOSE above the range high, at that bar's close time.

1. Stage 1, every symbol: spark closes of today's 5-minute bars, 20 a
   request. A chart goes on only if a completed bar after the range closed at
   or above the highest close of the range. That is a necessary condition
   (the range high is at least every range close), so no breakout is lost.
2. Stage 2, each candidate: the v8 chart with real highs and lows, one
   request each. Range high = the highest high of the range bars, range low =
   the lowest low. On a strong morning most charts are candidates, so stage 2
   checks at most `--max-confirm` (200) of them, the most traded first (price
   times volume so far), and prints PARTIAL with the count it skipped.
   `--max-confirm 0` checks them all.

For a fast answer, scan the daily watchlist or a list of names you trade
(`--watchlist`, `--symbols`) instead of the whole list.

A chart is usable only when every 5-minute bar from 9:15 to the cutoff is
there; a missing bar means a halt, a circuit freeze or a thin stock. Null
closes are dropped, a bar off the 5-minute grid (the live print, like
10:49:45) is dropped, and a bar counts only once it is complete (start + 5
minutes). Bars from 3:15 PM on are dropped: Yahoo's NSE bars for the last
quarter hour are stubs, gaps and the closing print. Before 9:35 AM, on a
weekend or NSE holiday, after the close, or after `no_entries_after` (an
expired setup) it prints one plain line and writes nothing.

## Data and limits

- Yahoo's chart and spark endpoints are free, unofficial and can lag. Bars are
  5-minute bars, bar by bar, never tick by tick. query2 first, query1 on a 429
  or 5xx, one retry after a 5-second wait on a 429.
- Yahoo often shows an NSE stock's 9:15 bar with zero volume (the pre-open
  auction is counted elsewhere). The price is right; the volume is not.
- Partial results are said as partial: "Fetched 1,980 of 2,040 charts (60
  failed or had no data)". Never round a partial scan up to "the whole market".
- The NSE holiday list for 2026 (circular FAOP71777). NSE posts next year's
  list in December; until it is added, the tools warn on 2027 dates.

## Steps

1. Once a week or so: `scan.py universe --index fno` (or `nifty100`). Ask
   the user which list they want the first time; say how many stocks it kept.
2. Before the open: `scan.py daily`. Tell the user the counts (fetched,
   liquid, scanned, hits) and the top few by setup.
3. After 9:35 AM IST (10:00 is a common time): `scan.py orb`. Tell the user
   how many usable charts broke their range and when, and that a later hit is
   closer to the price now.
4. The user picks one chart. Hand it on: `/trader-news SYMBOL` (what is
   moving it), then `/trader-entry SYMBOL` (the entry bar by bar). Never pick
   for them.

## Example: the reel, on the NSE clock

The repo's test fixture is the original reel's 234-chart wall from Monday Oct
19 2026, moved onto the NSE clock (9:30 ET becomes 9:15 IST) and labelled in
rupees. The tickers are US ones; the fixture checks the logic with numbers
checked by hand, it is not Indian market data. Scan at 10:00 AM:

```
python3 scan.py orb --offline wall5m-2026-10-19.json.gz --now "2026-10-19 10:00" --min-price 0
Fetched 233 of 234 charts (1 failed or had no data); 231 usable; 95 candidates, 95 confirmed with real highs and lows.
42 of 231 charts closed above their opening-range high by 10:00 AM:
   9:35 AM  AMC       Rs 2.97  range 2.90 to 2.96  +0.50% over
  ...
  10:00 AM  TSLA    Rs 364.18  range 354.47 to 362.18  +0.55% over
```

With the default Rs 50 floor, 59 charts drop out and it is 39 of 172. TSLA's
range is the 9:15 to 9:25 bars, high 362.18, low 354.47; the 9:55 bar closed
at 364.18, 0.55 % over the high, at 10:00 AM. The user picks it and Claude
hands it to `/trader-news`, then `/trader-entry`.

The pre-market scan on the same fixture (closes through Fri Oct 16) tags BLK,
CI, XOM, HD and KO a 20-day breakout, CCL and RCL a bull flag, F, JPM and GE a
reclaim of the 20-day average, BAC, MS, RIVN and PLUG oversold, and PNC an
oversold bounce.

## Rules

- Say what was scanned: how many symbols, how many charts came back, how many
  were usable, and the time of the data.
- Say "matched a rule", never "a buy", "a winner" or "a good trade".
- Never print a P&L, a return or a gain figure.
- A hit is stale once the price has moved on. Re-run before acting on it.
- A stock at its upper or lower circuit can show a "breakout" with no one on
  the other side. Say so when the bars are flat at the band.

## What it never does

It never places, sizes or checks an order, never says which stock to buy,
never calls data live or instant, and never promises that a setup works.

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
