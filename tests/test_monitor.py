import re
import smtplib

import pytest
from pages import FakeSession, node, page

from streeteasymonitor import cli, monitor
from streeteasymonitor.reader import Query, Reader
from streeteasymonitor.settings import Email, Search, Settings

ONE = Search('One', Query(max_price=4000))
TWO = Search('Two', Query(max_price=5000))


@pytest.fixture
def run(db):
    """Runs the searches once against these pages. Returns whether all went well, the IDs sent, and the reader."""

    def check(*answers, searches=(ONE,), send=None):
        sent = []
        reader = Reader(FakeSession(*answers), sleep=lambda seconds: None)
        fine = monitor.check(Settings(tuple(searches)), db, send or sent.extend, reader)
        return fine, [int(row['listing_id']) for row in sent], reader

    return check


def last(*ids):
    return page(*(node(id) for id in ids), more=False)


def test_first_run(run, capsys):
    """monitor 1.1: what is already listed isn't sent, also after the filters change"""
    assert run(last(2, 1))[:2] == (True, [])
    assert '2 current listings noted' in capsys.readouterr().out
    changed = Search('One', Query(max_price=6000))
    assert run(last(9, 8, 2, 1), searches=[changed])[:2] == (True, [])


def test_new_listing(run):
    """monitor 1.2: sent once, however many searches and runs find it"""
    both = [ONE, TWO]
    run(last(1), last(1), searches=both)
    assert run(last(3, 2, 1), last(3, 1), searches=both)[1] == [3, 2]
    assert run(last(3, 2, 1), last(3, 1), searches=both)[1] == []


def test_contacted_already(run, db, listing):
    """monitor 1.4: a listing contacted from the web page isn't news"""
    run(last(1))
    db.store([listing(2)])
    db.claim('2')
    assert run(last(2, 1))[1] == []


def test_reads_back(run):
    """monitor 1.3: until pages hold only older listings, within the limit"""
    run(last(50))
    _, sent, reader = run(*(page(node(n)) for n in (60, 55, 52, 49, 48, 47, 46)))
    assert set(sent) == {60, 55, 52, 49, 48, 47}
    assert len(reader.session.urls) == 6
    _, _, reader = run(*(page(node(900 - n)) for n in range(30)))
    assert len(reader.session.urls) == monitor.MOST_PAGES


def test_left_out(run):
    """monitor 1.4: ads, and texts the search skips, in any case"""
    search = Search('One', Query(), skip=('atlantic', 'Gowanus'))
    run(last(1), searches=[search])
    ad = node(9)
    found = [ad, node(8, street='9 Atlantic Avenue'), node(7, areaName='Gowanus'), node(6, areaName=None)]
    assert run(page(*found, sponsored=[ad], more=False), searches=[search])[1] == [6]


def test_new_search_beside_an_old_one(run):
    """monitor 1.5: noted by the new search, still sent for the old one"""
    run(last(1))
    assert run(last(2, 1), last(2, 1), searches=[TWO, ONE])[1] == [2]


def test_old_search_fails_beside_a_new_one(run):
    """monitor 1.5: also when the old one can't be read in that run"""
    run(last(1))
    assert run((500, ''), last(2, 1), searches=[ONE, TWO])[1] == []
    assert run(last(2, 1), last(2, 1), searches=[ONE, TWO])[1] == [2]


def test_same_filters_different_skip(run):
    """monitor 1.1, monitor 1.2, monitor 1.3: searches that differ only in what they skip are separate"""
    fussy, open_minded = Search('A', Query(), skip=('Gowanus',)), Search('B', Query())
    both = [fussy, open_minded]
    first = page(node(3, areaName='Gowanus'), node(1), more=False)
    assert run(first, searches=both)[1] == []
    pages = [page(node(100 - n, areaName='Gowanus')) for n in range(8)] + [first]
    assert run(*pages, searches=both)[1] == [100, 99, 98, 97, 96, 95, 94, 93]
    assert run(first, searches=[Search('A', Query())])[1] == []  # nothing skipped any more: a changed search


def test_run_already_going(run, db, capsys):
    """monitor 3.2: a second run at the same time does nothing"""
    run(last(1))
    again = []

    def send(listings):
        again.append(run(last(2, 1))[:2])

    assert run(last(2, 1), send=send)[0]
    assert again == [(False, [])]
    assert 'another check is still running' in capsys.readouterr().err


