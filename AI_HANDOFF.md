# StreetSweeper (streeteasy-monitor): AI handoff

Everything a new AI assistant needs to pick up this project without earlier chat history. Written 2026-12-28 against commit `b1d6037` plus the fixes listed in section 6, which are on branch `fix/web-app-bugs`. The full source is in the appendix, so this file works even if the AI can't open the repository.

**Secrets are left out on purpose.** Only variable names appear here. Don't paste `.env` into a chat.

## 1. Prompt to paste first

> You are taking over a small Python project described in the attached handoff file. Read all of it before suggesting changes. Section 5 lists behaviour that must not break, and section 6 lists known bugs. Where the repo's other docs disagree with this file, trust the source code. Never ask me to paste secrets. Start by summarising the project in five sentences, then ask what I want to work on.

## 2. What it is

A personal tool that searches StreetEasy for New York rentals, emails new matches as an HTML digest with photos and a map, and records them in SQLite so each is sent once. A password-protected Flask site can browse saved listings and run searches by hand.

- **Names:** "StreetSweeper" in emails and docs, "StreetEasy Monitor" in the web UI, `streeteasy-monitor` for the repo.
- **Repo:** `git@github.com:ntekarli/streeteasy-monitor.git`, branch `main`.
- **Origin:** a fork of Joe Schermer's project (remote `upstream`, `v13b9/streeteasy-monitor`). The original messaged brokers automatically. This fork replaced that with email alerts to the owner.
- **Stack:** Python 3.13 in CI and Docker, requests, BeautifulSoup, SQLite, Flask, HTMX, Bootstrap 5, Tom Select. No build step, tests or linter.

## 3. Current state (checked 2026-12-28)

- **The scheduled scraper is live.** GitHub Actions is still committing new listings, most recently on 2026-12-26.
- **The GitHub database has 349 listings**, 343 of them in East Village, priced $2,995 to $4,850.
- **The local checkout matched GitHub on 2026-12-28** (commit `b1d6037`, 349 listings). The scraper keeps committing database updates to `main`, so run `git pull` before starting work.
- **Last code change on `main`:** 2026-01-22. Bug fixes from 2026-12-28 are on branch `fix/web-app-bugs`, not yet merged when this was written (section 6).
- **No evidence the web app is deployed.** The repo has instructions for it, but nothing shows a live instance.
- **Saves have slowed** from about 25 update commits a month (Feb to Aug) to 6 each in November and December. The cause is unknown: it could be fewer listings or more blocked requests. The Actions logs would show which, and with the section 6 fixes `data/problems.txt` records every blocked run.

### Search settings

| Setting | Local `.env` | Default in `config.py` |
|---|---|---|
| `AREAS` | East Village | none (the run fails without one) |
| `MIN_PRICE` / `MAX_PRICE` | 2000 / 4500 | 2000 / 4500 |
| `MIN_BEDS` / `MAX_BEDS` | 1 / 2 | 1 / 2 |
| `BATHS` | 1 | 1 |
| `AMENITIES` | laundry, dishwasher | none |
| `NO_FEE` | false | false |

The live scraper uses GitHub Actions secrets, **not** this `.env`. The two probably differ: it has saved listings up to $4,850, above the local $4,500 limit. GitHub won't show secret values, so ask the owner.

## 4. How it works

```
GitHub Actions cron / CLI ─► main.py ─► Monitor ─► Search ─► Parser ─► new listings
Flask POST /search ────────►   │                                          │
                               ├─ 1. save each listing (Database) ◄───────┘
                               └─ 2. send one digest of all unsent (EmailNotifier)
```

1. `main()` sleeps 0 to 30 seconds, then opens a `Monitor` (one `requests.Session`, `Config`, `Database`).
2. `Search` validates parameters, maps area names to IDs using `areas.json`, and builds the URL.
3. `fetch()` visits the homepage for cookies, then the search URL. It makes up to 3 attempts, retrying 403s, 429s, exceptions and unreadable pages with backoff. If all fail it raises `ScrapeError`. A page headed "No results" is a valid empty search.
4. `Parser` reads `li` elements whose class matches `ListingCardsList_listCardWrapper`.
5. It drops known IDs, areas that weren't searched, featured listings, and anything matching `Config.filters`.
6. `main()` saves the listings, then sends one email covering everything not yet emailed, including listings from earlier failed emails. If the scrape or email failed, `main()` then raises. From the command line that is logged to `data/problems.txt`; in the web app it is shown on the page. The notifier fetches each listing page for its photo, and up to 8 pages again for map addresses.

URL format: `https://streeteasy.com/for-rent/nyc/status:open|price:2000-4500|area:117|beds:1-2|baths:>=1|amenities:laundry,dishwasher|no_fee:?sort_by=listed_desc`

Only the first page of results is read.

### Files

| Path | Role |
|---|---|
| `main.py` | Entry point; orders save, then email |
| `src/streeteasymonitor/config.py` | Env vars, defaults, post-scrape filters, request headers |
| `src/streeteasymonitor/monitor.py` | Holds the session, config and database for a run |
| `src/streeteasymonitor/search.py` | Validation, fetch and retry, HTML parsing, filtering |
| `src/streeteasymonitor/database.py` | SQLite access |
| `src/streeteasymonitor/email_notifier.py` | Digest email, photos, static map |
| `src/streeteasymonitor/utils.py` | NYC timestamps, area map, URL builder |
| `src/streeteasymonitor/data/areas.json` | 349 StreetEasy areas (name, ID, parent, boundary) |
| `app/__init__.py` | Flask app factory, login, rate limits, all routes |
| `app/app.py`, `app/forms.py` | Dev server on port 8002; search form |
| `app/templates/`, `app/static/` | UI (`index.html` is unused) |
| `.github/workflows/scrape.yml` | Production schedule; commits the database back |
| `data/db.sqlite3` | Live data, deliberately tracked in git |
| `data/problems.txt` | Log of failed scrapes and emails; created on the first problem |
| `cron/`, `Dockerfile`, `render.yaml` | Alternative ways to run it |
| `scripts/test_send.py` | Sends a real test email |

### Database

One table, `listings`: `id`, `created_at` (UTC), `listing_id` (unique), `url`, `price` (REAL), `address`, `neighborhood`, `listed_by`, `emailed_at` (empty until the email is sent). Older databases get `emailed_at` automatically on first use, with existing rows marked as sent. The committed database also has an unused `is_featured` column that `create_table()` doesn't create. There is no general migration system.

`listing_id` is `<building-slug>_<unit>`, taken from the listing URL.

### Web routes

All routes except `/login` require login. There is one admin user.

| Route | Purpose |
|---|---|
| `/` | Totals and the 10 latest listings |
| `/listings` | Browse; filter by neighborhood and price |
| `/search` | Run a search; HTMX swaps in the results table |
| `/<path:url>` | Opens a listing, using its Paddaddy page if offermate.app finds an exact match |
| `/login`, `/logout` | Session handling |

The "Contacted" column is left over from the original project. It really means "first seen".

### Production schedule

GitHub Actions runs 10 times a day, roughly every two hours from 7am to 2am Eastern, at irregular minutes. Cron is in UTC and the comments assume EST, so runs are an hour later in summer. Each run commits the database with `[skip ci]`, along with `data/problems.txt` if anything went wrong.

### External services

StreetEasy (scraped), an SMTP server (Gmail by default), Google Static Maps (optional), offermate.app and paddaddy.app (link lookup), and CDNs for front-end libraries.

## 5. Decisions to preserve

- **Save before emailing, then mark as sent.** Unsent listings are retried on the next run, and sent ones never repeat. The workflow must always commit the database for this to work.
- **Scraper problems are logged, not raised to GitHub.** The owner doesn't want "run failed" emails, so `main.py` exits normally, adds a line to `data/problems.txt` and shows a warning on the Actions run page. Don't change this to a failing exit code.
- **The strict area filter is intentional.** StreetEasy mixes in sponsored listings from elsewhere. Names must match exactly, so listings labelled with a sub-neighborhood are dropped too.
- **Featured listings are excluded** through `Config.filters['is_featured']`, and that flag is not stored.
- **The database stays in git.** It is the scheduled job's only memory. Un-tracking it would cause every listing to be emailed again.
- **Delays, retries and irregular run times are deliberate.** They were added in December 2025 after 403 errors from StreetEasy. Don't raise the request rate.
- **No map zoom is set**, so Google fits all the markers.
- **Inserts use a column whitelist**, so a new field must be added to `ALLOWED_COLUMNS` as well as the schema.
- **`ADMIN_PASSWORD` has no default**, and the web app refuses to start without it.

## 6. Known issues

### Open

Found by reading the code.

1. **The parser depends on StreetEasy's CSS class names** and on text guesses for address and neighborhood. All 349 saved listings have usable addresses, and live pages still matched on 2026-12-28. A redesign would now be logged as a problem.
2. **The Google Maps key is exposed** in each email's image URL and printed by `test_send.py`. Restrict the key in Google Cloud.
3. **The dev server is unsafe to expose.** `app/app.py` uses `debug=True` on `0.0.0.0`.
4. **Web searches block the request** through the random delay, scrape and email. The likely result is a timeout behind a proxy.
5. **The login form has no CSRF token**, and rate limits are held in memory per process.
6. **Smaller items:** photo and map steps fetch the same pages separately, and listing text isn't escaped in the email HTML.
7. **The bathroom filter may not work.** StreetEasy described a `baths:>=1` search as "at least 0 bathrooms". Not investigated.

### Fixed on 2026-12-28

Each fix was tested with network calls stubbed; no real scrape or email was run. They are on branch `fix/web-app-bugs`, which was on GitHub but not merged when this was written. Check whether it has been merged since. The live scraper runs whatever is on GitHub's `main`.

- The web app now loads `.env` at startup.
- The search form accepts 0 for price, bedrooms (studios) and bathrooms. How StreetEasy itself treats `beds:0-…` has not been checked.
- `/login?next=` only redirects within the site.
- The listing redirect checks the real hostname.
- `scripts/test_send.py` runs without `PYTHONPATH`.
- `gunicorn` is in `requirements.txt`.
- `.env.example` uses valid area and amenity names.
- Blocked, failed or unreadable scrapes are logged to `data/problems.txt` instead of looking like "No new listings".
- Listings whose email failed are retried on the next run.
- Request headers no longer offer Brotli, which `requests` can't decode here.

### Repo docs that are out of date

- `README.md` and `DEPLOY_GITHUB_ACTIONS.md` say it runs every 30 minutes. The workflow is authoritative.
- `README.md` warns about messaging brokers and links the original repo for cloning. Neither applies to this fork.
- `README_RUN.md` says listings are saved after the email is sent. It is the reverse; the email status is recorded afterwards.
- `.github/copilot-instructions.md` mentions a `Messager` class that no longer exists.
- `TROUBLESHOOTING_403.md` says GitHub's servers are probably blocked. Runs there still succeed at least some of the time.

## 7. Setup

```bash
git clone git@github.com:ntekarli/streeteasy-monitor.git
cd streeteasy-monitor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env` from the old machine, or create it from `.env.example`.

| Variable | Needed for |
|---|---|
| `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `EMAIL_RECIPIENT` | Email. Gmail needs an app password. Port 587 with STARTTLS; port 465 won't work |
| `MAPS_STATIC_API_KEY` | Map image (optional) |
| `AREAS` | Every CLI run. Comma-separated or a JSON list, using exact names |
| `MIN_PRICE`, `MAX_PRICE`, `MIN_BEDS`, `MAX_BEDS`, `BATHS`, `AMENITIES`, `NO_FEE` | Search settings (optional) |
| `ADMIN_PASSWORD` | Web app (required). Not in the current local `.env` |
| `SECRET_KEY` | Web app. If unset, sessions reset on restart and break across workers |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH` | Web app (optional). The username defaults to `admin` |

