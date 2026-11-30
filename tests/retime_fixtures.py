#!/usr/bin/env python3
"""One-off: move the original repo's US Yahoo fixtures onto the NSE clock.

    python3 tests/retime_fixtures.py ORIGINAL_FIXTURES_DIR tests/fixtures

The upstream repo (Jakeschincariol/day-trader-skill) tests its engines on real
October 2026 US bars. Real NSE data would change every hand-checked number in
315 tests, so instead each Yahoo chart / spark file is re-timed:

  - New York wall clock minus 15 minutes becomes India wall clock (9:30 ET ->
    9:15 IST, 10:15 ET -> 10:00 IST), on the same date;
  - Tue 20 Oct 2026 (Dussehra, NSE closed) becomes Wed 21 Oct 2026;
  - intraday bars at or after 3:30 PM IST are dropped (NSE is closed). Other
    days are kept as they are, so the hand-checked daily numbers still hold
    (a US session on an NSE holiday, like Fri 2 Oct, stays in the history);
  - meta says INR / NSE / Asia/Kolkata, and symbols get Yahoo's .NS suffix.

Prices and volumes are untouched. These files exercise the engines' logic;
they are not Indian market data (tests/fixtures/nse holds real NSE samples).
"""

import datetime
import gzip
import json
import os
import sys

EPOCH = datetime.datetime(1970, 1, 1)
IST = datetime.timedelta(hours=5, minutes=30)
SHIFT = datetime.timedelta(minutes=15)
REDATE = {datetime.date(2026, 10, 20): datetime.date(2026, 10, 21)}
NSE_CLOSE = datetime.time(15, 30)


def _nth_sunday(year, month, n):
    d = datetime.date(year, month, 1)
    d += datetime.timedelta(days=(6 - d.weekday()) % 7)
    return d + datetime.timedelta(weeks=n - 1)


def to_eastern(utc):
    start = datetime.datetime.combine(_nth_sunday(utc.year, 3, 2), datetime.time(7, 0))
    end = datetime.datetime.combine(_nth_sunday(utc.year, 11, 1), datetime.time(6, 0))
    return utc + datetime.timedelta(hours=-4 if start <= utc < end else -5)


def map_ts(ts):
    """Unix seconds (a US bar) -> (unix seconds on the NSE clock, India wall time)."""
    et = to_eastern(EPOCH + datetime.timedelta(seconds=int(ts)))
    local = et - SHIFT
    d = REDATE.get(local.date(), local.date())
    local = datetime.datetime.combine(d, local.time())
    return int((local - IST - EPOCH).total_seconds()), local


def keep(local, intraday):
    return not (intraday and local.time() >= NSE_CLOSE)


def nse_symbol(sym):
    if not sym or sym.upper().endswith((".NS", ".BO")) or sym.startswith("^"):
        return sym
    return sym.upper().replace(".", "-") + ".NS"


def retime_meta(meta):
    meta = dict(meta)
    for k in ("regularMarketTime",):
        if isinstance(meta.get(k), (int, float)):
            meta[k] = map_ts(meta[k])[0]
    meta.update(currency="INR", gmtoffset=19800, timezone="IST", exchangeTimezoneName="Asia/Kolkata",
                exchangeName="NSI", fullExchangeName="NSE")
    if "symbol" in meta:
        meta["symbol"] = nse_symbol(meta["symbol"])

    def periods(x):
        if isinstance(x, list):
            return [periods(y) for y in x]
        if isinstance(x, dict):
            y = dict(x)
            for k in ("start", "end"):
                if isinstance(y.get(k), (int, float)):
                    y[k] = map_ts(y[k])[0]
            if "timezone" in y:
                y["timezone"] = "IST"
            if "gmtoffset" in y:
                y["gmtoffset"] = 19800
            return {k: periods(v) if isinstance(v, (dict, list)) else v for k, v in y.items()}
        return x
    for k in ("currentTradingPeriod", "tradingPeriods"):
        if k in meta:
            meta[k] = periods(meta[k])
    return meta


def retime_result(res):
    res = dict(res)
    meta = res.get("meta") or {}
    gran = meta.get("dataGranularity") or ""
    t = res.get("timestamp") or []
    intraday = gran.endswith("m") or (len(t) > 1 and min(b - a for a, b in zip(t, t[1:])) < 86400 / 2)
    idx, new_t = [], []
    for i, ts in enumerate(t):
        nts, local = map_ts(ts)
        if keep(local, intraday):
            idx.append(i)
            new_t.append(nts)
    res["timestamp"] = new_t
    ind = res.get("indicators") or {}
    new_ind = {}
    for name, blocks in ind.items():
        nb = []
        for blk in blocks or []:
            nb.append({k: ([v[i] for i in idx if i < len(v)] if isinstance(v, list) else v) for k, v in blk.items()})
        new_ind[name] = nb
    res["indicators"] = new_ind
    res["meta"] = retime_meta(meta)
    return res


def retime_doc(doc):
    if isinstance(doc, dict) and "chart" in doc:
        ch = dict(doc["chart"])
        ch["result"] = [retime_result(r) for r in (ch.get("result") or [])] if ch.get("result") else ch.get("result")
        return dict(doc, chart=ch)
    if isinstance(doc, dict) and "spark" in doc:
        sp = dict(doc["spark"])
        items = []
        for it in sp.get("result") or []:
            it = dict(it)
            it["symbol"] = nse_symbol(it.get("symbol"))
            it["response"] = [retime_result(r) for r in it.get("response") or []]
            items.append(it)
        sp["result"] = items
        return dict(doc, spark=sp)
    if isinstance(doc, dict) and doc and all(isinstance(v, dict) and ("chart" in v or "spark" in v)
                                             for v in doc.values()):
        return {k: retime_doc(v) for k, v in doc.items()}
    return None


def main(src, dst):
    done = 0
    for root, _, files in os.walk(src):
        for f in sorted(files):
            if not f.endswith((".json", ".json.gz")):
                continue
            p = os.path.join(root, f)
            opener = gzip.open if f.endswith(".gz") else open
            with opener(p, "rt", encoding="utf-8") as fh:
                try:
                    doc = json.load(fh)
                except ValueError:
                    continue
            new = retime_doc(doc)
            if new is None:
                continue
            out = os.path.join(dst, os.path.relpath(p, src)).replace("2026-10-20", "2026-10-21").replace("-1001.json", "-0946.json")
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with opener(out, "wt", encoding="utf-8") as fh:
                json.dump(new, fh, separators=(",", ":"))
            if out != os.path.join(dst, os.path.relpath(p, src)) and os.path.exists(os.path.join(dst, os.path.relpath(p, src))):
                os.remove(os.path.join(dst, os.path.relpath(p, src)))
            done += 1
            print("retimed", os.path.relpath(out, dst))
    print("%d files" % done)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
