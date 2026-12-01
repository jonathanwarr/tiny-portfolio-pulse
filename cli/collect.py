"""
Portfolio Pulse — Step 1: Collect
---------------------------------
Pulls recent public customer chatter about Tiny portfolio companies into one file: raw.json

Sources:
  1. Apple App Store reviews (public RSS JSON feed, no login)
  2. Reddit posts (public JSON search, no login)

Run it:   python3 collect.py
Output:   raw.json  (every item tagged with company, source, date, text)

Uses only the Python standard library, so there's nothing to install.
"""

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

# ---------------------------------------------------------------------------
# CONFIG — the only part you should need to edit
# ---------------------------------------------------------------------------

DAYS_BACK = 30           # how far back to look
APP_STORE_PAGES = 3      # 50 reviews per page, Apple serves max 10 pages
COUNTRY = "us"           # App Store storefront

# Words that signal someone is talking about the PRODUCT, not just the topic.
# (r/Letterboxd is mostly film talk; we only want app/product feedback.)
PRODUCT_TERMS = ["app", "ads", "pro", "bug", "update", "feature", "subscription", "price", "crash"]

COMPANIES = [
    {
        "name": "Letterboxd",
        "app_store_ids": ["1054271011"],
        # mode "search_sub": search inside a subreddit for product terms
        "reddit": {"mode": "search_sub", "subreddit": "Letterboxd", "terms": PRODUCT_TERMS},
    },
    {
        "name": "Serato",
        "app_store_ids": ["6754231707"],  # Serato DJ for iOS
        # r/Serato is already about the product, so take all new posts
        "reddit": {"mode": "listing", "subreddit": "Serato"},
    },
    {
        "name": "AeroPress",
        "app_store_ids": [],
        "reddit": {"mode": "listing", "subreddit": "AeroPress"},
    },
    {
        "name": "Dribbble",
        "app_store_ids": [],
        # mode "search_all": search all of Reddit for the brand name
        "reddit": {"mode": "search_all", "query": "dribbble"},
    },
    {
        "name": "Creative Market",
        "app_store_ids": [],
        "reddit": {"mode": "search_all", "query": '"creative market"'},
    },
]

USER_AGENT = "portfolio-pulse/0.1 (demo; contact via GitHub)"
CUTOFF = datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_json(url):
    """Fetch a URL and return parsed JSON. Raises on HTTP/network errors."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def is_recent(dt):
    return dt >= CUTOFF


# ---------------------------------------------------------------------------
# Source 1: App Store
# ---------------------------------------------------------------------------

def parse_app_store_feed(data, company, app_id):
    """Turn one page of Apple's review feed into our standard item shape."""
    entries = data.get("feed", {}).get("entry", [])
    if isinstance(entries, dict):      # Apple returns a dict when there's only one entry
        entries = [entries]

    items = []
    for e in entries:
        if "im:rating" not in e:       # skip the app-info entry older feeds put first
            continue
        dt = datetime.fromisoformat(e["updated"]["label"])
        items.append({
            "company": company,
            "source": "app_store",
            "id": f"as-{e['id']['label']}",
            "date": dt.astimezone(timezone.utc).isoformat(),
            "rating": int(e["im:rating"]["label"]),
            "title": e.get("title", {}).get("label", ""),
            "text": e.get("content", {}).get("label", ""),
            "version": e.get("im:version", {}).get("label", ""),
            "url": f"https://apps.apple.com/{COUNTRY}/app/id{app_id}",
        })
    return items


def fetch_app_store(company, app_id):
    items = []
    for page in range(1, APP_STORE_PAGES + 1):
        url = (f"https://itunes.apple.com/{COUNTRY}/rss/customerreviews/"
               f"page={page}/id={app_id}/sortby=mostrecent/json")
        page_items = parse_app_store_feed(get_json(url), company, app_id)
        if not page_items:
            break
        items.extend(page_items)
        # newest-first feed: once a page dips past the cutoff, stop paging
        if not is_recent(datetime.fromisoformat(page_items[-1]["date"])):
            break
        time.sleep(1)
    return [i for i in items if is_recent(datetime.fromisoformat(i["date"]))]


# ---------------------------------------------------------------------------
# Source 2: Reddit
# ---------------------------------------------------------------------------