Valid amenities: `pets`, `doorman`, `laundry`, `elevator`, `private_outdoor_space`, `dishwasher`, `washer_dryer`, `gym`.

Run a search. This contacts StreetEasy, writes to the tracked database and sends a real email:

```bash
python main.py
```

Run the web app at http://localhost:8002. Add `ADMIN_PASSWORD` to `.env` first:

```bash
python -m app.app
```

Send a test email:

```bash
python scripts/test_send.py
```

## 8. Moving checklist

**Switching AI assistant only:** give it this file and, ideally, repo access. Hosting, secrets and data stay as they are.

**Also moving computer or GitHub account:**

- [ ] Run `git pull` so you have the newest listings.
- [ ] Move `.env` privately. It isn't in git.
- [ ] On a new GitHub repo, re-enter the Actions secrets. They can't be exported.
- [ ] Allow Actions to write to the repo so it can save the database.
- [ ] Disable the old workflow, or both copies will send emails.
- [ ] If the repo is or becomes public, note that the SMTP username appears in two December 2025 commits (`ec95225`, `970fbaa`). The current SMTP password and Maps key were not found in git history.

There is no `CLAUDE.md` or saved assistant memory to carry over. `.github/copilot-instructions.md` is the only AI-specific file.

## 9. Suggested next steps

These are suggestions, not commitments the owner has made.

1. Merge `fix/web-app-bugs`, if that hasn't happened yet.
2. After merging, check `data/problems.txt` after a week or so to learn whether blocking explains the slowdown.
3. Add parser tests using a saved results page. `.gitignore` excludes `tests/` and `test.*`, so change that first.
4. Before deploying the web app, deal with items 3 to 5.
5. Correct the outdated docs.

The README's own open to-dos are contact fields in the form, other ways to run continuously, pagination, class documentation and tests.

StreetEasy's terms may restrict scraping. The README limits this tool to personal, non-commercial use.

---

# Appendix A: source code

Exact copies of the working files, including the fixes in section 6. Left out: `areas.json` (condensed in Appendix B), the database, images, the licence (MIT), the existing docs, and the unused `index.html`.

## `main.py`

~~~~python
import os
import random
import time
from pathlib import Path

from src.streeteasymonitor.monitor import Monitor
from src.streeteasymonitor.config import Config
from src.streeteasymonitor.email_notifier import EmailNotifier
from src.streeteasymonitor.search import ScrapeError
from src.streeteasymonitor.utils import get_datetime


PROBLEM_LOG = Path(__file__).resolve().parent / 'data' / 'problems.txt'


def log_problem(error):
    """Record a failed run in data/problems.txt, one line each."""
    message = ' '.join(str(error).split())[:300] or type(error).__name__
    with open(PROBLEM_LOG, 'a', encoding='utf-8') as f:
        f.write(f'{get_datetime()} {message}\n')
    if os.environ.get('GITHUB_ACTIONS'):
        # Shows as a warning on the run's page without failing it
        print(f'::warning title=StreetSweeper::{message}')


def main(**kwargs):
    # Add random delay (0-30 seconds) to avoid predictable timing patterns
    # This helps prevent detection when running on schedules
    delay = random.uniform(0, 30)
    print(f'{get_datetime()} Starting in {delay:.1f} seconds to randomize timing...')
    time.sleep(delay)

    try:
        with Monitor(**kwargs) as monitor:
            errors = []

            try:
                listings = monitor.run()
            except ScrapeError as e:
                # Carry on, so listings from an earlier failed email still get sent
                print(f'{get_datetime()} {e}')
                errors.append(str(e))
                listings = []

            if listings:
                print(f'{get_datetime()} Found {len(listings)} listings')
                # Save before emailing, so nothing is lost or found twice if the email fails
                for listing in listings:
                    monitor.db.insert_new_listing(listing)

            # Includes any listings whose email failed on a previous run
            pending = monitor.db.get_unemailed_listings()
            if pending:
                email_notifier = EmailNotifier(monitor.config.get_email_config())
                if email_notifier.send_batch_notification(pending):
                    monitor.db.mark_emailed(pending)
                    print(f'{get_datetime()} Email sent for {len(pending)} listings\n')
                else:
                    errors.append(f'Email failed; {len(pending)} listings will be retried next run')

            # Tell the caller, so problems don't look like a quiet day
            if errors:
                raise RuntimeError('; '.join(errors))
    except Exception as e:
        print(f'Fatal error in main: {e}')
        import traceback
        traceback.print_exc()
        raise


if __name__ == '__main__':
    # Log problems rather than exiting with an error: a failed GitHub Actions
    # run sends an email every time
    try:
        main(**Config().get_search_params())
    except Exception as e:
        log_problem(e)
~~~~

## `src/streeteasymonitor/config.py`

~~~~python
from environs import Env
from fake_useragent import UserAgent


class Config:
    defaults = {
        'min_price': 2000,
        'max_price': 4500,
        'min_beds': 1,
        'max_beds': 2,
        'baths': 1,
        'areas': [
            # 'Carroll Gardens',
            # 'Clinton Hill',
            # 'Cobble Hill',
            # 'Crown Heights',
            # 'East Village',
            # 'Fort Greene',
            # 'Gowanus',
            # 'Greenpoint',
            # 'Park Slope',
            # 'Prospect Heights',
            # 'Prospect Lefferts Gardens',
            # 'Williamsburg',
            # 'Bedford-Stuyvesant',
            # 'Boerum Hill',
            # 'DUMBO',
            # 'Downtown Brooklyn',
            # 'Ridgewood',
            # 'Brooklyn Heights',
            # 'Lower East Side',
            # 'Upper East Side',
        ],
        'amenities': [
            # 'pets',
            # 'doorman',
            # 'laundry',
            # 'elevator',
            # 'private_outdoor_space',
            # 'dishwasher',
            # 'washer_dryer',
            # 'gym',
        ],
        'no_fee': False,
    }

    filters = {
        'is_featured': [True],  # Exclude featured listings
        'address': [
            # 'Herkimer',
            # 'Fulton',
        ],
        'neighborhood': [
            # 'Ocean Hill',
            # 'Flatbush',
            # 'Bushwick',
            # 'Weeksville',
            # 'Stuyvesant Heights',
            # 'New Development',
        ],
    }

    def __init__(self):
        self.env = Env()
        self.env.read_env()
        self._ua = UserAgent()  # Cache UserAgent instance for performance

    def get_headers(self):
        # Rotate user agents to avoid detection
        # Use fake-useragent library to get realistic, rotating user agents
        try:
            user_agent = self._ua.random
        except Exception:
            # Fallback to a recent Chrome user agent if fake-useragent fails
            user_agent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

        return {
            'User-Agent': user_agent,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            # No 'br': requests can't decode Brotli without an extra package
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Referer': 'https://www.google.com/',  # Make it look like traffic from Google
            'DNT': '1',
            'Cache-Control': 'max-age=0',
        }

    def get_email_config(self):
        port_str = self.env('SMTP_PORT', default='587')
        port = int(port_str) if port_str else 587
        return {
            'server': self.env('SMTP_SERVER', default='smtp.gmail.com'),
            'port': port,
            'username': self.env('SMTP_USERNAME', default=''),
            'password': self.env('SMTP_PASSWORD', default=''),
            'recipient': self.env('EMAIL_RECIPIENT', default=''),
            'maps_api_key': self.env('MAPS_STATIC_API_KEY', default=''),
        }

    def _parse_list(self, value: str):
        """Parse a CSV or JSON-style list from an environment string."""
        if not value:
            return []
        v = value.strip()
        if v.startswith('['):
            try:
                import json

                return json.loads(v)
            except Exception:
                pass
        return [item.strip() for item in v.split(',') if item.strip()]

    def get_search_params(self):
        """Load search parameters from environment (or fall back to defaults).

        Returns a dict suitable to pass into `main(**params)`.
        """
        # numeric fields - fall back to defaults if not set or empty
        def _int_env(name, default):
            s = self.env(name, default=str(default))
            return int(s) if s and str(s).strip() != '' else int(default)

        return {
            'min_price': _int_env('MIN_PRICE', self.defaults['min_price']),
            'max_price': _int_env('MAX_PRICE', self.defaults['max_price']),
            'min_beds': _int_env('MIN_BEDS', self.defaults['min_beds']),
            'max_beds': _int_env('MAX_BEDS', self.defaults['max_beds']),
            'baths': _int_env('BATHS', self.defaults['baths']),
            'areas': self._parse_list(self.env('AREAS', default=','.join(self.defaults['areas']))),
            'amenities': self._parse_list(self.env('AMENITIES', default=','.join(self.defaults['amenities']))),
            'no_fee': self.env('NO_FEE', default=str(self.defaults.get('no_fee', False))).lower() in ('1', 'true', 'yes'),
        }
~~~~

## `src/streeteasymonitor/database.py`

~~~~python
import os
import sqlite3


class Database:
    def __init__(self):
        self.base_dir = os.path.dirname(os.path.abspath(__file__))
        self.data_dir = os.path.join(self.base_dir, '../..', 'data')
        self.db_path = os.path.join(self.data_dir, 'db.sqlite3')

        os.makedirs(self.data_dir, exist_ok=True)
        self.create_table()

    def create_table(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS listings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    listing_id TEXT UNIQUE,
                    url TEXT,
                    price REAL,
                    address TEXT,
                    neighborhood TEXT,
                    listed_by TEXT,
                    emailed_at TIMESTAMP
                )
            """)
            conn.commit()
        self._add_emailed_at_column()

    def _add_emailed_at_column(self):
        """Upgrade databases created before email delivery was tracked.

        Existing listings are marked as emailed so they aren't all sent again.
        """
        def has_column(conn):
            return any(row[1] == 'emailed_at' for row in conn.execute('PRAGMA table_info(listings)'))

        with sqlite3.connect(self.db_path) as conn:
            if has_column(conn):
                return
            conn.execute('BEGIN IMMEDIATE')
            if not has_column(conn):  # Another process may have just added it
                conn.execute('ALTER TABLE listings ADD COLUMN emailed_at TIMESTAMP')
                conn.execute('UPDATE listings SET emailed_at = created_at')

    def get_unemailed_listings(self):
        """Get saved listings that haven't been emailed yet, newest first."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                'SELECT * FROM listings WHERE emailed_at IS NULL ORDER BY created_at DESC, id ASC'
            ).fetchall()
        # Prices are stored as REAL; show $3500 rather than $3500.0
        return [{**dict(row), 'price': f"{row['price']:.0f}"} for row in rows]

    def mark_emailed(self, listings):
        """Record that these listings were sent."""
        with sqlite3.connect(self.db_path) as conn:
            conn.executemany(
                'UPDATE listings SET emailed_at = CURRENT_TIMESTAMP WHERE listing_id = ?',
                [(listing['listing_id'],) for listing in listings],
            )

    def get_existing_ids(self):
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT listing_id FROM listings')
            return set(row[0] for row in cursor.fetchall())

    def get_listings_sorted(self, limit=None):
        """Get all listings sorted by created_at descending.

        Args:
            limit (int, optional): Maximum number of results to return. Defaults to None (all results).

        Returns:
            list[dict]: List of listing dictionaries.
        """
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            if limit:
                cursor.execute('SELECT * FROM listings ORDER BY created_at DESC LIMIT ?', (limit,))
            else:
                cursor.execute('SELECT * FROM listings ORDER BY created_at DESC')
            return [dict(row) for row in cursor.fetchall()]

    def get_statistics(self):
        """Get database statistics.

        Returns:
            dict: Statistics including total count, average price, etc.
        """
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            # Total count
            cursor.execute('SELECT COUNT(*) FROM listings')
            total = cursor.fetchone()[0]

            # Average price
            cursor.execute('SELECT AVG(price) FROM listings')
            avg_price = cursor.fetchone()[0] or 0

            # Unique neighborhoods count
            cursor.execute('SELECT COUNT(DISTINCT neighborhood) FROM listings WHERE neighborhood IS NOT NULL')
            neighborhoods = cursor.fetchone()[0]

            return {
                'total_listings': total,
                'avg_price': avg_price,
                'neighborhoods_count': neighborhoods
            }

    def insert_new_listing(self, listing):
        # Whitelist allowed columns to prevent SQL injection
        ALLOWED_COLUMNS = {'listing_id', 'url', 'price', 'address', 'neighborhood', 'listed_by'}

        # Remove is_featured field and any other non-whitelisted fields
        listing_to_insert = {
            k: v for k, v in listing.items()
            if k in ALLOWED_COLUMNS
        }

        if not listing_to_insert:
            raise ValueError('No valid columns to insert')

        # Build query with whitelisted columns
        columns = ', '.join(listing_to_insert.keys())
        placeholders = ', '.join('?' * len(listing_to_insert))
        sql = f'INSERT OR IGNORE INTO listings ({columns}) VALUES ({placeholders})'

        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(sql, tuple(listing_to_insert.values()))
            conn.commit()

            # Check if insert was successful (rowcount > 0)
            if cursor.rowcount > 0:
                from .utils import get_datetime
                print(f'{get_datetime()} ✓ Saved listing: {listing.get("listing_id")} ({listing.get("address")})')
            # If rowcount == 0, it means IGNORE was triggered (duplicate key)
