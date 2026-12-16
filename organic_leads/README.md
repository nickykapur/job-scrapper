# Local Leads (Panama Organic, Dublin South)

Two campaigns share this code (see `campaigns.py`):

| Campaign | Finds | Page | Workflows |
|---|---|---|---|
| **Dublin South** | Independent trades, shops & food, beauty & health businesses in South Dublin with **no website** (or only Facebook/Instagram), to offer them one | `…/job-scrapper/dublin/` | *Dublin South Leads*, *Dublin South - Send Emails* |
| **Panama** (paused) | Small organic/gourmet food shops in Panama City, to sell farm eggs | `…/job-scrapper/` | *Panama Organic Leads*, *Panama Leads - Send Emails* (manual only) |

## Dublin South

- **Finding:** Google Places (≈60 requests a run, needs `GOOGLE_PLACES_API_KEY`) plus
  OpenStreetMap, inside the box Inchicore/Clondalkin → Dalkey, Liffey → Tallaght/Cabinteely.
  Keeps businesses with no website of their own and a phone or email; drops chains.
  Nothing to crawl, so a run takes minutes.
- **Results:** https://nickykapur.github.io/job-scrapper/dublin/ with the same password.
  Phone-only businesses are listed too, with Call/WhatsApp buttons.
- **Emails:** only businesses that list an email. Templates are in
  `templates/dublin_south/` (English, signed Danny). The sender uses Irish time,
  `[TEST]` for test emails, and its own record on the `leads-state-dublin` branch.
  Automatic weekday sending needs the variable `AUTO_SEND_DUBLIN = true`.
- **Irish rules (ePrivacy Regulations 2011, S.I. 336):** unsolicited marketing emails to
  *companies* are allowed if you identify yourself and offer an easy opt-out. Many trades
  are *sole traders*, for whom the rules expect prior consent, so prefer calling or
  calling in for those, and honour every "not interested". The template's last line is
  the opt-out; keep it.

## Panama Organic

Finds **small and medium** organic, natural, gourmet and healthy-food businesses in
Panama City (shops, delis, naturistas, bakeries, brunch cafés, vegetarian restaurants)
and extracts their contact email, WhatsApp and Instagram, so you can offer them
eggs and other farm products. Includes Spanish email templates and a sender.

## How it avoids getting banned

| Step | Source | Why it's safe |
|---|---|---|
| Discover businesses | OpenStreetMap (Overpass API) | Open data, one query per run |
| Discover more (optional) | Google Places API | Official API with a key, so no scraping and nothing to block |
| Get emails | Each business's **own** website | ≤4 pages per site, robots.txt obeyed, 2–5 s random pause, one request at a time, stops at the first 403/429 |

It never scrapes Google Maps, Google Search, Instagram or Facebook. Those are the
sites that block scrapers, and scraping them breaks their terms. Each shop's website
sees only a few requests, like a normal visitor.

**Filtering out big businesses:** a blocklist of chains (Super 99, Riba Smith, Rey,
Romero, Machetazo, PriceSmart, fast-food…), OSM `brand:wikidata` tags, and any name
found at more than 3 locations is treated as a chain. Edit `CHAIN_BLOCKLIST` and
`MAX_BRANCHES` in `find_leads.py` to adjust.

## One-time setup (GitHub, all from the browser, nothing to install)

1. **Settings → Secrets and variables → Actions → New repository secret**
   - `LEADS_PASSWORD`: a long password (e.g. 4–5 random words). It unlocks the results page.
   - `GOOGLE_PLACES_API_KEY`: *optional but recommended*. OpenStreetMap alone covers
     only a fraction of Panamanian shops. Create the key in Google Cloud Console and
     enable "Places API (New)". A run makes about 40 requests, which stays inside
     Google's monthly free usage for most accounts. Check current pricing before you enable it.
2. **Actions → Panama Organic Leads → Run workflow.** It also runs by itself on
   the 1st of each month.
3. **Once, after the first run has started publishing** (a few minutes in, when the
   `gh-pages` branch exists): Settings → Pages → Build and deployment →
   Source: **Deploy from a branch**, Branch: **gh-pages**, folder **/ (root)** → **Save**.

## Seeing the results

Open **https://nickykapur.github.io/job-scrapper/** on your phone or any computer
and type your `LEADS_PASSWORD`. The page goes live a few minutes into a run with
every business found, then updates about every 8 minutes while emails are found.
A progress bar at the top shows "⏳ Buscando… 40 de 180", then "✅ Búsqueda completa".
If you leave the page open, a "Hay datos nuevos" button appears when there's a
newer version. The password is remembered until you close the browser tab. You get every business as a card with
**Email / WhatsApp / Llamar / Instagram / Web / Mapa** buttons, a search box,
a "Solo con email" filter, **Descargar CSV** (opens in Excel or Google Sheets) and
**Copiar todos los emails**.

