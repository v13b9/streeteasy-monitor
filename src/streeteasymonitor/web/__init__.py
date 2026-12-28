import os
import secrets
from datetime import UTC, datetime, timedelta

import timeago
from flask import Flask, render_template
from flask_bootstrap import Bootstrap5

from ..database import Database
from ..monitor import find_new
from ..reader import Query, ReadError
from .forms import SearchForm

PORT = 8002


def run() -> None:
    create_app().run(host='127.0.0.1', port=PORT, debug=False)


def create_app() -> Flask:
    app = Flask(__name__)
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY') or secrets.token_hex(32)
    Bootstrap5(app)
    db = Database()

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
        return render_template('index.html', form=SearchForm(), contacted=db.get_listings_sorted())

    @app.post('/')
    def search() -> str:
        form = SearchForm()
        if not form.validate_on_submit():
            problems = [f'{form[name].label.text}: {" ".join(errors)}' for name, errors in form.errors.items() if name]
            return render_template('results.html', problem=' '.join(problems))
        query = Query(**{name: value for name, value in form.data.items() if name not in ('csrf_token', 'submit')})
        try:
            return render_template('results.html', listings=find_new(query, db))
        except ReadError as error:
            return render_template('results.html', problem=str(error))

    return app
