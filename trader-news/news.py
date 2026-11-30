#!/usr/bin/env python3
"""News monitor for trader-news. Standard library only.

Watches headlines and NSE corporate announcements for the NSE stocks you watch
or hold and prints only what is new since the last check, newest first, with
how far each stock has moved today and a flag on anything that touches your
symbols.

    python3 news.py                                    # watchlist + plan + portfolio symbols
    python3 news.py --tickers RELIANCE TCS INFY
    python3 news.py --tickers RELIANCE --all --hours 72  # everything in 3 days, seen or not
    python3 news.py --no-nse                           # headlines only
    python3 news.py --no-moves                         # skip the price line per symbol

Your symbols, when --tickers is not given: every hit in trader/watchlist.json
(trader-scanner), the symbol in trader/plan.json (trader-exit) and the
positions in trader/portfolio.json. Company names (for the headline search)
come from those files or from trader/universe.txt (`scan.py universe`).

Sources, one request each per symbol:
  - Google News RSS, India edition, searched for the company name:
    https://news.google.com/rss/search?q="<Company name>"+when:2d&hl=en-IN&gl=IN&ceid=IN:en
  - NSE corporate announcements (board meetings, results, ratings, deals,
    director changes: what a listed company must tell the exchange):
    https://www.nseindia.in/api/corporate-announcements?index=equities&symbol=<SYMBOL>
    (NSE moved its site to nseindia.in; nseindia.com is tried too). NSE sits
    behind bot protection: the tool visits the announcements page first for
    its cookies, sends browser headers, and if Python is refused tries the
    computer's curl. If every way is refused it says so and the headlines
    still run. The company name in the announcements also names the
    headline search when no name is known.
  - The move: Yahoo Finance's chart endpoint for <SYMBOL>.NS (unofficial, can
    lag), the last price against yesterday's close:
    https://query2.finance.yahoo.com/v8/finance/chart/<SYMBOL>.NS?range=1d&interval=5m

Times print in India time (IST). State: trader/state/news.json remembers
what you have seen (30 days), so an item shows once. Offline: --offline DIR
reads google-<SYMBOL>.xml, announcements-<SYMBOL>.json and chart-<SYMBOL>.json
from DIR. The tests use it.

Headlines are leads, not facts: open the story before acting, and treat
nothing here as advice.
"""

import argparse
import datetime as _dt
import email.utils
import gzip
import hashlib
import http.cookiejar
import json
import math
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
import xml.etree.ElementTree as ET

IST = _dt.timedelta(hours=5, minutes=30)  # India Standard Time, UTC+5:30
GNEWS = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en"
CHART = "https://%s.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=5m"
NSE_ANN = "/api/corporate-announcements?index=equities&symbol=%s"   # on www.nseindia.in (or .com)
NSE_ANN_PAGE = "/companies-listing/corporate-filings-announcements"
BROWSER_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/126.0 Safari/537.36")
KEEP_DAYS = 30
MOVE_PCT = 3.0  # a stock this far from yesterday's close is flagged as moving

# NSE announcement subjects that can move a stock the same day: '!' in the output.
IMPORTANT_SUBJECTS = re.compile(
    r"financial result|outcome of board meeting|credit rating|acquisition|amalgamation|merger|"
    r"scheme of arrangement|insolvency|resolution plan|default|change in (?:director|management|"
    r"auditor|kmp)|resignation|cessation|appointment|buy ?back|bonus|split|dividend|fund rais|"
    r"preferential|qualified institutions|rights issue|pledge|fraud|search|raid|delist|"
    r"suspension|order|penalty|award of", re.I)
