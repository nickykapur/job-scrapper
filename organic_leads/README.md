# Panama Organic Leads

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
2. **Settings → Pages → Build and deployment → Source: "GitHub Actions"**.
3. Merge this into `main`, then **Actions → Panama Organic Leads → Run workflow**.
   It also runs by itself on the 1st of each month.

## Seeing the results

Open **https://nickykapur.github.io/job-scrapper/** on your phone or any computer
and type your `LEADS_PASSWORD`. You get every business as a card with
**Email / WhatsApp / Llamar / Instagram / Web / Mapa** buttons, a search box,
a "Solo con email" filter, **Descargar CSV** (opens in Excel or Google Sheets) and
**Copiar todos los emails**.

The page is public (the repository is public), but the leads inside it are encrypted
(AES-256). Without the password the page shows nothing. Search engines are told not
to index it. Each run replaces the page with fresh results.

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

- `templates/primer_contacto.txt`: first contact, offering a free sample
- `templates/seguimiento.txt`: follow-up, about a week later

Copy `templates/datos_remitente.example.json` to `datos_remitente.json` and fill in
your name, farm, products, minimum order and WhatsApp. `{nombre_negocio}` is filled
in from each lead.

## Sending (dry-run by default)

```bash
cd organic_leads
python send_emails.py ../leads.csv --datos datos_remitente.json            # writes previews/ only
export SMTP_HOST=smtp.gmail.com SMTP_PORT=587 SMTP_USER=you@gmail.com SMTP_PASSWORD='app-password'
python send_emails.py ../leads.csv --datos datos_remitente.json --send --limit 15
# a week later:
python send_emails.py ../leads.csv --datos datos_remitente.json \
  --template templates/seguimiento.txt --only-contacted-with primer_contacto --send
```

- `sent.csv` records who was mailed, so re-running never sends the same email twice.
- When someone replies "BAJA", add their address to `suppression.txt`.
- Keep it to **15–25 emails a day**, from a real address you answer. A new Gmail
  account that suddenly sends 200 cold emails gets suspended. For volume, use your
  own domain with SPF/DKIM set up, or a service such as Brevo or Mailgun.
- Panama's data protection law (Ley 81 de 2019) applies. Write only to business
  addresses, say who you are, and honor every opt-out at once.

`leads*.csv`, `sent.csv`, `suppression.txt`, `previews/` and `datos_remitente.json`
are git-ignored. Don't commit them to this public repository.
