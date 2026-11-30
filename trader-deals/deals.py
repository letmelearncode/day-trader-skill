#!/usr/bin/env python3
"""Big-money tracker for trader-deals. Standard library only.

Reads NSE's daily large-deal snapshot, the bulk, block and short-sale deals the
exchange publishes for every stock, and prints only the rows that are new
since the last check: who bought or sold, how many shares, at what price, and
what that came to in rupees. Flags stocks you hold or watch, and names that
look like institutions (mutual funds, insurers, foreign funds).

    python3 deals.py                         # new rows in today's snapshot
    python3 deals.py --all                   # every row, seen or not
    python3 deals.py --symbol IGIL --symbol RELIANCE
    python3 deals.py --client "mutual fund"  # one buyer or seller, by name
    python3 deals.py --min-cr 25             # only deals worth Rs 25 crore or more
    python3 deals.py --mine                  # only your watchlist, plan and holdings
    python3 deals.py --json

What the three kinds are (SEBI's rules, as of the 8 Oct 2025 block deal
circular, in force from 7 Dec 2025):
  - bulk: one client traded more than 0.5% of a company's listed shares in a
    day, in the normal market. The broker reports it the same day.
  - block: a single trade of Rs 25 crore or more in a block-deal window
    (8:45 to 9:00 AM at yesterday's close, 2:05 to 2:20 PM at the 1:45 to 2:00
    PM VWAP, both within 3%). Always delivered, never squared off.
  - short: institutions' disclosed short sales, the total for the day per stock.
    No names.

Source: https://www.nseindia.in/api/snapshot-capital-market-largedeal (NSE
moved its site to nseindia.in; nseindia.com is tried too). NSE sits behind bot
protection: the tool visits a page first for cookies, sends browser headers,
and if Python is refused tries the computer's curl. If every way is refused,
open that link in your browser, save the page and pass --offline FILE. The
snapshot covers the latest trading day and appears after the close.

State: trader/state/deals.json remembers the rows already shown (30 days).
Your symbols: trader/watchlist.json hits, trader/plan.json and
trader/portfolio.json positions.

A deal is a public record of what someone already did, published after the
close. It says nothing about why, or what they will do next. Not advice.
"""

import argparse
import datetime as _dt
import gzip
import hashlib
import http.cookiejar
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

LARGEDEAL_PATH = "/api/snapshot-capital-market-largedeal"   # on www.nseindia.in (or .com)
LARGEDEAL_PAGE = "/market-data/large-deals"
LARGEDEAL_URL = "https://www.nseindia.in" + LARGEDEAL_PATH
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/126.0 Safari/537.36")
CRORE, LAKH = 1e7, 1e5
KEEP_DAYS = 30
KINDS = (("bulk", "BULK_DEALS_DATA"), ("block", "BLOCK_DEALS_DATA"), ("short", "SHORT_DEALS_DATA"))
INSTITUTION = re.compile(
    r"MUTUAL FUND|\bMF\b|ASSET MANAGEMENT|\bAMC\b|INSURANCE|ASSURANCE|PENSION|PROVIDENT|"
    r"\bFUND\b|\bFUNDS\b|\bTRUST\b|\bPTE\b|\bPLC\b|\bLLC\b|\bL\.?P\.?$|\bSICAV\b|\bGMBH\b|\bS\.?A\.?$|"
    r"\bBANK\b|MORGAN STANLEY|GOLDMAN SACHS|\bBNP\b|SOCIETE GENERALE|CITIGROUP|NOMURA|"
    r"\bBOFA\b|MERRILL|JP ?MORGAN|\bUBS\b|BARCLAYS|HSBC|VANGUARD|BLACKROCK|GOVERNMENT OF|"
    r"\bINVESTMENT\b|\bINVESTMENTS\b|\bCAPITAL\b.*\bFUND\b|\bPTY\b", re.I)


class DealsError(Exception):
    pass


