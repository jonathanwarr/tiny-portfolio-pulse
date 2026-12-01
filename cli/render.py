"""
Portfolio Pulse — Step 3: Render
--------------------------------
Turns analysis.json into brief.html, a single self-contained page you can open,
share, or deploy anywhere (Vercel, Netlify, GitHub Pages...).

Run:  python3 render.py
Open: open brief.html

Standard library only.
"""

import json
from datetime import datetime
from html import escape

LOW_DATA_THRESHOLD = 10   # fewer relevant items than this -> show a "low data" flag

STATUS_STYLE = {
    "Act":   {"label": "Act",   "cls": "act"},
    "Watch": {"label": "Watch", "cls": "watch"},
    "Quiet": {"label": "Quiet", "cls": "quiet"},
}


def fmt_date(iso):
    return datetime.fromisoformat(iso).strftime("%b %-d, %Y")


def top_negative(themes):
    neg = [t for t in themes if t["sentiment"] == "negative"]
    return max(neg, key=lambda t: t["count"], default=None)


def theme_rows(themes, relevant):
    rows = []
    for t in themes:
        pct = round(100 * t["count"] / relevant) if relevant else 0
        rows.append(f"""
        <li class="theme">
          <div class="theme-head">
            <span class="dot {escape(t['sentiment'])}" title="{escape(t['sentiment'])}"></span>
            <span class="theme-name">{escape(t['name'])}</span>
            <span class="theme-count">{t['count']}</span>
          </div>
          <div class="bar"><span class="fill {escape(t['sentiment'])}" style="width:{max(pct, 2)}%"></span></div>
          <p class="theme-summary">{escape(t['summary'])}</p>
        </li>""")
    return "".join(rows)


def stat(label, value):
    return f'<div class="stat"><div class="stat-v">{value}</div><div class="stat-l">{label}</div></div>'


def company_card(c):
    s = c["stats"]
    st = STATUS_STYLE[c["status"]]
    low = s["items_relevant"] < LOW_DATA_THRESHOLD
    stats = [stat("relevant items", s["items_relevant"]),
             stat("in last 7 days", s["relevant_last_7_days"])]
    if s["app_store_avg_rating"] is not None:
        stats.append(stat("App Store avg", f'{s["app_store_avg_rating"]:.2f}★'))
        stats.append(stat("1–2★ reviews", f'{round(100 * s["app_store_low_star_share"])}%'))

    q = c.get("quote")
    quote_html = ""
    if q:
        src = "App Store" + (f' · {q["rating"]}★' if q.get("rating") else "") if q["source"] == "app_store" else "Reddit"
        link = f'<a href="{escape(q["url"])}" target="_blank" rel="noopener">{src}</a>' if q.get("url") else src
        quote_html = f'<blockquote>“{escape(q["text"])}”<cite>— {link}</cite></blockquote>'

    return f"""
    <article class="card" id="{escape(c['company'].lower().replace(' ', '-'))}">
      <header class="card-head">
        <h2>{escape(c['company'])}</h2>
        <span class="pill {st['cls']}">{st['label']}</span>
        {'<span class="pill low">Low data</span>' if low else ''}
      </header>
      <p class="reason">{escape(c['status_reason'][0].upper() + c['status_reason'][1:])}</p>
      <div class="stats">{''.join(stats)}</div>
      <ul class="themes">{theme_rows(c['themes'], s['items_relevant'])}</ul>
      {quote_html}
      <div class="action"><span class="action-l">Suggested action</span><p>{escape(c['action'])}</p></div>
    </article>"""


def look_here(companies):
    acts = [c for c in companies if c["status"] == "Act"][:2]
    if not acts:
        return '<section class="look"><h3>Where to look this week</h3><p>Nothing urgent. Every company is Watch or Quiet.</p></section>'
    items = []
    for c in acts:
        tn = top_negative(c["themes"])
        reason = c["status_reason"][0].upper() + c["status_reason"][1:]
        # skip "biggest complaint" when the status reason already names that theme
        detail = (f' Biggest complaint: <strong>{escape(tn["name"])}</strong> ({tn["count"]} items).'
                  if tn and tn["name"] not in c["status_reason"] else "")
        items.append(f"""
        <a class="look-item" href="#{escape(c['company'].lower().replace(' ', '-'))}">
          <div class="look-co">{escape(c['company'])}</div>
          <div class="look-why">{escape(reason)}.{detail}</div>
        </a>""")
    return f'<section class="look"><h3>Where to look this week</h3><div class="look-grid">{"".join(items)}</div></section>'


