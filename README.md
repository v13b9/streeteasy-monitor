# StreetEasy Monitor

> **Being updated (December 2026).** Searching and email alerts work again. Contacting listings from the web page comes
> next; see [the plan](docs/plans/refresh.md). Nothing is messaged automatically any more.

Watches StreetEasy for new rentals that match your search, from the command line or a small web page.

## Usage
```bash
$ git clone https://github.com/v13b9/streeteasy-monitor.git && cd streeteasy-monitor
$ python3.13 -m venv .venv && source .venv/bin/activate
(.venv) $ pip install -e ".[app]"
```
Copy `settings.example.toml` to `settings.toml` and put your searches in it. Then:

- `streeteasy-monitor check` runs every search once. The first run notes what is already listed; later runs email you
  what is new, or print it if you haven't set up email.
- `streeteasy-monitor web` serves a page with a search form at http://127.0.0.1:8002, on your own computer only.

### Run it on a schedule
Add a line like this with `crontab -e`, using your own path. It checks once an hour; please don't go much faster.
```
0 * * * * cd /path/to/streeteasy-monitor && .venv/bin/streeteasy-monitor check >> monitor.log 2>&1
```

### Coming from the 2024 version
Run the commands from the same folder as before: your database in `data/` is upgraded, and the listings you contacted
stay contacted. Searches moved from `config.py` to `settings.toml`. If you used the old cron scripts, remove their line
with `crontab -e`.

### Use the reader in your own project
```bash
$ pip install "git+https://github.com/v13b9/streeteasy-monitor"
```
```python
from streeteasymonitor.reader import Query, Reader

for listing in Reader().search(Query(areas=('Park Slope',), max_price=4000, min_beds=1)).listings:
    print(listing.address, listing.price, listing.url)
```

## Disclaimer
Users of this software are solely responsible for ensuring their use complies with StreetEasy's Terms of Service and all applicable laws and regulations. This tool is intended for personal, non-commercial use only. The authors do not endorse or encourage any use of this software that may violate StreetEasy's policies or any third-party rights.

Use of this software is at your own risk. The authors disclaim any responsibility for any misuse or any consequences that may arise from the use of this software.