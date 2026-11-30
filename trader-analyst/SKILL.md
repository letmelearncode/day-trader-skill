---
name: trader-analyst
description: >-
  The Earnings Analyst for NSE companies. Reads a company's reported
  quarterly numbers (Yahoo Finance's consolidated fundamentals for
  <SYMBOL>.NS) and sums up what changed: revenue, gross, operating and net
  margins, net profit and diluted EPS, quarter by quarter in Indian fiscal
  quarters (Q1 FY27 ends 30 June 2026), each against the same quarter a year
  earlier, with the trailing twelve months, in rupees crore. Says when a
  year-earlier quarter is missing and when newer results should already be
  out (SEBI's 45 and 60 day deadlines), and points to the official results
  filing on NSE. Reads an earnings call transcript when you paste one. Use
  when the user says "how were Reliance's results", "analyze the
  results", "what changed this quarter", "is revenue growing", "compare
  margins", "Q2 results", "sum up the con call", "are results due this
  week", or before trading a stock around its results.
argument-hint: "[symbols]"
---

# trader-analyst

Results move stocks more than anything else on the calendar, and the press
release is written to put the best number first. This skill lines up the
numbers the company reported, quarter by quarter, and says plainly what
changed. For a day trader it answers two questions before a trade: what did
the last results say, and are the next ones inside this trade?

Tool in this folder (standard library Python, no keys):

```bash
python3 "${CLAUDE_SKILL_DIR}/facts.py" --help
```

## What it reads and writes

- Reads Yahoo Finance's fundamentals-timeseries endpoint for `<SYMBOL>.NS`
  (quarterly total revenue, cost of revenue, gross profit, operating income,
  net income, diluted EPS; free, unofficial, consolidated figures). Yahoo can
  lag a few days after results and sometimes skips a quarter.
- Prints the link to the official filings:
  `https://www.nseindia.com/companies-listing/corporate-filings-financial-results?symbol=SYMBOL`.
  The results PDF there (standalone and consolidated, with the notes) is the
  source of truth.
- Writes `trader/metrics.json` with `--metrics`: one row per company (TTM
  revenue, net profit and diluted EPS, the latest margins and growth, the
  fiscal quarter), for your notes or a spreadsheet. `metrics.example.json` in
  this folder is a real run for RELIANCE on 2026-11-30.
- Company names come from `trader/universe.txt` (`scan.py universe`).
- Earnings calls: the tool does not fetch transcripts. If the user pastes one
  (companies post them on NSE as announcements, see `/trader-news`), read it
  and sum up what management said changed: guidance, margins, demand,
  anything they declined to answer.
- The next results date is announced to NSE as a "Board Meeting Intimation"
  (usually a week or more ahead): `/trader-news` shows it. Say where the date
  came from.

## The rules

- **Filed numbers win.** The table is Yahoo's copy. When it matters (a
  results day, a big change, an exceptional item), open the NSE results
  filing and use its numbers, and say which numbers came from where.
- **Compare like with like.** Growth is against the same quarter a year
  earlier. Quarter-on-quarter changes are shown but many businesses are
  seasonal. Consolidated and standalone numbers differ: Yahoo carries
  consolidated.
- **Say what is missing.** When Yahoo has no year-earlier quarter, growth is
  blank and the tool names the missing quarter. Never fill it from memory.
- **Say when the data lags.** SEBI's listing rules give companies 45 days
  after a quarter to publish results (60 for the audited fourth quarter).
  When that deadline has passed and Yahoo still stops at the quarter before,
  the tool prints a NOTE with the NSE link: read the filing itself before
  summarising.
- **Flag one-offs.** When net profit is above operating profit, gains outside
  the business (a stake sale, other income, tax items) are inside it. The tool
  says so. Banks and NBFCs earn interest, not sales: their margins here can be
  blank or not comparable.
- **Rupees crore.** One crore is 10 million. The tool prints Indian digit
  grouping (3,30,601 crore) so the numbers match the filings.

## Steps

1. Run it for the companies in question (or the symbols on
   `trader/watchlist.json`):

   ```bash
   python3 "${CLAUDE_SKILL_DIR}/facts.py" RELIANCE
   python3 "${CLAUDE_SKILL_DIR}/facts.py" RELIANCE TCS INFY --metrics trader/metrics.json
   ```

   `--quarters 8` shows two years, `--json` everything machine readable.
2. Open the latest results filing on NSE when the numbers need context
   (exceptional items, segment detail, a missing quarter), and read it.
3. Write the summary: one line on the quarter (revenue, EPS, growth), one on
   margins, one on anything unusual (a one-off, a missing quarter, data that
   lags), and the links. Plain words, real numbers, no adjectives the numbers
   do not support.
4. If the next results fall inside the planned trade (an overnight hold, or
   results announced during market hours), say it before `/trader-exit` sets
   the stop: a stop does not protect against a gap, the stock can open past
   it.

## Example: RELIANCE

`facts.py RELIANCE` on 2026-11-30, from Yahoo's real figures (the repo's
fixture):

```
quarter end fiscal      revenue  rev yoy   gross    oper     net net profit  EPS dil EPS yoy
2026-09-30  Q2 FY27    3,30,601        -   27.1%   12.5%    7.7%     25,548    18.88       -
2026-06-30  Q1 FY27    3,09,468   +27.0%   26.8%   10.5%    6.8%     20,946    15.48  -22.4%
2026-03-31  Q4 FY26    2,94,059        -   26.6%   10.0%    5.8%     16,971    12.54       -
2025-12-31  Q3 FY26    2,64,905        -   29.7%   11.9%    7.0%     18,645    13.78       -
2025-06-30  Q1 FY26    2,43,632        -   31.7%   11.9%   11.1%     26,994    19.95       -

Last 4 quarters: revenue Rs 11,99,033 cr, net profit Rs 82,110 cr, diluted EPS Rs 60.68.
```

Yahoo served no quarter for Sep 2025, so the latest quarter has no
year-earlier growth, and the tool says to take the comparison from the NSE
filing. Operating margin rose 2.0 points on the quarter before. Q1 FY27's net
profit is down 22.4% on a year earlier while revenue is up 27.0%: the
year-earlier quarter was the higher one, which is the kind of thing to check
in the filing (an exceptional gain in that quarter) before reading it as a
decline in the business. The results for the quarter ending 31 Dec 2026 are
due by 14 Feb 2027; from the next day, if Yahoo still stops at September, the
tool prints a NOTE.

## What it never does

- Never says a stock is cheap, expensive, a buy or a sell. It reports what
  the company reported.
- Never invents a number the data does not have, or estimates a missing
  quarter.
- Never presents Yahoo's copy as the official filing.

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
