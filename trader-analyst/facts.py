#!/usr/bin/env python3
"""Earnings reader for trader-analyst. Standard library only.

Pulls an NSE company's reported quarterly numbers and lays out what changed,
quarter by quarter: revenue, gross, operating and net margins, net profit,
diluted EPS, and growth against the same quarter a year earlier.

    python3 facts.py RELIANCE
    python3 facts.py RELIANCE TCS --quarters 8
    python3 facts.py RELIANCE --json
    python3 facts.py RELIANCE TCS INFY HDFCBANK --metrics trader/metrics.json

Source: Yahoo Finance's fundamentals-timeseries endpoint for <SYMBOL>.NS
(unofficial, no key, can lag a few days after results and can skip a quarter):
  https://query2.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/<SYMBOL>.NS
      ?type=quarterlyTotalRevenue,quarterlyCostOfRevenue,quarterlyGrossProfit,
            quarterlyOperatingIncome,quarterlyNetIncome,quarterlyDilutedEPS
      &period1=<5 years ago>&period2=<now>
The figures are the consolidated ones Yahoo carries, in rupees. The official
source is the results filing on NSE; the tool prints the link to it:
  https://www.nseindia.com/companies-listing/corporate-filings-financial-results?symbol=<SYMBOL>

How the quarters are read:
  - Indian fiscal years run April to March: the quarter ending 30 Jun 2026 is
    Q1 FY27, the one ending 31 Mar 2027 is Q4 FY27.
  - Year-on-year growth compares with the quarter ending about 365 days
    earlier. When Yahoo is missing that quarter, growth is left blank and the
    tool says which quarter is missing, rather than guessing.
  - SEBI's listing rules give companies 45 days after a quarter (60 for the
    audited Q4) to publish results. When a newer quarter should already be
    out and Yahoo does not have it yet, the tool says so: read the NSE filing.
  - Banks and NBFCs report revenue differently (interest income); margins for
    them can be blank or not comparable with other companies.

--metrics FILE merges one row per symbol into a JSON file (for notes or a
sheet): TTM revenue and EPS, margins, growth. Offline: --offline DIR reads
fundamentals-<SYMBOL>.json from DIR. The tests use it.

Numbers only: this tool never says whether a stock is a buy.
"""

import argparse
import datetime as _dt
import gzip
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

TS_URL = ("https://%s.finance.yahoo.com/ws/fundamentals-timeseries/v1/finance/timeseries/%s"
          "?type=%s&period1=%d&period2=%d")
RESULTS_URL = ("https://www.nseindia.com/companies-listing/corporate-filings-financial-results"
               "?symbol=%s")
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/126.0 Safari/537.36")
CRORE = 1e7

TYPES = {
    "revenue": "quarterlyTotalRevenue",
    "cost_of_revenue": "quarterlyCostOfRevenue",
    "gross_profit": "quarterlyGrossProfit",
    "operating_income": "quarterlyOperatingIncome",
    "net_income": "quarterlyNetIncome",
    "eps_diluted": "quarterlyDilutedEPS",
}
RESULT_DAYS = 45      # SEBI LODR: quarterly results within 45 days of the quarter's end
RESULT_DAYS_Q4 = 60   # audited annual results: 60 days


class FactsError(Exception):
    pass


def nse_symbol(sym):
    """'RELIANCE', 'reliance.ns', 'M%26M.NS' -> NSE symbol as NSE writes it ('M&M')."""
    s = urllib.parse.unquote(str(sym or "")).strip().upper()
    for suffix in (".NS", ".BO"):
        if s.endswith(suffix):
            s = s[:-len(suffix)]
    return s


def yahoo_symbol(sym):
    """NSE symbol -> Yahoo's, URL-quoted ('M&M' -> 'M%26M.NS')."""
    return urllib.parse.quote(nse_symbol(sym) + ".NS", safe=".-")


class Fetcher(object):
    def __init__(self, offline=None, pause=0.2):
        self.offline, self.pause, self._last = offline, pause, 0.0

    def json(self, url, name):
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path):
                raise FactsError("offline: no file %s" % path)
            with open(path, encoding="utf-8") as fh:
                return json.load(fh)
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()
        req = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA,
                                                   "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
        except urllib.error.HTTPError as exc:
            raise FactsError("HTTP %s for %s" % (exc.code, url))
        except urllib.error.URLError as exc:
            raise FactsError("could not reach %s: %s" % (url, exc.reason))
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError:
            raise FactsError("not JSON from %s" % url)


