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
    [listing], more, _ = parse(page(full))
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
    [listing], *_ = parse(page(node(1, geoPoint='$2a', photos='$2b'), extra=extra))
    assert (listing.latitude, listing.longitude) == (40.6, -73.9)
    assert listing.photos == ('https://photos/1',)
    [listing], *_ = parse(page(node(1, geoPoint='$99', photos='$undefined')))
    assert (listing.latitude, listing.photos) == (None, ())


def test_references_after_text():
    """reader 1.2: a stored text has a length instead of a line end, and may look like something stored"""
    text = 'Café 2a:{"latitude":1}\n2a:{"latitude":2} abed'
    extra = f'1f:T{len(text.encode()):x},{text}2a:{{"latitude":40.6,"longitude":-73.9}}\n'
    [listing], *_ = parse(page(node(1, geoPoint='$2a'), extra=extra))
    assert (listing.latitude, listing.longitude) == (40.6, -73.9)


@pytest.mark.parametrize(
    'odd',
    [
        {'geoPoint': 'x'},
        {'geoPoint': [1]},
        {'geoPoint': {'latitude': '40.6', 'longitude': -73.9}},
        {'geoPoint': {'latitude': 40.6}},
        {'geoPoint': '$2a'},
        {'photos': {'url': 'x'}},
        {'photos': ['x', None, {'url': 5}]},
        {'photos': 5},
    ],
)
def test_odd_details(odd):
    """reader 1.6: the listing is read without them"""
    [listing], _, skipped = parse(page(node(1, **odd), extra='2a:{broken'))
    assert (listing.id, listing.latitude, listing.photos, skipped) == (1, None, (), 0)


@pytest.mark.parametrize('odd', [{'price': '3000'}, {'price': True}, {'bedroomCount': '1'}, {'areaName': 5}])
def test_odd_listing_is_left_out(odd):
    """reader 1.6: a price or room count that isn't a number can't be compared with a search"""
    found, _, skipped = parse(page(node(1, **odd), node(2, price=None, bedroomCount=None)))
    assert ([listing.id for listing in found], skipped) == ([2], 1)


def test_odd_listing(make):
    """reader 1.6: one that can't be read is left out and counted"""
    results = make(page(node(1), node('x')), page(node(3), node(4, urlPath=5), more=False)).search(Query())
    assert (ids(results), results.skipped) == ([1, 3], 2)
    with pytest.raises(ReadError, match='listings'):
        parse(page(node('x'), node('y')))


def test_long_listing_and_quotes():
    """reader 1.3: length and quotes don't matter"""
    photos = [{'url': f'https://photos/{n}', 'description': 'The "big" {room}' * 10} for n in range(200)]
    found, *_ = parse(page(node(1, photos=photos), node(2)))
    assert [(listing.id, len(listing.photos)) for listing in found] == [(1, 200), (2, 0)]


def test_ads():
    """reader 1.4: ads are marked"""
    ad = node(1)
    found, *_ = parse(page(ad, node(2), sponsored=[ad]))
    assert [listing.sponsored for listing in found] == [True, False]


@pytest.mark.parametrize(
    ('path', 'unit', 'address'),
    [
        ('/building/1-example-street-brooklyn/5', '#5', '1 example street brooklyn #5'),
        ('/building/1-example-street-brooklyn', None, '1 example street brooklyn'),
        ('', None, ''),
    ],
)
def test_no_street(path, unit, address):
    """reader 1.5: the address comes from the link"""
    [listing], *_ = parse(page(node(5, street='$undefined', displayUnit=unit, urlPath=path)))
    assert listing.address == address


def test_repeated_on_a_page(make):
    """reader 1.4, reader 2.3: a listing that is also an ad is returned once, as itself"""
    ad, other_ad = node(5, tier='ad'), node(7, tier='ad')
    reader = make(page(ad, node(5), other_ad, sponsored=[ad, other_ad]), page(node(7), node(6), more=False))
    results = reader.search(Query())
    assert [(listing.id, listing.sponsored) for listing in results.listings] == [(5, False), (7, False), (6, False)]


