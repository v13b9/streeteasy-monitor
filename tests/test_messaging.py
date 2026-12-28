from types import SimpleNamespace

from streeteasymonitor.messager import Messager

OPENED = {'data': {'data': {'pageflowId': 'flow', 'replyToken': 'token'}}}


class FakeSession:
    """Answers each post with the next (status, body), and keeps what was sent."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []

    def post(self, url, json):
        self.sent.append(json['variables']['request'].copy())
        status, body = self.answers.pop(0)
        return SimpleNamespace(status_code=status, json=lambda: body)


FIELDS = {'message': 'Hello', 'phone': '', 'email': 'me@example.com', 'name': 'Sam', 'search_partners': None}


def send(db, session, *listings):
    db.record('a', 1, listings, to_email=False)
    rows = [{'listing_id': str(listing.id), 'address': listing.address} for listing in listings]
    Messager(FIELDS, session, db, rows).send_messages()


def contacted(db):
    return {row['listing_id'] for row in db.contacted()}


def test_opens_then_submits(db, listing):
    """messaging 1.1, messaging 1.2: the form is opened, submitted with the settings, and the listing stored"""
    session = FakeSession((200, OPENED), (200, {}))
    send(db, session, listing(1))
    opened, submitted = session.sent
    assert opened['context']['rental_id'] == '1'
    assert (submitted['pageflowId'], submitted['replyToken']) == ('flow', 'token')
    assert submitted['fieldValues'] == FIELDS
    assert contacted(db) == {'1'}


def test_failure_is_not_stored(db, listing):
    """messaging 1.3: listings that couldn't be contacted aren't stored, and the rest are still tried"""
    session = FakeSession((200, {'errors': []}), (200, OPENED), (500, {}), (200, OPENED), (200, {}))
    send(db, session, listing(1), listing(2), listing(3))
    assert contacted(db) == {'3'}
