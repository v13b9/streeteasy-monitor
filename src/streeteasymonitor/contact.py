"""Sends one question about one listing, through StreetEasy's own contact form."""

from dataclasses import dataclass
from typing import Any

import requests

API = 'https://api-v6.streeteasy.com/'
HEADERS = {'Origin': 'https://streeteasy.com', 'Referer': 'https://streeteasy.com/', 'User-Agent': 'streeteasy-monitor'}
FORM = 'ContactBox-Rentals-Consumer-AskQuestion-v0.0.2'
OPEN = """
mutation StartPageFlow($request: KoiosStartPageflowRequest!) {
  data: startPageflow(request: $request) {
    ... on KoiosErrorResponse { code message errorFields }
    ... on KoiosStartPageflowSuccess { code pageflowId replyToken }
  }
}
"""
SUBMIT = """
mutation FinishPageflow($request: KoiosFinishPageflowRequest) {
  data: finishPageflow(request: $request) {
    ... on KoiosErrorResponse { code message errorFields }
    ... on KoiosFinishPageflowSuccess { code returnConfig }
  }
}
"""


class NotSent(RuntimeError):
    """The message was not sent."""


class Unclear(RuntimeError):
    """The message may have been sent: StreetEasy's answer to it didn't arrive or made no sense."""


@dataclass(frozen=True)
class Sender:
    name: str
    email: str
    message: str
    phone: str | None = None


def send(listing_id: str, sender: Sender, session: requests.Session | None = None) -> str | None:
    """Send the message. Returns the name of who it went to, if StreetEasy says."""
    session = session or requests.Session()
    context = {'_client': {'koiosClient': 'koios.js v0.0.5'}, 'rental_id': listing_id}
    try:
        form = _post(session, OPEN, {'name': FORM, 'context': context, 'isStrict': False})
        ticket = {'pageflowId': form['pageflowId'], 'replyToken': form['replyToken']}
    except (requests.RequestException, KeyError, TypeError, ValueError) as error:
        raise NotSent(f"StreetEasy's contact form didn't open ({error!r})") from error
    fields = {
        'name': sender.name,
        'email': sender.email,
        'message': sender.message,
        'phone': sender.phone or None,
        'search_partners': None,
    }
    try:
        answer = _post(session, SUBMIT, {**ticket, 'fieldValues': fields})
        if answer['code'] == 200 and 'returnConfig' in answer:
            return _recipient(answer['returnConfig'])
        reason = f'{answer.get("message") or answer["code"]} {answer.get("errorFields") or ""}'.strip()
    except requests.ConnectTimeout as error:
        raise NotSent("StreetEasy couldn't be reached") from error
    except (requests.RequestException, AttributeError, KeyError, TypeError, ValueError) as error:
        raise Unclear(repr(error)) from error
    raise NotSent(f'StreetEasy said: {reason}')


def _post(session: requests.Session, query: str, request: dict[str, Any]) -> dict[str, Any]:
    response = session.post(API, json={'query': query, 'variables': {'request': request}}, headers=HEADERS, timeout=25)
    response.raise_for_status()
    return response.json()['data']['data']


def _recipient(config: Any) -> str | None:  # noqa: ANN401  (whatever StreetEasy sends)
    confirmation = config.get('confirmation') if isinstance(config, dict) else None
    name = confirmation.get('listedByName') if isinstance(confirmation, dict) else None
    return name if isinstance(name, str) else None