# ---------------------------------------------------------------- NSE's website

# NSE moved its website to nseindia.in in 2026 (nseindia.com redirects there); both are tried.
NSE_HOSTS = ("https://www.nseindia.in", "https://www.nseindia.com")
ACCEPT_LANGUAGE = "en-IN,en-GB;q=0.9,en;q=0.8"


class NseRefused(Exception):
    pass


class NseSession(object):
    """A browser-like visit to NSE's website, for its JSON API.

    NSE sits behind bot protection: it wants a first visit to a page (which sets cookies),
    then the API call with those cookies and browser headers. It tries Python's own HTTP on
    each host, then the computer's curl (some networks let curl through when Python is
    refused). A reply that is not JSON (an "Access Denied" page) counts as refused."""

    def __init__(self, pause=0.3, curl=None):
        self.pause = pause
        self.curl = shutil.which("curl") if curl is None else curl
        self._openers = {}
        self._jars = {}
        self._last = 0.0
        self.via = None

    def _wait(self):
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()

    @staticmethod
    def _json(data, url):
        try:
            text = data.decode("utf-8") if isinstance(data, bytes) else data
            return json.loads(text)
        except (ValueError, UnicodeDecodeError):
            raise NseRefused("%s: not JSON (NSE refused the script)" % url)

    def _urllib(self, host, path, warm):
        opener = self._openers.get(host)
        if opener is None:
            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            self._openers[host] = opener
            for page in ("/", warm) if warm != "/" else ("/",):
                try:  # the visits only collect cookies; the API call decides
                    self._get(opener, host + page, {
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                        "Upgrade-Insecure-Requests": "1"})
                except NseRefused:
                    pass
        url = host + path
        return self._json(self._get(opener, url, {"Accept": "application/json, text/plain, */*",
                                                  "Referer": host + warm}), url)

    def _get(self, opener, url, headers):
        self._wait()
        h = {"User-Agent": BROWSER_UA, "Accept-Language": ACCEPT_LANGUAGE, "Accept-Encoding": "gzip",
             "Connection": "keep-alive"}
        h.update(headers)
        try:
            with opener.open(urllib.request.Request(url, headers=h), timeout=30) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as exc:
            raise NseRefused("%s: HTTP %s" % (url, exc.code))
        except (urllib.error.URLError, OSError) as exc:
            raise NseRefused("%s: %s" % (url, getattr(exc, "reason", exc)))

    def _curl(self, host, path, warm):
        jar = self._jars.get(host)
        base = [self.curl, "-sS", "-L", "--compressed", "--max-time", "30", "-A", BROWSER_UA,
                "-H", "Accept-Language: " + ACCEPT_LANGUAGE]
        if jar is None:
            fd, jar = tempfile.mkstemp(prefix="nse-cookies-", suffix=".txt")
            os.close(fd)
            self._jars[host] = jar
            for page in ("/", warm) if warm != "/" else ("/",):
                self._wait()
                try:
                    subprocess.run(base + ["-c", jar, "-b", jar, "-o", os.devnull, "-H",
                                           "Accept: text/html,application/xhtml+xml,*/*;q=0.8", host + page],
                                   capture_output=True, timeout=40)
                except (OSError, subprocess.SubprocessError):
                    pass
        url = host + path
        self._wait()
        try:
            r = subprocess.run(base + ["-c", jar, "-b", jar, "-H", "Accept: application/json, text/plain, */*",
                                       "-H", "Referer: " + host + warm, url], capture_output=True, timeout=40)
        except (OSError, subprocess.SubprocessError) as exc:
            raise NseRefused("%s via curl: %s" % (url, exc))
        if r.returncode != 0:
            raise NseRefused("%s via curl: exit %d %s" % (url, r.returncode,
                                                          r.stderr.decode("utf-8", "replace").strip()[:80]))
        return self._json(r.stdout, url + " via curl")

    def get_json(self, path, warm="/"):
        """GET an /api/... path; returns the parsed JSON or raises NseRefused with every attempt."""
        tries = []
        for how in ("urllib", "curl"):
            if how == "curl" and not self.curl:
                continue
            for host in NSE_HOSTS:
                try:
                    doc = (self._urllib if how == "urllib" else self._curl)(host, path, warm)
                    self.via = "%s %s" % (host.split("//")[1], "(curl)" if how == "curl" else "")
                    return doc
                except NseRefused as exc:
                    tries.append(str(exc))
        raise NseRefused("; ".join(tries))

    def close(self):
        for jar in self._jars.values():
            try:
                os.remove(jar)
            except OSError:
                pass
        self._jars = {}