KEYWORDS = [
    ("earnings", r"\bearnings\b|\bresults?\b|\bQ[1-4]\b|\bprofit\b|\bguidance\b|\bforecast\b|\bEPS\b"),
    ("analyst", r"\bupgrade[sd]?\b|\bdowngrade[sd]?\b|price target|target price|\boutperform\b|"
                r"\bunderperform\b|\brating\b"),
    ("legal", r"\blawsuit\b|\bsued\b|\bprobe\b|\binvestigation\b|\bSEBI order\b|\bpenalty\b|"
              r"\bNCLT\b|\bcourt\b|\bED\b|\braids?\b|\bCCI\b"),
    ("deal", r"\bacqui(?:re|res|red|sition)\b|\bmerger\b|\bamalgamation\b|\btakeover\b|\bdeal\b|"
             r"\bstake\b|\border win\b|\bbags? (?:an? )?order\b|\bblock deal\b|\bbulk deal\b"),
    ("capital", r"\bdividend\b|\bbuy ?back\b|\bbonus\b|\bstock split\b|\brights issue\b|\bQIP\b|"
                r"\bpreferential\b|\bfund rais|\bOFS\b|\boffer for sale\b|\bIPO\b"),
    ("people", r"\bCEO\b|\bCFO\b|\bMD\b|\bchairman\b|\bresign|\bsteps down\b|\bappoint|\bpromoter\b"),
    ("risk", r"\brecall\b|\binsolven|\bbankrupt|\bdefault\b|\bdelist|\bhack|\bbreach\b|\boutage\b|"
             r"\bfraud\b|\bshares? pledged\b|\bpledg(?:e|ed|ing) (?:of )?(?:shares|stake)|\bpromoter pledge"),
    ("halt", r"\b(?:upper|lower) circuit\b|\bsuspend|\bsuspension\b|\bASM\b|\bGSM\b|"
             r"\btrading (?:halt|pause)"),
    ("regulatory", r"\bSEBI\b|\bUSFDA\b|\bFDA\b|\bDCGI\b|\bregulator|\blicen[cs]e\b|"
                   r"\bTRAI\b|\bRBI nod\b|\bnod\b"),
    ("macro", r"\bRBI\b|\brepo rate\b|\bMPC\b|\bCPI\b|\binflation\b|\bGDP\b|\bGST\b|"
              r"\bbudget\b|\bFII\b|\bFPI\b|\bNifty\b|\bSensex\b|\bcrude\b|\brupee\b|\btariffs?\b"),
]


class NewsError(Exception):
    pass


# ---------------------------------------------------------------- time





def to_ist(utc):
    """UTC (naive or aware) -> naive India wall-clock time. IST is UTC+5:30 all year (no DST)."""
    if getattr(utc, "tzinfo", None) is not None and utc.utcoffset() is not None:
        utc = utc - utc.utcoffset()
    return utc.replace(tzinfo=None) + IST


# ---------------------------------------------------------------- inputs

def load_json(path):
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    return None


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


def universe_names(path="trader/universe.txt"):
    """SYMBOL -> company name from the scanner's `SYMBOL|Name` universe file."""
    out = {}
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                sym, _, name = ln.strip().partition("|")
                if sym and name:
                    out[nse_symbol(sym)] = name.strip()
    return out


def watch_from_files(portfolio="trader/portfolio.json", watchlist="trader/watchlist.json",
                     plan="trader/plan.json"):
    """{symbol: name or None}: the scanner's hits, the planned trade and your holdings."""
    out = {}
    wl = load_json(watchlist) or {}
    for h in wl.get("hits", []):
        sym = h.get("symbol") or h.get("ticker")
        if sym:
            out[nse_symbol(sym)] = h.get("name")
    pl = load_json(plan) or {}
    if pl.get("symbol"):
        out.setdefault(nse_symbol(pl["symbol"]), pl.get("name"))
    pf = load_json(portfolio) or {}
    for p in pf.get("positions", []):
        sym = p.get("ticker") or p.get("symbol")
        if sym:
            out[nse_symbol(sym)] = p.get("name") or out.get(nse_symbol(sym))
    return out


def short_name(name):
    """'Reliance Industries Limited' -> 'Reliance Industries': how the press writes it."""
    name = " ".join((name or "").split())
    name = re.sub(r"\s+(?:Limited|Ltd\.?)$", "", name, flags=re.I)
    return name


# ---------------------------------------------------------------- fetching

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


class Fetcher(object):
    def __init__(self, offline=None, pause=0.15):
        self.offline = offline
        self.pause = pause
        self._last = 0.0
        self._nse = None  # NseSession, made on first use

    def _open(self, opener, url, headers):
        gap = time.time() - self._last
        if gap < self.pause:
            time.sleep(self.pause - gap)
        self._last = time.time()
        req = urllib.request.Request(url, headers=dict({"User-Agent": BROWSER_UA,
                                                        "Accept-Encoding": "gzip"}, **headers))
        try:
            with opener.open(req, timeout=30) as resp:
                data = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    data = gzip.decompress(data)
                return data
        except urllib.error.HTTPError as exc:
            raise NewsError("HTTP %s for %s" % (exc.code, url))
        except urllib.error.URLError as exc:
            raise NewsError("could not reach %s: %s" % (url, exc.reason))

    def get(self, url, name, nse=False):
        if self.offline:
            path = os.path.join(self.offline, name)
            if not os.path.isfile(path):
                raise NewsError("offline: no file %s" % path)
            with open(path, "rb") as fh:
                return fh.read()
        if not nse:
            return self._open(urllib.request.build_opener(), url, {})
        if self._nse is None:
            self._nse = NseSession(pause=self.pause)
        try:
            return json.dumps(self._nse.get_json(url, NSE_ANN_PAGE)).encode("utf-8")
        except NseRefused as exc:
            raise NewsError("NSE refused every way in (%s). Open https://www.nseindia.in%s in your "
                            "browser to read them" % (exc, NSE_ANN_PAGE))

    def close(self):
        if self._nse is not None:
            self._nse.close()


