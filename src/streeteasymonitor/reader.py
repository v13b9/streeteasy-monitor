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
from typing import Any, NamedTuple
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
BACK_PAGES = 150  # the furthest a read back goes unless told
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
            filters.append('area:' + ','.join(map(str, sorted(areas()[area] for area in self.areas))))
        if self.min_beds is not None or self.max_beds is not None:
            filters.append(f'beds:{_range(self.min_beds, self.max_beds)}')
        if self.min_baths:
            filters.append(f'baths>={self.min_baths}')
        if self.amenities:
            if bad := [name for name in self.amenities if name not in AMENITIES]:
                raise ValueError(f'unknown amenity: {bad[0]}')
            filters.append('amenities:' + ','.join(sorted(self.amenities)))
        path = '/'.join(['/for-rent', quote(place), *(['|'.join(filters)] if filters else [])])
        return f'{SITE}{path}?sort_by=listed_desc' + (f'&page={page}' if page > 1 else '')


@dataclass
class Results:
    listings: list[Listing] = field(default_factory=list)
    pages: int = 0  # the last page read
    truncated: bool = False  # the deadline ended the read before it got far enough back
    resume_page: int | None = None  # if truncated: the page to carry on from next time
    skipped: int = 0  # listings that couldn't be read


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
        pages: int | None = None,
        *,
        back_to: int | None = None,
        min_pages: int = 0,
        deadline: float | None = None,
        resume_page: int | None = None,
        timeout: float = 25,
    ) -> Results:
        """Read up to `pages` pages (2 unless told), newest first, stopping where the results end.

        To read back over a gap, give `back_to`, the newest listing ID known before it: reading then stops
        once several pages in a row hold only older ones, but not before `min_pages`, and never goes past
        `pages` (then 150 unless told). No page after the first is asked for once `time.monotonic()` passes
        `deadline`; the results are then truncated, and passing their `resume_page` next time carries on.

        Raises Blocked if StreetEasy refuses, ReadError if a page can't be read or has no listings.
        """
        results = Results()
        found: dict[int, Listing] = {}
        old_pages = 0
        for page in _page_numbers(pages or (2 if back_to is None else BACK_PAGES), resume_page):
            if page > 1:
                # A long read goes slower.
                pause = random.uniform(1.0, 2.5) if page <= 6 else random.uniform(3.0, 6.0)
                if deadline is not None and time.monotonic() + pause >= deadline:
                    results.truncated = True
                    results.resume_page = max(results.pages, resume_page or 0)
                    break
                self.sleep(pause)
            listings, more, skipped = parse(self._get(query.url(page), timeout))
            results.pages = page
            results.skipped += skipped
            new = {listing.id for listing in listings} - found.keys()
            for listing in listings:
                # A listing can also be shown as an ad; the listing itself wins.
                if listing.id not in found or found[listing.id].sponsored:
                    found[listing.id] = listing
            if not new or not more:
                break
            if back_to is not None:
                newest = max((listing.id for listing in listings if not listing.sponsored), default=0)
                old_pages = old_pages + 1 if newest < back_to else 0
                if old_pages >= OLD_PAGES and page >= min_pages:
                    break
        results.listings = list(found.values())
        return results

    def _get(self, url: str, timeout: float) -> str:
        if url in self._pages:
            return self._pages[url]
        if self.blocked:
            raise Blocked(f'streeteasy blocked: skipped, {self.blocked} earlier this run')
        response = self._request(url, timeout)
        if response.status_code in REFUSALS and not _is_captcha(response):
            self.sleep(RETRY_AFTER)
            response = self._request(url, timeout)
        if _is_captcha(response):
            self.blocked = 'captcha page'
        elif response.status_code in REFUSALS:
            self.blocked = f'HTTP {response.status_code}'
        if self.blocked:
            raise Blocked(f'streeteasy blocked: {self.blocked}')
        if response.status_code != 200:
            raise ReadError(f'streeteasy fetch failed: HTTP {response.status_code}')
        self._pages[url] = response.text
        return response.text

    def _request(self, url: str, timeout: float) -> requests.Response:
        try:
            return self.session.get(url, headers=HEADERS, timeout=timeout)
        except requests.RequestException as error:
            raise ReadError(f'streeteasy fetch failed: {error}') from error


def _is_captcha(response: requests.Response) -> bool:
    return 'px-captcha' in response.text.lower()


@cache
def areas() -> dict[str, int]:
    """StreetEasy's area names and their IDs."""
    return json.loads(files(__package__).joinpath('areas.json').read_text(encoding='utf-8'))


class Page(NamedTuple):
    listings: list[Listing]
    more: bool  # another page follows
    skipped: int  # listings that couldn't be read