The page is public (the repository is public), but the leads inside it are encrypted
(AES-256). Without the password the page shows nothing. Search engines are told not
to index it. Each run replaces the page with fresh results. If a run finds no businesses at all (the map servers were down), it stops without touching the page.

Run it locally instead:
```bash
pip install requests beautifulsoup4
python organic_leads/find_leads.py --out leads.csv             # full run
python organic_leads/find_leads.py --out leads.csv --no-crawl  # just list businesses
```

### CSV columns
`name, category, score, emails, phone, whatsapp, instagram, website, address, lat, lon, crawl_status, source, maps_url`.
A higher `score` means a stronger match (organic, natural, gourmet, local, brunch…).
`emails` puts the best address first: the shop's own domain, then `ventas@`/`info@`.

Many small Panamanian shops have no website, only Instagram or WhatsApp. Those rows
still have `phone`/`whatsapp`/`instagram`, so contact them there by hand.

## Email templates (Spanish)

- `templates/primer_contacto.txt`: first contact, written personally by you (first person, no footer), offering a sample
- `templates/seguimiento.txt`: one follow-up, 7 days later, in the same email thread

`{nombre_negocio}` is filled in from each lead. Everything else comes from your
`SENDER_DETAILS` secret (below).

## Sending from Gmail (workflow "Panama Leads - Send Emails")

### One-time setup
1. **Gmail App Password.** Turn on 2-Step Verification on your Google account, then
   go to Google Account → Security → *App passwords* and create one named "leads".
   Copy the 16 letters.
2. **IMAP on.** In Gmail: Settings → See all settings → Forwarding and POP/IMAP →
   Enable IMAP. The sender reads your inbox to spot replies, "BAJA" and bounces.
3. **Repository secrets** (Settings → Secrets and variables → Actions):
   - `SMTP_USER`: your Gmail address
   - `SMTP_PASSWORD`: the App Password
   - `SENDER_DETAILS`: the contents of `templates/datos_remitente.example.json`
     with your name, farm, location, products, delivery frequency and WhatsApp
   - `TEST_TO` *(optional)*: where test emails go; defaults to your Gmail

### Using it
1. **Actions → Panama Leads - Send Emails → Run workflow → mode: `test`.** It
   sends you 4 samples (first contact and follow-up for your top 2 leads), marked [PRUEBA].
   Check they arrive in your **Inbox**, not Spam or Promotions, and read them through.
   For a second opinion, forward one to mail-tester.com.
2. Run it with **mode: `send`**. That's real.
3. To make it automatic: Settings → Secrets and variables → Actions → **Variables** →
   New variable `AUTO_SEND` = `true`. It then runs Monday to Friday at 9:41 Panama
   time. Delete the variable to pause.

Each run's summary page shows the counts: replies, BAJA, bounces, sent and remaining.
Read and answer the replies themselves in Gmail as normal.

### How it stays out of spam
- **Warm-up:** at most 10 emails a day in week 1, 20 in week 2, then 25 (the
  `max_per_day` input can lower it). Sends are 1–3 minutes apart, on weekday mornings.
- **Plain text** with the business's name, from your real Gmail through Google's own
  servers. No links to track, no images, no attachments.
- **One first email and one follow-up per business, ever.** The follow-up goes only
  if they haven't answered, and it threads under the first email.
- **Bad addresses never get sent to.** Domains that can't receive mail are skipped
  (DNS MX check), and bounced addresses are blocked after the first bounce.
- **Opt-out:** "BAJA" replies are detected and blocked automatically. A
  `List-Unsubscribe` header gives Gmail users a one-click "Unsubscribe" link
  instead of "Report spam".
- **It stops the moment Gmail pushes back** and tries again the next day.
- It won't run without inbox access, so a BAJA is never ignored.

Use a Gmail account that's at least a few months old, and reply to people quickly.
Real conversations are what convince Gmail you're a person, not a bulk sender.
Panama's data protection law (Ley 81 de 2019) applies: business addresses only,
say who you are, honor opt-outs. The sender does the last part for you.

### Where the data lives
Who was emailed, who replied and who opted out is stored **encrypted** (with
`LEADS_PASSWORD`) in `state.enc` on the `leads-state` branch. Deleting that branch
resets everything, including the BAJA list, so don't delete it. Logs show counts only.
