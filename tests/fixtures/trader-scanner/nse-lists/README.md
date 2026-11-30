# NSE list samples for `scan.py universe --index`

Hand-written in the shape of NSE's real files (the symbols and ISINs are
real, the selection is cut down), so the universe filter can be tested
offline under NSE's own file names:

- `EQUITY_L.csv`: a copy of `../../nse/EQUITY_L-sample.csv`.
- `ind_nifty100list.csv`: NSE Indices' constituent list format
  (`Company Name,Industry,Symbol,Series,ISIN Code`), from
  `https://nsearchives.nseindia.com/content/indices/ind_nifty100list.csv`.
  ITC is on it but not in the cut-down equity list, to test the "on the list
  but not EQ" line.
- `fo_mktlots.csv`: NSE's F&O lot-size file format (`UNDERLYING,SYMBOL`, then
  one column of lot sizes a month, padded with spaces), from
  `https://nsearchives.nseindia.com/content/fo/fo_mktlots.csv`. The index rows
  (NIFTY, BANKNIFTY) and a repeated header row are there on purpose. The lot
  sizes are placeholders.