CSS = """
:root{--ink:#16181d;--muted:#5d6470;--line:#e6e3dc;--bg:#f7f5f0;--card:#fff;
--act:#c2410c;--act-bg:#fff1e8;--watch:#a16207;--watch-bg:#fef7e0;--quiet:#3f6f52;--quiet-bg:#eaf4ee;
--neg:#d9480f;--pos:#2f9e44;--mix:#868e96}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 ui-sans-serif,-apple-system,"Segoe UI",Inter,sans-serif}
.wrap{max-width:860px;margin:0 auto;padding:48px 24px 64px}
.kicker{font-size:12px;letter-spacing:.14em;text-transform:uppercase;color:var(--muted);margin:0 0 8px}
h1{font:600 40px/1.1 Georgia,"Times New Roman",serif;margin:0 0 10px;letter-spacing:-.01em}
.sub{color:var(--muted);margin:0 0 32px}
.look{background:var(--ink);color:#fff;border-radius:14px;padding:22px 24px;margin-bottom:28px}
.look h3{margin:0 0 14px;font-size:13px;letter-spacing:.12em;text-transform:uppercase;color:#c9ccd3;font-weight:600}
.look-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px}
.look-item{display:block;background:#23262d;border-radius:10px;padding:14px 16px;color:#fff;text-decoration:none;border-left:3px solid var(--act)}
.look-item:hover{background:#2b2f37}
.look-co{font-weight:600;font-size:18px;margin-bottom:4px}
.look-why{font-size:14px;color:#d5d8de}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:24px;margin-bottom:18px}
.card-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.card h2{font:600 24px/1.2 Georgia,serif;margin:0;margin-right:4px}
.pill{font-size:12px;font-weight:600;padding:3px 10px;border-radius:999px;letter-spacing:.02em}
.pill.act{background:var(--act-bg);color:var(--act)}.pill.watch{background:var(--watch-bg);color:var(--watch)}
.pill.quiet{background:var(--quiet-bg);color:var(--quiet)}.pill.low{background:#f1f3f5;color:var(--muted)}
.reason{color:var(--muted);font-size:14px;margin:6px 0 16px}
.stats{display:flex;gap:28px;flex-wrap:wrap;padding:14px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line);margin-bottom:16px}
.stat-v{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}
.stat-l{font-size:12px;color:var(--muted)}
.themes{list-style:none;padding:0;margin:0 0 8px}
.theme{margin-bottom:14px}
.theme-head{display:flex;align-items:center;gap:8px}
.theme-name{font-weight:600;font-size:15px;flex:1}
.theme-count{font-variant-numeric:tabular-nums;color:var(--muted);font-size:14px}
.dot{width:9px;height:9px;border-radius:50%;flex:none}
.dot.negative,.fill.negative{background:var(--neg)}.dot.positive,.fill.positive{background:var(--pos)}
.dot.mixed,.fill.mixed{background:var(--mix)}
.bar{height:4px;background:#f1efe9;border-radius:4px;margin:6px 0 6px 17px;overflow:hidden}
.fill{display:block;height:100%;border-radius:4px}
.theme-summary{margin:0 0 0 17px;font-size:14px;color:var(--muted)}
blockquote{margin:18px 0;padding:14px 18px;background:var(--bg);border-left:3px solid var(--ink);border-radius:0 8px 8px 0;font:italic 17px/1.5 Georgia,serif}
cite{display:block;font:normal 13px/1.4 ui-sans-serif,-apple-system,sans-serif;color:var(--muted);margin-top:6px}
cite a{color:inherit}
.action{background:#f4f6fb;border-radius:10px;padding:14px 16px}
.action-l{font-size:12px;font-weight:600;letter-spacing:.1em;text-transform:uppercase;color:#4c6ef5}
.action p{margin:4px 0 0}
.legend{display:flex;gap:16px;font-size:13px;color:var(--muted);margin:-14px 0 22px;flex-wrap:wrap}
.legend span{display:inline-flex;align-items:center;gap:6px}
footer{margin-top:36px;padding-top:20px;border-top:1px solid var(--line);font-size:13px;color:var(--muted)}
footer p{margin:0 0 8px}
@media (max-width:600px){h1{font-size:30px}.stats{gap:18px}}
"""


def main():
    with open("analysis.json", encoding="utf-8") as f:
        a = json.load(f)
    companies = a["companies"]
    total_collected = sum(c["stats"]["items_collected"] for c in companies)
    total_relevant = sum(c["stats"]["items_relevant"] for c in companies)
    r = a["rules"]

    page = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Portfolio Pulse — {fmt_date(a['generated_at'])}</title>
<style>{CSS}</style></head>
<body><div class="wrap">
  <p class="kicker">Portfolio Pulse · Tiny</p>
  <h1>What customers said this month</h1>
  <p class="sub">{len(companies)} companies · {total_relevant} relevant posts and reviews (from {total_collected} collected) · last {a['window_days']} days · generated {fmt_date(a['generated_at'])}</p>
  {look_here(companies)}
  <div class="legend"><span><i class="dot negative"></i>negative</span><span><i class="dot mixed"></i>mixed</span><span><i class="dot positive"></i>positive</span><span>Bar = share of that company's relevant items</span></div>
  {''.join(company_card(c) for c in companies)}
  <footer>
    <p><strong>How this works.</strong> Public App Store reviews and Reddit posts from the last {a['window_days']} days are collected for each company. Claude ({escape(a['model'])}) filters out irrelevant items, groups the rest into themes, and suggests one action. Python does the counting: every number on this page is computed from the data, and every quote is checked word for word against its source.</p>
    <p><strong>Status rules.</strong> Act: a negative theme of at least {r['act_min_items']} items that makes up {round(r['act_min_share']*100)}%+ of relevant items, or an App Store average of {r['act_low_rating']}★ or lower across 10+ reviews. Watch: any negative theme of {r['watch_min_items']}+ items. Quiet: neither. "Low data" means fewer than {LOW_DATA_THRESHOLD} relevant items, so read those cards as early signals.</p>
    <p>Reddit data was collected via Firecrawl's Reddit providers. Built by Jonathan Warr.</p>
  </footer>
</div></body></html>"""

    with open("brief.html", "w", encoding="utf-8") as f:
        f.write(page)
    print("Saved brief.html — open it with: open brief.html")


if __name__ == "__main__":
    main()