~~~~

## `src/streeteasymonitor/email_notifier.py`

~~~~python
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from urllib.parse import quote
from .utils import get_datetime


class EmailNotifier:
    def __init__(self, smtp_config):
        self.smtp_server = smtp_config['server']
        self.smtp_port = smtp_config['port']
        self.sender_email = smtp_config['username']
        self.sender_password = smtp_config['password']
        self.recipient_email = smtp_config['recipient']
        self.maps_api_key = smtp_config.get('maps_api_key', '')

    def send_batch_notification(self, listings):
        """Send one email with all listings in HTML format."""
        if not listings:
            return False
            
        subject = f"StreetSweeper: {len(listings)} New Rental{'s' if len(listings) != 1 else ''} Found"

        try:
            # Check the login first, so a broken mail setup doesn't cost
            # a round of listing page requests on every retry
            with self._connect():
                pass

            html_body = self._format_html_email(listings)
            text_body = self._format_text_email(listings)
            self._send_email(subject, html_body, text_body)
            print(f'{get_datetime()} Batch email sent successfully with {len(listings)} listings\n')
            return True
        except Exception as e:
            print(f'{get_datetime()} Error sending batch email: {e}\n')
            return False

    def _format_html_email(self, listings):
        """Format all listings as HTML email with photos and cards."""
        import time
        import random
        
        # Build map image URL if API key is available
        map_img_html = ''
        if self.maps_api_key:
            map_url = self._build_static_map_url(listings)
            if map_url:
                map_img_html = f'<img src="{map_url}" alt="Map" style="width: 100%; max-width: 600px; height: auto; margin-bottom: 20px; border-radius: 8px;">'
        
        # Build listing cards
        cards_html = ''
        for i, listing in enumerate(listings):
            # Add random delay between photo fetches (except for first one)
            if i > 0:
                delay = random.uniform(1.5, 3.5)
                time.sleep(delay)
            
            photo_url = self._get_listing_photo(listing['url'])
            
            cards_html += f'''
            <div style="background: white; border-radius: 12px; overflow: hidden; margin-bottom: 20px; box-shadow: 0 2px 8px rgba(0,0,0,0.1);">
                <img src="{photo_url}" alt="{listing['address']}" style="width: 100%; height: 250px; object-fit: cover;">
                <div style="padding: 20px;">
                    <h2 style="margin: 0 0 10px 0; font-size: 24px; color: #2c3e50;">
                        <a href="{listing['url']}" style="color: #2c3e50; text-decoration: none;">{listing['address']}</a>
                    </h2>
                    <p style="margin: 5px 0; color: #7f8c8d; font-size: 14px;">📍 {listing['neighborhood']}</p>
                    <p style="margin: 15px 0; font-size: 32px; font-weight: bold; color: #27ae60;">${listing['price']}</p>
                    <a href="{listing['url']}" style="display: inline-block; background: #3498db; color: white; padding: 12px 24px; text-decoration: none; border-radius: 6px; font-weight: bold; margin-top: 10px;">View Listing</a>
                </div>
            </div>
            '''
        
        # Complete HTML email
        html = f'''
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
        </head>
        <body style="margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; background-color: #f5f5f5;">
            <div style="max-width: 600px; margin: 0 auto; padding: 20px;">
                <div style="text-align: center; margin-bottom: 30px;">
                    <h1 style="color: #2c3e50; margin: 0 0 10px 0;">🏠 StreetSweeper</h1>
                    <p style="color: #7f8c8d; margin: 0;">Found {len(listings)} new rental listing{'s' if len(listings) != 1 else ''} matching your criteria</p>
                </div>
                
                {map_img_html}
                
                {cards_html}
                
                <div style="text-align: center; margin-top: 30px; padding: 20px; color: #95a5a6; font-size: 12px;">
                    <p>StreetSweeper - Automated Rental Monitoring</p>
                </div>
            </div>
        </body>
        </html>
        '''
        return html
    
    def _format_text_email(self, listings):
        """Format all listings as plain text email (fallback)."""
        text = f"StreetSweeper - Found {len(listings)} new listing{'s' if len(listings) != 1 else ''}\n\n"
        
        for i, listing in enumerate(listings, 1):
            text += f"{i}. {listing['address']}\n"
            text += f"   Price: ${listing['price']}\n"
            text += f"   Neighborhood: {listing['neighborhood']}\n"
            text += f"   URL: {listing['url']}\n\n"
        
        text += "---\nStreetSweeper - Automated Rental Monitoring"
        return text
    
    def _get_listing_photo(self, listing_url):
        """Extract the first photo URL from a StreetEasy listing page."""
        try:
            import requests
            from fake_useragent import UserAgent
            from bs4 import BeautifulSoup
            
            ua = UserAgent()
            headers = {
                'user-agent': ua.random,
                'accept-language': 'en-US,en;q=0.9',
                'referer': 'https://streeteasy.com/',
            }
            
            # Fetch the listing page
            response = requests.get(listing_url, headers=headers, timeout=15)
            if response.status_code != 200:
                print(f"  Warning: Photo fetch returned status {response.status_code} for {listing_url}")
                return self._get_placeholder_image()
            
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Try multiple selectors for images
            # Look for meta og:image tag (most reliable)
            og_image = soup.find('meta', property='og:image')
            if og_image:
                return og_image.get('content', self._get_placeholder_image())
            
            # Look for photo gallery images
            img = soup.find('img', class_=lambda x: x and 'photo' in str(x).lower())
            if img and img.get('src'):
                return img['src']
            
            # Look for any Zillow static image
            img = soup.find('img', src=lambda x: x and 'photos.zillowstatic.com' in x)
            if img:
                return img['src']
            
            return self._get_placeholder_image()
            
        except Exception as e:
            print(f"  Warning: Could not fetch photo for listing: {e}")
            return self._get_placeholder_image()
    
    def _get_placeholder_image(self):
        """Return a placeholder image URL."""
        return 'https://via.placeholder.com/600x400/3498db/ffffff?text=No+Image+Available'
    
    def _get_full_address_with_zip(self, listing_url):
        """Extract full address including ZIP code from listing page."""
        try:
            import requests
            from fake_useragent import UserAgent
            from bs4 import BeautifulSoup
            import re
            
            ua = UserAgent()
            headers = {
                'user-agent': ua.random,
                'accept-language': 'en-US,en;q=0.9',
                'referer': 'https://streeteasy.com/',
            }
            
            response = requests.get(listing_url, headers=headers, timeout=10)
            if response.status_code != 200:
                return None
            
            soup = BeautifulSoup(response.content, 'html.parser')
            
            # Look for address with ZIP in the page text
            # StreetEasy typically shows full address like "123 Main St, Brooklyn, NY 11201"
            page_text = soup.get_text()
            
            # Match pattern: Address, Borough, NY ZIP
            zip_pattern = r'([^\n]+),\s*(Brooklyn|Manhattan|Queens|Bronx|Staten Island),\s*NY\s*(\d{5})'
            match = re.search(zip_pattern, page_text)
            
            if match:
                return f"{match.group(1).strip()}, {match.group(2)}, NY {match.group(3)}"
            
            return None
            
        except Exception as e:
            print(f"  Warning: Could not fetch full address: {e}")
            return None
    
    def _build_static_map_url(self, listings):
        """Build Google Static Maps URL with markers for all listing addresses."""
        import time
        import random
        
        if not self.maps_api_key or not listings:
            return None
        
        # Take up to 8 listings for the map
        map_listings = listings[:8]
        
        # Build markers parameter
        markers = []
        for i, listing in enumerate(map_listings):
            # Add random delay between address fetches (except for first one)
            if i > 0:
                delay = random.uniform(1.0, 2.5)
                time.sleep(delay)
            
            # Get full address with ZIP from listing page for accurate geocoding
            full_address = self._get_full_address_with_zip(listing['url'])
            
            if full_address:
                markers.append(f"markers=color:red%7C{quote(full_address)}")
            elif listing['address'] and listing['address'] != 'N/A':
                # Fallback to basic address if full address extraction fails
                address_clean = listing['address'].replace('#', '').strip()
                markers.append(f"markers=color:red%7C{quote(address_clean + ', New York, NY')}")
        
        if not markers:
            return None
        
        # Build complete URL
        # Note: No zoom/center specified - Google Maps will auto-fit to show all markers
        markers_str = '&'.join(markers)
        map_url = f"https://maps.googleapis.com/maps/api/staticmap?size=600x300&maptype=roadmap&{markers_str}&key={self.maps_api_key}"

        return map_url

    def _connect(self):
        """Open a logged-in SMTP connection."""
        server = smtplib.SMTP(self.smtp_server, self.smtp_port, timeout=30)
        try:
            server.starttls()
            server.login(self.sender_email, self.sender_password)
        except Exception:
            server.close()
            raise
        return server

    def _send_email(self, subject, html_body, text_body):
        """Send email via SMTP with HTML and plain text alternatives."""
        message = MIMEMultipart('alternative')
        message['From'] = self.sender_email
        message['To'] = self.recipient_email
        message['Subject'] = subject
        
        # Attach both plain text and HTML versions
        message.attach(MIMEText(text_body, 'plain'))
        message.attach(MIMEText(html_body, 'html'))

        with self._connect() as server:
            server.send_message(message)
~~~~

## `src/streeteasymonitor/monitor.py`

~~~~python
import requests

from src.streeteasymonitor.search import Search
from src.streeteasymonitor.database import Database
from src.streeteasymonitor.email_notifier import EmailNotifier
from src.streeteasymonitor.config import Config


