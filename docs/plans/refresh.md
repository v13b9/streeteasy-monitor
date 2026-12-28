Status: approved 2026-12-28, in progress

# Refresh streeteasy-monitor

## Intent
The search has stopped working: StreetEasy's results page no longer has the elements the 2024 parser looks
for (checked 2026-12-28). This effort replaces the parser with a tested reader that works, makes the project
safe to run, and turns the reader into a package other projects can install. The first one is a private
multi-site apartment watcher, which will drop its own copy of the reader.

## Requirements
### 1. Reader
Built: `docs/specs/reader.md`.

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
- No no-fee filter: StreetEasy ignores it now (checked 2026-12-28).
- Test pages are made up, not saved from StreetEasy, so no real listings or brokers are published.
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
- [x] Package layout and the reader
- [x] Remove the 2024 parser, random user agents and messaging every match
### Group 3: monitor (requirements 2 and 4)
- [ ] Settings file, database upgrade, email alerts, cron scripts
### Group 4: contacting and web page (requirement 3)
- [ ] Contact button, refreshed page and README, tag v1.0.0
### Group 5: in the apartment watcher
- [ ] Install the tagged version; same listings and IDs as its own reader on the same saved pages
