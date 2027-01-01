"""News ingestion.

Source: Google News RSS, queried per beat with an explicit day window, so we get
*that day's* headlines with the outlet name and publication time.  Each item's
Google News link is decoded to the publisher URL, and the publisher page is
fetched for the article text.  Nothing here needs an API key or an account.

What one news day gives us:
  headline  -> the article title, seen by every persona
  article   -> the publisher's text, read only by personas whose beat it is

Everything is cached under cache/news/<date>.json, so a run is reproducible and
can be replayed offline.
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(ROOT, "cache", "news")
UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/121.0 Safari/537.36"
)
IST = timezone(timedelta(hours=5, minutes=30))

# One query per beat.  The brief's three personas map to three beats.
BEATS = {
    "sports": {
        "query": '(cricket OR football OR tennis OR "test match" OR basketball OR '
                 'olympics OR "premier league" OR "world cup" OR badminton OR hockey)',
        "hint": r"cricket|football|tennis|match|basketball|olympic|league|cup|"
                r"batsman|bowler|wicket|goal|coach|athlete|badminton|hockey|f1|grand prix",
    },
    "entertainment": {
        "query": '(film OR movie OR album OR music OR actor OR actress OR '
                 '"box office" OR series OR concert OR celebrity OR trailer)',
        "hint": r"film|movie|album|music|actor|actress|box office|series|concert|"
                r"celebrity|trailer|song|singer|director|netflix|show|star",
    },
    "current_affairs": {
        "query": '(election OR parliament OR minister OR economy OR budget OR '
                 'policy OR summit OR court OR "stock market" OR startup OR chip OR ai)',
        "hint": r"election|parliament|minister|economy|budget|policy|summit|court|"
                r"market|stock|startup|chip|government|president|prime|bill|bank|"
                r"trade|tariff|ai\b|technology|company",
    },
}

MAX_PER_BEAT = 10
MAX_BODIES = 26


def _get(url: str, timeout: int = 20, data: bytes | None = None, headers: dict | None = None) -> str:
    h = {"User-Agent": UA, "Accept-Language": "en-IN,en;q=0.9"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h, data=data)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _clean(s: str) -> str:
    s = s.replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"')
    s = s.replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">")
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _gn_search(query: str, after: str, before: str, retries: int = 3) -> str:
    q = f"{query} after:{after} before:{before}"
    url = (
        "https://news.google.com/rss/search?q="
        + urllib.parse.quote(q)
        + "&hl=en-IN&gl=IN&ceid=IN:en"
    )
    for attempt in range(retries):
        try:
            return _get(url, timeout=25)
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 503) and attempt < retries - 1:
                time.sleep(20 * (attempt + 1))
                continue
            raise
        except Exception:
            if attempt < retries - 1:
                time.sleep(5)
                continue
            raise
    raise RuntimeError("unreachable")


def _rss_items(xml: str) -> list[dict]:
    out = []
    for raw in re.findall(r"<item>(.*?)</item>", xml, re.S):
        title = re.search(r"<title>(.*?)</title>", raw, re.S)
        link = re.search(r"<link>(.*?)</link>", raw, re.S)
        pub = re.search(r"<pubDate>(.*?)</pubDate>", raw, re.S)
        src = re.search(r'<source url="(.*?)">(.*?)</source>', raw, re.S)
        if not (title and link):
            continue
        # Google News appends " - Outlet" to every title.
        t = _clean(title.group(1))
        outlet = _clean(src.group(2)) if src else ""
        if outlet and t.endswith(" - " + outlet):
            t = t[: -(len(outlet) + 3)].strip()
        out.append(
            {
                "title": t,
                "gn_url": _clean(link.group(1)),
                "pub": _clean(pub.group(1)) if pub else "",
                "outlet": outlet,
                "outlet_url": _clean(src.group(1)) if src else "",
            }
        )
    return out


def _pub_dt(pub: str) -> datetime | None:
    for fmt in ("%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S %z"):
        try:
            dt = datetime.strptime(pub, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            continue
    return None


def _decode_publisher(gn_url: str) -> str:
    """Google News article links are opaque ids; decode to the publisher URL."""
    try:
        html = _get(gn_url, timeout=20)
        sg = re.search(r'data-n-a-sg="([^"]+)"', html)
        ts = re.search(r'data-n-a-ts="([^"]+)"', html)
        if not (sg and ts):
            return ""
        aid = gn_url.split("/articles/")[1].split("?")[0]
        payload = [
            "garturlreq",
            [["X", "X", ["X", "X"], None, None, 1, 1, "IN:en", None, 1, None, None, None, None, None, 0, 1],
             "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
            aid,
            ts.group(1),
            sg.group(1),
        ]
        freq = [[["Fbv4je", json.dumps(payload), None, "generic"]]]
        body = urllib.parse.urlencode({"f.req": json.dumps(freq)}).encode()
        resp = _get(
            "https://news.google.com/_/DotsSplashUi/data/batchexecute",
            timeout=20,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
        )
        found = re.findall(r'https?://(?!news\.google)[^"\\\s]+', resp)
        return found[0] if found else ""
    except Exception:
        return ""


def _article_text(html: str) -> str:
    try:
        import trafilatura

        out = trafilatura.extract(html, include_comments=False, include_tables=False)
        if out and len(out) > 300:
            return re.sub(r"\s+", " ", out).strip()
    except Exception:
        pass
    html = re.sub(r"(?is)<(script|style|nav|footer|header|aside|form|figure)[^>]*>.*?</\1>", " ", html)
    paras = re.findall(r"(?is)<p[^>]*>(.*?)</p>", html)
    text = " ".join(_clean(p) for p in paras)
    return re.sub(r"\s+", " ", text).strip()


def _sentence_split(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"'(])", text)
    return [p.strip() for p in parts if len(p.strip()) > 30]


def _enrich(item: dict) -> dict:
    """Resolve the publisher URL and read the article."""
    item["body"] = ""
    item["body_ok"] = False
    url = _decode_publisher(item["gn_url"])
    if not url:
        item["url"] = item["gn_url"]
        return item
    item["url"] = url
    try:
        html = _get(url, timeout=15)
        text = _article_text(html)
        if len(text) > 300:
            item["body"] = text[:6000]
            item["body_ok"] = True
    except Exception as exc:
        item["body_error"] = type(exc).__name__
    return item


def _looks_like_headline(title: str, hint: str) -> bool:
    words = re.findall(r"[A-Za-z]{2,}", title)
    if len(words) < 5 or len(title) < 28:
        return False
    if len(title) > 160:
        return False
    # Aggregator junk: "Site Name | Weather , news , sports"
    if title.count(" , ") >= 2:
        return False
    return bool(re.search(hint, title, re.I))


def fetch_day(date: str, refresh: bool = False) -> dict:
    """Fetch one news day (Asia/Kolkata day boundaries)."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    path = os.path.join(CACHE_DIR, f"{date}.json")
    if os.path.exists(path) and not refresh:
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    day = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=IST)
    after = (day - timedelta(days=1)).strftime("%Y-%m-%d")
    before = (day + timedelta(days=1)).strftime("%Y-%m-%d")

    items: list[dict] = []
    seen: set[str] = set()
    for beat, cfg in BEATS.items():
        try:
            xml = _gn_search(cfg["query"], after, before)
        except Exception as exc:
            print(f"  ! {date} {beat}: search failed ({exc})")
            continue
        kept = 0
        for raw in _rss_items(xml):
            dt = _pub_dt(raw["pub"])
            if not dt or not (day <= dt < day + timedelta(days=1)):
                continue
            if not _looks_like_headline(raw["title"], cfg["hint"]):
                continue
            key = re.sub(r"[^a-z0-9]", "", raw["title"].lower())[:60]
            if key in seen:
                continue
            seen.add(key)
            items.append(
                {
                    "beat": beat,
                    "topic": beat,
                    "title": raw["title"],
                    "outlet": raw["outlet"],
                    "gn_url": raw["gn_url"],
                    "published": date,
                    "published_utc": dt.isoformat(),
                }
            )
            kept += 1
            if kept >= MAX_PER_BEAT:
                break
        time.sleep(3)  # be polite to the news index

    for item in items[:MAX_BODIES]:
        _enrich(item)
    for item in items:
        item.setdefault("url", item["gn_url"])
        item.setdefault("body", "")
        item.setdefault("body_ok", False)

    payload = {
        "date": date,
        "source": "Google News RSS (hl=en-IN, gl=IN), day window %s..%s IST" % (date, date),
        "items": items,
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1, ensure_ascii=False)
    return payload


def load_day(date: str) -> dict:
    with open(os.path.join(CACHE_DIR, f"{date}.json"), encoding="utf-8") as f:
        return json.load(f)


if __name__ == "__main__":
    import sys

    for d in sys.argv[1:] or ["2026-12-28"]:
        day = fetch_day(d, refresh=True)
        per_beat = {}
        for it in day["items"]:
            per_beat.setdefault(it["beat"], []).append(it)
        print(f"{d}: {len(day['items'])} items")
        for beat, its in per_beat.items():
            print(f"  {beat}: {len(its)} ({sum(1 for i in its if i['body_ok'])} with article text)")
            for i in its[:4]:
                print(f"    - {i['outlet'][:18]:18} | {i['title'][:70]} | body={'Y' if i['body_ok'] else 'n'}")
