import pytest
from pages import FakeSession, node, page

from streeteasymonitor import cli, monitor
from streeteasymonitor.config import Config
from streeteasymonitor.reader import Query, Reader


@pytest.fixture
def results(monkeypatch):
    """Sets what every Reader finds."""

    def install(*answers):
        monkeypatch.setattr(monitor, 'Reader', lambda: Reader(FakeSession(*answers), sleep=lambda seconds: None))

    return install


def test_new(db, listing, results):
    """monitor 1.1: contacted listings and ads are left out"""
    db.insert_new_listing(listing)
    ad = node(3)
    results(page(ad, node(2), node(1), sponsored=[ad], more=False))
    assert [found.id for found in monitor.find_new(Query(), db)] == [2]


def test_filters(db, results, monkeypatch):
    """monitor 1.2: by address and neighborhood"""
    monkeypatch.setattr(Config, 'filters', {'address': ['Atlantic'], 'neighborhood': ['Gowanus']})
    results(page(node(1, street='9 Atlantic Avenue'), node(2, areaName='Gowanus'), node(3, areaName=None), more=False))
    assert [found.id for found in monitor.find_new(Query(), db)] == [3]


def test_command(db, results, capsys):
    """monitor 2.1: prints, and stores nothing as contacted"""
    results(page(node(2, price=None), node(1), more=False))
    assert cli.main(['search']) == 0
    out = capsys.readouterr().out
    assert '1 Example Street #2, Park Slope: price not given' in out
    assert '1 Example Street #1, Park Slope: $3,000  https://streeteasy.com/building/' in out
    assert '2 new listings' in out
    assert db.get_existing_ids() == set()


def test_command_fails(db, results, capsys):
    """monitor 2.2: says why, exits with 1"""
    results('<div id="px-captcha">')
    assert cli.main(['search']) == 1
    assert 'captcha page' in capsys.readouterr().err
