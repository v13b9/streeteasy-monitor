"""Sends one question about one listing, through StreetEasy's own contact form."""

from dataclasses import dataclass
from typing import Any

import requests
from urllib3.exceptions import NewConnectionError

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
    except (requests.RequestException, Unclear) as error:
        raise NotSent(f"StreetEasy's contact form didn't open: {error}") from error
    if not (form.get('pageflowId') and form.get('replyToken')):
        raise NotSent("StreetEasy's contact form didn't open: something is missing from its answer")
    fields = {
        'name': sender.name,
        'email': sender.email,
        'message': sender.message,
        'phone': sender.phone or None,
        'search_partners': None,
    }
    request = {'pageflowId': form['pageflowId'], 'replyToken': form['replyToken'], 'fieldValues': fields}
    try:
        answer = _post(session, SUBMIT, request)
    except requests.RequestException as error:
        if _never_connected(error):
            raise NotSent("StreetEasy couldn't be reached") from error
        raise Unclear(str(error)) from error
    if 'returnConfig' not in answer:
        raise Unclear('no confirmation in the answer')
    return _recipient(answer['returnConfig'])


def _post(session: requests.Session, query: str, request: dict[str, Any]) -> dict[str, Any]:
    """StreetEasy's answer. NotSent if it is a clear no, Unclear if it is no clear answer."""
    response = session.post(API, json={'query': query, 'variables': {'request': request}}, headers=HEADERS, timeout=25)
    status = response.status_code
    if status >= 500:
        raise Unclear(f'HTTP {status}')
    try:
        body = response.json()
    except ValueError:
        body = None
    data = body.get('data') if isinstance(body, dict) else None
    answer = data.get('data') if isinstance(data, dict) else None
    if isinstance(answer, dict) and (answer.get('message') or answer.get('errorFields')):
        reason = [answer.get('message'), answer.get('errorFields')]
        raise NotSent('StreetEasy said: ' + ' '.join(str(part) for part in reason if part))
    if isinstance(body, dict) and not data and body.get('errors'):
        error = body['errors'][0] if isinstance(body['errors'], list) else body['errors']
        raise NotSent(f'StreetEasy said: {error.get("message") if isinstance(error, dict) else error}')
    if status != 200:
        raise NotSent(f'StreetEasy refused: HTTP {status}')
    if not isinstance(answer, dict) or answer.get('code') != 200:
        raise Unclear('an answer that makes no sense')
    return answer


def _never_connected(error: requests.RequestException) -> bool:
    if isinstance(error, requests.ConnectTimeout):
        return True
    cause = error.args[0] if error.args else None
    return isinstance(getattr(cause, 'reason', cause), NewConnectionError)


def _recipient(config: Any) -> str | None:  # noqa: ANN401  (whatever StreetEasy sends)
    confirmation = config.get('confirmation') if isinstance(config, dict) else None
    name = confirmation.get('listedByName') if isinstance(confirmation, dict) else None
    return name if isinstance(name, str) else None