def test_send_fails(run, capsys):
    """monitor 2.3: sent with the next run instead"""

    def fail(listings):
        raise smtplib.SMTPServerDisconnected('gone')

    run(last(1))
    assert not run(last(2, 1), send=fail)[0]
    assert '1 new listings not sent, trying again next time: gone' in capsys.readouterr().err
    assert run(last(3, 2, 1))[:2] == (True, [3, 2])


def test_one_search_fails(run, capsys):
    """monitor 3.1: the others still run"""
    both = [ONE, TWO]
    run(last(1), last(1), searches=both)
    assert run((500, ''), last(2, 1), searches=both)[:2] == (False, [2])
    assert 'One: streeteasy fetch failed: HTTP 500' in capsys.readouterr().err


class FakeSMTP:
    log: list = []

    def __init__(self, host, port, timeout):
        self.log.append((type(self).__name__, host, port))

    def close(self):
        pass

    def quit(self):
        raise smtplib.SMTPServerDisconnected('hung up')  # after accepting the message, which is fine

    def starttls(self):
        self.log.append('starttls')

    def login(self, user, password):
        self.log.append((user, password))

    def send_message(self, message):
        self.log.append(message)


@pytest.mark.parametrize(('port', 'secured'), [(465, []), (587, ['starttls'])])
def test_email(monkeypatch, db, listing, port, secured):
    """monitor 2.1: one encrypted email, newest first"""
    monkeypatch.setattr(FakeSMTP, 'log', [])
    monkeypatch.setattr(smtplib, 'SMTP_SSL' if port == 465 else 'SMTP', FakeSMTP)
    found = [listing(1), listing(3, price=None, bedroomCount=0), listing(2, bedroomCount=None, areaName=None)]
    for one in found:  # by several searches, in any order
        db.record(f'search {one.id}', 3, [one], [one])
    monitor.emailer(Email('to@example.com', 'me@example.com', 'mail.example.com', port), 'secret')(db.to_email())
    *steps, message = FakeSMTP.log
    assert steps == [('FakeSMTP', 'mail.example.com', port), *secured, ('me@example.com', 'secret')]
    assert (message['To'], message['Subject']) == ('to@example.com', '3 new StreetEasy listings')
    link = 'https://streeteasy.com/building/1-example-street-brooklyn'
    assert message.get_content() == (
        f'1 Example Street #3\nprice not given, studio, Park Slope\n{link}/3\n\n'
        f'1 Example Street #2\n$3,000\n{link}/2\n\n'
        f'1 Example Street #1\n$3,000, 1 bed, Park Slope\n{link}/1\n'
    )


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A folder with one search, whose runs find listing 1, then 2 and 1."""
    (tmp_path / 'settings.toml').write_text('[[search]]\nname = "One"\n')
    answers = [last(1), last(2, 1)]
    monkeypatch.setattr(monitor, 'Reader', lambda: Reader(FakeSession(answers.pop(0))))
    return tmp_path


def test_prints(folder, capsys):
    """monitor 2.2: without email settings"""
    assert cli.main(['--folder', str(folder), 'check']) == 0
    assert 'Example Street' not in capsys.readouterr().out
    assert cli.main(['--folder', str(folder), 'check']) == 0
    assert re.match(r'1 Example Street #2\n\$3,000, 1 bed, Park Slope\nhttps://\S+/2\n$', capsys.readouterr().out)


def test_command_emails(folder, monkeypatch):
    """monitor 2.1: with email settings, and the password from .env"""
    monkeypatch.setattr(FakeSMTP, 'log', [])
    monkeypatch.setattr(smtplib, 'SMTP_SSL', FakeSMTP)
    with (folder / 'settings.toml').open('a') as file:
        file.write('[email]\nto = "to@example.com"\nuser = "me@example.com"\n')
    (folder / '.env').write_text("SMTP_PASSWORD='from-${NAME}'\n")
    assert [cli.main(['--folder', str(folder), 'check']) for _ in range(2)] == [0, 0]
    assert ('me@example.com', 'from-${NAME}') in FakeSMTP.log
    assert sum(1 for step in FakeSMTP.log if not isinstance(step, tuple)) == 1
