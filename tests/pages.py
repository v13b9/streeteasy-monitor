"""Made-up StreetEasy results pages, built the way the real ones are."""

import json
from types import SimpleNamespace

import requests


def node(id, **fields):
    return {
        'id': str(id),
        'areaName': 'Park Slope',
        'price': 3000,
        'bedroomCount': 1,
        'urlPath': f'/building/1-example-street-brooklyn/{id}',
        'street': '1 Example Street',
        'displayUnit': f'#{id}',
    } | fields


def page(*nodes, more=True, sponsored=(), extra=''):
    """A page with these listings. `extra` is text put on lines of its own, for "$2a" references."""
    edges = [{'node': n, '__typename': 'SponsoredRentalEdge' if n in sponsored else 'OrganicRentalEdge'} for n in nodes]
    data = {'listingData': {'totalCount': len(edges), 'edges': edges, 'pageInfo': {'hasNextPage': more}}}
    text = f'1:["x"]\n{extra}\n5:["$","div",null,{json.dumps(data, separators=(",", ":"))}]\n'
    half = len(text) // 2  # real pages split their data between scripts anywhere
    scripts = (f'<script>self.__next_f.push([1,{json.dumps(part)}])</script>' for part in (text[:half], text[half:]))
    return f'<html>{"".join(scripts)}</html>'


class FakeSession(requests.Session):
    """Answers each request with the next (status, text), and keeps the addresses."""

    def __init__(self, *answers):
        super().__init__()
        self.answers = [answer if isinstance(answer, tuple) else (200, answer) for answer in answers]
        self.urls = []

    def get(self, url, **kwargs):  # ty: ignore[incompatible-method-override]
        self.urls.append(url)
        status, text = self.answers.pop(0)
        return SimpleNamespace(status_code=status, text=text)
