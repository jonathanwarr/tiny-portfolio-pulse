"""
Portfolio Pulse — shared logic for the web app.
Same pipeline as collect.py + analyze.py, packaged as functions the API calls.
(Files starting with "_" in /api are not turned into URLs by Vercel.)
"""

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")

MODEL = "claude-sonnet-5-5"
API_URL = "https://api.anthropic.com/v1/messages"
DAYS_BACK = 30
APP_STORE_PAGES = 3
COUNTRY = "us"
MAX_TEXT_CHARS = 500
MAX_ITEMS = 120           # cap what one run sends to Claude
USER_AGENT = "portfolio-pulse/0.2"

ACT_MIN_ITEMS, ACT_MIN_SHARE, ACT_LOW_RATING, WATCH_MIN_ITEMS = 5, 0.25, 2.5, 3
RULES = {"act_min_items": ACT_MIN_ITEMS, "act_min_share": ACT_MIN_SHARE,
         "act_low_rating": ACT_LOW_RATING, "watch_min_items": WATCH_MIN_ITEMS}

# The Tiny portfolio companies the demo knows about.
COMPANIES = {
    "Letterboxd":      {"app_store_ids": ["1054271011"]},
    "Serato":          {"app_store_ids": ["6754231707"]},
    "AeroPress":       {"app_store_ids": []},
    "Dribbble":        {"app_store_ids": []},
    "Creative Market": {"app_store_ids": []},
}


class PulseError(Exception):
    """An error safe to show the user."""


# ---------------------------------------------------------------------------
# Collect
# ---------------------------------------------------------------------------

def _cutoff():
    return datetime.now(timezone.utc) - timedelta(days=DAYS_BACK)


def _get_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_app_store_id(text):
    """Accepts an apps.apple.com link or a bare numeric id."""
    text = (text or "").strip()
    m = re.search(r"id(\d{6,12})", text) or re.fullmatch(r"(\d{6,12})", text)
    if not m:
        raise PulseError("That doesn't look like an App Store link. Paste a link like https://apps.apple.com/us/app/name/id123456789")
    return m.group(1)


def app_store_name(app_id):
    try:
        res = _get_json(f"https://itunes.apple.com/lookup?id={app_id}&country={COUNTRY}")
        if res.get("results"):
            return res["results"][0].get("trackName") or f"App {app_id}"
    except Exception:
        pass
    raise PulseError(f"Couldn't find an App Store app with id {app_id}.")


def fetch_app_store(company, app_id):
    cutoff, items = _cutoff(), []
    for page in range(1, APP_STORE_PAGES + 1):
        url = (f"https://itunes.apple.com/{COUNTRY}/rss/customerreviews/"
               f"page={page}/id={app_id}/sortby=mostrecent/json")
        entries = _get_json(url).get("feed", {}).get("entry", [])
        if isinstance(entries, dict):
            entries = [entries]
        page_items = []
        for e in entries:
            if "im:rating" not in e:
                continue
            dt = datetime.fromisoformat(e["updated"]["label"]).astimezone(timezone.utc)
            page_items.append({
                "company": company, "source": "app_store", "id": f"as-{e['id']['label']}",
                "date": dt.isoformat(), "rating": int(e["im:rating"]["label"]),
                "title": e.get("title", {}).get("label", ""),
                "text": e.get("content", {}).get("label", ""),
                "url": f"https://apps.apple.com/{COUNTRY}/app/id{app_id}",
            })
        if not page_items:
            break
        items.extend(page_items)
        if datetime.fromisoformat(page_items[-1]["date"]) < cutoff:
            break
    return [i for i in items if datetime.fromisoformat(i["date"]) >= cutoff]


def load_reddit_snapshot(company):
    """Reddit blocks scripts that aren't logged in; we use a snapshot pulled through Firecrawl."""
    path = os.path.join(DATA_DIR, "reddit_firecrawl.json")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        snap = json.load(f)
    # The snapshot is a point-in-time pull, so don't apply the rolling cutoff to it.
    return [i for i in snap["items"] if i["company"] == company]