class Monitor:
    def __init__(self, **kwargs):
        self.config = Config()
        self.db = Database()

        self.session = requests.Session()
        self.session.headers.update(self.config.get_headers())

        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, *args, **kwargs):
        self.session.close()

    def run(self):
        """Fetch new listings and return them. Caller handles email/DB insertion."""
        self.search = Search(self)
        self.listings = self.search.fetch()
        return self.listings
~~~~

## `src/streeteasymonitor/search.py`

~~~~python
import json
import re

from bs4 import BeautifulSoup

from .config import Config
from .utils import build_url, get_datetime, get_area_map


class ScrapeError(RuntimeError):
    """StreetEasy could not be searched, as opposed to having no new listings."""


class Search:
    """A search based on the current session, database instance, and keyword arguments for constructing a StreetEasy search URL.

    Attributes:
        area_map (dict[str, str]): A mapping of StreetEasy's neighborhood names and corresponding codes used for URL construction.
    """

    area_map: dict[str, str] = get_area_map()

    def __init__(self, monitor) -> None:
        """Initializes the search.

        Args:
            monitor (Monitor): A Monitor instance encapsulating a session, a database connection, and keyword arguments for constructing a search URL.

        Attributes:
            session (requests.Session): The session instance.
            db (Database): The database instance.
            kwargs (dict[str, str]): The search parameter components.
            codes (list[str, str]): The StreetEasy neighborhood codes corresponding to selected neighborhood names.

            price (str): The price range component of the search URL.
            area (str): The neighborhood code component of the search URL.
            beds (str): The number of beds component of the search URL.

            parameters (dict[str, str]): Dictionary mapping query components for URL construction.
            url (str): Search URL for the current query.
            listings (list[dict[str, str]]): Listings corresponding to the current search - initially empty.
        """

        self.session = monitor.session
        self.db = monitor.db
        self.kwargs = monitor.kwargs

        # Validate required parameters
        if not self.kwargs.get('areas'):
            raise ValueError('At least one area must be specified for the search')

        # Validate that all areas exist in the area map
        invalid_areas = [area for area in self.kwargs['areas'] if area not in Search.area_map]
        if invalid_areas:
            raise ValueError(f'Invalid area(s): {", ".join(invalid_areas)}')

        self.codes = [Search.area_map[area] for area in self.kwargs['areas']]

        # Validate price range
        min_price = self.kwargs.get('min_price', 0)
        max_price = self.kwargs.get('max_price', 0)
        if min_price < 0 or max_price < 0:
            raise ValueError('Price values must be non-negative')
        if max_price > 0 and min_price > max_price:
            raise ValueError('Minimum price cannot be greater than maximum price')

        # Validate bedroom range
        min_beds = self.kwargs.get('min_beds', 0)
        max_beds = self.kwargs.get('max_beds', 0)
        if min_beds < 0 or max_beds < 0:
            raise ValueError('Bedroom values must be non-negative')
        if max_beds > 0 and min_beds > max_beds:
            raise ValueError('Minimum beds cannot be greater than maximum beds')

        self.area = ','.join(self.codes)
        self.price = f"{self.kwargs['min_price']}-{self.kwargs['max_price']}"
        self.beds = f"{self.kwargs['min_beds']}-{self.kwargs['max_beds']}"
        self.baths = f">={self.kwargs['baths']}"
        self.amenities = f"{','.join(self.kwargs.get('amenities', []))}"
        self.no_fee = f"{1 if self.kwargs.get('no_fee') == True else ''}"


        self.parameters = {
            'status': 'open',
            'price': self.price,
            'area': self.area,
            'beds': self.beds,
            'baths': self.baths,
            'amenities': self.amenities,
            'no_fee': self.no_fee,
        }

        self.url = build_url(**self.parameters)
        self.listings = []

    def fetch(self) -> list[dict[str, str]]:
        """Check the search URL for new listings.

        Raises:
            ScrapeError: If every attempt was blocked, failed, or returned an unreadable page.
        """
        import time

        print(f'Running script with parameters:\n{json.dumps(self.parameters, indent=2)}\n')
        print(f'URL: {self.url}')

        # Retry logic with exponential backoff
        max_retries = 3
        retry_delay = 2  # seconds

        failure = None

        for attempt in range(max_retries):
            try:
                # Always visit homepage first to establish session like a real user
                # This helps avoid 403 errors
                if attempt == 0:
                    # First attempt - visit homepage to establish cookies
                    self.session.get('https://streeteasy.com/', timeout=30)
                    time.sleep(1.5)  # Small delay between requests
                else:
                    print(f'{get_datetime()} Retry attempt {attempt}/{max_retries - 1}...')
                    time.sleep(retry_delay * (2 ** (attempt - 1)))  # Exponential backoff
                    # Visit homepage again to refresh session
                    self.session.get('https://streeteasy.com/for-rent/nyc', timeout=30)
                    time.sleep(2)

                self.r = self.session.get(self.url, timeout=30)
                
                if self.r.status_code == 200:
                    parser = Parser(self.r.content, self.db, self.kwargs)
                    self.listings = parser.listings
                    failure = None
                    break  # Success, exit retry loop
                failure = f'StreetEasy returned status code {self.r.status_code}'
                if self.r.status_code in [403, 429]:
                    print(f'{get_datetime()} Error: Received status code {self.r.status_code}')
                    if attempt < max_retries - 1:
                        print(f'{get_datetime()} Will retry with exponential backoff...\n')
                        continue
                    else:
                        print(f'{get_datetime()} Max retries reached.\n')
                else:
                    print(f'{get_datetime()} Error: Received status code {self.r.status_code}\n')
                    break
                    
            except Exception as e:
                failure = str(e) or type(e).__name__
                print(f'{get_datetime()} Error fetching listings: {e}')
                if attempt < max_retries - 1:
                    print(f'{get_datetime()} Will retry...\n')
                    continue
                else:
                    print(f'{get_datetime()} Max retries reached.\n')
                    break

        if failure:
            raise ScrapeError(f'Search failed: {failure}')

        if not self.listings:
            print(f'{get_datetime()} No new listings.\n')

        return self.listings


class Parser:
    """Separates parsing functionality from search.

    Attributes:
        price_pattern (re.Pattern): Regular expression used for stripping commas and dollar signs from listing price.
    """

    price_pattern = re.compile(r'[$,]')

    def __init__(self, content: bytes, db, kwargs: dict = None) -> None:
        """Initialize the parse object.

        Args:
            content (bytes): HTML content of a successful GET request to the search URL.
            db (Database): Database instance used for fetching listing IDs that already exist in the database.
            kwargs (dict): Search parameters including areas for filtering.

        Attributes:
            soup (bs4.BeautifulSoup): Beautiful Soup object for parsing HTML contents.
            existing_ids (list[str]): Listing IDs that have already been stored in the database.
            kwargs (dict): Search parameters for filtering.
        """

        self.soup = BeautifulSoup(content, 'html.parser')
        self.existing_ids = db.get_existing_ids()
        self.kwargs = kwargs or {}

    def parse(self, card) -> dict[str, str]:
        """Parse the contents of one listing."""
        # Find the link to get URL and extract listing ID from it
        link = card.find('a', href=re.compile(r'/building/[^/]+/\w+'))
        if not link:
            return None
        
        url = link['href']
        # Extract building slug and unit ID from URL (e.g., /building/foo-bar/123)
        match = re.search(r'/building/([^/]+)/(\w+)', url)
        if match:
            building_slug = match.group(1)
            unit_id = match.group(2)
            listing_id = f"{building_slug}_{unit_id}"
        else:
            return None
        
        # Find price (look for span with $ symbol)
        price_elem = None
        for elem in card.find_all('span'):
            text = elem.get_text(strip=True)
            if text.startswith('$') and text[1:].replace(',', '').isdigit():
                price_elem = elem
                break
        
        if not price_elem:
            return None
        
        price = Parser.price_pattern.sub('', price_elem.get_text())
        
        # Get all text from card
        all_text = list(card.stripped_strings)
        
        # Find address (look for text with street/avenue and apartment number like "#4A")
        address = 'N/A'
        for text in all_text:
            # Skip "in [Neighborhood]" pattern
            if text.startswith('in '):
                continue
            # Look for street addresses or building names with unit numbers
            if ('#' in text or any(word in text.lower() for word in ['street', 'avenue', 'road', 'st ', 'ave '])) and len(text) > 10 and len(text) < 80:
                address = text
                break
        
        # If no address with # found, look for any address-like text
        if address == 'N/A':
            for text in all_text:
                if text.startswith('in '):
                    continue
                if any(word in text for word in ['East', 'West', 'North', 'South']) and any(char.isdigit() for char in text) and len(text) > 10 and len(text) < 80:
                    address = text
                    break
        
        # Find neighborhood (usually appears after "in" in the text)
        neighborhood = 'N/A'
        full_text = ' '.join(all_text)
        neighborhood_match = re.search(r' in ([A-Z][^|$]+?)(?:\s+\d+|\||$)', full_text)
        if neighborhood_match:
            neighborhood = neighborhood_match.group(1).strip()
        
        # Find listed by (broker/management company)
        listed_by = 'N/A'
        for i, text in enumerate(all_text):
            if text.lower() == 'listing by' and i + 1 < len(all_text):
                listed_by = all_text[i + 1]
                break
        
        # Detect if listing is featured (has "Featured" badge or special styling)
        is_featured = False
        if 'featured' in full_text.lower():
            is_featured = True
        # Also check for special badge elements that might indicate featured status
        for elem in card.find_all(['span', 'div', 'p']):
            if 'featured' in elem.get_text().lower():
                is_featured = True
                break

        return {
            'listing_id': listing_id,
            'url': f"https://streeteasy.com{url}" if not url.startswith('http') else url,
            'price': price,
            'address': address,
            'neighborhood': neighborhood,
            'listed_by': listed_by,
            'is_featured': is_featured,
        }

    def filter(self, target) -> bool:
        """Filter a listing based on attributes not captured by StreetEasy's interface natively."""
        if target['listing_id'] in self.existing_ids:
            return False

        # STRICT: Only allow listings from neighborhoods we're actually searching for
        # This prevents StreetEasy from including sponsored/similar listings from other areas
        searched_neighborhoods = self.kwargs.get('areas', [])
        if searched_neighborhoods and target.get('neighborhood') not in searched_neighborhoods:
            print(f"  Filtering out {target.get('address')} - {target.get('neighborhood')} (not in search areas)")
            return False

        for key, filter_values in Config.filters.items():
            target_value = target.get(key, '')
            
            # Handle boolean filters (like is_featured)
            if isinstance(target_value, bool):
                if target_value in filter_values:
                    return False
            # Handle string filters (like address, neighborhood, url)
            else:
                if any(substring in str(target_value) for substring in filter_values):
                    return False

        return True

    def has_no_results_message(self) -> bool:
        """Check whether StreetEasy says the search matched nothing."""
        return any(
            heading.get_text(strip=True).lower() == 'no results'
            for heading in self.soup.find_all(['h1', 'h2', 'h3'])
        )

    @property
    def listings(self) -> dict[str, str]:
        """Return all parsed and filtered listings."""
        # Updated selector for new CSS modules-based class names
        cards = self.soup.find_all('li', class_=re.compile(r'ListingCardsList_listCardWrapper'))
        parsed = [listing for card in cards if (listing := self.parse(card)) is not None]

        # Nothing readable: fine if the page says so, otherwise it's a
        # challenge page or StreetEasy changed its layout
        if not parsed and (cards or not self.has_no_results_message()):
            raise ScrapeError(
                f'could not read the results page ({len(cards)} listing cards found, none readable)'
            )

        filtered = [card for card in parsed if self.filter(card)]
        return filtered
