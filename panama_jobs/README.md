# Panama Jobs (free replacement for the Railway portal)

A password-protected job page for Divya and Viresh, rebuilt to run for **$0**:
GitHub Actions fetches the jobs, GitHub Pages serves the page. No server, no database.

**Page:** https://nickykapur.github.io/job-scrapper/jobs/ (password: the `JOBS_PASSWORD` secret)

## How it works

`.github/workflows/panama-jobs.yml` runs at 8:23, 11:23 and 15:23 Panama time (and on demand):

1. **Konzerta**: reads the newest Panama ads through the JSON API the Konzerta website
   itself uses (`POST /api/avisos/searchV2`, site `BMPA`). No login. About 60 new ads a day,
   each with its full description. A normal run reads 1–3 pages of 100.
2. **LinkedIn**: the public job search (`jobs-guest/.../seeMoreJobPostings`) for each
   person's LinkedIn terms, last 24 hours, location Panama. LinkedIn sometimes answers
   "too many requests". The run then waits once, stops asking LinkedIn and keeps the rest.
   The page shows "LinkedIn: rate-limited" when that happened.
3. **Matching** (`profiles.py`): a job is kept when its **title** contains one of a person's
   terms, or its description contains one of their specific **phrases**. Case and accents
   are ignored, and whole words only. Edit `profiles.py` to change what each person sees.
4. **Publishing**: jobs are merged with what the page already holds (it is read back with
   the password), duplicates across the two sites are dropped, and jobs older than 30 days
   expire. The page is encrypted (AES-256) and pushed to `gh-pages/jobs/`, next to the
   leads pages.

## The page

- Filter by person (Everyone / Divya / Viresh) and by site, plus a search box.
- **NEW** marks jobs added since your last visit.
- **✓ Applied** and **✕ Hide** are saved in that browser, so they don't sync between devices.
- The password is remembered until the tab is closed.

## Setup

1. Repository secret **`JOBS_PASSWORD`**: the password Divya and Viresh will use. Keep it
   different from `LEADS_PASSWORD`.
2. GitHub Pages must serve the `gh-pages` branch (already the case for the leads pages).
3. Actions → **Panama Jobs** → Run workflow. The first run looks back 14 days.

## The old Railway portal (paused)

- **Before switching Railway off**, run Actions → **Backup Railway Database** once. It saves
  an encrypted copy (password `LEADS_PASSWORD`) on the `db-backup` branch. Restore steps
  are at the top of that workflow file.
- The schedules of `job-scraper.yml` (pushes jobs to Railway) and `daily-analytics.yml`
  are commented out so they don't fail every few hours. Restore the `schedule:` lines to
  bring them back. All the portal code is still in the repository.

Tests: `python panama_jobs/test_panama_jobs.py`