# ---------------------------------------------------------------- inputs

def load_json(path):
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


def nse_symbol(sym):
    s = urllib.parse.unquote(str(sym or "")).strip().upper()
    for suffix in (".NS", ".BO"):
        if s.endswith(suffix):
            s = s[:-len(suffix)]
    return s


def your_symbols(portfolio="trader/portfolio.json", watchlist="trader/watchlist.json",
                 plan="trader/plan.json"):
    """{symbol: why}: holdings first, then the plan, then the scanner's hits."""
    out = {}
    for h in (load_json(watchlist) or {}).get("hits", []):
        if h.get("symbol"):
            out[nse_symbol(h["symbol"])] = "watchlist"
    pl = load_json(plan) or {}
    if pl.get("symbol"):
        out[nse_symbol(pl["symbol"])] = "plan"
    for p in (load_json(portfolio) or {}).get("positions", []):
        sym = p.get("ticker") or p.get("symbol")
        if sym:
            out[nse_symbol(sym)] = "held"
    return out


def fetch_snapshot(session=None):
    session = session or NseSession()
    try:
        return session.get_json(LARGEDEAL_PATH, LARGEDEAL_PAGE)
    except NseRefused as exc:
        raise DealsError("NSE refused every way in (%s). Open %s in your browser, save the page "
                         "and pass --offline FILE." % (exc, LARGEDEAL_URL))
    finally:
        session.close()


# ---------------------------------------------------------------- parsing

def _num(v):
    try:
        return float(str(v).replace(",", "")) if v not in (None, "", "-") else None
    except ValueError:
        return None


def nse_date(v):
    """'27-Nov-2026' -> '2026-11-27' (or the text unchanged when it is not that shape)."""
    try:
        return _dt.datetime.strptime((v or "").strip(), "%d-%b-%Y").date().isoformat()
    except ValueError:
        return (v or "").strip() or None


def parse_snapshot(doc):
    """NSE large-deal JSON -> (as_of 'YYYY-MM-DD', rows)."""
    if not isinstance(doc, dict) or not any(k in doc for _, k in KINDS):
        raise DealsError("not NSE's large-deal snapshot")
    rows = []
    for kind, key in KINDS:
        for r in doc.get(key) or []:
            qty = _num(r.get("qty"))
            price = _num(r.get("watp"))
            side = (r.get("buySell") or "").strip().lower() or None
            client = " ".join(str(r.get("clientName") or "").split()) or None
            row = {"kind": kind, "date": nse_date(r.get("date")),
                   "symbol": nse_symbol(r.get("symbol")),
                   "name": " ".join(str(r.get("name") or "").split()),
                   "client": client, "side": side,
                   "qty": int(qty) if qty is not None else None, "price": price,
                   "value": round(qty * price, 2) if qty is not None and price is not None else None,
                   "institution": bool(client and INSTITUTION.search(client))}
            key_txt = "|".join(str(row[k]) for k in ("kind", "date", "symbol", "client", "side",
                                                         "qty", "price"))
            row["id"] = hashlib.sha1(key_txt.encode("utf-8")).hexdigest()[:16]
            rows.append(row)
    return nse_date(doc.get("as_on_date")), rows