def reddit_url(cfg):
    if cfg["mode"] == "listing":
        return f"https://www.reddit.com/r/{cfg['subreddit']}/new.json?limit=100"
    if cfg["mode"] == "search_sub":
        q = " OR ".join(cfg["terms"])
        params = {"q": q, "restrict_sr": 1, "sort": "new", "t": "month", "limit": 100}
        return f"https://www.reddit.com/r/{cfg['subreddit']}/search.json?" + urllib.parse.urlencode(params)
    if cfg["mode"] == "search_all":
        params = {"q": cfg["query"], "sort": "new", "t": "month", "limit": 100}
        return "https://www.reddit.com/search.json?" + urllib.parse.urlencode(params)
    raise ValueError(f"Unknown reddit mode: {cfg['mode']}")


def parse_reddit(data, company):
    items = []
    for child in data.get("data", {}).get("children", []):
        p = child.get("data", {})
        dt = datetime.fromtimestamp(p["created_utc"], tz=timezone.utc)
        if not is_recent(dt):
            continue
        items.append({
            "company": company,
            "source": "reddit",
            "id": f"rd-{p['id']}",
            "date": dt.isoformat(),
            "rating": None,
            "title": p.get("title", ""),
            "text": p.get("selftext") or "",
            "score": p.get("score", 0),
            "comments": p.get("num_comments", 0),
            "subreddit": p.get("subreddit", ""),
            "url": "https://www.reddit.com" + p.get("permalink", ""),
        })
    return items


def fetch_reddit(company, cfg):
    return parse_reddit(get_json(reddit_url(cfg)), company)


# Reddit blocks most scripts that aren't logged in (HTTP 403).
# Fallback: reddit_firecrawl.json, a snapshot pulled through Firecrawl's
# Reddit data providers, already in the same item shape as above.
REDDIT_FALLBACK_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                    "..", "api", "data", "reddit_firecrawl.json")


def load_reddit_fallback(company):
    try:
        with open(REDDIT_FALLBACK_FILE, encoding="utf-8") as f:
            snapshot = json.load(f)
    except FileNotFoundError:
        return None
    return [i for i in snapshot["items"]
            if i["company"] == company and is_recent(datetime.fromisoformat(i["date"]))]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    all_items, errors = [], []

    for c in COMPANIES:
        name = c["name"]

        for app_id in c["app_store_ids"]:
            try:
                got = fetch_app_store(name, app_id)
                all_items.extend(got)
                print(f"  {name:<16} app_store  {len(got):>4} items")
            except Exception as ex:
                errors.append({"company": name, "source": "app_store", "error": str(ex)})
                print(f"  {name:<16} app_store  FAILED ({ex})")

        try:
            got = fetch_reddit(name, c["reddit"])
            all_items.extend(got)
            print(f"  {name:<16} reddit     {len(got):>4} items")
        except Exception as ex:
            fallback = load_reddit_fallback(name)
            if fallback is not None:
                all_items.extend(fallback)
                print(f"  {name:<16} reddit     {len(fallback):>4} items (live blocked, used Reddit snapshot)")
            else:
                errors.append({"company": name, "source": "reddit", "error": str(ex)})
                print(f"  {name:<16} reddit     FAILED ({ex})")
        time.sleep(2)   # be polite to Reddit

    # Drop duplicates: the same post cross-posted to several subreddits shows up
    # more than once, sometimes with small title edits. Match on the post body
    # (first 150 letters/digits) when there is one, otherwise on the title.
    def dedupe_key(i):
        body = "".join(ch for ch in (i.get("text") or "").lower() if ch.isalnum())[:150]
        title = "".join(ch for ch in i["title"].lower() if ch.isalnum())
        return (i["company"], body if len(body) >= 60 else title)

    seen, deduped = set(), []
    for i in all_items:
        key = dedupe_key(i)
        if i["source"] == "reddit" and key in seen:
            continue
        seen.add(key)
        deduped.append(i)
    if len(deduped) < len(all_items):
        print(f"\n  Removed {len(all_items) - len(deduped)} duplicate cross-posts")
    all_items = deduped

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": DAYS_BACK,
        "item_count": len(all_items),
        "errors": errors,
        "items": all_items,
    }
    with open("raw.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

    print(f"\nSaved {len(all_items)} items to raw.json ({len(errors)} source errors)")


if __name__ == "__main__":
    main()