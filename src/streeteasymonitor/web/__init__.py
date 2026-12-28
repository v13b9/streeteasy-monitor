import os
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

import timeago
from flask import Flask, render_template
from flask_bootstrap import Bootstrap5

from ..database import Database
from ..reader import Query, Reader, ReadError
from .forms import SearchForm

PORT = 8002


def run(folder: Path) -> None:
    create_app(folder).run(host='127.0.0.1', port=PORT, debug=False)


def create_app(folder: Path) -> Flask:
    app = Flask(__name__)
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    Bootstrap5(app)
    db = Database(folder / 'data' / 'db.sqlite3')

    @app.template_filter()
    def usd(value: float | None) -> str:
        return '' if value is None else f'${int(value):,}'

    @app.template_filter()
    def format_datetime(created_at: str) -> str:
        """How long ago for the last 8 hours, then the local date and time."""
        then = datetime.fromisoformat(created_at).replace(tzinfo=UTC).astimezone()
        now = datetime.now().astimezone()
        return timeago.format(then, now) if now - then < timedelta(hours=8) else then.strftime('%B %-d, %Y %-I:%M %p')

    @app.get('/')
    def index() -> str:
        return render_template('index.html', form=SearchForm(), contacted=db.contacted())

    @app.post('/')
    def search() -> str:
        form = SearchForm()
        if not form.validate_on_submit():
            problems = [f'{form[name].label.text}: {" ".join(errors)}' for name, errors in form.errors.items() if name]
            return render_template('results.html', problem=' '.join(problems))
        query = Query(**{name: value for name, value in form.data.items() if name not in ('csrf_token', 'submit')})
        try:
            found = Reader().search(query).listings
        except ReadError as error:
            return render_template('results.html', problem=str(error))
        contacted = {row['listing_id'] for row in db.contacted()}
        new = [listing for listing in found if not listing.sponsored and str(listing.id) not in contacted]
        return render_template('results.html', listings=new)

    return app
