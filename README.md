# Tiny Portfolio Pulse

Reads the last 30 days of public App Store reviews and Reddit posts about Tiny's companies, and tells you which one needs attention and what to do about it.

Built as a demo for Tiny. Press one button and get a one-page answer: who needs a look this week, why, and the next step.

## What it does

- **Run full portfolio:** checks Letterboxd, Serato, AeroPress, Dribbble and Creative Market, then puts the company that needs the most attention on top, fully open. The rest sit below as collapsed rows, sorted by priority.
- **Check one:** runs a single company and shows its full report.
- **Any App Store app:** paste an App Store link and get the same report for any app.

Every report leads with **what to do this week**, then the reason, the numbers, the themes and a verified quote.

## How it works

1. **Collect.** Public App Store reviews from the last 30 days, pulled live. Reddit posts from a recent snapshot (see limitations). Cross-posted duplicates are removed.
2. **Claude reads.** Claude drops anything that isn't about the company, groups the rest into specific themes, picks one representative quote, and suggests an action only when a theme has at least 3 mentions.
3. **Python checks.** Every number on the page is counted from the data, not written by the model. Every quote is matched word for word against its source and dropped if it isn't found. The status comes from fixed rules:

| Status | Rule |
|---|---|
| **Needs attention** | A complaint with 5+ mentions that makes up 25%+ of the conversation, or an App Store rating of 2.5★ or lower across 10+ reviews |
| **Watch** | A complaint with 3+ mentions |
| **Quiet** | Neither |
| **Low data** | Fewer than 10 relevant posts and reviews |

## Design decisions

- **Claude judges, Python counts.** The model decides what's relevant and what the themes are. Code does the arithmetic, so the numbers can be trusted and checked.
- **Quotes are verified.** A quote that can't be found word for word in the source is dropped rather than shown.
- **Status rules are written down.** Anyone can see why a company was flagged.
- **No forced actions.** If nothing justifies an action, the report says "nothing to do this week" rather than inventing one.
- **Clean slate.** The page shows nothing until you run it, so every result on screen is fresh.

## Run it locally

Needs Python 3.10+ and an Anthropic API key. No packages to install (standard library only).

```bash
cp .env.example .env        # then paste your key into .env
python3 serve.py
# open http://localhost:8000
```

## Deploy to Vercel

1. Import this repo into Vercel (no framework preset needed).
2. Add environment variables:
   - `ANTHROPIC_API_KEY`: your key
   - `DEMO_ACCESS_CODE` (optional): adds an access-code box so only people with the code can run checks
3. Deploy. `vercel.json` serves `public/` and runs the Python functions in `api/`.

## Project structure

```
public/index.html       The page (layout, run controls, report rendering)
api/_lib.py             Shared logic: collect, analyze, status rules, quote checks
api/run.py              POST /api/run   (one company or any App Store link)
api/brief.py            GET  /api/brief (company list and settings)
api/data/               Reddit snapshot
serve.py                Local dev server (reads .env)
cli/                    The original command-line version (collect, analyze, render)
```

## Limitations

- **Reddit is a snapshot.** Reddit blocks scripts that aren't logged in, and new API access now requires approval. Reddit posts were collected once through Firecrawl's Reddit providers. App Store data is live.
- **App Store numbers are a 30-day snapshot.** They come from US reviews with written text, not the all-time rating. Reviewers who write tend to skew negative.
- **One storefront, two sources.** US App Store and Reddit only. AeroPress, Dribbble and Creative Market have no app, so their reports use Reddit alone.

## What's next

- Live Reddit through the Firecrawl API
- A scheduled weekly run that emails the brief
- History, to show whether a complaint is growing or fading
- More sources: Google Play, Trustpilot, support tickets

Built by Jonathan Warr with Claude.