def dedupe(items):
    def key(i):
        body = "".join(ch for ch in (i.get("text") or "").lower() if ch.isalnum())[:150]
        title = "".join(ch for ch in i["title"].lower() if ch.isalnum())
        return body if len(body) >= 60 else title
    seen, out = set(), []
    for i in items:
        k = key(i)
        if i["source"] == "reddit" and k in seen:
            continue
        seen.add(k)
        out.append(i)
    return out


def collect(company=None, app_store_url=None):
    """Returns (display_name, items, notes)."""
    notes = []
    if app_store_url:
        app_id = parse_app_store_id(app_store_url)
        name = app_store_name(app_id)
        items = fetch_app_store(name, app_id)
        notes.append("App Store reviews only (custom app)")
        return name, items, notes

    if company not in COMPANIES:
        raise PulseError(f"Unknown company: {company}")
    items = []
    for app_id in COMPANIES[company]["app_store_ids"]:
        try:
            items += fetch_app_store(company, app_id)
        except Exception:
            notes.append("App Store fetch failed")
    reddit = load_reddit_snapshot(company)
    if reddit:
        notes.append("Reddit from Firecrawl snapshot")
    items += reddit
    return company, dedupe(items), notes


# ---------------------------------------------------------------------------
# Analyze
# ---------------------------------------------------------------------------

PROMPT = """You are an operator reviewing public customer feedback for {company}, \
a company owned by Tiny (a long-term holding company). Below are {n} recent items \
from the App Store and Reddit, from the last {days} days.

Your job:
1. Decide which items are actually about {company}'s product, service or business \
(relevant) and which are not (e.g. general film talk, self-promotion of other apps, \
unrelated uses of the word).
2. Group the RELEVANT items into at most 5 themes. Each theme has a short name, a \
sentiment (negative, positive or mixed), a one-sentence summary, and the ids of the \
items that belong to it. An item can belong to at most one theme. Each theme must \
be ONE specific issue or topic. Do not create catch-all themes that bundle unrelated \
things (e.g. "feature requests and value questions"). Leave an item out of every \
theme rather than force it into a vague one.
3. For the most important theme, pick ONE representative quote. Copy it EXACTLY, \
word for word, from an item's title or text (max 25 words), and give that item's id.
4. Suggest ONE concrete action the company's operator could take this week, but \
only if a theme with at least 3 items justifies it, and base the action on that \
theme. If nothing does, the action must be exactly: \
"No action needed this week; keep monitoring."

Respond with JSON only, no prose, in exactly this shape:
{{
  "relevant_ids": ["..."],
  "themes": [
    {{"name": "...", "sentiment": "negative|positive|mixed", "summary": "...", "item_ids": ["..."]}}
  ],
  "quote": {{"text": "...", "item_id": "..."}},
  "action": "..."
}}

ITEMS:
{items}
"""