def fetch_timeseries(fetcher, sym, now=None):
    now = now or _dt.datetime.now(_dt.timezone.utc)
    p2 = int(now.timestamp())
    p1 = p2 - 5 * 366 * 86400
    types = ",".join(TYPES.values())
    name = "fundamentals-%s.json" % nse_symbol(sym)
    try:
        return fetcher.json(TS_URL % ("query2", yahoo_symbol(sym), types, p1, p2), name)
    except FactsError as exc:
        if fetcher.offline or "HTTP 4" not in str(exc) and "HTTP 5" not in str(exc):
            raise
        return fetcher.json(TS_URL % ("query1", yahoo_symbol(sym), types, p1, p2), name)


# ---------------------------------------------------------------- facts

def _date(s):
    return _dt.date.fromisoformat(s)


def fiscal_label(end):
    """Quarter end -> Indian fiscal quarter: 2026-06-30 -> 'Q1 FY27', 2027-03-31 -> 'Q4 FY27'."""
    d = _date(end)
    q = {6: 1, 9: 2, 12: 3, 3: 4}.get(d.month)
    if q is None:
        return ""
    fy = d.year + 1 if d.month >= 4 else d.year
    return "Q%d FY%02d" % (q, fy % 100)


def series_from(doc):
    """Yahoo timeseries JSON -> {key: {end: {"value", "end", "currency"}}}."""
    try:
        result = doc["timeseries"]["result"] or []
    except (KeyError, TypeError):
        raise FactsError("not a Yahoo fundamentals-timeseries reply")
    by_type = {}
    for block in result:
        types = (block.get("meta") or {}).get("type") or []
        for t in types:
            by_type[t] = block.get(t) or []
    out = {}
    for key, t in TYPES.items():
        q = {}
        for e in by_type.get(t, []):
            if not e or e.get("periodType", "3M") != "3M":
                continue
            raw = (e.get("reportedValue") or {}).get("raw")
            end = e.get("asOfDate")
            if raw is None or not end:
                continue
            q[end] = {"value": raw, "end": end, "currency": e.get("currencyCode") or "INR"}
        out[key] = q
    return out


def _yoy_match(series_, end, days=365, slack=10):
    target = _date(end) - _dt.timedelta(days=days)
    best = None
    for e in series_:
        gap = abs((_date(e) - target).days)
        if gap <= slack and (best is None or gap < best[0]):
            best = (gap, e)
    return series_[best[1]] if best else None


def pct(a, b):
    if a is None or b in (None, 0):
        return None
    return round(100.0 * (a - b) / abs(b), 1)


def margin(part, whole):
    if part is None or not whole:
        return None
    return round(100.0 * part / whole, 1)


def year_before(end):
    """The quarter end a year earlier (31 Dec 2025 -> 2024-12-31)."""
    d = _date(end)
    return d.replace(year=d.year - 1).isoformat()


def analyse(doc, quarters=6, name=None):
    """Every number in the report, as a dict."""
    s = series_from(doc)
    rev = s["revenue"]
    if not rev and not s["net_income"]:
        raise FactsError("Yahoo has no quarterly revenue or net profit for this symbol")
    ends = sorted(set(rev) | set(s["net_income"]), reverse=True)[:quarters]
    currency = next((v["currency"] for v in list(rev.values()) + list(s["net_income"].values())), "INR")
    rows, missing = [], []
    for end in ends:
        r = rev.get(end, {}).get("value")
        gp = s["gross_profit"].get(end, {}).get("value")
        if gp is None and r is not None and end in s["cost_of_revenue"]:
            gp = r - s["cost_of_revenue"][end]["value"]
        oi = s["operating_income"].get(end, {}).get("value")
        ni = s["net_income"].get(end, {}).get("value")
        eps = s["eps_diluted"].get(end, {}).get("value")
        prior = {k: _yoy_match(s[k], end) for k in ("revenue", "net_income", "eps_diluted")}
        if prior["revenue"] is None and prior["net_income"] is None:
            missing.append({"quarter": end, "year_before": year_before(end)})
        rows.append({
            "end": end, "fiscal": fiscal_label(end),
            "revenue": r, "gross_profit": gp, "operating_income": oi, "net_income": ni,
            "eps_diluted": round(eps, 2) if eps is not None else None,
            "gross_margin": margin(gp, r), "operating_margin": margin(oi, r),
            "net_margin": margin(ni, r),
            "revenue_yoy": pct(r, (prior["revenue"] or {}).get("value")),
            "net_income_yoy": pct(ni, (prior["net_income"] or {}).get("value")),
            "eps_yoy": pct(eps, (prior["eps_diluted"] or {}).get("value")),
        })
    ttm = {}
    for key in ("revenue", "net_income", "eps_diluted"):
        last4 = sorted(s[key])[-4:]
        if len(last4) == 4 and (_date(last4[-1]) - _date(last4[0])).days < 300:
            ttm[key] = sum(s[key][e]["value"] for e in last4)
    if "eps_diluted" in ttm:
        ttm["eps_diluted"] = round(ttm["eps_diluted"], 2)
    # a year-earlier quarter that is simply older than what Yahoo serves is not a gap
    first = min(set(rev) | set(s["net_income"]))
    missing = [m for m in missing if m["year_before"] >= first]
    return {"entity": name, "currency": currency, "rows": rows, "ttm": ttm, "missing": missing}


