"""Tests run without the network and without anyone's real settings or database."""

import socket

import pytest
from pages import node, page

from streeteasymonitor.database import Database
from streeteasymonitor.reader import parse


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise RuntimeError('tests must not use the network')

    monkeypatch.setattr(socket.socket, 'connect', refuse)
    monkeypatch.setattr(socket, 'getaddrinfo', refuse)
    for name in ('SMTP_PASSWORD', 'NAME', 'EMAIL', 'MESSAGE', 'PHONE'):
        monkeypatch.setenv(name, '')  # so that what a test's .env sets is undone after it
        monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / 'data' / 'db.sqlite3')


@pytest.fixture
def listing():
    """Makes a listing with this ID."""
    return lambda id, **fields: parse(page(node(id, **fields)))[0][0]