def call_claude(prompt):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise PulseError("The server has no ANTHROPIC_API_KEY set.")
    body = json.dumps({"model": MODEL, "max_tokens": 4000,
                       "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, headers={
        "x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise PulseError(f"Claude API error {e.code}. Check the API key and credit balance.")
    return "".join(b.get("text", "") for b in data["content"])


def _parse_json(text):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    return json.loads(text)


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def _verify_quote(quote, by_id):
    if not quote or quote.get("item_id") not in by_id:
        return None
    item = by_id[quote["item_id"]]
    if _norm(quote.get("text")) and _norm(quote["text"]) in _norm(item["title"] + " " + (item.get("text") or "")):
        return {"text": quote["text"], "item_id": item["id"], "source": item["source"],
                "url": item.get("url"), "rating": item.get("rating")}
    return None


def _status(themes, relevant_count, ratings):
    avg = round(sum(ratings) / len(ratings), 2) if ratings else None
    neg = [t for t in themes if t["sentiment"] == "negative"]
    top = max(neg, key=lambda t: t["count"], default=None)
    if top and top["count"] >= ACT_MIN_ITEMS and relevant_count and top["count"] / relevant_count >= ACT_MIN_SHARE:
        return "Act", f'"{top["name"]}" makes up {top["count"]} of {relevant_count} relevant posts and reviews'
    if avg is not None and len(ratings) >= 10 and avg <= ACT_LOW_RATING:
        return "Act", f"App Store rating is {avg}★ across {len(ratings)} reviews, at or below the {ACT_LOW_RATING}★ line"
    if top and top["count"] >= WATCH_MIN_ITEMS:
        return "Watch", f'"{top["name"]}" came up {top["count"]} times'
    return "Quiet", "No complaint big enough to act on"


def analyze(company, items):
    if not items:
        raise PulseError(f"No reviews or posts found for {company} in the last {DAYS_BACK} days.")
    items = sorted(items, key=lambda i: i["date"], reverse=True)[:MAX_ITEMS]
    by_id = {i["id"]: i for i in items}
    compact = [{"id": i["id"], "source": i["source"], "date": i["date"][:10], "rating": i.get("rating"),
                "title": i["title"], "text": (i.get("text") or "")[:MAX_TEXT_CHARS]} for i in items]
    prompt = PROMPT.format(company=company, n=len(items), days=DAYS_BACK,
                           items=json.dumps(compact, ensure_ascii=False))
    try:
        result = _parse_json(call_claude(prompt))
    except (json.JSONDecodeError, KeyError):
        raise PulseError("Claude's reply couldn't be read. Try running it again.")

    relevant = [by_id[x] for x in result.get("relevant_ids", []) if x in by_id]
    themes = []
    for t in result.get("themes", []):
        ids = [x for x in t.get("item_ids", []) if x in by_id]
        themes.append({"name": t.get("name", ""), "sentiment": t.get("sentiment", "mixed"),
                       "summary": t.get("summary", ""), "count": len(ids), "item_ids": ids})
    themes.sort(key=lambda t: t["count"], reverse=True)
    ratings = [i["rating"] for i in relevant if i["source"] == "app_store" and i.get("rating")]
    now = datetime.now(timezone.utc)
    status, reason = _status(themes, len(relevant), ratings)
    return {
        "company": company, "status": status, "status_reason": reason,
        "stats": {
            "items_collected": len(items), "items_relevant": len(relevant),
            "relevant_last_7_days": sum(1 for i in relevant if datetime.fromisoformat(i["date"]) >= now - timedelta(days=7)),
            "app_store_reviews": len(ratings),
            "reddit_posts": sum(1 for i in relevant if i["source"] == "reddit"),
            "app_store_avg_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "app_store_low_star_share": round(sum(1 for r in ratings if r <= 2) / len(ratings), 2) if ratings else None,
        },
        "themes": themes,
        "quote": _verify_quote(result.get("quote"), by_id),
        "action": result.get("action", ""),
    }


# ---------------------------------------------------------------------------
# Request handlers (used by Vercel functions and the local dev server)
# ---------------------------------------------------------------------------

def access_code_required():
    return bool(os.environ.get("DEMO_ACCESS_CODE"))


def handle_brief():
    """Settings the page needs on load. The page starts clean, so no saved results are sent."""
    return 200, {"companies": list(COMPANIES), "requires_code": access_code_required(),
                 "rules": RULES, "model": MODEL, "window_days": DAYS_BACK}


def handle_run(payload):
    code = os.environ.get("DEMO_ACCESS_CODE")
    if code and (payload.get("code") or "").strip() != code:
        return 403, {"error": "Wrong access code."}
    started = time.time()
    try:
        name, items, notes = collect(payload.get("company"), payload.get("app_store_url"))
        result = analyze(name, items)
    except PulseError as e:
        return 400, {"error": str(e)}
    except Exception as e:
        return 500, {"error": f"Something went wrong: {type(e).__name__}"}
    result["notes"] = notes
    result["custom"] = bool(payload.get("app_store_url"))
    result["has_app"] = result["custom"] or bool(COMPANIES.get(name, {}).get("app_store_ids"))
    result["ran_at"] = datetime.now(timezone.utc).isoformat()
    result["seconds"] = round(time.time() - started, 1)
    return 200, result
