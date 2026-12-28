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


_CLEAR_NO = set(range(400, 500)) - {408, 409}  # not a timeout, nor perhaps "already sent"


def _post(session: requests.Session, query: str, request: dict[str, Any]) -> dict[str, Any]:
    """StreetEasy's answer. NotSent if it is a clear no, Unclear if it is no clear answer."""
    response = session.post(
        API,
        json={'query': query, 'variables': {'request': request}},
        headers=HEADERS,
        timeout=25,
        allow_redirects=False,
    )
    status = response.status_code
    try:
        body = response.json()
    except ValueError:
        body = None
    body = body if isinstance(body, dict) else {}
    data = body.get('data')
    answer = data.get('data') if isinstance(data, dict) else None
    answer = answer if isinstance(answer, dict) else {}
    code = answer.get('code')
    if code == 200 and ('returnConfig' in answer or 'pageflowId' in answer):
        return answer
    # From here on it wasn't accepted. Only a clear no may count as not sent, or the message could go out twice.
    if status >= 500 or status in (408, 409) or 300 <= status < 400:
        raise Unclear(f'HTTP {status}')
    reason = ' '.join(str(part) for part in (answer.get('message'), answer.get('errorFields')) if part)
    if answer.get('errorFields') or code in _CLEAR_NO:
        raise NotSent(f'StreetEasy said: {reason or code}')
    errors = body.get('errors')
    errors = [error for error in errors if isinstance(error, dict)] if isinstance(errors, list) else []
    # With "data", or an error that has a "path", StreetEasy had already started on the request.
    if 'data' in body or any(error.get('path') for error in errors):
        raise Unclear(reason or 'an answer that makes no sense')
    if errors:
        raise NotSent(f'StreetEasy said: {errors[0].get("message")}')
    if status >= 400:
        raise NotSent(f'StreetEasy refused: HTTP {status}')
    raise Unclear('an answer that makes no sense')


def _never_connected(error: requests.RequestException) -> bool:
    if isinstance(error, requests.ConnectTimeout):
        return True
    cause = error.args[0] if error.args else None
    return isinstance(getattr(cause, 'reason', cause), NewConnectionError)


def _recipient(config: Any) -> str | None:  # noqa: ANN401  (whatever StreetEasy sends)
    confirmation = config.get('confirmation') if isinstance(config, dict) else None
    name = confirmation.get('listedByName') if isinstance(confirmation, dict) else None
    return name if isinstance(name, str) else None
