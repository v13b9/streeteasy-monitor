# StreetEasy Monitor

> **Being updated (December 2026).** The search works again after StreetEasy changed its pages. Email alerts and
> contacting listings from the web page come next; see [the plan](docs/plans/refresh.md). Nothing is messaged
> automatically any more.

Watches StreetEasy for new rentals that match your search, from the command line or a small web page.

## Usage
```bash
$ git clone https://github.com/v13b9/streeteasy-monitor.git && cd streeteasy-monitor
$ python3.13 -m venv .venv && source .venv/bin/activate
(.venv) $ pip install -e ".[app]"
```
- `streeteasy-monitor search` prints new listings for the search in `src/streeteasymonitor/config.py`.
- `streeteasy-monitor web` serves a page with a search form at http://127.0.0.1:8002, on your own computer only.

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