def next_quarter_end(end):
    d = _date(end)
    m, y = d.month + 3, d.year
    if m > 12:
        m, y = m - 12, y + 1
    last = (_dt.date(y + (m == 12), m % 12 + 1, 1) - _dt.timedelta(days=1)).day
    return _dt.date(y, m, last)


def stale_note(result, symbol, today=None):
    """A note when a newer quarter's results should be out but Yahoo does not have them."""
    if not result["rows"]:
        return None
    today = today or _dt.date.today()
    latest = result["rows"][0]["end"]
    nxt = next_quarter_end(latest)
    due = nxt + _dt.timedelta(days=RESULT_DAYS_Q4 if nxt.month == 3 else RESULT_DAYS)
    if today > due:
        return ("Yahoo's numbers stop at the quarter ending %s, but results for the quarter "
                "ending %s were due by %s. Read them on NSE: %s" % (
                    latest, nxt.isoformat(), due.isoformat(), RESULTS_URL % urllib.parse.quote(symbol)))
    return None


def inr_group(n):
    """1234567 -> '12,34,567' (Indian grouping: lakh and crore)."""
    neg, s = n < 0, str(abs(int(round(n))))
    if len(s) > 3:
        head, tail, parts = s[:-3], s[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        s = ",".join(([head] if head else []) + parts + [tail])
    return ("-" if neg else "") + s


def money(v):
    """Rupees -> 'Rs 25,548 cr' (1 crore = 10 million)."""
    if v is None:
        return "n/a"
    return "Rs %s cr" % inr_group(v / CRORE)


def changes(result):
    """Plain sentences: what changed in the latest quarter."""
    rows = result["rows"]
    if not rows:
        return []
    cur = rows[0]
    prev = rows[1] if len(rows) > 1 else None
    out = []
    label = "Quarter ending %s (%s)" % (cur["end"], cur["fiscal"]) if cur["fiscal"] else \
        "Quarter ending %s" % cur["end"]
    line = "%s: revenue %s" % (label, money(cur["revenue"]))
    if cur["revenue_yoy"] is not None:
        line += " (%+.1f%% vs a year earlier)" % cur["revenue_yoy"]
    line += ", net profit %s" % money(cur["net_income"])
    if cur["net_income_yoy"] is not None:
        line += " (%+.1f%%)" % cur["net_income_yoy"]
    if cur["eps_diluted"] is not None:
        line += ", diluted EPS Rs %.2f" % cur["eps_diluted"]
        if cur["eps_yoy"] is not None:
            line += " (%+.1f%%)" % cur["eps_yoy"]
    out.append(line + ".")
    gap = [m for m in result.get("missing", []) if m["quarter"] == cur["end"]]
    if gap:
        out.append("No year-earlier growth: Yahoo is missing the quarter ending %s. The NSE "
                   "results filing has the comparison." % gap[0]["year_before"])
    for key, name in (("gross_margin", "Gross margin"), ("operating_margin", "Operating margin"),
                      ("net_margin", "Net margin")):
        if cur[key] is None:
            continue
        s = "%s %.1f%%" % (name, cur[key])
        if prev and prev[key] is not None:
            s += " (%+.1f points vs the quarter before)" % (cur[key] - prev[key])
        out.append(s + ".")
    if cur["net_income"] is not None and cur["operating_income"] is not None \
            and cur["net_income"] > cur["operating_income"]:
        out.append("Net profit is above operating profit: it includes gains outside the "
                   "business (a stake sale, other income, tax items). Check the results filing "
                   "for exceptional items before reading it as growth.")
    if prev and cur["revenue"] is not None and prev["revenue"]:
        out.append("Revenue %+.1f%% vs the quarter before (many businesses are seasonal: "
                   "compare with a year earlier first)." % pct(cur["revenue"], prev["revenue"]))
    return out


# ---------------------------------------------------------------- output

def _cr(v):
    if v is None:
        return "-"
    return inr_group(v / CRORE)


def _p(v):
    return "-" if v is None else "%+.1f%%" % v if v < 0 or v > 0 else "0.0%"


def _pm(v):
    return "-" if v is None else "%.1f%%" % v


def render(symbol, result, today=None):
    who = "%s (%s)" % (result["entity"], symbol) if result["entity"] else symbol
    unit = "Rs crore" if result["currency"] == "INR" else "%s, in units of 10 million" % result["currency"]
    out = ["%s, NSE. %s except EPS. Source: Yahoo Finance (consolidated, unofficial)." % (who, unit), ""]
    out.append("%-11s %-8s %10s %8s %7s %7s %7s %10s %8s %7s" % (
        "quarter end", "fiscal", "revenue", "rev yoy", "gross", "oper", "net",
        "net profit", "EPS dil", "EPS yoy"))
    for r in result["rows"]:
        out.append("%-11s %-8s %10s %8s %7s %7s %7s %10s %8s %7s" % (
            r["end"], r["fiscal"], _cr(r["revenue"]), _p(r["revenue_yoy"]),
            _pm(r["gross_margin"]), _pm(r["operating_margin"]), _pm(r["net_margin"]),
            _cr(r["net_income"]), "-" if r["eps_diluted"] is None else "%.2f" % r["eps_diluted"],
            _p(r["eps_yoy"])))
    t = result["ttm"]
    if t:
        out.append("")
        out.append("Last 4 quarters: revenue %s, net profit %s, diluted EPS %s." % (
            money(t["revenue"]) if t.get("revenue") is not None else "-",
            money(t["net_income"]) if t.get("net_income") is not None else "-",
            "Rs %.2f" % t["eps_diluted"] if t.get("eps_diluted") is not None else "-"))
    out.append("")
    out.append("What changed:")
    for line in changes(result):
        out.append("  - " + line)
    out.append("")
    out.append("Official results filings: %s" % (RESULTS_URL % urllib.parse.quote(symbol)))
    note = stale_note(result, symbol, today)
    if note:
        out.append("")
        out.append("NOTE: " + note)
    return "\n".join(out) + "\n"


def metrics_row(symbol, result):
    rows = result["rows"]
    cur = rows[0] if rows else {}
    t = result["ttm"]
    return {"ticker": symbol, "name": result["entity"], "exchange": "NSE",
            "currency": result["currency"], "period_end": cur.get("end"),
            "fiscal": cur.get("fiscal"), "revenue_ttm": t.get("revenue"),
            "net_income_ttm": t.get("net_income"), "eps_ttm": t.get("eps_diluted"),
            "revenue_growth_yoy": cur.get("revenue_yoy"), "eps_growth_yoy": cur.get("eps_yoy"),
            "net_income_growth_yoy": cur.get("net_income_yoy"),
            "gross_margin": cur.get("gross_margin"), "operating_margin": cur.get("operating_margin"),
            "net_margin": cur.get("net_margin"),
            "source": "Yahoo Finance fundamentals-timeseries (unofficial)"}


def universe_names(path="trader/universe.txt"):
    out = {}
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                sym, _, name = ln.strip().partition("|")
                if sym and name:
                    out[nse_symbol(sym)] = name.strip()
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tickers", nargs="*", help="NSE symbols, e.g. RELIANCE TCS")
    ap.add_argument("--quarters", type=int, default=6)
    ap.add_argument("--metrics", metavar="FILE", help="merge a row per symbol into this JSON")
    ap.add_argument("--universe", default="trader/universe.txt", help="SYMBOL|Name lines, for names")
    ap.add_argument("--offline", metavar="DIR")
    ap.add_argument("--today", help="YYYY-MM-DD, for reproducible runs")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not args.tickers:
        ap.print_help()
        return 2
    today = _dt.date.fromisoformat(args.today) if args.today else None
    fetcher = Fetcher(offline=args.offline)
    names = universe_names(args.universe)
    results, rows, failed = [], [], 0
    for t in args.tickers:
        sym = nse_symbol(t)
        try:
            doc = fetch_timeseries(fetcher, sym)
            result = analyse(doc, quarters=args.quarters, name=names.get(sym))
        except FactsError as exc:
            print("facts: %s: %s" % (sym, exc), file=sys.stderr)
            failed += 1
            continue
        results.append({"ticker": sym, "result": result, "changes": changes(result),
                        "results_url": RESULTS_URL % urllib.parse.quote(sym),
                        "note": stale_note(result, sym, today)})
        rows.append(metrics_row(sym, result))
        if not args.json:
            sys.stdout.write(render(sym, result, today))
            sys.stdout.write("\n")
    if args.json:
        print(json.dumps(results, indent=2))
    if args.metrics and rows:
        existing = {}
        if os.path.isfile(args.metrics):
            with open(args.metrics, encoding="utf-8") as fh:
                existing = {r["ticker"]: r for r in json.load(fh).get("companies", [])}
        for r in rows:
            existing[r["ticker"]] = r
        folder = os.path.dirname(args.metrics)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(args.metrics, "w", encoding="utf-8") as fh:
            json.dump({"as_of": (today or _dt.date.today()).isoformat(),
                       "companies": sorted(existing.values(), key=lambda r: r["ticker"])},
                      fh, indent=2)
            fh.write("\n")
        if not args.json:
            print("wrote %s (%d companies)" % (args.metrics, len(existing)))
    return 0 if results and not failed else (1 if results else 2)


if __name__ == "__main__":
    sys.exit(main())
