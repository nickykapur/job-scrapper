# Panama Tech Jobs (free replacement for the Railway portal)

One shared page of **software engineering and related jobs in Panama**, with no accounts,
running for **$0**: GitHub Actions fetches the jobs, GitHub Pages serves the page. No
server, no database.

**Page:** https://nickykapur.github.io/job-scrapper/jobs/ (open; add a `JOBS_PASSWORD`
secret to lock it)

## How it works

`.github/workflows/panama-jobs.yml` runs at 8:23, 11:23 and 15:23 Panama time (and on demand):

1. **Konzerta**: **every live Panama ad** (about 2,000, ~21 pages of 100, a few seconds
   apart), read through the JSON API the Konzerta website itself uses (`POST
   /api/avisos/searchV2`, site `BMPA`). No login, and each ad comes with its full
   description. Konzerta jobs stay on the page as long as Konzerta lists them; an ad it takes
   down disappears on the next complete sweep (a sweep that fails partway drops nothing).
2. **LinkedIn**: the public job search (`jobs-guest/.../seeMoreJobPostings`), **last 24
   hours**, location Panama, as **one** search that ORs all the tech terms together
   (`LINKEDIN_QUERY`), up to 3 pages. LinkedIn refuses repeated searches ("too many
   requests"), so one search is the most it reliably answers. If it refuses, the run keeps
   Konzerta's jobs and the page shows "LinkedIn: rate-limited".
3. **Filtering** (`profiles.py`): a job is kept when its title contains a tech term, or
   Konzerta filed it under *Tecnología, Sistemas y Telecomunicaciones*, unless the title is
   on the exclude list. Jobs are grouped as Software & web, Data & AI, Infrastructure/cloud/
   security, IT support, QA & testing, Product & projects, or Other tech. The terms were
   chosen by checking each one against all 2,045 live Konzerta ads (Dec 2026): about 82
   of them are tech. Words that also hit non-tech jobs are only used as phrases, e.g.
   "desarrollador web" (not "desarrollador de negocios").
4. **Publishing**: jobs are merged with what the page already holds (it is read back each
   run), duplicates across the two sites are dropped, and LinkedIn jobs older than 30 days expire.
   The page is pushed to `gh-pages/jobs/`, next to the leads pages. It is open by default;
   with a `JOBS_PASSWORD` secret it is encrypted (AES-256) instead.

## The page

- Two switches and a search box, nothing else: **Konzerta | LinkedIn** and **No English
  needed | Needs English** (defaults: Konzerta, No English needed). Always every job,
  newest first. No login, no password.
- Each job shows whether English is needed (read from the description by `english.py`).
- **NEW** marks jobs added since your last visit.
- **✓ Applied** fades a job; **Hide** removes it ("Show hidden" brings it back). Saved in
  that browser, so they don't sync between devices.

## Setup

Nothing to configure. GitHub Pages already serves the `gh-pages` branch for the leads
pages. Actions → **Panama Jobs** → Run workflow (it also runs three times a day).

## The old Railway portal (paused)

- **Before switching Railway off**, run Actions → **Backup Railway Database** once. It saves
  an encrypted copy (password `LEADS_PASSWORD`) on the `db-backup` branch. Restore steps
  are at the top of that workflow file.
- The schedules of `job-scraper.yml` (pushes jobs to Railway) and `daily-analytics.yml`
  are commented out so they don't fail every few hours. Restore the `schedule:` lines to
  bring them back. All the portal code is still in the repository.

Tests: `python panama_jobs/test_panama_jobs.py`