~~~~

## `src/streeteasymonitor/utils.py`

~~~~python
from datetime import datetime
from dateutil.tz import gettz

import json
import os

dir = os.path.dirname(os.path.abspath(__file__))


def get_datetime() -> str:
    """Get current timestamp for logging."""
    NYC = gettz('America/New_York')
    now = datetime.now().astimezone(NYC)
    date_now = now.strftime('%b %d, %Y')
    time_now = now.strftime('%I:%M %p')
    return f'[{date_now} - {time_now}]'


def get_area_map() -> dict[str, str]:
    """Load StreetEasy's area name and ID mapping."""
    with open(os.path.join(dir, 'data/areas.json'), 'r') as f:
        areas = json.load(f)
    return {area['name']: area['id'] for area in areas}


def build_url(**kwargs) -> str:
    """Construct search URL based on input parameters."""
    q = '|'.join([f'{k}:{v}' for k, v in kwargs.items()])
    return f'https://streeteasy.com/for-rent/nyc/{q}?sort_by=listed_desc'
~~~~

## `app/__init__.py`

~~~~python
from datetime import datetime, timedelta, UTC
import os
from urllib.parse import urlsplit

from dateutil.tz import gettz
from dotenv import load_dotenv
from flask_bootstrap import Bootstrap5
from flask import Flask, flash, request, redirect, render_template, session, url_for
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
import requests
import timeago
from werkzeug.security import check_password_hash, generate_password_hash

from src.streeteasymonitor.database import Database

from .forms import SearchForm

from main import main


def is_safe_next_path(target):
    """Allow only paths on this site as a post-login destination."""
    return (
        bool(target)
        and target.startswith('/')
        and not target.startswith('//')
        and '\\' not in target  # Browsers treat backslashes as slashes
        and target.isprintable()  # Browsers strip tabs and newlines
    )


def is_streeteasy_url(url):
    """Check the URL's actual host, not just whether it mentions StreetEasy."""
    if '\\' in url or not url.isprintable():
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname or ''
    except ValueError:
        return False
    return parts.scheme in ('http', 'https') and (
        host == 'streeteasy.com' or host.endswith('.streeteasy.com')
    )


def create_app():
    # Load .env before reading configuration; real environment variables win
    load_dotenv()

    paddaddy_base_url = 'https://paddaddy.app'
    offermate_lookup_api = 'https://offermate.app/unit_lookup'

    app = Flask(__name__)
    bootstrap = Bootstrap5(app)
    db = Database()

    # Configuration
    class FlaskConfig:
        SECRET_KEY = os.environ.get('SECRET_KEY') or os.urandom(24).hex()
        ADMIN_USERNAME = os.environ.get('ADMIN_USERNAME', 'admin')

        # Require ADMIN_PASSWORD to be set explicitly
        admin_password = os.environ.get('ADMIN_PASSWORD')
        if not admin_password:
            raise ValueError(
                'ADMIN_PASSWORD environment variable must be set. '
                'Add it to your .env file or set it in your deployment configuration.'
            )
        ADMIN_PASSWORD_HASH = os.environ.get('ADMIN_PASSWORD_HASH') or generate_password_hash(admin_password)

    app.config.from_object(FlaskConfig())

    # Initialize rate limiter
    limiter = Limiter(
        app=app,
        key_func=get_remote_address,
        default_limits=["200 per day", "50 per hour"],
        storage_uri="memory://"
    )

    # Initialize Flask-Login
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = 'login'
    login_manager.login_message = 'Please log in to access this page.'

    # Simple User class for single-user authentication
    class User(UserMixin):
        def __init__(self, id):
            self.id = id

    @login_manager.user_loader
    def load_user(user_id):
        if user_id == app.config['ADMIN_USERNAME']:
            return User(user_id)
        return None

    @app.template_filter()
    def usd(value):
        """Format value as USD."""
        return f'${int(value):,}'

    @app.template_filter()
    def format_datetime(created_at):
        """Format date and time for current timezone."""
        local_tz = gettz()
        now = datetime.now(local_tz)
        parsed = datetime.fromisoformat(created_at).replace(tzinfo=UTC).astimezone()

        time_ago = timeago.format(parsed, now)

        date_formatted = parsed.strftime('%B %e, %Y')
        time_formatted = parsed.strftime('%l:%M %p')
        datetime_formatted = f'{date_formatted} {time_formatted}'

        return time_ago if now - parsed < timedelta(hours=8) else datetime_formatted
    
    @app.route('/login', methods=['GET', 'POST'])
    @limiter.limit("10 per minute")
    def login():
        if current_user.is_authenticated:
            return redirect(url_for('dashboard'))

        if request.method == 'POST':
            username = request.form.get('username')
            password = request.form.get('password')

            if (username == app.config['ADMIN_USERNAME'] and
                check_password_hash(app.config['ADMIN_PASSWORD_HASH'], password)):
                user = User(username)
                login_user(user, remember=True)
                next_page = request.args.get('next')
                return redirect(next_page if is_safe_next_path(next_page) else url_for('dashboard'))
            else:
                flash('Invalid username or password', 'danger')

        return render_template('login.html')

    @app.route('/logout')
    @login_required
    def logout():
        logout_user()
        flash('You have been logged out successfully.', 'success')
        return redirect(url_for('login'))

    @app.route('/')
    @login_required
    def dashboard():
        """Dashboard home page with statistics and recent listings."""
        all_listings = db.get_listings_sorted()

        # Calculate statistics
        total_listings = len(all_listings)
        recent_listings = [l for l in all_listings[:10]]  # Last 10

        # Calculate average price if there are listings
        avg_price = sum(l['price'] for l in all_listings) / total_listings if total_listings > 0 else 0

        # Get unique neighborhoods
        neighborhoods = set(l['neighborhood'] for l in all_listings if l['neighborhood'])

        stats = {
            'total_listings': total_listings,
            'avg_price': avg_price,
            'neighborhoods_count': len(neighborhoods),
            'recent_count': len(recent_listings)
        }

        return render_template('dashboard.html', stats=stats, recent_listings=recent_listings)

    @app.route('/search', methods=['GET', 'POST'])
    @login_required
    @limiter.limit("5 per minute")
    def search():
        """Search page with form."""
        form = SearchForm()

        if request.method == 'POST':
            if form.validate_on_submit():
                kwargs = {
                    field.name: field.default if field.data is None else field.data
                    for field in form
                    if field.name != 'csrf_token' and field.name != 'submit'
                }
                session['data'] = kwargs

                try:
                    main(**kwargs)
                    flash('Search completed successfully!', 'success')
                    return render_template('table.html', listings=db.get_listings_sorted())
                except ValueError as e:
                    flash(f'Validation error: {str(e)}', 'danger')
                    return redirect(url_for('search'))
                except Exception as e:
                    flash(f'Search failed: {str(e)}', 'danger')
                    return redirect(url_for('search'))

            flash('Invalid form submission', 'danger')
            return redirect(url_for('search'))

        data = session.pop('data', None)

        return render_template(
            'search.html',
            listings=db.get_listings_sorted(),
            form=SearchForm(data=data),
        )

    @app.route('/listings')
    @login_required
    def listings():
        """View all listings with filtering options."""
        all_listings = db.get_listings_sorted()

        # Get filter parameters
        neighborhood = request.args.get('neighborhood')
        min_price = request.args.get('min_price', type=float)
        max_price = request.args.get('max_price', type=float)

        # Apply filters
        filtered_listings = all_listings
        if neighborhood:
            filtered_listings = [l for l in filtered_listings if l['neighborhood'] == neighborhood]
        if min_price is not None:
            filtered_listings = [l for l in filtered_listings if l['price'] >= min_price]
        if max_price is not None:
            filtered_listings = [l for l in filtered_listings if l['price'] <= max_price]

        # Get unique neighborhoods for filter dropdown
        all_neighborhoods = sorted(set(l['neighborhood'] for l in all_listings if l['neighborhood']))

        return render_template(
            'listings.html',
            listings=filtered_listings,
            all_neighborhoods=all_neighborhoods,
            current_neighborhood=neighborhood,
            current_min_price=min_price,
            current_max_price=max_price
        )
    

    @app.route('/<path:url>', methods=['GET'])
    @login_required
    def url_redirect(url):
        """Redirect to paddaddy or original listing URL."""
        # Validate URL to prevent open redirect
        if not url.startswith('http'):
            url = 'https://' + url

        # Only allow StreetEasy URLs
        if not is_streeteasy_url(url):
            flash('Invalid URL - only StreetEasy links are allowed', 'danger')
            return redirect(url_for('dashboard'))

        try:
            params = {'q': url}
            r = requests.get(offermate_lookup_api, params=params, timeout=5)
            json = r.json()
            if (
                json.get('matching_listings')
                and json['matching_listings'][0]['similarity_type'] == 'exact_match'
            ):
                paddaddy_id = json['matching_listings'][0]['url']
                redirect_url = paddaddy_base_url + paddaddy_id
            else:
                redirect_url = url
        except Exception as e:
            print(f'Error: {e}')
            redirect_url = url

        return redirect(redirect_url, code=302)

    return app
~~~~

## `app/app.py`

~~~~python
from . import create_app

PORT = 8002

if __name__ == '__main__':
    app = create_app()

    app.run(
        host='0.0.0.0',
        port=PORT,
        debug=True,
    )
~~~~

## `app/forms.py`

~~~~python
from flask_wtf import FlaskForm
from wtforms import SelectMultipleField, IntegerField, SubmitField, BooleanField
from wtforms.validators import NumberRange, InputRequired, Optional

neighborhoods = {
    "Brooklyn": [
        "Greenpoint",
        "Williamsburg",
        "Downtown Brooklyn",
        "Fort Greene",
        "Brooklyn Heights",
        "Boerum Hill",
        "DUMBO",
        "Vinegar Hill",
        "Bedford-Stuyvesant",
        "Stuyvesant Heights",
        "Bushwick",
        "East New York",
        "Red Hook",
        "Park Slope",
        "Gowanus",
        "Carroll Gardens",
        "Cobble Hill",
        "Sunset Park",
        "Windsor Terrace",
        "Crown Heights",
        "Prospect Heights",
        "Weeksville",
        "Prospect Lefferts Gardens",
        "Bay Ridge",
        "Dyker Heights",
        "Fort Hamilton",
        "Bensonhurst",
        "Borough Park",
        "Kensington",
        "Coney Island",
        "Brighton Beach",
        "Flatbush",
        "Cypress Hills",
        "Midwood",
        "Ocean Hill",
        "Brownsville",
        "Prospect Park South",
        "East Flatbush",
        "Canarsie",
        "Flatlands",
        "Marine Park",
        "Clinton Hill",
        "East Williamsburg",
    ],
    "Manhattan": [
        "Financial District",
        "Tribeca",
        "Stuyvesant Town/PCV",
        "Soho",
        "Little Italy",
        "Lower East Side",
        "Chinatown",
        "Two Bridges",
        "Battery Park City",
        "Chelsea",
        "Greenwich Village",
        "East Village",
        "Noho",
        "Midtown",
        "Midtown South",
        "Midtown East",
        "Midtown West",
        "Murray Hill",
        "Kips Bay",
        "Upper West Side",
        "Upper East Side",
        "Hudson Yards",
        "Morningside Heights",
        "Hamilton Heights",
        "Washington Heights",
        "Inwood",
        "Hell's Kitchen",
        "West Harlem",
        "Central Harlem",
        "East Harlem",
        "West Village",
        "Flatiron",
        "NoMad",
        "Nolita",
    ],
    "Queens": [
        "Astoria",
        "Long Island City",
        "Sunnyside",
        "Woodside",
        "Jackson Heights",
        "Elmhurst",
        "Corona",
        "Maspeth",
        "Middle Village",
        "Ridgewood",
        "Glendale",
        "Rego Park",
        "Forest Hills",
        "Flushing",
        "Ditmars-Steinway",
    ],
}

