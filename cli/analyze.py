"""
Portfolio Pulse — Step 2: Analyze
---------------------------------
Reads raw.json, sends each company's items to Claude, and writes analysis.json.

Division of labour (this is the part worth explaining in the Loom):
  - Claude does the judgement:  is this item relevant? what themes are there?
                                which items belong to each theme? what should they do?
  - Python does the counting:   theme sizes, ratings, the status rule, quote checking.
  So every number in the brief is computed, not generated, and every quote is
  verified to exist word-for-word in the source data.

Setup (once):   export ANTHROPIC_API_KEY="sk-ant-..."
Run:            python3 analyze.py
Test w/o API:   python3 analyze.py --dry-run     (shows what would be sent)

Standard library only, nothing to install.
"""

import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

MODEL = "claude-sonnet-5-5"
API_URL = "https://api.anthropic.com/v1/messages"
MAX_TEXT_CHARS = 500      # trim long posts before sending

# ---------------------------------------------------------------------------
# Status rules — written down so the result is explainable, not a vibe.
# Applied in Python to Claude's themes (see apply_status_rules).
# ---------------------------------------------------------------------------
ACT_MIN_ITEMS = 5          # a negative theme needs at least this many items...
ACT_MIN_SHARE = 0.25       # ...and at least this share of relevant items -> ACT
ACT_LOW_RATING = 2.5       # or: avg App Store rating at/below this (with >= 10 reviews) -> ACT
WATCH_MIN_ITEMS = 3        # any negative theme this big -> WATCH
# otherwise -> QUIET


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


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def compact_item(i):
    """The minimum Claude needs to judge an item."""
    return {
        "id": i["id"],
        "source": i["source"],
        "date": i["date"][:10],
        "rating": i.get("rating"),
        "title": i["title"],
        "text": (i.get("text") or "")[:MAX_TEXT_CHARS],
    }


