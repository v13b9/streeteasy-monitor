"""Reads StreetEasy's rental search results.

Results pages carry their listings as JSON inside the page's scripts. `Reader.search` builds the search
address, reads as many pages as asked, newest first, and returns `Listing`s. It needs only `requests`.
"""

import json
import random
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from functools import cache
from importlib.resources import files
from typing import Any
from urllib.parse import quote

import requests

SITE = 'https://streeteasy.com'
AMENITIES = {
    'pets': 'Pets allowed',
    'doorman': 'Doorman',
    'laundry': 'Laundry',
    'elevator': 'Elevator',
    'private_outdoor_space': 'Private outdoor space',
    'dishwasher': 'Dishwasher',
    'washer_dryer': 'Washer dryer',
    'gym': 'Gym',
}
HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
        '(KHTML, like Gecko) Chrome/124.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.9',
}
REFUSALS = (403, 429)
RETRY_AFTER = 45.0  # seconds before the one second try after a refusal

NEWEST_PAGES = 3  # always read before resuming an earlier read
RESUME_OVERLAP = 3  # pages read again when resuming: listings taken down since then move the rest up
OLD_PAGES = 3  # pages in a row with only older listings that end a read back

_SCRIPT = re.compile(r'self\.__next_f\.push\(\[1,("(?:[^"\\]|\\.)*")\]\)')
_JSON = json.JSONDecoder()


class ReadError(RuntimeError):
    """The results couldn't be read."""


class Blocked(ReadError):
    """StreetEasy refused: 403 or 429 twice, or a captcha page."""


@dataclass(frozen=True)
class Listing:
    id: int  # grows over time, so a higher ID was listed later
    url: str
    address: str  # with the unit: "1 Example Street #1A"
    neighborhood: str | None
    price: int | None
    bedrooms: int | None  # 0 is a studio
    bathrooms: float | None
    square_feet: int | None
    building_type: str | None
    available: str | None  # ISO date
    latitude: float | None
    longitude: float | None
    photos: tuple[str, ...]
    by_owner: bool
    sponsored: bool  # an ad, shown whether or not it matches the search


@dataclass(frozen=True)
class Query:
    """What to search for. Areas are names from `areas()`, or one of StreetEasy's own short names ("ues")."""

    areas: tuple[str, ...] = ()
    min_price: int | None = None
    max_price: int | None = None
    min_beds: int | None = None
    max_beds: int | None = None
    min_baths: int | None = None
    amenities: tuple[str, ...] = ()

    def url(self, page: int = 1) -> str:
        place = 'nyc'
        filters = []
        if self.min_price is not None or self.max_price is not None:
            filters.append(f'price:{_range(self.min_price, self.max_price)}')
        if unknown := [area for area in self.areas if area not in areas()]:
            if len(self.areas) > 1:
                raise ValueError(f'unknown area: {unknown[0]}')
            place = self.areas[0]
        elif self.areas:
            filters.append('area:' + ','.join(str(areas()[area]) for area in self.areas))
        if self.min_beds is not None or self.max_beds is not None:
            filters.append(f'beds:{_range(self.min_beds, self.max_beds)}')
        if self.min_baths:
            filters.append(f'baths>={self.min_baths}')
        if self.amenities:
            if bad := [name for name in self.amenities if name not in AMENITIES]:
                raise ValueError(f'unknown amenity: {bad[0]}')
            filters.append('amenities:' + ','.join(self.amenities))
        path = '/'.join(['/for-rent', quote(place), *(['|'.join(filters)] if filters else [])])
        return f'{SITE}{path}?sort_by=listed_desc' + (f'&page={page}' if page > 1 else '')


@dataclass
class Results:
    listings: list[Listing] = field(default_factory=list)
    pages: int = 0  # the last page read
    truncated: bool = False  # the deadline ended the read before it got far enough back


