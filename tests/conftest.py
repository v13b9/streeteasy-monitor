"""Tests run without the network and without anyone's real settings or database."""

import socket

import pytest

from src.streeteasymonitor.database import Database


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    def refuse(*args, **kwargs):
        raise RuntimeError('tests must not use the network')

    monkeypatch.setattr(socket.socket, 'connect', refuse)
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)
    for name, value in {'MESSAGE': 'Hello', 'PHONE': '', 'EMAIL': 'me@example.com', 'NAME': 'Sam'}.items():
        monkeypatch.setenv(name, value)


@pytest.fixture
def db(monkeypatch, tmp_path):
    """A Database in a temporary folder. Every Database made during the test uses it."""

    def init(self):
        self.db_path = str(tmp_path / 'db.sqlite3')
        self.create_table()

    monkeypatch.setattr(Database, '__init__', init)
    return Database()


@pytest.fixture
def listing():
    return {
        'listing_id': '1',
        'url': 'https://streeteasy.com/building/example/1a',
        'price': '3000',
        'address': '1 Example Street #1A',
        'neighborhood': 'Park Slope',
    }
