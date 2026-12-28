from types import SimpleNamespace

from src.streeteasymonitor.config import Config
from src.streeteasymonitor.messager import Messager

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


def send(db, session, *listings):
    Messager(SimpleNamespace(config=Config(), session=session, db=db), listings).send_messages()


def test_opens_then_submits(db, listing):
    """messaging 1.1, messaging 1.2: the form is opened, submitted with the settings, and the listing stored"""
    session = FakeSession((200, OPENED), (200, {}))
    send(db, session, listing)
    opened, submitted = session.sent
    assert opened['context']['rental_id'] == '1'
    assert (submitted['pageflowId'], submitted['replyToken']) == ('flow', 'token')
    assert submitted['fieldValues'] == {
        'message': 'Hello',
        'phone': '',
        'email': 'me@example.com',
        'name': 'Sam',
        'search_partners': None,
    }
    assert db.get_existing_ids() == {'1'}


def test_failure_is_not_stored(db, listing):
    """messaging 1.3: listings that couldn't be contacted aren't stored, and the rest are still tried"""
    not_opened, not_submitted, fine = (listing | {'listing_id': n} for n in '123')
    session = FakeSession((200, {'errors': []}), (200, OPENED), (500, {}), (200, OPENED), (200, {}))
    send(db, session, not_opened, not_submitted, fine)
    assert db.get_existing_ids() == {'3'}