extras = {
    'pets': 'Pets allowed',
    'doorman': 'Doorman',
    'laundry': 'Laundry',
    'elevator': 'Elevator',
    'private_outdoor_space': 'Private outdoor space',
    'dishwasher': 'Dishwasher',
    'washer_dryer': 'Washer dryer',
    'gym': 'Gym',
}

class SearchForm(FlaskForm):
    min_price = IntegerField(
        'Min Price',
        validators=[
            InputRequired(),
            NumberRange(
                min=0,
                max=10000,
                message=('test'),
            ),
        ],
        render_kw={
            'step': '100',
            'placeholder': 'Min',
            'class': 'form-control',
        },
    )
    max_price = IntegerField(
        'Max Price',
        validators=[
            InputRequired(),
            NumberRange(
                min=100,
                max=10000,
            ),
        ],
        render_kw={
            'step': '100',
            'placeholder': 'Max',
            'class': 'form-control',
        },
    )
    no_fee = BooleanField(
        'No fee',
        validators=[Optional()],
        render_kw={
            'class': 'form-check-input',
        },
    )
    min_beds = IntegerField(
        'Min Beds',
        validators=[
            InputRequired(),
            NumberRange(
                min=0,
                max=4,
            ),
        ],
        render_kw={
            'placeholder': 'Min',
            'class': 'form-control',
        },
    )
    max_beds = IntegerField(
        'Max Beds',
        validators=[
            InputRequired(),
            NumberRange(
                min=0,
                max=4,
            ),
        ],
        render_kw={
            'placeholder': 'Max',
            'class': 'form-control',
        },
    )
    baths = IntegerField(
        'Bathrooms',
        validators=[
            InputRequired(),
            NumberRange(
                min=0,
                max=4,
            ),
        ],
        render_kw={
            'placeholder': 'Min',
            'class': 'form-control',
        },
    )
    areas = SelectMultipleField(
        'Neighborhoods',
        choices=neighborhoods,
        validators=[InputRequired()],
        render_kw={
            'placeholder': 'Select neighborhoods',
            'class': 'form-select',
        },
    )
    amenities = SelectMultipleField(
        'Amenities',
        default=[],
        choices=list(extras.items()),
        validators=[Optional()],
        render_kw={
            'placeholder': 'Select amenities',
            'class': 'form-select',
        },
    )

    submit = SubmitField('Run')
~~~~

## `app/static/script.js`

~~~~javascript
document.addEventListener('DOMContentLoaded', function () {

    new TomSelect('#areas', {
        hidePlaceholder: true,
        plugins: [
            'remove_button',
            'clear_button',
            'optgroup_columns',
        ],
        maxOptions: null,
    });
    
    new TomSelect('#amenities', {
        hidePlaceholder: true,
        plugins: [
            'remove_button',
            'clear_button',
        ],
    });

    const form = document.querySelector('.needs-validation');
    form.addEventListener('submit', function (event) {
        if (form.checkValidity() === false) {
            event.preventDefault();
            event.stopPropagation();
        }
        form.classList.add('was-validated');
    }, false);

});
~~~~

## `app/static/styles.css`

Empty file.

## `app/templates/dashboard.html`

~~~~html
{% extends "layout.html" %}

{% block title %}
    Dashboard - StreetEasy Monitor
{% endblock %}

{% block main %}

<div class="container mt-4">
    {% with messages = get_flashed_messages(with_categories=true) %}
        {% if messages %}
            {% for category, message in messages %}
                <div class="alert alert-{{ category }} alert-dismissible fade show" role="alert">
                    {{ message }}
                    <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
                </div>
            {% endfor %}
        {% endif %}
    {% endwith %}

    <h1 class="mb-4">Dashboard</h1>

    <!-- Statistics Cards -->
    <div class="row mb-4">
        <div class="col-md-3">
            <div class="card text-white bg-primary">
                <div class="card-body">
                    <h5 class="card-title">Total Listings</h5>
                    <h2 class="card-text">{{ stats.total_listings }}</h2>
                </div>
            </div>
        </div>
        <div class="col-md-3">
            <div class="card text-white bg-success">
                <div class="card-body">
                    <h5 class="card-title">Average Price</h5>
                    <h2 class="card-text">{{ stats.avg_price | usd }}</h2>
                </div>
            </div>
        </div>
        <div class="col-md-3">
            <div class="card text-white bg-info">
                <div class="card-body">
                    <h5 class="card-title">Neighborhoods</h5>
                    <h2 class="card-text">{{ stats.neighborhoods_count }}</h2>
                </div>
            </div>
        </div>
        <div class="col-md-3">
            <div class="card text-white bg-warning">
                <div class="card-body">
                    <h5 class="card-title">Recent Listings</h5>
                    <h2 class="card-text">{{ stats.recent_count }}</h2>
                </div>
            </div>
        </div>
    </div>

    <!-- Recent Listings -->
    <div class="row">
        <div class="col-12">
            <div class="card">
                <div class="card-header d-flex justify-content-between align-items-center">
                    <h5 class="mb-0">Recent Listings</h5>
                    <a href="{{ url_for('listings') }}" class="btn btn-sm btn-primary">View All</a>
                </div>
                <div class="card-body">
                    {% if recent_listings %}
                        <table class="table table-hover">
                            <thead>
                                <tr>
                                    <th scope="col">Contacted</th>
                                    <th scope="col">Address</th>
                                    <th scope="col">Neighborhood</th>
                                    <th scope="col">Price</th>
                                </tr>
                            </thead>
                            <tbody>
                                {% for listing in recent_listings %}
                                <tr>
                                    <td>{{ listing["created_at"] | format_datetime }}</td>
                                    <td><a href='/{{ listing["url"] }}' target="_blank">{{ listing["address"] }}</a></td>
                                    <td>{{ listing["neighborhood"] }}</td>
                                    <td>{{ listing["price"] | usd }}</td>
                                </tr>
                                {% endfor %}
                            </tbody>
                        </table>
                    {% else %}
                        <p class="text-muted">No listings found. Run a search to get started.</p>
                    {% endif %}
                </div>
            </div>
        </div>
    </div>
</div>

{% endblock %}
~~~~

## `app/templates/form.html`

~~~~html
<form hx-post="{{ url_for('search') }}" hx-validate="true" hx-target="#table" class="needs-validation" novalidate>
    {{ form.hidden_tag() }}
    <div class="row mt-2">

        <div class="col-4">
            <label><b>Price</b></label>
            <div class="input-group">
                {{ form.min_price }}
                <span class="input-group-text">to</span>
                {{ form.max_price }}
                <span class="input-group-text">No fee</span>
                <div class="input-group-text">
                    {{ form.no_fee }}
                </div>
            </div>

            <div class="row mt-2">
                <div class="col-7">
                    <label><b>Bedrooms</b></label>
                    <div class="input-group">
                        {{ form.min_beds }}
                        <span class="input-group-text">to</span>
                        {{ form.max_beds }}
                    </div>
                </div>

                <div class="col-5">
                    {{ form.baths.label(style="font-weight: bold;") }}
                    {{ form.baths }}
                </div>
            </div>
        </div>

        <div class="col-6">
            {{ form.areas.label(style="font-weight: bold;") }}
            {{ form.areas(style="visibility: hidden; height: 38px;") }}
            {{ form.amenities.label(style="font-weight: bold;", class="mt-2") }}
            {{ form.amenities(style="visibility: hidden; height: 38px;") }}
        </div>

        <div class="col mt-2">
            <button type="post" class="btn btn-primary w-100" style="aspect-ratio: 1/1;">
                Run
            </button>
        </div>
    
    </div>
</form>
~~~~

## `app/templates/layout.html`

~~~~html
<!DOCTYPE html>
<html lang="en" data-bs-theme="light">
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="initial-scale=1, width=device-width">
        <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet" integrity="sha384-QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH" crossorigin="anonymous">
        <link href="https://cdn.jsdelivr.net/npm/tom-select@2.3.1/dist/css/tom-select.bootstrap5.min.css" rel="stylesheet">
        <link href="{{ url_for('static', filename='styles.css') }}" rel="stylesheet">

        <script src="https://unpkg.com/htmx.org@2.0.2" defer></script>
        <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/js/bootstrap.bundle.min.js" integrity="sha384-YvpcrYf0tY3lHB60NNkmXc5s9fDVZLESaAA55NDzOxhy9GkcIdslK1eN7N6jIeHz" crossorigin="anonymous" defer></script>
        <script src="https://cdn.jsdelivr.net/npm/tom-select@2.3.1/dist/js/tom-select.complete.min.js" defer></script>     
        <script type="text/javascript" src="{{ url_for('static', filename='script.js') }}" defer></script>
        <link rel="shortcut icon" href="{{ url_for('static', filename='favicon.ico') }}">
        <title>{% block title %}{% endblock %}</title>
    </head>

    <body>
        {% if current_user.is_authenticated %}
        <nav class="navbar navbar-expand-lg navbar-dark bg-dark">
            <div class="container-fluid">
                <a class="navbar-brand" href="{{ url_for('dashboard') }}">StreetEasy Monitor</a>
                <button class="navbar-toggler" type="button" data-bs-toggle="collapse" data-bs-target="#navbarNav"
                        aria-controls="navbarNav" aria-expanded="false" aria-label="Toggle navigation">
                    <span class="navbar-toggler-icon"></span>
                </button>
                <div class="collapse navbar-collapse" id="navbarNav">
                    <ul class="navbar-nav me-auto">
                        <li class="nav-item">
                            <a class="nav-link" href="{{ url_for('dashboard') }}">Dashboard</a>
                        </li>
                        <li class="nav-item">
                            <a class="nav-link" href="{{ url_for('listings') }}">All Listings</a>
                        </li>
                        <li class="nav-item">
                            <a class="nav-link" href="{{ url_for('search') }}">Run Search</a>
                        </li>
                    </ul>
                    <ul class="navbar-nav">
                        <li class="nav-item">
                            <a class="nav-link" href="{{ url_for('logout') }}">Logout</a>
                        </li>
                    </ul>
                </div>
            </div>
        </nav>
        {% endif %}

        <main class="container">
            {% block main %}{% endblock %}
        </main>
        <footer class="mb-5"></footer>
    </body>
</html>    
~~~~

## `app/templates/listings.html`

~~~~html
{% extends "layout.html" %}

{% block title %}
    All Listings - StreetEasy Monitor
{% endblock %}

{% block main %}