def select(rows, symbols=None, client=None, min_cr=None, kinds=None):
    out = []
    for r in rows:
        if symbols and r["symbol"] not in symbols:
            continue
        if client and not (r["client"] and client.lower() in r["client"].lower()):
            continue
        if min_cr is not None and (r["value"] is None or r["value"] < min_cr * CRORE):
            continue
        if kinds and r["kind"] not in kinds:
            continue
        out.append(r)
    return out


def summarise(rows):
    """Per stock: shares and rupees bought and sold in bulk and block deals."""
    by = {}
    for r in rows:
        if r["kind"] == "short" or r["side"] not in ("buy", "sell") or r["qty"] is None:
            continue
        s = by.setdefault(r["symbol"], {"symbol": r["symbol"], "name": r["name"], "buy_qty": 0,
                                        "sell_qty": 0, "buy_value": 0.0, "sell_value": 0.0,
                                        "buyers": [], "sellers": []})
        s["%s_qty" % r["side"]] += r["qty"]
        s["%s_value" % r["side"]] += r["value"] or 0.0
        who = s["buyers" if r["side"] == "buy" else "sellers"]
        if r["client"] and r["client"] not in who:
            who.append(r["client"])
    for s in by.values():
        s["net_qty"] = s["buy_qty"] - s["sell_qty"]
        s["buy_value"], s["sell_value"] = round(s["buy_value"], 2), round(s["sell_value"], 2)
        s["same_client_both_sides"] = sorted(set(s["buyers"]) & set(s["sellers"]))
    return sorted(by.values(), key=lambda s: -(s["buy_value"] + s["sell_value"]))


# ---------------------------------------------------------------- state

def mark_new(rows, state):
    seen = state.setdefault("seen", {})
    for r in rows:
        r["new"] = r["id"] not in seen
    return rows


def remember(rows, state, now):
    seen = state.setdefault("seen", {})
    stamp = now.isoformat()
    for r in rows:
        seen.setdefault(r["id"], stamp)
    cutoff = (now - _dt.timedelta(days=KEEP_DAYS)).isoformat()
    state["seen"] = {k: v for k, v in seen.items() if v >= cutoff}
    state["last_check"] = stamp


# ---------------------------------------------------------------- output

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


def rupees(v):
    """Rs 25.00 cr, Rs 10.10 lakh, Rs 9,500."""
    if v is None:
        return "-"
    if abs(v) >= CRORE:
        return "Rs %s cr" % ("{:,.2f}".format(v / CRORE) if abs(v) < 1000 * CRORE else inr_group(v / CRORE))
    if abs(v) >= LAKH:
        return "Rs %.2f lakh" % (v / LAKH)
    return "Rs %s" % inr_group(v)


