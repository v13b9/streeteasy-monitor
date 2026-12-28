Status: approved 2026-12-28, in progress

# Refresh streeteasy-monitor

## Intent
The search has stopped working: StreetEasy's results page no longer has the elements the 2024 parser looks
for (checked 2026-12-28). This effort replaces the parser with a tested reader that works, makes the project
safe to run, and turns the reader into a package other projects can install. The first one is a private
multi-site apartment watcher, which will drop its own copy of the reader.

## Requirements
### 1. Reader (becomes `docs/specs/reader.md`)
The package SHALL read StreetEasy's search results into plain listings, using nothing but `requests`.
- *1.1 Listings*: given a results page, when it is read, then each listing has its StreetEasy ID, address,
  unit, price, bedrooms, bathrooms, neighborhood, location, photos, move-in date, link and whether the owner listed it.
- *1.2 Every filter*: given price, bedrooms, bathrooms, neighborhoods, amenities and no-fee, then all of them
  are in the search address (checked live 2026-12-28).
- *1.3 Refused once*: given one 403 or 429, then it waits 45 seconds and tries once more.
- *1.4 Refused*: given a second refusal, or any captcha page, then it asks nothing more in that run and says
  why. A captcha is never retried.
- *1.5 Nothing readable*: given a page with no listings in it, then that is an error, never "no new listings".
- *1.6 Newest first*: pages are read newest first, with a pause between them, until one adds nothing new.
- *1.7 Reading back*: given the last listing known before a gap, then pages are read until several in a row
  are older, within a page limit and a deadline; a read cut short says so and can be resumed.

### 2. Monitor and alerts
- *2.1 Settings file*: several named searches live in one file outside the code; a mistake in it is reported
  by name before anything is fetched.
- *2.2 First run*: a new search records what is already listed without emailing it.
- *2.3 New listings*: later runs email each new listing once, with a link.
- *2.4 Email fails*: the listings stay unsent and go out with the next run.
- *2.5 One search fails*: the others still run, and the command exits non-zero.

### 3. Contacting
- *3.1 Only on request*: a message is sent only when someone presses Contact on one listing.
- *3.2 Sent means accepted*: it counts as sent only if StreetEasy's reply says so, not on HTTP 200 alone.
- *3.3 Once*: a listing that was contacted can't be contacted again.
- *3.4 Phone is optional* (StreetEasy's form says so, checked 2026-12-28).

### 4. Upgrade
- *4.1 Old database*: an existing database is upgraded in place, and its contacted listings stay contacted.

## Out of scope
- Other listing sites, matching across sites, and automatic messaging of every match.
- Accounts, logins, or serving the web page to other machines.
- PyPI. Versions are Git tags.
- Rewriting Git history.

## Design choices
- One package, `streeteasymonitor`; the web page is an optional extra, so a project that wants only the reader
  doesn't install Flask.
- Listings come out of the reader in its own plain form. Projects using it convert them to theirs.
- Paddaddy links go: they sent every clicked listing through a third party.
- CI runs on GitHub's machines, because the repo is public. `scripts/trace.py` is a copy, because the original
  is in a private repo.
- Scheduled runs use cron, hourly by default instead of every 8 minutes.

## Tasks
### Group 1: foundation
- [x] Checks, CI, and tests that pin what the database, messaging and web page do today
- [x] Debugger off, page served to this computer only, no fixed secret key
### Group 2: reader (requirement 1)
- [ ] Package layout and the reader, with a saved results page as the test sample
- [ ] Remove the 2024 parser and random user agents
### Group 3: monitor (requirements 2 and 4)
- [ ] Settings file, database upgrade, email alerts, cron scripts
### Group 4: contacting and web page (requirement 3)
- [ ] Contact button, refreshed page and README, tag v1.0.0
### Group 5: in the apartment watcher
- [ ] Install the tagged version; same listings and IDs as its own reader on the same saved pages