class Reader:
    """Reads search results for one run. After a refusal it asks StreetEasy nothing more, so make a new one
    for the next run."""

    def __init__(self, session: requests.Session | None = None, sleep: Callable[[float], object] = time.sleep) -> None:
        self.session = session or requests.Session()
        self.sleep = sleep
        self.blocked: str | None = None
        self._pages: dict[str, str] = {}  # searches in one run may share an address

    def search(
        self,
        query: Query,
        pages: int = 2,
        *,
        back_to: int | None = None,
        min_pages: int = 0,
        deadline: float | None = None,
        resume_page: int | None = None,
        timeout: float = 25,
    ) -> Results:
        """Read up to `pages` pages, newest first, stopping where the results end.

        To read back over a gap, give `back_to`, the newest listing ID known before it: reading then stops
        once several pages in a row hold only older ones, but not before `min_pages`, and `pages` is only a
        limit. No page after the first is asked for once `time.monotonic()` passes `deadline`; the results
        are then marked truncated, and `resume_page` carries on from their last page next time.

        Raises Blocked if StreetEasy refuses, ReadError if a page can't be read or has no listings.
        """
        results = Results()
        seen: set[int] = set()
        old_pages = 0
        for page in _page_numbers(pages, resume_page):
            if page > 1:
                if deadline is not None and time.monotonic() >= deadline:
                    results.truncated = True
                    break
                # A long read goes slower.
                self.sleep(random.uniform(1.0, 2.5) if page <= 6 else random.uniform(3.0, 6.0))
            found, more = parse(self._get(query.url(page), timeout))
            results.pages = page
            new = [listing for listing in found if listing.id not in seen]
            seen.update(listing.id for listing in new)
            results.listings += new
            if not new or not more:
                break
            if back_to is not None:
                old_pages = old_pages + 1 if max(listing.id for listing in new) < back_to else 0
                if old_pages >= OLD_PAGES and page >= min_pages:
                    break
        return results

    def _get(self, url: str, timeout: float) -> str:
        if url in self._pages:
            return self._pages[url]
        if self.blocked:
            raise Blocked(f'streeteasy blocked: skipped, {self.blocked} earlier this run')
        response = self._request(url, timeout)
        if response.status_code in REFUSALS:
            self.sleep(RETRY_AFTER)
            response = self._request(url, timeout)
        if response.status_code in REFUSALS:
            self.blocked = f'HTTP {response.status_code}'
        elif response.status_code != 200:
            raise ReadError(f'streeteasy fetch failed: HTTP {response.status_code}')
        elif 'px-captcha' in response.text[:3000].lower():
            self.blocked = 'captcha page'
        if self.blocked:
            raise Blocked(f'streeteasy blocked: {self.blocked}')
        self._pages[url] = response.text
        return response.text

    def _request(self, url: str, timeout: float) -> requests.Response:
        try:
            return self.session.get(url, headers=HEADERS, timeout=timeout)
        except requests.RequestException as error:
            raise ReadError(f'streeteasy fetch failed: {error}') from error


@cache
def areas() -> dict[str, int]:
    """StreetEasy's area names and their IDs."""
    return json.loads(files(__package__).joinpath('areas.json').read_text(encoding='utf-8'))


def parse(html: str) -> tuple[list[Listing], bool]:
    """The listings on a results page, and whether another page follows."""
    text = ''.join(json.loads(script[1]) for script in _SCRIPT.finditer(html))
    start = text.find('"listingData":{')
    if start < 0:
        raise ReadError('streeteasy: no listings found on the page; its layout may have changed')
    try:
        data = _JSON.raw_decode(text, text.index('{', start))[0]
        listings = [_listing(edge, text) for edge in data['edges']]
        more = bool(data['pageInfo']['hasNextPage'])
    except (ValueError, KeyError, TypeError) as error:
        raise ReadError(f"streeteasy: the page's listings couldn't be read ({error!r})") from error
    return listings, more


def _listing(edge: dict[str, Any], text: str) -> Listing:
    node = edge['node']
    place = _value(node.get('geoPoint'), text) or {}
    photos = (_value(photo, text) for photo in _value(node.get('photos'), text) or [])
    path = node.get('urlPath') or ''
    address = f'{node.get("street") or ""} {node.get("displayUnit") or node.get("unit") or ""}'.strip()
    baths = node.get('fullBathroomCount')
    return Listing(
        id=int(node['id']),
        url=SITE + path,
        # A few listings have no street; the building's part of the link says where it is.
        address=address or path.strip('/').split('/')[-2:][0].replace('-', ' '),
        neighborhood=node.get('areaName'),
        price=node.get('price'),
        bedrooms=node.get('bedroomCount'),
        bathrooms=None if baths is None else baths + 0.5 * (node.get('halfBathroomCount') or 0),
        square_feet=node.get('livingAreaSize') or None,
        building_type=node.get('buildingType'),
        available=node.get('availableAt'),
        latitude=place.get('latitude'),
        longitude=place.get('longitude'),
        photos=tuple(photo['url'] for photo in photos if photo and photo.get('url')),
        by_owner=node.get('sourceType') == 'OWNER',
        sponsored=edge.get('__typename') == 'SponsoredRentalEdge',
    )


def _value(value: Any, text: str) -> Any:  # noqa: ANN401  (any JSON value)
    """`value`, or what it points at: "$2a" stands for the JSON on the page's line that starts with `2a:`."""
    if not (isinstance(value, str) and value.startswith('$')):
        return value
    line = re.search(rf'^{re.escape(value[1:])}:(?=[\[{{])', text, re.MULTILINE)
    return _JSON.raw_decode(text, line.end())[0] if line else None


def _range(low: int | None, high: int | None) -> str:
    return f'{"" if low is None else low}-{"" if high is None else high}'


def _page_numbers(pages: int, resume_page: int | None) -> Iterable[int]:
    if resume_page is None:
        return range(1, pages + 1)
    again = max(NEWEST_PAGES + 1, resume_page - RESUME_OVERLAP)
    return [*range(1, min(NEWEST_PAGES, pages) + 1), *range(again, pages + 1)]
