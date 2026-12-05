# Brand intent search

Every 3 hours this finds **brands in India, or brands anywhere targeting India**, that want
**influencer / creator marketing**: they ask for LinkedIn creators, influencers, UGC creators, an
influencer agency or a vendor to supply creators (any platform), or they're running an influencer
campaign. It also collects the **agencies, vendors and creators who reply** in the comments, and
**Indian companies hiring** for influencer and marketing roles.

| Tab | One row per |
|---|---|
| `github script for brands` | India-relevant brand asking for influencers/creators/influencer agencies, or running an influencer campaign |
| `github script for hiring companies` | company with a job ad located in India for an influencer/creator role or a marketing role (social media, brand, digital, content...) |
| `github script for agencies` | agency/vendor pitching in the comments of an ask (any country; anchors' own team skipped), or an agency posting such an ask itself |
| `github script for creators` | creator replying to an ask (any country) |
| `Removed (review)` | rows taken out on review, with the reason; never added again |
| `github script for brands (US)` | archive of US rows from before the India-only change; not updated |

Only items from the **last 14 days**, no duplicates across all these tabs, no per-run target: each run
adds every genuine row it finds. Every brand/hiring row has a **Signal**, **Why Added** and **Why Kept**.
It's free: no LinkedIn login, no paid APIs, GitHub Actions in a public repo.

## Sources

| Source | How | What counts |
|---|---|---|
| LinkedIn posts | Web search (`site:linkedin.com/posts` plus phrases like "looking for an influencer marketing agency"), then the public post page | The post asks for an agency, creators or influencers. The poster isn't an agency advertising itself. The post is at most 14 days old (the date is in the link). |
| LinkedIn jobs | LinkedIn's public job search, in India and the US, for the last 14 days | Influencer, creator or LinkedIn-marketing roles at a company that isn't an agency or recruiter |
| Reddit | Web search (`site:reddit.com`), then Reddit's public JSON when it answers | Same asks as LinkedIn posts. If Reddit refuses cloud servers, the search title and snippet are used and the row says "(search snippet)". |
| News | News search | Brands calling agency pitches or mandates, or seeking an agency |

**Market rules:**
- The poster's LinkedIn country (`in.linkedin.com` is India, `www.linkedin.com` is US) or the job location decides first.
- Otherwise, any mention of India or an Indian city or currency marks the row "India market".

**Commenters:**
- **Agency:** a company page, or a person whose headline has an agency/marketing/media word plus a role (Founder, Director and so on).
- **Creator:** a headline with creator, influencer, UGC, Top Voice and so on.
- Everyone else (friends saying congrats) is ignored.

All rules are plain regular expressions in `brand_intent/intent.py`, so they're easy to tune.

## What to expect

These are measured on GitHub, October 2026:

- **LinkedIn jobs:** the first runs took in the last 14 days of postings, about 320 brands; about 2 in 3
  influencer-marketing job ads are from agencies or recruiters and are skipped. After that, each run adds
  only newly posted jobs: a handful to a couple of dozen.
- **LinkedIn posts:** the related-posts crawl reads up to 300 posts per run on the topic. Posts where a
  brand itself asks for an agency or creators are rare, about 1 in 300. Most posts on the topic are
  agencies and creators marketing themselves, and those are skipped.
- **News:** an agency pitch or mandate from time to time (for example ICC's 2027 Women's Champions
  Trophy marketing and PR mandate).
- **Reddit:** Reddit refuses GitHub's machines, and threads without a date are skipped. Expect little
  from it.
- **Agencies and creators:** these come from the comments on the brand posts above, so they're few.
  LinkedIn hides most commenters' headlines when you're logged out, so they're judged mostly by what
  they write.

Each run aims for `TARGET_BRANDS` (100) new genuine brands and **never pads**. The run log says how many
it found and how far short it was ("target 100, short by N"), plus a duplicate check of the sheet.

LinkedIn only shows "More relevant posts" on posts about 3+ days old. The crawl reads those first,
re-reads younger posts in a later run, and keeps its unread queue between runs in the Actions cache.

## Run it

- **Automatic:** `.github/workflows/brand-intent.yml` runs every 3 hours (:17, with :47 as a backup when GitHub drops the first).
- **By hand:** Actions → Brand intent search → Run workflow. Tick "dry run" to print results without writing.
- **Locally:**

  ```
  pip install -r requirements.txt
  GOOGLE_SERVICE_ACCOUNT_JSON="$(cat key.json)" python -m brand_intent.run          # writes to the sheet
  python -m brand_intent.run --dry-run                                               # prints only
  python -m pytest -q                                                                # offline tests
  ```

## Setup (one time)

1. Share the sheet with `brand-bot@brand-intent-118912.iam.gserviceaccount.com` as **Editor**.
2. Add the robot's JSON key as the repository secret `GOOGLE_SERVICE_ACCOUNT_JSON` (Settings → Secrets and variables → Actions).

The tabs are created automatically on the first run.

## Settings

Environment variables, defaults in `brand_intent/config.py`:

| Variable | Default | Meaning |
|---|---|---|
| `MAX_AGE_DAYS` | 14 | Oldest post, job or news item kept |
| `SEARCHES_PER_RUN` | 30 | Web searches per run, spaced `SEARCH_GAP_SECONDS` (20) apart |
| `MAX_POST_PAGES` | 150 | LinkedIn post pages read per run |
| `JOB_PAGES_PER_QUERY` | 2 | Pages of 10 jobs per keyword and country |

Search phrases rotate every run (`brand_intent/queries.py`), so over a day every phrase is used
without asking too much of the search engines at once.

# AI companies research (`ai_companies/`)

Finds **AI product companies** for cold outreach in three segments, using only evidence from the
**last 30 days**:

| Segment | Meaning |
|---|---|
| `seg1` | US HQ with an India focus (India team/hiring, or selling into India) |
| `seg2` | India HQ |
| `seg3` | HQ outside the US and India, with an India team |

Size: 51-500 staff (`qualifies`); 11-50 is a separate `small` bucket. IT services, staffing, consulting,
outsourcing, dev shops, training institutes and agencies are rejected.

**Data stays local.** This repo is public, so seeds, the leave-out list and results are never committed.
Keep them outside the repo, or in `ai_companies_data/` or `local_data/` (both git-ignored). The runner
refuses to write anywhere else inside the repo.

## Inputs (local files)

- `seeds.csv`: `name,domain,segment,size_bucket,query`. Build it from raw tab-separated exports
  (`name, domain, segment, size_bucket, query, id`) with `python -m ai_companies.seeds RAW.tsv ... --out seeds.csv`;
  rows are merged per company and segment.
- `leaveout.csv`: `name,domain,source` for companies already in outreach. Matched on domain first
  (registrable part, so `app.acme.ai` = `acme.ai`), then on the exact normalized name (only legal suffixes
  like Inc/Ltd/Pvt are dropped, so "Acme AI Labs" does not match "Acme").

## What it checks per company (free, no keys)

| Source | What counts |
|---|---|
| Homepage | Regex: services words (staffing, consulting, IT services, outsourcing, offshore, development company, solutions provider, recruitment, training institute, upskilling/certification programmes, IT-services phrasing like "digital transformation", "development services", "dedicated teams"...; a page that says "services" nearly as often as product words counts as one more services signal) vs product words (platform, pricing, book a demo, API, sign up...); AI words. A careers-page link is followed once. |
| Global job boards | Public APIs of Greenhouse, Lever, Ashby, Workable, SmartRecruiters. Board names come from links on the site (homepage or careers page), else guesses from the domain and name (Greenhouse, Lever, Ashby only: Workable rate-limits guessing, and SmartRecruiters' robots.txt disallows its API for other bots, so those are used only when linked). A guessed board counts only if its data, a job URL or the first job page names the company's domain. |
| Indian job boards | Keka (`/careers/api/jobs/default/active`), Zoho Recruit (jobs embedded in the careers page), Freshteam (JobPosting on each job page), Darwinbox (only when linked, and only if the page carries JobPosting data). Linked boards first, then guesses from the domain; a guessed board counts only if its company name or website matches. |
| Own careers page | schema.org `JobPosting` (JSON-LD) with `datePosted` on the homepage or careers page. |
| Indian news feeds | Read once per run: Inc42, Entrackr, ET Tech (several sections), VCCircle (news sitemap). Items in the window whose headline or summary contains the company name as written (one-word names under 5 letters are skipped). Being Indian outlets, a mention counts as India evidence. Not used: YourStory (its robots.txt shuts out AI agents by name), Moneycontrol (403), feed paging on Inc42 (disallowed). |
| Google News RSS | Items in the window whose headline names the company (LinkedIn/X links skipped). As of December 2026 news.google.com's robots.txt disallows `/rss/search`, so this source is skipped and shows as "news: robots.txt disallows" in the summary. |

Jobs count when they are in India (or an Indian city) and dated on/after the cutoff. Every request sends
User-Agent `anchors-research-bot`, has timeouts, waits about 1 second between requests to the same host,
backs off on 429, and obeys robots.txt (RFC 9309: a 4xx robots.txt means no rules). Sources whose
robots.txt disallows this use are skipped and counted in the summary; nothing tries to get around a block.
No LinkedIn or X.

**Verdicts:**

| Verdict | Meaning | `evidence_type` |
|---|---|---|
| `qualifies` | AI product, fresh dated India evidence, 51-500 | `jobs` or `news` |
| `small` | same, 11-50 | `jobs` or `news` |
| `qualifies (Apollo signal only)` | AI product, no other fresh evidence; the only signal is the seed's Apollo filter (India job posted in the window). Apollo data, not independently verified. Kept separate so it can be filtered. | `apollo_job_filter` |
| `unsure` | product/AI not confirmed, or nothing fresh | |
| `reject` | services firm, or the homepage shows no AI | |

Undated or older evidence is "stale" and never qualifies. Each row has a one-line reason and the evidence
date and URL.

Rows in the clean list get `fit` = "AI product", or "AI product (check: possible services firm)" when the page had any services signal or the name looks like a services firm (Technologies, Solutions, Labs...).

**Manual review** lives in a local CSV passed with `--overrides` (`domain,verdict,fit,notes`; empty cells
keep the pipeline's value). Use it to drop a company, demote one, tag `fit` (e.g. "AI-adjacent") or add notes.

## Run it (locally)

```
pip install -r requirements.txt
python -m ai_companies.run --seeds PATH/seeds.csv --leaveout PATH/leaveout.csv --out PATH/outdir \
    [--overrides PATH/overrides.csv] [--redo unsure,qualifies]   # --redo: research cached rows with these verdicts again
python -m pytest -q tests/test_ai_companies*.py      # offline tests, synthetic data only
```

Outputs in `--out`: `candidates.csv` (all researched companies, best first), `clean_list.csv` (only
`qualifies`, `small` and Apollo-only rows: company, domain, segment, size_bucket, fit, verdict, evidence_type,
evidence_date, evidence_url, notes), `left_out.csv`,
`summary.md` (counts per segment and per source), and `results.jsonl` (a cache, so a stopped run resumes).
Settings (env vars, defaults in `ai_companies/config.py`): `AI_MAX_AGE_DAYS` 30, `AI_HOST_GAP_SECONDS` 1,
`AI_WORKERS` 16, `AI_MAX_TOKEN_GUESSES` 2.

It runs locally on purpose: the inputs and results are private, and a public repo's Actions logs and
artifacts are public. `.github/workflows/ai-companies.yml` (manual only) just runs the offline tests.
