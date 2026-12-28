import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import timeago
from dotenv import dotenv_values
from flask import Flask, Response, render_template
from flask_bootstrap import Bootstrap5
from flask_wtf.csrf import CSRFError, CSRFProtect

from .. import contact as messages
from ..database import Database
from ..reader import Query, Reader, ReadError
from .forms import SearchForm

PORT = 8002


def run(folder: Path) -> None:
    create_app(folder).run(host='127.0.0.1', port=PORT, debug=False)


def read_sender(folder: Path) -> messages.Sender | None:
    """Who messages come from. None if something needed is missing.

    Only the .env file counts: NAME and EMAIL may be set for something else in the environment.
    """
    values = dotenv_values(folder / '.env', interpolate=False)
    name, email, message, phone = ((values.get(key) or '').strip() for key in ('NAME', 'EMAIL', 'MESSAGE', 'PHONE'))
    return messages.Sender(name, email, message, phone or None) if name and email and message else None


def create_app(folder: Path) -> Flask:
    app = Flask(__name__)
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    # Pressing Contact sends a message, so other websites must not be able to: every POST needs this page's token,
    # and the page answers only to its own names.
    app.config['TRUSTED_HOSTS'] = ['127.0.0.1', 'localhost']
    app.config['WTF_CSRF_TIME_LIMIT'] = None  # the page may stay open for days
    CSRFProtect(app)
    Bootstrap5(app)
    db = Database(folder / 'data' / 'db.sqlite3')
    sender = read_sender(folder)
    app.context_processor(lambda: {'can_contact': sender is not None, 'sender': sender})

    for template_filter in (usd, beds, format_datetime):
        app.add_template_filter(template_filter)

    @app.errorhandler(CSRFError)
    def out_of_date(error: CSRFError) -> tuple[str, int]:
        return 'Reload the page and try again: the program was restarted since it was opened.', 400

    @app.after_request
    def not_in_a_frame(response: Response) -> Response:
        response.headers['X-Frame-Options'] = 'DENY'
        return response

    @app.get('/')
    def index() -> str:
        return render_template('index.html', form=SearchForm(), recent=db.recent(), contacted=db.contacted())

    @app.post('/')
    def search() -> str:
        form = SearchForm()
        if not form.validate_on_submit():
            problems = [f'{form[name].label.text}: {" ".join(errors)}' for name, errors in form.errors.items() if name]
            return render_template('results.html', problem=' '.join(problems))
        values = {name: value for name, value in form.data.items() if name not in ('csrf_token', 'submit')}
        areas, amenities = tuple(values.pop('areas')), tuple(values.pop('amenities'))
        query = Query(areas=areas, amenities=amenities, **values)
        try:
            found = [listing for listing in Reader().search(query).listings if not listing.sponsored]
        except ReadError as error:
            return render_template('results.html', problem=str(error))
        db.store(found)
        return render_template('results.html', found=db.not_contacted([str(listing.id) for listing in found]))

    @app.post('/contact/<listing_id>')
    def contact(listing_id: str) -> str:
        state, notice = _contact(db, listing_id, sender)
        return _pressed(db, listing_id, state, notice)

    @app.post('/undo/<listing_id>')
    def undo(listing_id: str) -> str:
        undone = db.undo(listing_id)
        return _pressed(db, listing_id, '', 'Can be contacted again.' if undone else 'This can’t be undone.')

    return app


def _contact(db: Database, listing_id: str, sender: messages.Sender | None) -> tuple[str, str]:
    """Send the message, once. Returns what to show in the button's place ('' for the button) and what to say."""
    if sender is None:
        return '', 'Not sent. NAME, EMAIL and MESSAGE are not all set.'
    claim = db.claim(listing_id)
    if not claim:
        return 'Contacted', 'Already contacted.'
    try:
        recipient = messages.send(listing_id, sender)
    except messages.NotSent as error:
        db.release(listing_id, claim)
        return '', f'Not sent. {error}'
    except messages.Unclear:
        db.unclear(listing_id, claim)
        return 'Maybe sent', 'This may have been sent: check your email for a confirmation from StreetEasy.'
    db.sent(listing_id)
    return 'Sent', f'Sent to {recipient}.' if recipient else 'Sent.'


def _pressed(db: Database, listing_id: str, state: str, notice: str) -> str:
    """What a pressed button is replaced with, plus the notice and lists as they are now."""
    return render_template(
        'pressed.html',
        listing=db.listing(listing_id),
        state=state,
        notice=notice,
        recent=db.recent(),
        contacted=db.contacted(),
    )


def usd(value: float | None) -> str:
    return '' if value is None else f'${int(value):,}'


def beds(value: int | None) -> str:
    return '' if value is None else 'Studio' if value == 0 else f'{value} bed'


def format_datetime(created_at: str) -> str:
    """How long ago for the last 8 hours, then the local date and time."""
    then = datetime.fromisoformat(created_at).replace(tzinfo=UTC).astimezone()
    now = datetime.now().astimezone()
    return timeago.format(then, now) if now - then < timedelta(hours=8) else then.strftime('%B %-d, %Y %-I:%M %p')