def call_claude(prompt):
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("ANTHROPIC_API_KEY is not set. Run: export ANTHROPIC_API_KEY=\"sk-ant-...\"")
    body = json.dumps({
        "model": MODEL,
        "max_tokens": 4000,
        "messages": [{"role": "user", "content": prompt}],
    }).encode("utf-8")
    req = urllib.request.Request(API_URL, data=body, headers={
        "x-api-key": key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return "".join(block.get("text", "") for block in data["content"])


def parse_json(text):
    """Claude is asked for bare JSON; strip code fences just in case."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    return json.loads(text)


def norm(s):
    return re.sub(r"\s+", " ", s or "").strip().lower()


def verify_quote(quote, by_id):
    """Keep the quote only if it really appears in the item it claims to come from."""
    if not quote or quote.get("item_id") not in by_id:
        return None
    item = by_id[quote["item_id"]]
    haystack = norm(item["title"] + " " + (item.get("text") or ""))
    if norm(quote["text"]) and norm(quote["text"]) in haystack:
        return {"text": quote["text"], "item_id": item["id"], "source": item["source"],
                "url": item.get("url"), "rating": item.get("rating")}
    return None


def apply_status_rules(themes, relevant_count, app_ratings):
    avg_rating = round(sum(app_ratings) / len(app_ratings), 2) if app_ratings else None
    negatives = [t for t in themes if t["sentiment"] == "negative"]
    top_neg = max(negatives, key=lambda t: t["count"], default=None)

    if top_neg and top_neg["count"] >= ACT_MIN_ITEMS and relevant_count and \
            top_neg["count"] / relevant_count >= ACT_MIN_SHARE:
        return "Act", f'"{top_neg["name"]}" is {top_neg["count"]} of {relevant_count} relevant items'
    if avg_rating is not None and len(app_ratings) >= 10 and avg_rating <= ACT_LOW_RATING:
        return "Act", f"average App Store rating is {avg_rating} across {len(app_ratings)} reviews"
    if top_neg and top_neg["count"] >= WATCH_MIN_ITEMS:
        return "Watch", f'"{top_neg["name"]}" has {top_neg["count"]} items'
    return "Quiet", "no negative theme above threshold"


# ---------------------------------------------------------------------------
# Per-company analysis
# ---------------------------------------------------------------------------

def analyze_company(company, items, window_days, dry_run=False):
    by_id = {i["id"]: i for i in items}
    prompt = PROMPT.format(company=company, n=len(items), days=window_days,
                           items=json.dumps([compact_item(i) for i in items], ensure_ascii=False))
    if dry_run:
        print(f"\n--- {company}: {len(items)} items, ~{len(prompt)//4:,} tokens ---")
        print(prompt[:1500] + ("\n..." if len(prompt) > 1500 else ""))
        return None

    result = parse_json(call_claude(prompt))

    relevant_ids = [x for x in result.get("relevant_ids", []) if x in by_id]
    relevant = [by_id[x] for x in relevant_ids]

    # Python recounts every theme from the ids Claude assigned (ignores any ids that don't exist)
    themes = []
    for t in result.get("themes", []):
        ids = [x for x in t.get("item_ids", []) if x in by_id]
        themes.append({"name": t["name"], "sentiment": t["sentiment"], "summary": t["summary"],
                       "count": len(ids), "item_ids": ids})
    themes.sort(key=lambda t: t["count"], reverse=True)

    app_ratings = [i["rating"] for i in relevant if i["source"] == "app_store" and i.get("rating")]
    now = datetime.now(timezone.utc)
    last_7 = sum(1 for i in relevant if datetime.fromisoformat(i["date"]) >= now - timedelta(days=7))

    status, reason = apply_status_rules(themes, len(relevant), app_ratings)

    return {
        "company": company,
        "status": status,
        "status_reason": reason,
        "stats": {
            "items_collected": len(items),
            "items_relevant": len(relevant),
            "relevant_last_7_days": last_7,
            "app_store_reviews": len(app_ratings),
            "app_store_avg_rating": round(sum(app_ratings) / len(app_ratings), 2) if app_ratings else None,
            "app_store_low_star_share": round(sum(1 for r in app_ratings if r <= 2) / len(app_ratings), 2) if app_ratings else None,
        },
        "themes": themes,
        "quote": verify_quote(result.get("quote"), by_id),
        "action": result.get("action", ""),
    }


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    dry_run = "--dry-run" in sys.argv
    with open("raw.json", encoding="utf-8") as f:
        raw = json.load(f)

    companies = []
    for i in raw["items"]:
        if i["company"] not in companies:
            companies.append(i["company"])

    results = []
    for company in companies:
        items = [i for i in raw["items"] if i["company"] == company]
        print(f"  Analyzing {company} ({len(items)} items)...")
        r = analyze_company(company, items, raw["window_days"], dry_run)
        if r:
            results.append(r)
            q = "verified" if r["quote"] else "DROPPED (not found in source)"
            print(f"    -> {r['status']}: {r['status_reason']}  | quote {q}")

    if dry_run:
        return

    rank = {"Act": 0, "Watch": 1, "Quiet": 2}
    results.sort(key=lambda r: (rank[r["status"]], -(r["stats"]["items_relevant"] or 0)))

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "window_days": raw["window_days"],
        "data_collected_at": raw["generated_at"],
        "model": MODEL,
        "rules": {"act_min_items": ACT_MIN_ITEMS, "act_min_share": ACT_MIN_SHARE,
                  "act_low_rating": ACT_LOW_RATING, "watch_min_items": WATCH_MIN_ITEMS},
        "look_here_first": [r["company"] for r in results if r["status"] == "Act"][:2],
        "companies": results,
    }
    with open("analysis.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\nSaved analysis.json — look here first: {', '.join(out['look_here_first']) or 'nothing urgent'}")


if __name__ == "__main__":
    main()