@pytest.mark.parametrize(
    ('query', 'path'),
    [
        (Query(), 'nyc'),
        (Query(areas=('ues',), max_price=4000), 'ues/price:-4000'),
        (Query(areas=('brooklyn',), min_price=0, max_price=4000), 'brooklyn/price:0-4000'),
        (
            Query(('Carroll Gardens', 'Park Slope'), 3000, 4500, 0, 2, 2, ('pets', 'gym')),
            'nyc/price:3000-4500|area:319,321|beds:0-2|baths>=2|amenities:gym,pets',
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
    assert (ids(results), results.pages, results.truncated, results.resume_page) == ([3, 2, 1], 2, False, None)
    assert [re.findall(r'page=(\d+)', url) for url in reader.session.urls] == [[], ['2']]
    assert len(pauses) == 1 and pauses[0] >= 1
    reader.search(Query(), pages=1)
    assert len(reader.session.urls) == 2  # already read in this run


def test_nothing_new_ends_the_read(make):
    """reader 2.3: a page that adds nothing new is the last"""
    reader = make(page(node(1)), page(node(1)), page(node(2)))
    assert ids(reader.search(Query(), pages=3)) == [1]


@pytest.mark.parametrize(
    'answer',
    [
        '<html></html>',
        '<script>self.__next_f.push([1,"\\x27"])</script>',
        page({'id': 'x'}),
        (404, ''),
        (500, ''),
    ],
    ids=['no data', 'bad script', 'bad listing', '404', '500'],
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
    [
        ([(403, ''), (403, '')], 'HTTP 403'),
        (['<div id="px-captcha">'], 'captcha page'),
        ([(403, '<div id="px-captcha">')], 'captcha page'),
        ([' ' * 9000 + '<div id="px-captcha">'], 'captcha page'),
    ],
    ids=['twice', 'captcha', 'captcha with 403', 'captcha far down'],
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


def test_ads_do_not_count(make):
    """reader 4.1: a new ad on an old page doesn't keep the read going"""
    ads = [node(900 + n) for n in range(9)]
    reader = make(*(page(ad, node(40 - n), sponsored=[ad]) for n, ad in enumerate(ads)))
    assert reader.search(Query(), back_to=50).pages == 3


def test_reads_back_by_default_beyond_two_pages(make):
    """reader 4.1: without a page limit, a read back isn't held to the usual two pages"""
    reader = make(*(page(node(n)) for n in (90, 80, 70, 40, 39, 38, 37)))
    assert reader.search(Query(), back_to=50).pages == 6


def test_deadline_passes_during_the_pause(make, monkeypatch):
    """reader 4.2: a page whose pause would end too late isn't asked for"""
    monkeypatch.setattr(time, 'monotonic', lambda: 100.0)
    assert make(page(node(1))).search(Query(), back_to=0, deadline=100.5).truncated


def test_cut_short_again_keeps_its_place(make):
    """reader 4.2: a resumed read that gets no further reports the page it was to resume from"""
    results = make(page(node(1))).search(Query(), back_to=0, resume_page=50, deadline=time.monotonic() - 1)
    assert (results.truncated, results.pages, results.resume_page) == (True, 1, 50)


def test_deadline(make):
    """reader 4.2: the first page is read, then no more"""
    results = make(page(node(1))).search(Query(), pages=150, back_to=0, deadline=time.monotonic() - 1)
    assert (ids(results), results.pages, results.truncated, results.resume_page) == ([1], 1, True, 1)


def test_resume(make):
    """reader 4.3: the newest three, then from three before where it stopped"""
    reader = make(*(page(node(100 - n)) for n in range(6)))
    reader.search(Query(), pages=12, resume_page=13)
    assert [re.findall(r'page=(\d+)', url) for url in reader.session.urls] == [[], ['2'], ['3'], ['10'], ['11'], ['12']]
