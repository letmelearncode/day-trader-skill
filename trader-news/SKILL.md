---
name: trader-news
description: >-
  News Monitor for NSE stocks. Tracks breaking news on every stock you watch
  and flags what moves it: Google News India headlines per company, each
  company's corporate announcements on NSE (results, board meetings, credit
  ratings, director changes, buybacks, acquisitions) and how far each stock
  is from yesterday's close. Shows only what is new since the last check,
  newest first, in India time, tags each item (earnings, analyst, deal,
  capital, halt or circuit, regulatory, macro...) and never repeats one. Use
  when the user says "any news on RELIANCE", "why is this moving", "what's
  the news on my watchlist", "morning briefing", "pre-market news", "monitor
  the news", "did anything break", "check NSE announcements", "corporate
  announcements", or after /trader-scanner finds setups.
argument-hint: "[symbols]"
---

# trader-news

A chart can look perfect and still be about to gap on a results date, a
circuit or a regulator's order. Before a setup becomes a trade, this skill
reads the two feeds that carry those first, for every stock on the
watchlist, and tells you only what is new. It also prints how far each stock
has moved today, so a headline and a move sit side by side.

Tool in this folder (standard library Python, no keys):

```bash
python3 "${CLAUDE_SKILL_DIR}/news.py"                              # watchlist + plan + portfolio
python3 "${CLAUDE_SKILL_DIR}/news.py" --tickers RELIANCE TCS --hours 12
python3 "${CLAUDE_SKILL_DIR}/news.py" --no-nse --json              # headlines only
```

## What it reads and writes

| file / feed | what |
| --- | --- |
| `--tickers`, else `trader/watchlist.json` | the scanner's hits (trader-scanner) |
| `trader/plan.json` | the trade you are planning (trader-exit) |
| `trader/portfolio.json` | what you hold (trader-broker records fills there) |
| `trader/universe.txt` | company names for the headline search (`scan.py universe` writes it) |
| Google News RSS, India edition | `https://news.google.com/rss/search?q="Reliance Industries"+when:2d&hl=en-IN&gl=IN&ceid=IN:en`, searched by company name (by `"SYMBOL" NSE` when no name is known) |
| NSE corporate announcements | `https://www.nseindia.in/api/corporate-announcements?index=equities&symbol=RELIANCE` (NSE moved its site to nseindia.in; nseindia.com is tried too). NSE sits behind bot protection, so the tool visits NSE's pages first for cookies, sends browser headers, and if Python is refused tries the computer's `curl`. The company name in the announcements also names the headline search. If every way is refused it says so, lists each attempt, and the headlines still run |
| Yahoo Finance chart endpoint | `<SYMBOL>.NS`: the last price against yesterday's close (unofficial, can lag) |
| `trader/state/news.json` | what has been shown (kept 30 days) |

## The rules

- **Never guess the company behind a symbol.** Symbols are short and
  ambiguous (JPL is Jio Platforms Limited). The tool takes the name from
  NSE's announcements, from `trader/universe.txt`, or from the watchlist. If
  none of those has it, say the name is unknown, or look it up with the NSE
  MCP's `search_symbols` (see below), before judging whether a headline is
  about the stock.
- **Headlines are leads, not facts.** Before telling the user something
  happened, open the story or the filing and read it. Quote the source and
  link it. Never summarise a paywalled story you could not read: say so.
- **Filings beat headlines.** If an NSE announcement and a headline disagree,
  the announcement (and its PDF) is what the company told the exchange.
- **Say what it touches.** Every item lists the symbols it touches (by the
  symbol in capitals, `NSE: SYMBOL`, or the company's name) and its tags:
  earnings, analyst, legal, deal, capital, people, risk, halt, regulatory,
  macro. Announcements marked `!` carry a subject that can move a stock the
  same day: financial results, outcome of a board meeting, a credit rating,
  an acquisition or scheme of arrangement, a director or auditor change, a
  buyback, bonus, split or dividend, fund raising, a pledge, insolvency or a
  regulator's order.
- **MOVING** marks a stock 3 % or more from yesterday's close (`--move-pct`).
  A move with no headline is worth saying out loud too. NSE stocks have
  daily price bands (circuits): a stock frozen at its band may have no
  sellers or buyers, and a stop cannot fill until it trades.
- **No predictions.** Report what was published and how far the price is from
  yesterday's close. Never say what the stock will do next.

## Steps

1. Run the check: `python3 "${CLAUDE_SKILL_DIR}/news.py"`. Exit code 1 means
   nothing new. `--all` shows items already seen, `--json` gives everything
   machine readable, `--dry-run` leaves the state alone.
2. Read the items that matter: every `!` announcement, anything tagged
   earnings, halt, legal, regulatory or risk, and every MOVING symbol first.
3. Write a short brief, per symbol: what happened, the source and link, the
   move, and one line on why it matters to the setup (for example "results
   are on Thursday after the close: an overnight gap can jump past any stop").
4. If a story changes the picture, say so before `/trader-entry` and
   `/trader-exit`: a results date inside the trade, a circuit, a block deal
   (`/trader-deals`), a fund raise. Never act on a headline alone.

During the session: `/loop 15m /trader-news`, or a scheduled task each
morning before the 9:15 open.

## When NSE refuses

The note lists every attempt (`www.nseindia.in`, `www.nseindia.com`, each by
Python and by curl). Then: open the announcements page
(`https://www.nseindia.in/companies-listing/corporate-filings-announcements`)
in a browser and read it there, or save the JSON from the API link in the
browser as `announcements-SYMBOL.json` in a folder and run
`news.py --offline FOLDER`. Say plainly that the filings were not checked:
it is a blind spot, not "no news".

NSE's official MCP server (`https://mcp.nseindia.in/cmmkt/mcp`, live market
data, and `https://mcp.nseindia.in/bhavcopy/cm/mcp`, end-of-day data; no
key) has live quotes, top movers and symbol search, but no corporate
announcements, so it does not replace this feed. If it is connected, use
`cm_get_stock_quote` for an official price and `search_symbols` to confirm
which company a symbol is.

## Example: RELIANCE, Monday 30 Nov 2026

The repo's fixtures: NSE's real announcements for RELIANCE and a Google News
India feed (its first item is real, two are made up to test the time
window). A check at 10:30 AM IST with `--hours 1000` (an excerpt):

```
  2026-11-30 06:30 IST  RELIANCE    TradingView     Weekly Recap: Coal-to-gas investment pledge and positive RELIANCE outlook
  2026-11-19 18:35 IST  RELIANCE    NSE filing      Reliance Industries told NSE: Updates
! 2026-11-04 20:47 IST  RELIANCE    NSE filing      Reliance Industries told NSE: Credit Rating
      tags: analyst  https://nsearchives.nseindia.in/corporate/...
! 2026-10-30 19:40 IST  RELIANCE    NSE filing      Reliance Industries told NSE: Outcome of Board Meeting
      tags: earnings  https://nsearchives.nseindia.in/corporate/...
```

The price line from the Yahoo chart of Fri 27 Nov reads `RELIANCE   Rs
1,382.60 -0.97% vs yesterday's close Rs 1,396.20 at 15:30 IST`. The brief:
"No new announcement since the 19 Nov update (an investor meeting, no price
sensitive information shared). Last results were on 30 Oct. Nothing in the
headlines changes today's setup." When a symbol has no news, say so rather
than padding the brief.

## What it never does

- Never invents or embellishes a story, a quote or a number.
- Never trades on news, and never tells the user to buy or sell because of a
  headline.
- Never hammers a server: one request per feed per symbol, a pause between
  calls, and one visit to NSE's home page per run.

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
