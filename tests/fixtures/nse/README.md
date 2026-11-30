# NSE fixtures

Real NSE-side data, captured on 30 Nov 2026 through a browser, used to test the
Indian parsers:

- `RELIANCE-2026-11-27-5m.json` Yahoo v8 5-minute chart of RELIANCE.NS for Fri 27
  Nov 2026 (prices rounded to the paisa). Note Yahoo's NSE quirks, kept as they
  came: the 9:15 bar carries 0 volume, the 3:15 bar is a stub, the 3:20 bar is
  empty and the 3:25 bar is the closing-session print.
- `fundamentals-RELIANCE.json` Yahoo fundamentals-timeseries, five quarters
  (note the Sep 2025 quarter is missing, as Yahoo served it).
- `largedeal-2026-11-27.json` NSE's large-deal snapshot, trimmed to a few rows
  of each kind.
- `announcements-RELIANCE.json` NSE corporate announcements, trimmed (texts and
  file names of rows 2-5 are shortened stand-ins).

Format samples written by hand in the exact shape of the real feeds:

- `EQUITY_L-sample.csv` NSE's "Securities available for Equity segment" list
  (real symbols and ISINs; two made-up rows test the series filter).
- `google-news-RELIANCE.xml` Google News RSS (India edition); item 1 is real,
  items 2-3 are made up to test the time window.

The US fixtures in the other folders are the original repo's real October 2026
bars moved onto the NSE clock by `tests/retime_fixtures.py`: 9:30 ET becomes
9:15 IST, bars from 3:30 PM IST on are dropped, and Tue 20 Oct 2026 (Dussehra,
NSE closed) becomes Wed 21 Oct. Other days are kept as they were. Prices are unchanged
and labelled INR. They exercise the engines' logic with hand-checked numbers;
they are not Indian market data.