<div class="container mt-4">
    <h1 class="mb-4">All Listings</h1>

    <!-- Filters -->
    <div class="card mb-4">
        <div class="card-body">
            <form method="GET" action="{{ url_for('listings') }}" class="row g-3">
                <div class="col-md-4">
                    <label for="neighborhood" class="form-label">Neighborhood</label>
                    <select class="form-select" id="neighborhood" name="neighborhood">
                        <option value="">All Neighborhoods</option>
                        {% for n in all_neighborhoods %}
                            <option value="{{ n }}" {% if n == current_neighborhood %}selected{% endif %}>{{ n }}</option>
                        {% endfor %}
                    </select>
                </div>
                <div class="col-md-3">
                    <label for="min_price" class="form-label">Min Price</label>
                    <input type="number" class="form-control" id="min_price" name="min_price"
                           value="{{ current_min_price or '' }}" placeholder="No minimum">
                </div>
                <div class="col-md-3">
                    <label for="max_price" class="form-label">Max Price</label>
                    <input type="number" class="form-control" id="max_price" name="max_price"
                           value="{{ current_max_price or '' }}" placeholder="No maximum">
                </div>
                <div class="col-md-2 d-flex align-items-end">
                    <button type="submit" class="btn btn-primary w-100">Filter</button>
                </div>
            </form>
        </div>
    </div>

    <!-- Results count -->
    <p class="text-muted">Showing {{ listings|length }} listing(s)</p>

    <!-- Listings Table -->
    {% if listings %}
        <div class="table-responsive">
            <table class="table table-hover table-striped">
                <thead class="table-dark">
                    <tr>
                        <th scope="col">Contacted</th>
                        <th scope="col">Address</th>
                        <th scope="col">Neighborhood</th>
                        <th scope="col">Price</th>
                        <th scope="col">Listed By</th>
                    </tr>
                </thead>
                <tbody>
                    {% for listing in listings %}
                    <tr>
                        <td>{{ listing["created_at"] | format_datetime }}</td>
                        <td><a href='/{{ listing["url"] }}' target="_blank">{{ listing["address"] }}</a></td>
                        <td>{{ listing["neighborhood"] }}</td>
                        <td>{{ listing["price"] | usd }}</td>
                        <td>{{ listing["listed_by"] or 'N/A' }}</td>
                    </tr>
                    {% endfor %}
                </tbody>
            </table>
        </div>
    {% else %}
        <div class="alert alert-info">
            No listings found matching your criteria. Try adjusting your filters.
        </div>
    {% endif %}
</div>

{% endblock %}
~~~~

## `app/templates/login.html`

~~~~html
{% extends "layout.html" %}

{% block title %}
    Login - StreetEasy Monitor
{% endblock %}

{% block main %}

<div class="container">
    <div class="row justify-content-center mt-5">
        <div class="col-md-6 col-lg-4">
            <div class="card shadow">
                <div class="card-body">
                    <h2 class="card-title text-center mb-4">StreetEasy Monitor</h2>

                    {% with messages = get_flashed_messages(with_categories=true) %}
                        {% if messages %}
                            {% for category, message in messages %}
                                <div class="alert alert-{{ category }} alert-dismissible fade show" role="alert">
                                    {{ message }}
                                    <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
                                </div>
                            {% endfor %}
                        {% endif %}
                    {% endwith %}

                    <form method="POST" action="{{ url_for('login') }}">
                        <div class="mb-3">
                            <label for="username" class="form-label">Username</label>
                            <input type="text" class="form-control" id="username" name="username" required autofocus>
                        </div>
                        <div class="mb-3">
                            <label for="password" class="form-label">Password</label>
                            <input type="password" class="form-control" id="password" name="password" required>
                        </div>
                        <div class="d-grid">
                            <button type="submit" class="btn btn-primary">Login</button>
                        </div>
                    </form>
                </div>
            </div>
        </div>
    </div>
</div>

{% endblock %}
~~~~

## `app/templates/search.html`

~~~~html
{% extends "layout.html" %}

{% block title %}
    Search - StreetEasy Monitor
{% endblock %}

{% block main %}

<div class="container mt-4">
    {% with messages = get_flashed_messages(with_categories=true) %}
        {% if messages %}
            {% for category, message in messages %}
                <div class="alert alert-{{ category }} alert-dismissible fade show" role="alert">
                    {{ message }}
                    <button type="button" class="btn-close" data-bs-dismiss="alert" aria-label="Close"></button>
                </div>
            {% endfor %}
        {% endif %}
    {% endwith %}

    <h1 class="mb-4">Run New Search</h1>

    <div class="row">
        <div class="col" id="form">
            {% include 'form.html' %}
        </div>
    </div>

    <div class="row mt-4">
        <div class="col" id="table">
            {% include 'table.html' %}
        </div>
    </div>
</div>

{% endblock %}
~~~~

## `app/templates/table.html`

~~~~html
<table class="table table-hover mt-2">
    <thead>
        <tr>
            <th scope="col">Contacted</th>
            <th scope="col">Address</th>
            <th scope="col">Neighborhood</th>
            <th scope="col">Price</th>
        </tr>
    </thead>
    <tbody class="table-group-divider">
        {% for listing in listings %}
        <tr>
            <td>{{ listing["created_at"] | format_datetime }}</td>
            <td><a href='/{{ listing["url"] }}' target="_blank">{{ listing["address"] }}</a></td>
            <td>{{ listing["neighborhood"] }}</td>
            <td>{{ listing["price"] | usd }}</td>
        </tr>
        {% endfor %}
    </tbody>
</table>
~~~~

## `.github/workflows/scrape.yml`

~~~~yaml
name: StreetSweeper - Scheduled Scraper

# Run roughly every 2 hours from early morning to late night with randomness
# Times (EST): ~7am, ~9am, ~11am, ~1pm, ~3pm, ~5pm, ~7pm, ~9pm, ~11pm, ~2am
on:
  schedule:
    - cron: '12 11 * * *'  # ~7:12 AM EST
    - cron: '27 13 * * *'  # ~9:27 AM EST
    - cron: '43 15 * * *'  # ~11:43 AM EST
    - cron: '18 17 * * *'  # ~1:18 PM EST
    - cron: '51 19 * * *'  # ~3:51 PM EST
    - cron: '09 21 * * *'  # ~5:09 PM EST
    - cron: '34 23 * * *'  # ~7:34 PM EST
    - cron: '22 1 * * *'   # ~9:22 PM EST
    - cron: '47 3 * * *'   # ~11:47 PM EST
    - cron: '15 6 * * *'   # ~2:15 AM EST (late night check)
  # Also allow manual trigger from Actions tab
  workflow_dispatch:

jobs:
  scrape:
    runs-on: ubuntu-latest
    
    steps:
      - name: Checkout code
        uses: actions/checkout@v4

      - name: Set up Python
        uses: actions/setup-python@v4
        with:
          python-version: '3.13'

      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -r requirements.txt

      - name: Run scraper
        env:
          SMTP_SERVER: ${{ secrets.SMTP_SERVER }}
          SMTP_PORT: ${{ secrets.SMTP_PORT }}
          SMTP_USERNAME: ${{ secrets.SMTP_USERNAME }}
          SMTP_PASSWORD: ${{ secrets.SMTP_PASSWORD }}
          EMAIL_RECIPIENT: ${{ secrets.EMAIL_RECIPIENT }}
          MAPS_STATIC_API_KEY: ${{ secrets.MAPS_STATIC_API_KEY }}
          MIN_PRICE: ${{ secrets.MIN_PRICE }}
          MAX_PRICE: ${{ secrets.MAX_PRICE }}
          MIN_BEDS: ${{ secrets.MIN_BEDS }}
          MAX_BEDS: ${{ secrets.MAX_BEDS }}
          BATHS: ${{ secrets.BATHS }}
          AREAS: ${{ secrets.AREAS }}
          AMENITIES: ${{ secrets.AMENITIES }}
          NO_FEE: ${{ secrets.NO_FEE }}
        run: |
          PYTHONPATH=. python main.py

      # Also saves data/problems.txt, where main.py logs failed scrapes and emails
      - name: Commit DB updates (if any)
        if: ${{ !cancelled() }}
        run: |
          git config --local user.email "action@github.com"
          git config --local user.name "GitHub Action"
          git add -A
          git diff-index --quiet HEAD || git commit -m "Update listings DB [skip ci]"
          git push
~~~~

## `.env.example`

~~~~text
# Flask Web App Configuration
SECRET_KEY=your-secret-key-here-use-random-string
ADMIN_USERNAME=admin
ADMIN_PASSWORD=your-secure-password-here

# Email Configuration (for sending notifications)
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-app-specific-password
EMAIL_RECIPIENT=recipient@example.com

# Google Maps API (for email maps)
MAPS_STATIC_API_KEY=your-google-maps-api-key

# Search Parameters (defaults, can be overridden in web UI or CLI)
MIN_PRICE=2000
MAX_PRICE=4000
MIN_BEDS=1
MAX_BEDS=2
BATHS=1
# Area names must match StreetEasy exactly (see app/forms.py)
AREAS="Upper West Side,Upper East Side"
AMENITIES=dishwasher,laundry
NO_FEE=true
~~~~

## `.gitignore`

~~~~text
.DS_Store
node_modules/
flask_session/
.ruff_cache
.python-version
get_device_id.py
app.js
package.json
package-lock.json
cron_test/
cron_job/
cron/cron.dat
cron/cron.log
__pycache__/
test.*
*.log
fe_test.py
archive/
flask_test/
tests/
archive/
*.sqlite3
!data/db.sqlite3
.env
~~~~

## `Dockerfile`

~~~~text
FROM python:3.13-slim

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy project
COPY . .

# Ensure data directory exists for SQLite
RUN mkdir -p data

# Run the scraper
CMD ["python", "main.py"]
~~~~

## `cron/create_cron.sh`

~~~~bash
#!/bin/bash
# initialize cron and log files
CRON_FILE="cron.dat"
LOG_FILE="cron.log"

# find and set absolute paths
PYTHON_PATH="$(which python)"
PARENT_DIR="$(dirname "$PWD")"
SCRIPT_PATH="$PARENT_DIR/main.py"
LOG_PATH="$PWD/$LOG_FILE"

# set schedule
CRON_SCHEDULE="*/8 * * * *"

write_cron_job() {
    echo "$CRON_SCHEDULE $PYTHON_PATH $SCRIPT_PATH >> $LOG_PATH 2>&1" > "$CRON_FILE"
}

# write cron job to cron.dat
if [ -s "$CRON_FILE" ]; then
    read -n 1 -p "Cron.dat already exists. Overwrite? (y/n) " answer
    echo
    if [[ "$answer" =~ ^[Yy]$ ]]; then
        echo "Overwriting $CRON_FILE"
        write_cron_job
        exit 0
    else
        echo "Exiting without overwriting"
        exit 0
    fi
else
    echo "Writing $CRON_FILE"
    write_cron_job
    exit 0
fi
~~~~

## `cron/start_cron.sh`

~~~~bash
#!/bin/bash
CRON_FILE="cron.dat"

if [ ! -s "$CRON_FILE" ]; then
    echo "Cron.dat is empty. Write cron job to file or run create_cron.sh"
    exit 1
fi

start_cron_job() {
    echo "Starting cron job:"
    cat "$CRON_FILE"
    crontab "$CRON_FILE"
}

if crontab -l; then
    read -n 1 -p "Cron job already running. Overwrite? (y/n) " ANSWER
    echo
    if [[ "$ANSWER" =~ ^[Yy]$ ]]; then
        echo "Overwriting crontab"
        start_cron_job
    else
        echo "Exiting without overwriting"
    fi
else
    start_cron_job
fi
~~~~

## `cron/stop_cron.sh`

~~~~bash
#!/bin/bash
CRON_FILE="cron.dat"

