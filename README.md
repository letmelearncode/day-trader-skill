# The Day Trader skill, NSE edition

11 Claude skills for day trading on India's NSE: scan thousands of charts, track breaking news, time every entry and exit, and replay every outcome before you risk a rupee.

This is a port of Jake Schincariol's
[https://github.com/Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)
(MIT) from the US market to the National Stock Exchange of India: India time,
the NSE session and holidays, NSE symbols and tick sizes, rupees, Zerodha's
charges, Zerodha Kite as the broker, and Indian data sources. The method, the
safety gates and the tests come from the original; the mistakes in the port
are this fork's.

Free, MIT, no signup, no API key for the data. The tools are plain Python
that read free public data: Yahoo Finance charts and fundamentals for
`<SYMBOL>.NS`, NSE's own equity list, corporate announcements and large-deal
snapshot, and Google News India.

One scans thousands of charts for setups. Another tracks breaking news on
every stock you watch. One watches a setup bar by bar and tells you the moment
to get in, and another sets your stop and your target before you do. And the
Time Machine, before you risk a rupee, replays the rest of the session 10,000
times from the stock's own recent bars, plus every past day the same setup
fired, and tells you the honest odds.

And no trade goes through until you say yes. Nothing in this pack can place
an order on its own. Paper trading is the default.

> **This is for intraday trading, not investing.** Every trade is bought and
> sold the same day (Zerodha's MIS product). SEBI's July 2024 study of the
> cash segment found that 7 in 10 individual intraday traders lost money in
> FY23. If you are building long-term wealth, this is the wrong tool.

## What changed from the US original

| | original (US) | this fork (NSE) |
| --- | --- | --- |
| clock | New York time, 9:30 to 4:00, NYSE holidays and early closes | India time (UTC+5:30, no daylight saving), 9:15 to 3:30, the 2026 NSE holiday list (circular FAOP71777); the tools trade 9:15 to 3:15 and plan to be flat by 3:10, before Zerodha's 3:25 auto square-off |
| symbols | US tickers from Nasdaq Trader's lists | NSE symbols (`RELIANCE`, `M&M`, `BAJAJ-AUTO`), the EQ series of NSE's `EQUITY_L.csv`; `.NS` is added for Yahoo |
| prices | cents | NSE's tick grid (0.01 under Rs 250, 0.05 to Rs 1,000, 0.10 to Rs 5,000, then 0.50, 1, 5); stops round down onto it, targets up |
| money | dollars | rupees, Indian digit grouping, crore and lakh |
| costs | none | Zerodha's intraday charges (brokerage, STT, exchange, SEBI, stamp, GST) inside the max loss |
| broker | Alpaca (bracket orders) | Zerodha Kite MCP: an MIS entry, then an SL-M stop-loss; the target is an alert (Kite has no OCO for MIS); paper mode records fills, since Zerodha has no paper account |
| news | Yahoo headlines, SEC 8-Ks | Google News India, NSE corporate announcements |
| earnings | SEC XBRL | Yahoo fundamentals for `.NS` (consolidated), Indian fiscal quarters, SEBI's 45 / 60 day results deadlines, links to the NSE filing |
| eleventh skill | `/trader-pelosi` (US Congress trades) | `/trader-deals` (NSE bulk, block and short deals) |

## Install

Paste this into Claude:

```
https://github.com/letmelearncode/day-trader-skill install skill
```

Or as a plugin, in Claude Code:

```
/plugin marketplace add letmelearncode/day-trader-skill
/plugin install day-trader-skill-nse@day-trader-skill-nse
```

Claude Code namespaces plugin skills, so installed as a plugin they show up as
`/day-trader-skill-nse:trader-scanner` and so on. Copy the folders instead if
you want plain `/trader-scanner`:

```bash
git clone https://github.com/letmelearncode/day-trader-skill.git
cp -r day-trader-skill/trader-* ~/.claude/skills/
```

Project-local instead of global: copy the same folders into your repo's
`.claude/skills/`. No Claude Code at all? Paste any single `SKILL.md` at the
top of a chat and it runs as a mode. You lose the Python tools, but the method
works.

The tools need Python 3.8 or newer. Nothing to pip install, and no keys for
the data.

## Zerodha Kite, in short

`/trader-broker` has the full steps. The short version:

- **Paper first, and paper is the default.** Zerodha has no paper account, so
  with `"paper": true` nothing is sent: you say yes to a ticket and Claude
  records a paper fill. The risk limits count paper trades like real ones.
- **Read only.** Zerodha's hosted Kite MCP server (`https://mcp.kite.trade/mcp`)
  needs no keys and shows holdings, positions, orders and quotes. Its README
  says it leaves out "potentially destructive trading operations", so it
  cannot place orders.
- **Placing orders** needs Zerodha's open-source server
  (github.com/zerodha/kite-mcp-server) run on your computer with your own
  Kite Connect app's key and secret, typed into Claude Desktop's config file,
  never into the chat. Set `place_order`, `modify_order` and `cancel_order` to
  "Needs approval"; block the GTT tools. Kite sessions end every day, so you
  log in each morning.
- `trader-broker/claude_desktop_config.example.json` has both blocks.

## NSE's official MCP server (optional)

NSE runs its own MCP servers, no key needed: live market data at
`https://mcp.nseindia.in/cmmkt/mcp` (quotes, top movers, symbol search) and
end-of-day data at `https://mcp.nseindia.in/bhavcopy/cm/mcp` (daily history,
corporate actions). They are a good companion to this pack: an official live
quote when Yahoo lags, and a way to confirm which company a symbol is. They
have no corporate announcements, bulk or block deals, or intraday bars, so
the pack's own tools still fetch those. In Claude Code:

```
claude mcp add --transport http nse-market https://mcp.nseindia.in/cmmkt/mcp
claude mcp add --transport http nse-bhavcopy https://mcp.nseindia.in/bhavcopy/cm/mcp
```

## The eleven

| command | job | what it does |
| --- | --- | --- |
| `/trader-scanner` | Chart Scanner | Scans thousands of NSE charts for setups: opening-range breakouts, flags, oversold bounces. |
| `/trader-news` | News Monitor | Tracks breaking news and NSE announcements on every stock you watch and flags what moves it. |
| `/trader-entry` | Entry Timer | Watches a setup bar by bar and tells you the moment to get in. |
| `/trader-exit` | Exit Planner | Sets your stop and your target on NSE's tick grid before you enter, so you know when to get out. |
| `/trader-timemachine` | Time Machine | Replays every possible outcome of a trade before you risk a rupee: 10,000 simulated sessions plus every past time the setup fired. |
| `/trader-risk` | Risk Manager | Checks every trade against your limits, charges included, and stops anything over them. |
| `/trader-budget` | Budget Manager | Sizes every position to your budget and your max loss per trade, with Zerodha's charges. |
| `/trader-broker` | Order Executor | Sends approved orders to Zerodha Kite, paper trading by default, never without your yes. |
| `/trader-alerts` | Price Alerts | Rings when a price, a stop, the flat-by time or the 9:15 opening bell hits. |
| `/trader-analyst` | Earnings Analyst | Reads quarterly results and sums up what changed, in Indian fiscal quarters. |
| `/trader-deals` | Big Money Tracker | Reads NSE's bulk, block and short deals after the close and flags your stocks. |

## How to use it

Everything lands in a `trader/` folder in your project, and each skill reads
what the last one wrote:

```
scanner -> news -> entry -> exit -> timemachine -> budget -> risk -> broker   (one trade)
alerts: stop, target, flat by 3:10 PM                                          (while it is open)
news / analyst / deals                                                         (on a schedule)
```

A typical morning:

1. **`/trader-scanner`** once a week, `scan.py universe --index fno` (or
   `nifty100`), so every scan only looks at liquid stocks. Then before 9:15
   (`scan.py daily`) for setups on daily closes, and after 9:35
   (`scan.py orb`) for opening-range breakouts.
2. **`/trader-news RELIANCE`**: Google News India and NSE announcements for
   the chart you picked, and how far it is from yesterday's close.
3. **`/trader-entry RELIANCE`** watches it bar by bar and says the moment a
   5-minute bar closes above the range.
4. **`/trader-exit`** sets the stop (the range midpoint, rounded down onto the
   tick) and the target (rounded up onto the tick), flat by 3:10 PM.
5. **`/trader-timemachine`** replays it 10,000 times on the stock's own last
   60 days and gives one honest verdict.
6. **`/trader-budget`** sizes it to your max loss with charges.
7. **`/trader-risk`** checks it: PASS or BLOCK, with the reason.
8. **`/trader-broker`** shows the ticket in plain words. You type yes for that
   exact order. In paper mode Claude records it; live, Claude's own
   "Allow once / Deny" card asks you once more.
9. **`/trader-alerts`** rings on the stop, the target (on Kite the target is
   this alert) and at 3:10 PM to flatten whatever is still open.

**The worked example in the docs.** The original repo's example is a real
Tesla trade on Monday 19 October 2026. This fork keeps those real bars as a
test fixture, moved onto the NSE clock (9:30 ET becomes 9:15 IST) and
labelled in rupees, so every engine is checked against numbers worked out by
hand. They are not Indian market data, and TSLA is not an NSE stock. On that
fixture: the 9:55 bar closes at Rs 364.18 above the 354.47 to 362.18 range;
the stop rounds down to 358.30 on the Rs 0.05 tick; the 1R target rounds up
to 370.10; the Time Machine says "close to a coin flip"; a Rs 50 max loss buys
7 shares (Rs 41.16 at the stop, Rs 43.84 with charges; without charges it
would have been 8). The news, analyst and deals examples use real NSE data
for RELIANCE and a real large-deal snapshot.

## The tools

All standard-library Python. The data tools read public endpoints and are
polite about it.

```bash
python3 trader-scanner/scan.py universe --index fno                    # liquid: stocks with F&O contracts
python3 trader-scanner/scan.py universe                                # or every EQ-series stock
python3 trader-scanner/scan.py daily                                   # pre-market setups
python3 trader-scanner/scan.py orb --at 10:00                          # opening-range breakouts so far
python3 trader-news/news.py --tickers RELIANCE --hours 12              # headlines, NSE announcements, the move
python3 trader-entry/entry.py check RELIANCE --setup orb               # waiting / triggered / expired
python3 trader-entry/entry.py watch RELIANCE --until 14:45             # bar by bar until it triggers
python3 trader-exit/exit.py plan --stop or-mid --target 1R --write     # -> trader/plan.json
python3 trader-timemachine/timemachine.py run --write --until 15:10    # 10,000 replays + the history
python3 trader-budget/size.py --write                                  # -> trader/orders.json
python3 trader-risk/check.py                                           # PASS / BLOCK per order
python3 trader-broker/ticket.py show                                   # the tickets, READY or not
python3 trader-alerts/alerts.py add --from-plan                        # stop, target, flat by
python3 trader-alerts/alerts.py check                                  # rings what hit, once
python3 trader-analyst/facts.py RELIANCE                               # quarters, growth, EPS
python3 trader-deals/deals.py --mine                                   # bulk and block deals in your stocks
```

```bash
python3 -m unittest discover -s tests -v
```

The tests run offline. The engine tests use the original repo's real US bars
retimed onto the NSE clock (`tests/retime_fixtures.py` rebuilds them); the
NSE parsers use real NSE-side data captured on 30 Nov 2026 (RELIANCE's
5-minute chart and quarterly figures, its NSE announcements, the 27 Nov
large-deal snapshot) plus hand-written samples in the exact shape of NSE's
equity list and Google News. `tests/fixtures/nse/README.md` lists which is
which.

## Fine print

**Not financial advice.** This is software that reads public data and does
arithmetic. It does not know your situation and it cannot see the future.
Most people who day trade lose money. You can lose money. Decide for
yourself, and talk to a SEBI-registered investment adviser if you need
advice.

**No trade goes through until you say yes.** Only `/trader-broker` can lead to
an order, and only after `/trader-risk` passes that exact order and you type
yes for it in the chat. Set your Kite order tools to "Needs approval" in
Claude (Customize, Connectors, tool permissions), never "Always allow", so
Claude's own "Allow once / Deny" card is a second check. No F&O, margin (MTF),
short selling or leverage unless you turn them on.

**Paper first.** `"paper": true` is the default in `config.example.json`, and
in paper mode nothing is sent to Kite. Keys live in Claude Desktop's config
file, never in the chat. The example limits (a Rs 5,000 budget, a Rs 50 max
loss) are sized for the test fixtures, not a suggestion.

**Intraday on NSE.** Zerodha squares off open MIS positions at 3:25 PM (3:20
before 26 Dec 2025; it can change this) and charges Rs 50 + GST per order it
squares off. The plans here aim to be flat by 3:10. Stocks have daily price
bands: at an upper or lower circuit there may be no one on the other side,
and a stop cannot fill until the stock trades again.

**The Time Machine is a simulation, not a prediction.** It is built from the
stock's own last 60 days of 5-minute bars. The future can do things those 60
days never did: results, a block deal, a circuit, a headline. Treat its odds
as a reality check, never as a promise. Charges are not in the replays.

**A stop is a plan, not a guarantee.** In a fast market, across a gap or at
a circuit, a stop order can fill well past its price. The max loss shown is
the loss at the stop price plus estimated charges.

**The data is free and unofficial.** Yahoo Finance's endpoints are not an
official API: they can lag, change or rate-limit you, and Yahoo's NSE bars
have quirks (a 9:15 bar with zero volume, stubs after 3:15). NSE's website
sits behind bot protection and moved its site to nseindia.in in 2026: the
tools try nseindia.in and nseindia.com, by Python and then by your
computer's `curl`. If NSE still refuses, they say so, and you can save the
page from your browser and pass it with `--offline`. Check anything that matters
against Kite before you act on it.

**The holiday list is for 2026.** NSE publishes next year's list in
December. Until it is added to the tools, they warn on 2027 dates.

**Taxes.** In India, gains from intraday equity trading are taxed as
speculative business income, and speculative losses can only be set off
against speculative income. Every trade also pays STT. Nothing here is tax
advice; ask a chartered accountant.

## Files

```
trader-scanner/     SKILL.md, scan.py
trader-news/        SKILL.md, news.py
trader-entry/       SKILL.md, entry.py
trader-exit/        SKILL.md, exit.py
trader-timemachine/ SKILL.md, timemachine.py
trader-risk/        SKILL.md, check.py
trader-budget/      SKILL.md, size.py, config.example.json, targets.example.json
trader-broker/      SKILL.md, ticket.py, claude_desktop_config.example.json
trader-alerts/      SKILL.md, alerts.py, alerts.example.json
trader-analyst/     SKILL.md, facts.py, metrics.example.json
trader-deals/       SKILL.md, deals.py
tests/              unittest suite + offline fixtures
```

MIT. The original by [Jake Schincariol](https://opusjake.ai); the NSE port by
[letmelearncode](https://github.com/letmelearncode).