_ODD = (AttributeError, KeyError, TypeError, ValueError)  # what data in an unexpected form leads to


def parse(html: str) -> Page:
    """What a results page holds."""
    try:
        text = ''.join(json.loads(script[1]) for script in _SCRIPT.finditer(html))
        start = text.find('"listingData":{')
        if start < 0:
            raise ReadError('streeteasy: no listings found on the page; its layout may have changed')
        data = _JSON.raw_decode(text, text.index('{', start))[0]
        edges, more = list(data['edges']), bool(data['pageInfo']['hasNextPage'])
    except _ODD as error:
        raise ReadError(f"streeteasy: the page's listings couldn't be read ({error!r})") from error
    rows = _rows(text)
    listings = []
    problem = None
    for edge in edges:
        try:
            listings.append(_listing(edge, rows))
        except _ODD as error:
            problem = error
    if problem and not listings:
        raise ReadError(f"streeteasy: none of the page's listings could be read ({problem!r})") from problem
    return Page(listings, more, len(edges) - len(listings))


def _listing(edge: dict[str, Any], rows: dict[str, str]) -> Listing:
    node = {name: _value(value, rows) for name, value in edge['node'].items()}
    place = node.get('geoPoint')
    at = (place.get('latitude'), place.get('longitude')) if isinstance(place, dict) else (None, None)
    latitude, longitude = at if all(_is_number(value) for value in at) else (None, None)
    photos = node.get('photos')
    photos = [_value(photo, rows) for photo in photos] if isinstance(photos, list) else []
    path = node.get('urlPath') or ''
    # A few listings have no street; their link, /building/<street>/<unit>, says where they are.
    street = node.get('street') or ' '.join(path.split('/')[2:3]).replace('-', ' ')
    baths = node.get('fullBathroomCount')
    for name in ('price', 'bedroomCount', 'livingAreaSize'):
        if node.get(name) is not None and not _is_number(node[name]):
            raise TypeError(f'{name} is {node[name]!r}')
    for name in ('areaName', 'buildingType', 'availableAt'):
        if not isinstance(node.get(name), str | None):
            raise TypeError(f'{name} is {node[name]!r}')
    return Listing(
        id=int(node['id']),
        url=SITE + path,
        address=f'{street} {node.get("displayUnit") or node.get("unit") or ""}'.strip(),
        neighborhood=node.get('areaName'),
        price=node.get('price'),
        bedrooms=node.get('bedroomCount'),
        bathrooms=None if baths is None else baths + 0.5 * (node.get('halfBathroomCount') or 0),
        square_feet=node.get('livingAreaSize') or None,
        building_type=node.get('buildingType'),
        available=node.get('availableAt'),
        latitude=latitude,
        longitude=longitude,
        photos=tuple(photo['url'] for photo in photos if isinstance(photo, dict) and isinstance(photo.get('url'), str)),
        by_owner=node.get('sourceType') == 'OWNER',
        sponsored=edge.get('__typename') == 'SponsoredRentalEdge',
    )


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _value(value: Any, rows: dict[str, str]) -> Any:  # noqa: ANN401  (any JSON value)
    """`value`, or what it points at: "$2a" stands for the JSON stored as `2a`."""
    if not (isinstance(value, str) and value.startswith('$')):
        return value
    row = rows.get(value[1:], '')
    try:
        return json.loads(row) if row.startswith(('[', '{')) else None
    except ValueError:
        return None


_NAME = re.compile(rb'[0-9a-f]+')
_TEXT_ROW = re.compile(rb'[0-9a-f]+:T([0-9a-f]+),')


def _rows(text: str) -> dict[str, str]:
    """What the page stores by name: `2a:<JSON>` up to the end of the line, or `2a:T<length>,<text>`, which has no
    line end. The length is hexadecimal and in bytes."""
    data = text.encode(errors='surrogatepass')
    rows = {}
    at = 0
    while at < len(data):
        if stored := _TEXT_ROW.match(data, at):
            at = stored.end() + int(stored[1], 16)
            continue
        end = data.find(b'\n', at)
        end = len(data) if end < 0 else end
        name, _, value = data[at:end].partition(b':')
        if _NAME.fullmatch(name):
            rows[name.decode()] = value.decode(errors='surrogatepass')
        at = end + 1
    return rows


def _range(low: int | None, high: int | None) -> str:
    return f'{"" if low is None else low}-{"" if high is None else high}'


def _page_numbers(pages: int, resume_page: int | None) -> Iterable[int]:
    if resume_page is None:
        return range(1, pages + 1)
    again = max(NEWEST_PAGES + 1, resume_page - RESUME_OVERLAP)
    return [*range(1, min(NEWEST_PAGES, pages) + 1), *range(again, pages + 1)]
