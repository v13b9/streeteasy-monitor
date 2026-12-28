import re
import time

import pytest
import requests
from pages import FakeSession, node, page

from streeteasymonitor.reader import OLD_PAGES, Blocked, Listing, Query, Reader, ReadError, areas, parse


@pytest.fixture
def pauses():
    return []


@pytest.fixture
def make(pauses):
    return lambda *answers: Reader(FakeSession(*answers), sleep=pauses.append)


def ids(results):
    return [listing.id for listing in results.listings]


def test_listing():
    """reader 1.1: everything a listing has"""
    full = node(
        7,
        fullBathroomCount=1,
        halfBathroomCount=1,
        livingAreaSize=800,
        buildingType='CONDO',
        availableAt='2027-01-01',
        geoPoint={'latitude': 40.6, 'longitude': -73.9},
        photos=[{'url': 'https://photos/1'}, {'url': 'https://photos/2'}],
        sourceType='OWNER',
    )
    [listing], more = parse(page(full))
    assert more
    assert listing == Listing(
        id=7,
        url='https://streeteasy.com/building/1-example-street-brooklyn/7',
        address='1 Example Street #7',
        neighborhood='Park Slope',
        price=3000,
        bedrooms=1,
        bathrooms=1.5,
        square_feet=800,
        building_type='CONDO',
        available='2027-01-01',
        latitude=40.6,
        longitude=-73.9,
        photos=('https://photos/1', 'https://photos/2'),
        by_owner=True,
        sponsored=False,
    )


def test_references():
    """reader 1.2: "$2a" is the line starting 2a:, not one that only ends that way"""
    extra = '12a:{"latitude":1}\n2a:{"latitude":40.6,"longitude":-73.9}\n2b:["$2c",null]\n2c:{"url":"https://photos/1"}'
    [listing], _ = parse(page(node(1, geoPoint='$2a', photos='$2b'), extra=extra))
    assert (listing.latitude, listing.longitude) == (40.6, -73.9)
    assert listing.photos == ('https://photos/1',)
    [listing], _ = parse(page(node(1, geoPoint='$99', photos='$undefined')))
    assert (listing.latitude, listing.photos) == (None, ())


def test_long_listing_and_quotes():
    """reader 1.3: length and quotes don't matter"""
    photos = [{'url': f'https://photos/{n}', 'description': 'The "big" {room}' * 10} for n in range(200)]
    found, _ = parse(page(node(1, photos=photos), node(2)))
    assert [(listing.id, len(listing.photos)) for listing in found] == [(1, 200), (2, 0)]


def test_ads():
    """reader 1.4: ads are marked"""
    ad = node(1)
    found, _ = parse(page(ad, node(2), sponsored=[ad]))
    assert [listing.sponsored for listing in found] == [True, False]


def test_no_street():
    """reader 1.5: the address comes from the link"""
    [listing], _ = parse(page(node('5', street=None, displayUnit=None, unit=None)))
    assert listing.address == '1 example street brooklyn'


@pytest.mark.parametrize(
    ('query', 'path'),
    [
        (Query(), 'nyc'),
        (Query(areas=('ues',), max_price=4000), 'ues/price:-4000'),
        (Query(areas=('brooklyn',), min_price=0, max_price=4000), 'brooklyn/price:0-4000'),
        (
            Query(('Park Slope', 'Carroll Gardens'), 3000, 4500, 0, 2, 2, ('pets', 'gym')),
            'nyc/price:3000-4500|area:319,321|beds:0-2|baths>=2|amenities:pets,gym',
        ),
    ],
)
def test_filters(query, path):
    """reader 2.1: the search address"""
    assert query.url() == f'https://streeteasy.com/for-rent/{path}?sort_by=listed_desc'
    assert query.url(3) == query.url() + '&page=3'


def test_unknown_names():
    """reader 2.2: unknown amenities, and unknown areas among several"""
    with pytest.raises(ValueError, match='unknown area: Atlantis'):
        Query(('Park Slope', 'Atlantis')).url()
    with pytest.raises(ValueError, match='unknown amenity: moat'):
        Query(amenities=('moat',)).url()
    assert areas()['Park Slope'] == 319