# ---------------------------------------------------------------- parsing

def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _text(el, name):
    for c in el.iter():
        if _local(c.tag) == name:
            return (c.text or "").strip()
    return ""


def parse_time(value):
    """RFC 822 (RSS) or ISO 8601 (Atom) -> aware UTC datetime, or None."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        d = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        d = None
    if d is None:
        try:
            d = _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=_dt.timezone.utc)
    return d.astimezone(_dt.timezone.utc)


def parse_rss(data, ticker):
    """Google News RSS -> items. Google ends each title with ' - <Source>'."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise NewsError("RSS for %s is not valid XML: %s" % (ticker, exc))
    out = []
    for it in root.iter("item"):
        title = _text(it, "title")
        source = _text(it, "source")
        if source and title.endswith(" - " + source):
            title = title[:-len(source) - 3].rstrip()
        link = _text(it, "link")
        guid = _text(it, "guid") or link
        summary = re.sub(r"<[^>]+>", " ", _text(it, "description"))
        summary = " ".join(summary.replace("&nbsp;", " ").split())
        out.append({"id": "rss:" + guid, "source": source or "Google News", "kind": "headline",
                    "ticker": ticker, "title": title, "summary": summary,
                    "link": link, "time": parse_time(_text(it, "pubDate"))})
    return out


def ist_text_to_utc(value):
    """'2026-11-19 18:35:25' or '19-Nov-2026 18:35:25' (India time) -> aware UTC, or None."""
    for fmt in ("%Y-%m-%d %H:%M:%S", "%d-%b-%Y %H:%M:%S"):
        try:
            d = _dt.datetime.strptime((value or "").strip(), fmt)
        except ValueError:
            continue
        return (d - IST).replace(tzinfo=_dt.timezone.utc)
    return None


def parse_announcements(data, ticker):
    """NSE corporate-announcements JSON -> items."""
    try:
        rows = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
    except ValueError:
        raise NewsError("NSE announcements for %s are not JSON (NSE may have refused the "
                        "request)" % ticker)
    if isinstance(rows, dict):
        rows = rows.get("data") or []
    if not isinstance(rows, list):
        raise NewsError("NSE announcements for %s: unexpected shape" % ticker)
    out = []
    for r in rows:
        subject = " ".join(str(r.get("desc") or "announcement").split())
        company = short_name(r.get("sm_name")) or ticker
        text = " ".join(str(r.get("attchmntText") or "").split())
        out.append({"id": "nse:%s" % (r.get("seq_id") or r.get("attchmntFile") or subject),
                    "source": "NSE filing", "kind": "filing", "form": subject,
                    "ticker": nse_symbol(r.get("symbol") or ticker),
                    "title": "%s told NSE: %s" % (company, subject), "summary": text,
                    "company": " ".join(str(r.get("sm_name") or "").split()) or None,
                    "important": bool(IMPORTANT_SUBJECTS.search(subject)),
                    "link": r.get("attchmntFile") or "",
                    "time": ist_text_to_utc(r.get("sort_date")) or ist_text_to_utc(r.get("an_dt"))})
    return out