if crontab -l; then
    echo "Cron job found, saving to $CRON_FILE..."
    crontab -l > "$CRON_FILE"
    echo "Removing existing cron job..."
    crontab -r
    echo "Cron job stopped and saved to $CRON_FILE."
else
    echo "No cron jobs running."
fi
~~~~

## `render.yaml`

~~~~yaml
# Render deployment configuration for StreetSweeper
# 
# How to deploy:
# 1. Push this file + code to your GitHub fork
# 2. Go to https://render.com, sign in, and connect your GitHub account
# 3. Create a new "Background Worker" service
# 4. Select your fork (yourusername/streeteasy-monitor)
# 5. Set start command to: python main.py
# 6. Add these environment variables in the Render dashboard:
#    - SMTP_SERVER: smtp.gmail.com (or your provider)
#    - SMTP_PORT: 587
#    - SMTP_USERNAME: your-email@gmail.com
#    - SMTP_PASSWORD: your-app-password
#    - EMAIL_RECIPIENT: your-email@gmail.com
# 7. Click "Deploy"
# 
# Once deployed, Render will:
# - Watch your fork for pushes to main
# - Auto-rebuild and restart on each push
# - Keep the SQLite DB persistent (on paid tier; free tier resets on redeploy)
#
# For scheduled runs (e.g., every 30 min) instead of continuous:
# - Use Render "Cron Jobs" or modify main.py to run once then exit
# - Or use a different deployment (GitHub Actions, cloud scheduler, etc.)

services:
  - type: worker
    name: streeteasy-monitor
    env: python
    buildCommand: pip install -r requirements.txt
    startCommand: python main.py
    envVars:
      - key: SMTP_SERVER
        sync: false
      - key: SMTP_PORT
        sync: false
      - key: SMTP_USERNAME
        sync: false
      - key: SMTP_PASSWORD
        sync: false
      - key: EMAIL_RECIPIENT
        sync: false
~~~~

## `requirements.txt`

~~~~text
beautifulsoup4==4.12.3
blinker==1.8.2
Bootstrap-Flask==2.4.0
bs4==0.0.2
certifi==2024.7.4
charset-normalizer==3.3.2
click==8.1.7
environs==11.0.0
fake-useragent==1.5.1
Flask==3.0.3
Flask-Limiter==3.5.0
Flask-Login==0.6.3
Flask-WTF==1.2.1
gunicorn==23.0.0
idna==3.7
itsdangerous==2.2.0
Jinja2==3.1.4
MarkupSafe==2.1.5
marshmallow==3.21.3
packaging==24.1
python-dateutil==2.9.0.post0
python-dotenv==1.0.1
requests==2.32.3
six==1.16.0
soupsieve==2.5
timeago==1.0.16
urllib3==2.2.2
Werkzeug==3.0.3
WTForms==3.1.2
~~~~

## `scripts/test_send.py`

~~~~python
import sys
from pathlib import Path

# Allow running as `python scripts/test_send.py` from any directory
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.streeteasymonitor.config import Config
from src.streeteasymonitor.email_notifier import EmailNotifier

if __name__ == '__main__':
    cfg = Config()
    email_cfg = cfg.get_email_config()

    notifier = EmailNotifier(email_cfg)

    listing = {
        'listing_id': 'test123',
        'address': '123 Test St',
        'price': 2500,
        'neighborhood': 'Testville',
        'url': 'https://streeteasy.com/rental/123',
    }

    print('Using SMTP config:')
    print({k: ('***' if k in ('password',) else v) for k, v in email_cfg.items()})

    # send_batch_notification expects a list of listings
    ok = notifier.send_batch_notification([listing])
    print('RESULT:', 'OK' if ok else 'FAILED')
~~~~

# Appendix B: StreetEasy area IDs

Every name accepted by `AREAS`, with its ID. Format: `name=id`. To rebuild a working `areas.json`, only `name` and `id` are needed.

~~~~text
NYC and NJ=1
Manhattan=100
Roosevelt Island=101
All Downtown=102
Civic Center=103
Financial District=104
Tribeca=105
Stuyvesant Town/PCV=106
Soho=107
Little Italy=108
Lower East Side=109
Chinatown=110
Two Bridges=111
Battery Park City=112
Gramercy Park=113
Fulton/Seaport=114
Chelsea=115
Greenwich Village=116
East Village=117
Noho=118
All Midtown=119
Midtown=120
Central Park South=121
Midtown South=122
Midtown East=123
Midtown West=124
Murray Hill=130
Sutton Place=131
Turtle Bay=132
Kips Bay=133
Beekman=134
All Upper West Side=135
Lincoln Square=136
Upper West Side=137
Manhattan Valley=138
All Upper East Side=139
Upper East Side=140
Lenox Hill=141
Yorkville=142
Carnegie Hill=143
All Upper Manhattan=144
Hudson Heights=145
Hudson Yards=146
Morningside Heights=147
Hamilton Heights=148
Washington Heights=149
Inwood=150
Fort George=151
Hell's Kitchen=152
West Harlem=153
Central Harlem=154
East Harlem=155
West Village=157
Flatiron=158
NoMad=159
Manhattanville=161
Nolita=162
West Chelsea=163
Upper Carnegie Hill=164
South Harlem=165
Hudson Square=166
Bronx=200
Mott Haven=201
Melrose=202
Port Morris=203
Hunts Point=204
Longwood=205
Morrisania=207
Claremont=208
Crotona Park East=209
Highbridge=210
Concourse=211
Morris Heights=212
University Heights=213
Fordham=214
Mt. Hope=215
East Tremont=216
Belmont=218
West Farms=219
Kingsbridge Heights=220
Bedford Park=221
Kingsbridge=224
Riverdale=225
Marble Hill=226
Fieldston=227
Soundview=228
Castle Hill=229
Parkchester=231
Throgs Neck=232
Pelham Bay=233
Co-op City=234
Westchester Square=235
City Island=236
Morris Park=237
Pelham Parkway=238
Van Nest=240
Laconia=241
Williamsbridge=242
Baychester=243
Woodlawn=244
Wakefield=245
Eastchester=246
Tremont=248
Spuyten Duyvil=249
Norwood=260
Bronxwood=265
Pelham Gardens=266
Locust Point=267
Woodstock=270
North New York=271
Westchester Village=272
Country Club=273
Schuylerville=274
Edenwald=276
Brooklyn=300
Greenpoint=301
Williamsburg=302
Downtown Brooklyn=303
Fort Greene=304
Brooklyn Heights=305
Boerum Hill=306
DUMBO=307
Vinegar Hill=308
Farragut=309
Bedford-Stuyvesant=310
Stuyvesant Heights=312
Bushwick=313
East New York=314
New Lots=315
City Line=316
Starrett City=317
Red Hook=318
Park Slope=319
Gowanus=320
Carroll Gardens=321
Cobble Hill=322
Sunset Park=323
Windsor Terrace=324
Crown Heights=325
Prospect Heights=326
Weeksville=327
Columbia St Waterfront District=328
Prospect Lefferts Gardens=329
Wingate=330
Bay Ridge=331
Dyker Heights=332
Fort Hamilton=333
Bensonhurst=334
Mapleton=335
Bath Beach=336
Gravesend=337
Borough Park=338
Ocean Parkway=339
Kensington=340
Coney Island=341
Brighton Beach=342
Ditmas Park=343
Homecrest=344
Seagate=345
Flatbush=346
Cypress Hills=347
Midwood=348
Sheepshead Bay=349
Manhattan Beach=350
Fiske Terrace=352
Ocean Hill=353
Brownsville=354
Prospect Park South=355
East Flatbush=358
Canarsie=359
Flatlands=360
Marine Park=361
Mill Basin=362
Bergen Beach=363
Clinton Hill=364
Old Mill Basin=365
Madison=366
Greenwood=367
Gerritsen Beach=370
East Williamsburg=373
Queens=400
Astoria=401
Long Island City=402
Sunnyside=403
Woodside=404
Jackson Heights=405
East Elmhurst=406
North Corona=407
Elmhurst=408
Corona=409
Maspeth=410
Middle Village=411
Ridgewood=412
Glendale=413
Rego Park=414
Forest Hills=415
Flushing=416
Whitestone=417
College Point=418
Fresh Meadows=419
Kew Gardens Hills=420
Jamaica Hills=421
Woodhaven=422
Richmond Hill=423
Kew Gardens=424
Howard Beach=425
Ozone Park=426
South Ozone Park=427
Bayside=428
Douglaston=429
Little Neck=430
Auburndale=431
Jamaica=432
South Jamaica=433
Hollis=434
St. Albans=435
Laurelton=436
Cambria Heights=437
Queens Village=438
Glen Oaks=439
Far Rockaway=440
Broad Channel=441
Floral Park=442
Bellerose=443
Rosedale=444
Springfield Gardens=445
Briarwood=446
Jamaica Estates=447
Arverne=448
New Hyde Park=449
South Richmond Hill=450
Oakland Gardens=451
Rockaway Park=452
Hillcrest=453
Pomonok=454
Utopia=455
East Flushing=456
Murray Hill (Queens)=457
Clearview=459
Malba=460
Beechhurst=461
Bayswater=462
Belle Harbor=463
Breezy Point=464
Neponsit=465
Edgemere=466
Hamilton Beach=467
Ramblersville=468
Rockwood Park=469
Lindenwood=470
Old Howard Beach=471
Hammels=473
Ditmars-Steinway=474
Rockaway All=477
Hunters Point=478
Brookville=479
Bay Terrace (Queens)=480
Staten Island=500
North Shore=501
South Shore=502
East Shore=503
West Shore=504
Mid-Island=505
Annadale=507
Arden Heights=508
Arlington=509
Arrochar=510
Bay Terrace=511
Bloomfield=512
Bulls Head=514
Castleton Corners=516
Charleston=517
Chelsea (Staten Island)=518
Clifton=519
Dongan Hills=522
Egbertville=523
Elm Park=524
Eltingville=525
Emerson Hill=526
Fort Wadsworth=527
Graniteville=528
Grant City=529
Grasmere=530
Great Kills=531
Greenridge=532
Grymes Hill=533
Howland Hook=537
Huguenot=538
Lighthouse Hill=540
Manor Heights=543
Mariners Harbor=544
Meiers Corners=545
Midland Beach=546
New Brighton=547
New Dorp=548
New Springville=549
Oakwood=550
Ocean Breeze=551
Park Hill=553
Pleasant Plains=554
Port Richmond=556
Princes Bay=557
Richmond Valley=560
Richmondtown=561
Rosebank=562
Rossville=563
Shore Acres=565
Silver Lake=566
South Beach=568
Saint George=569
Stapleton=571
Sunnyside (Staten Island)=573
Todt Hill=575
Tompkinsville=576
Tottenville=577
Travis=578
West Brighton=580
Westerleigh=582
Willowbrook=583
Woodrow=584
New Dorp Beach=591
Oakwood Beach=592
North Jersey=800000
Cliffside Park=856000
Edgewater=862000
Fort Lee=869000
New Jersey=1000000
Jersey City=1001000
Historic Downtown=1001150
Waterfront=1001250
Paulus Hook=1001270
The Heights=1001400
Journal Square=1001600
McGinley Square=1001800
West Side=1002100
Bayonne=1003000
Hoboken=1004000
East Newark=1005000
Union City=1006000
North Bergen=1007000
Weehawken=1008000
Guttenberg=1009000
Harrison=1010000
Kearny=1011000
Secaucus=1012000
West New York=1013000
Newport=1117007
Bergen/Lafayette=1117008
Unassigned=9999999
~~~~