def test_pages(make, pauses):
    """reader 2.3: pages in order, a pause between, each listing once, stopping at the last page"""
    reader = make(page(node(3), node(2)), page(node(2), node(1), more=False))
    results = reader.search(Query(), pages=5)
    assert (ids(results), results.pages, results.truncated) == ([3, 2, 1], 2, False)
    assert [re.findall(r'page=(\d+)', url) for url in reader.session.urls] == [[], ['2']]
    assert len(pauses) == 1 and pauses[0] >= 1
    reader.search(Query(), pages=1)
    assert len(reader.session.urls) == 2  # already read in this run


def test_nothing_new_ends_the_read(make):
    """reader 2.3: a page that adds nothing new is the last"""
    reader = make(page(node(1)), page(node(1)), page(node(2)))
    assert ids(reader.search(Query(), pages=3)) == [1]


@pytest.mark.parametrize(
    'answer', ['<html></html>', page({'id': 'x'}), (404, ''), (500, '')], ids=['no data', 'odd data', '404', '500']
)
def test_unreadable(make, answer):
    """reader 2.4: an unreadable page is an error, and not a refusal"""
    reader = make(answer)
    with pytest.raises(ReadError) as error:
        reader.search(Query())
    assert not isinstance(error.value, Blocked)
    assert len(reader.session.urls) == 1


def test_connection_error(make, monkeypatch):
    """reader 2.4: so is a failed connection"""
    reader = make()

    def fail(*args, **kwargs):
        raise requests.ConnectionError('no route')

    monkeypatch.setattr(reader.session, 'get', fail)
    with pytest.raises(ReadError, match='no route'):
        reader.search(Query())


def test_no_matches(make):
    """reader 2.4: matching nothing is fine"""
    assert ids(make(page(more=False)).search(Query())) == []


def test_refused_once(make, pauses):
    """reader 3.1: one second try after 45 seconds"""
    assert ids(make((429, ''), page(node(1), more=False)).search(Query())) == [1]
    assert pauses == [45]


@pytest.mark.parametrize(
    ('answers', 'reason'),
    [([(403, ''), (403, '')], 'HTTP 403'), (['<div id="px-captcha">'], 'captcha page')],
    ids=['twice', 'captcha'],
)
def test_refused(make, answers, reason):
    """reader 3.2: nothing more is asked in this run"""
    reader = make(*answers)
    with pytest.raises(Blocked, match=f'^streeteasy blocked: {reason}$'):
        reader.search(Query())
    with pytest.raises(Blocked, match=f'skipped, {reason} earlier this run'):
        reader.search(Query(areas=('ues',)))
    assert len(reader.session.urls) == len(answers)


def test_reads_back(make):
    """reader 4.1: until three pages in a row are older, one newer listing starting the count again"""
    old_and_new = [60, 40, 55, 39, 38, 37, 36]
    results = make(*(page(node(n)) for n in old_and_new)).search(Query(), pages=150, back_to=50)
    assert ids(results) == [60, 40, 55, 39, 38, 37]
    assert OLD_PAGES == 3


def test_reads_back_a_minimum(make):
    """reader 4.1: never fewer pages than the minimum"""
    reader = make(*(page(node(40 - n)) for n in range(12)))
    assert reader.search(Query(), pages=150, back_to=50, min_pages=8).pages == 8


def test_deadline(make):
    """reader 4.2: the first page is read, then no more"""
    results = make(page(node(1))).search(Query(), pages=150, back_to=0, deadline=time.monotonic() - 1)
    assert (ids(results), results.pages, results.truncated) == ([1], 1, True)


def test_resume(make):
    """reader 4.3: the newest three, then from three before where it stopped"""
    reader = make(*(page(node(100 - n)) for n in range(6)))
    reader.search(Query(), pages=12, resume_page=13)
    assert [re.findall(r'page=(\d+)', url) for url in reader.session.urls] == [[], ['2'], ['3'], ['10'], ['11'], ['12']]