def parse_chart(data, ticker):
    """Yahoo chart JSON -> {"ticker", "price", "prev_close", "pct", "time"} or raise."""
    try:
        doc = json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
        meta = doc["chart"]["result"][0]["meta"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise NewsError("chart for %s is not usable" % ticker)
    price = meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    if not price or not prev:
        raise NewsError("chart for %s has no price" % ticker)
    when = meta.get("regularMarketTime")
    return {"ticker": ticker, "price": round(float(price), 2), "prev_close": round(float(prev), 2),
            "pct": round((float(price) / float(prev) - 1) * 100, 2),
            "time": _dt.datetime.fromtimestamp(when, _dt.timezone.utc) if when else None}


def collect_moves(fetcher, watch, errors=None):
    errors = [] if errors is None else errors
    out = []
    for t in sorted(watch):
        name = "chart-%s.json" % t
        try:
            try:
                data = fetcher.get(CHART % ("query2", yahoo_symbol(t)), name)
            except NewsError as exc:
                if fetcher.offline or not re.search(r"HTTP (429|5\d\d)", str(exc)):
                    raise
                data = fetcher.get(CHART % ("query1", yahoo_symbol(t)), name)
            out.append(parse_chart(data, t))
        except NewsError as exc:
            if not (fetcher.offline and "no file" in str(exc)):
                errors.append("price for %s: %s" % (t, exc))
    return out


def mention_patterns(watch):
    pats = {}
    for t, name in watch.items():
        sym = re.escape(t)
        alts = [r"\(%s\)" % sym, r"\b(?:NSE|BSE)\s*:\s*%s\b" % sym]
        if len(t) >= 3 and t.isalpha():
            alts.append(r"(?<![\w&-])%s(?![\w&-])" % sym)  # the bare symbol, in capitals
        name = short_name(name)
        if name and len(name) >= 4:
            alts.append(r"\b%s\b" % re.escape(name).replace(r"\ ", r"[\s-]"))
        pats[t] = re.compile("|".join(alts))
    return pats


def tag(items, watch):
    """Which of your symbols each item touches, and why it matters."""
    pats = mention_patterns(watch)
    for it in items:
        hay = "%s %s" % (it["title"], it.get("summary") or "")
        touches = {it["ticker"]} if it["ticker"] in watch else set()
        for t, rx in pats.items():
            if rx.search(hay):
                touches.add(t)
        it["touches"] = sorted(touches)
        it["tags"] = [label for label, rx in KEYWORDS if re.search(rx, hay, re.I)]
        if it["kind"] == "filing" and re.search(r"financial result|outcome of board", it.get("form", ""), re.I) \
                and "earnings" not in it["tags"]:
            it["tags"].insert(0, "earnings")
    return items


def dedupe(items):
    """One item per story: same id, or same link, or same title the same day."""
    seen, out = {}, []
    for it in items:
        keys = [it["id"], it["link"],
                "%s|%s" % (re.sub(r"\W+", " ", it["title"].lower()).strip(),
                           it["time"].date() if it["time"] else "")]
        hit = next((seen[k] for k in keys if k and k in seen), None)
        if hit is not None:
            for t in it.get("touches", []):
                if t not in hit["touches"]:
                    hit["touches"].append(t)
            hit["touches"].sort()
            continue
        for k in keys:
            if k:
                seen[k] = it
        out.append(it)
    return out


def fingerprint(it):
    return hashlib.sha1(it["id"].encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- the check

def news_query(sym, name, hours=48):
    """The Google News search for one stock: the company name if known, else the symbol."""
    days = max(1, int(math.ceil(hours / 24.0)))
    name = short_name(name)
    q = '"%s"' % name if name else '"%s" NSE' % sym
    return urllib.parse.quote_plus("%s when:%dd" % (q, days))


def collect(fetcher, watch, nse=True, hours=48, errors=None):
    """NSE announcements first (their company name also names the headline search when the
    symbol has none), then Google News."""
    errors = [] if errors is None else errors
    items = []
    if nse:
        for t in sorted(watch):
            try:
                data = fetcher.get(NSE_ANN % urllib.parse.quote(t), "announcements-%s.json" % t, nse=True)
                rows = parse_announcements(data, t)
                items += rows
                if not watch.get(t):
                    named = next((r for r in rows if r.get("company")), None)
                    if named:
                        watch[t] = named["company"]
            except NewsError as exc:
                if not (fetcher.offline and "no file" in str(exc)):
                    errors.append("NSE announcements for %s: %s" % (t, exc))
    for t in sorted(watch):
        try:
            items += parse_rss(fetcher.get(GNEWS % news_query(t, watch[t], hours),
                                           "google-%s.xml" % t), t)
        except NewsError as exc:
            errors.append("headlines for %s: %s" % (t, exc))
    return items


def select(items, state, now, hours=48, show_all=False):
    """Items within the window; only unseen ones unless show_all."""
    seen = state.setdefault("seen", {})
    cutoff = now - _dt.timedelta(hours=hours)
    ahead = now + _dt.timedelta(minutes=10)  # a pinned --now: nothing from after it
    out = []
    for it in items:
        if it["time"] is not None and (it["time"] < cutoff or it["time"] > ahead):
            continue
        fp = fingerprint(it)
        it["new"] = fp not in seen
        if it["new"] or show_all:
            out.append(it)
    out.sort(key=lambda i: (i["time"] or now), reverse=True)
    return out


def remember(items, state, now):
    seen = state.setdefault("seen", {})
    stamp = now.isoformat()
    for it in items:
        seen.setdefault(fingerprint(it), stamp)
    cutoff = (now - _dt.timedelta(days=KEEP_DAYS)).isoformat()
    state["seen"] = {k: v for k, v in seen.items() if v >= cutoff}
    state["last_check"] = stamp


def render_moves(moves, move_pct=MOVE_PCT):
    out = []
    for m in moves:
        flag = "MOVING" if abs(m["pct"]) >= move_pct else ""
        when = (" at %s IST" % to_ist(m["time"]).strftime("%H:%M")) if m.get("time") else ""
        out.append("%-10s Rs %s %+.2f%% vs yesterday's close Rs %s%s  %s" % (
            m["ticker"], "{:,.2f}".format(m["price"]), m["pct"], "{:,.2f}".format(m["prev_close"]),
            when, flag))
    return out


def render(items, errors, now, moves=None, move_pct=MOVE_PCT):
    out = render_moves(moves or [], move_pct)
    if out:
        out.append("")
    if not items:
        out.append("Nothing new.")
    for it in items:
        when = to_ist(it["time"]).strftime("%Y-%m-%d %H:%M IST") if it["time"] else "time unknown"
        mark = "!" if it.get("important") else " "
        who = ",".join(it["touches"]) or it["ticker"]
        out.append("%s %s  %-11s %-15s %s" % (mark, when, who, it["source"][:15], it["title"]))
        extra = []
        if it["tags"]:
            extra.append("tags: " + ", ".join(it["tags"]))
        extra.append(it["link"])
        out.append("      " + "  ".join(extra))
    for e in errors:
        out.append("note: %s" % e)
    out.append("Checked %s. Headlines are leads, not facts; open the story before acting. "
               "Not financial advice." % to_ist(now).strftime("%Y-%m-%d %H:%M IST"))
    return "\n".join(out) + "\n"


def _json_ready(items):
    out = []
    for it in items:
        d = dict(it)
        d["time"] = it["time"].isoformat() if it["time"] else None
        out.append(d)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tickers", nargs="*", help="NSE symbols; default: watchlist + plan + portfolio")
    ap.add_argument("--portfolio", default="trader/portfolio.json")
    ap.add_argument("--watchlist", default="trader/watchlist.json")
    ap.add_argument("--plan", default="trader/plan.json")
    ap.add_argument("--universe", default="trader/universe.txt", help="SYMBOL|Name lines, for names")
    ap.add_argument("--state", default="trader/state/news.json")
    ap.add_argument("--hours", type=float, default=48, help="ignore items older than this")
    ap.add_argument("--all", action="store_true", help="show seen items too")
    ap.add_argument("--no-nse", action="store_true", help="headlines only, no NSE announcements")
    ap.add_argument("--no-moves", action="store_true", help="skip the price line per symbol")
    ap.add_argument("--move-pct", type=float, default=MOVE_PCT, help="flag a move this big (percent)")
    ap.add_argument("--offline", metavar="DIR")
    ap.add_argument("--now", help="ISO time, for reproducible runs")
    ap.add_argument("--dry-run", action="store_true", help="do not update the state file")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    known = watch_from_files(args.portfolio, args.watchlist, args.plan)
    if args.tickers:
        watch = {nse_symbol(t): known.get(nse_symbol(t)) for t in args.tickers}
    else:
        watch = known
    if not watch:
        print("news: no symbols. Pass --tickers, or run /trader-scanner first (it writes "
              "trader/watchlist.json).", file=sys.stderr)
        return 2
    names = universe_names(args.universe)
    watch = {t: (n or names.get(t)) for t, n in watch.items()}
    now = parse_time(args.now) if args.now else _dt.datetime.now(_dt.timezone.utc)
    state = load_json(args.state) or {}
    state.pop("ciks", None)
    errors = []
    fetcher = Fetcher(offline=args.offline)
    items = collect(fetcher, watch, nse=not args.no_nse, hours=args.hours, errors=errors)
    items = dedupe(tag(items, watch))
    shown = select(items, state, now, hours=args.hours, show_all=args.all)
    moves = [] if args.no_moves else collect_moves(fetcher, watch, errors)
    fetcher.close()
    if args.json:
        mv = [dict(m, time=m["time"].isoformat() if m.get("time") else None,
                   moving=abs(m["pct"]) >= args.move_pct) for m in moves]
        print(json.dumps({"checked": now.isoformat(), "moves": mv, "items": _json_ready(shown),
                          "notes": errors}, indent=2))
    else:
        sys.stdout.write(render(shown, errors, now, moves, args.move_pct))
    if not args.dry_run:
        remember(items, state, now)
        folder = os.path.dirname(args.state)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with open(args.state, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)
            fh.write("\n")
    return 0 if any(i["new"] for i in shown) else 1


if __name__ == "__main__":
    sys.exit(main())