def render(as_of, rows, summary, yours, shown_all=False):
    out = ["NSE large deals for %s (%s)." % (as_of or "an unknown day",
                                            "all rows" if shown_all else "new since the last check")]
    if not rows:
        out.append("Nothing new.")
    for kind, title in (("block", "Block deals (Rs 25 crore and up, in the block windows)"),
                        ("bulk", "Bulk deals (over 0.5% of the company's shares in a day)"),
                        ("short", "Short sales disclosed (institutions, total for the day)")):
        part = [r for r in rows if r["kind"] == kind]
        if not part:
            continue
        out.append("")
        out.append(title + ":")
        for r in part:
            mark = "*" if r["symbol"] in yours else " "
            if kind == "short":
                out.append("%s %-12s %s shares sold short  %s" % (mark, r["symbol"],
                                                                 inr_group(r["qty"] or 0), r["name"]))
                continue
            out.append("%s %-12s %-4s %12s @ Rs %-9s %-15s %s%s" % (
                mark, r["symbol"], (r["side"] or "?").upper(), inr_group(r["qty"] or 0),
                ("%.2f" % r["price"]) if r["price"] is not None else "-", rupees(r["value"]),
                r["client"] or "(no name)", "  [institution]" if r["institution"] else ""))
    lines = []
    for s in summary:
        parts = []
        if s["buy_qty"]:
            parts.append("bought %s shares (%s)" % (inr_group(s["buy_qty"]), rupees(s["buy_value"])))
        if s["sell_qty"]:
            parts.append("sold %s shares (%s)" % (inr_group(s["sell_qty"]), rupees(s["sell_value"])))
        txt = "%s: %s" % (s["symbol"], ", ".join(parts))
        if s["buy_qty"] and s["sell_qty"]:
            txt += "; net %s" % inr_group(s["net_qty"])
        if s["same_client_both_sides"]:
            txt += "; %s on both sides: a trade in and out, not a stake change" % (
                ", ".join(s["same_client_both_sides"]))
        lines.append(txt)
    if lines:
        out.append("")
        out.append("By stock (the rows above only):")
        out.extend("  " + l for l in lines)
    mine = sorted({r["symbol"] for r in rows if r["symbol"] in yours})
    if mine:
        out.append("")
        out.append("* touches your stocks: " + ", ".join("%s (%s)" % (m, yours[m]) for m in mine))
    out.append("")
    out.append("Published after the close: this is what they already did, not what they will do "
               "next. [institution] is a guess from the name. Not financial advice.")
    return "\n".join(out) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--symbol", action="append", help="only this NSE symbol (repeat for more)")
    ap.add_argument("--client", help="only buyers or sellers whose name contains this")
    ap.add_argument("--min-cr", type=float, help="only deals worth at least this many crore")
    ap.add_argument("--kind", action="append", choices=["bulk", "block", "short"])
    ap.add_argument("--mine", action="store_true", help="only stocks you hold, plan or watch")
    ap.add_argument("--all", action="store_true", help="show rows seen before too")
    ap.add_argument("--portfolio", default="trader/portfolio.json")
    ap.add_argument("--watchlist", default="trader/watchlist.json")
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--state", default="trader/state/deals.json")
    ap.add_argument("--offline", metavar="FILE", help="read a saved snapshot instead of NSE")
    ap.add_argument("--now", help="ISO time, for reproducible runs")
    ap.add_argument("--dry-run", action="store_true", help="do not update the state file")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    try:
        if args.offline:
            with open(args.offline, encoding="utf-8") as fh:
                doc = json.load(fh)
        else:
            doc = fetch_snapshot()
        as_of, rows = parse_snapshot(doc)
    except (OSError, ValueError, DealsError) as exc:
        print("deals: %s" % exc, file=sys.stderr)
        return 2
    now = _dt.datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else _dt.datetime.now(_dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=_dt.timezone.utc)
    yours = your_symbols(args.portfolio, args.watchlist, args.plan)
    symbols = {nse_symbol(s) for s in (args.symbol or [])}
    if args.mine:
        if not yours:
            print("deals: --mine, but no trader/portfolio.json, plan.json or watchlist.json "
                  "symbols found", file=sys.stderr)
            return 2
        symbols |= set(yours)
    picked = select(rows, symbols or None, args.client, args.min_cr, set(args.kind or []) or None)
    state = load_json(args.state) or {}
    mark_new(picked, state)
    shown = picked if args.all else [r for r in picked if r["new"]]
    summary = summarise(shown)
    if args.json:
        print(json.dumps({"as_of": as_of, "checked": now.isoformat(), "rows": shown,
                          "by_stock": summary, "yours": yours}, indent=2))
    else:
        sys.stdout.write(render(as_of, shown, summary, yours, args.all))
    if not args.dry_run:
        remember(picked, state, now)
        folder = os.path.dirname(args.state)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(args.state, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
    return 0 if any(r["new"] for r in shown) else 1


if __name__ == "__main__":
    sys.exit(main())
