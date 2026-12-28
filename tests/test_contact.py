import json

import pytest
import requests
from urllib3.exceptions import NewConnectionError

from streeteasymonitor.contact import NotSent, Sender, Unclear, send

SENDER = Sender('Sam', 'sam@example.com', 'Is it available?')
OPENED = {'code': 200, 'pageflowId': 'flow', 'replyToken': 'token'}
SENT = {'code': 200, 'returnConfig': {'confirmation': {'listedByName': 'Pat Broker'}}}


class FakeSession(requests.Session):
    """Answers each post with the next one: an error to raise, a status, a text, or StreetEasy's answer."""

    def __init__(self, *answers):
        super().__init__()
        self.answers = list(answers)
        self.sent = []
        self.redirects = []

    def post(self, url, json=None, **kwargs):  # ty: ignore[incompatible-method-override]
        assert json
        self.sent.append(json['variables']['request'])
        self.redirects.append(kwargs.get('allow_redirects'))
        return respond(self.answers.pop(0))


def respond(answer):
    if isinstance(answer, Exception):
        raise answer
    response = requests.Response()
    response.status_code, answer = answer if isinstance(answer, tuple) else (200, answer)
    if isinstance(answer, int):
        response.status_code, answer = answer, ''
    text = answer if isinstance(answer, str) else json.dumps({'data': {'data': answer}})
    response._content = text.encode()
    return response


@pytest.mark.parametrize('phone', [None, '', '2125550100'])
def test_what_is_sent(phone):
    """contact 1.1: the listing's form, then the sender's details"""
    session = FakeSession(OPENED, SENT)
    send('7', Sender('Sam', 'sam@example.com', 'Is it available?', phone), session)
    opened, submitted = session.sent
    assert opened['context']['rental_id'] == '7'
    assert submitted == {
        'pageflowId': 'flow',
        'replyToken': 'token',
        'fieldValues': {
            'name': 'Sam',
            'email': 'sam@example.com',
            'message': 'Is it available?',
            'phone': phone or None,
            'search_partners': None,
        },
    }


@pytest.mark.parametrize(
    ('config', 'name'), [(SENT['returnConfig'], 'Pat Broker'), ({}, None), (None, None), ({'confirmation': 'x'}, None)]
)
def test_sent(config, name):
    """contact 1.2: accepted, with or without a name"""
    assert send('7', SENDER, FakeSession(OPENED, {'code': 200, 'returnConfig': config})) == name


@pytest.mark.parametrize(
    ('answers', 'reason'),
    [
        ([500], "form didn't open"),
        ([requests.ConnectionError('down')], "form didn't open"),
        ([requests.ReadTimeout()], "form didn't open"),
        (['<html>'], "form didn't open"),
        ([None], "form didn't open"),
        ([{'code': 404, 'message': 'No such rental'}], 'StreetEasy said: No such rental'),
        ([OPENED | {'pageflowId': ''}], "form didn't open"),
        ([OPENED, {'code': 400, 'message': 'Invalid', 'errorFields': ['email']}], r"Invalid \['email'\]"),
        ([OPENED, {'code': 200, 'message': None, 'errorFields': ['phone']}], r"said: \['phone'\]"),
        ([OPENED, (400, {'code': 400, 'message': 'Invalid email'})], 'StreetEasy said: Invalid email'),
        ([OPENED, '{"errors": [{"message": "Unknown field"}]}'], 'StreetEasy said: Unknown field'),
        ([OPENED, 403], 'HTTP 403'),
        ([OPENED, 429], 'HTTP 429'),
        ([OPENED, requests.ConnectTimeout()], "couldn't be reached"),
        ([OPENED, requests.ConnectionError(NewConnectionError(None, 'refused'))], "couldn't be reached"),  # ty: ignore
    ],
)
def test_not_sent(answers, reason):
    """contact 1.3: with the reason, also when the HTTP status is 200"""
    with pytest.raises(NotSent, match=reason):
        send('7', SENDER, FakeSession(*answers))


@pytest.mark.parametrize(
    'answer',
    [
        500,
        (500, {'code': 400, 'message': 'Invalid'}),
        '<html>',
        None,
        {},
        '{"data": null, "errors": [{"message": "Internal server error", "path": ["data"]}]}',
        {'code': 504, 'message': 'Gateway timeout'},
        {'code': '504', 'message': 'Gateway timeout'},
        {'message': 'timed out'},
        (202, {'code': 202, 'message': 'Queued'}),
        (400, '{"data": null, "errors": [{"message": "Error", "path": ["data"]}]}'),
        (400, '{"data": {"data": null}}'),
        '{"errors": [{"message": "Error", "path": ["data"]}]}',
        409,
        204,
        302,
        307,
        408,
        requests.ReadTimeout(),
        requests.ConnectionError('cut'),
    ],
)
def test_unclear(answer):
    """contact 1.4: no clear answer after the message went out"""
    with pytest.raises(Unclear):
        send('7', SENDER, FakeSession(OPENED, answer))


def test_accepted_with_another_status():
    """contact 1.2: StreetEasy's answer counts, not the HTTP status"""
    assert send('7', SENDER, FakeSession(OPENED, (202, SENT))) == 'Pat Broker'


def test_redirects_are_not_followed():
    """contact 1.4: following one could send the message again"""
    session = FakeSession(OPENED, SENT)
    send('7', SENDER, session)
    assert session.redirects == [False, False]
