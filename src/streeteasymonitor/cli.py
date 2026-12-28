"""The `streeteasy-monitor` command."""

import argparse
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='streeteasy-monitor', description='Watch StreetEasy for new rentals.')
    parser.add_argument(
        '--folder',
        type=Path,
        default=Path(),
        help='where settings.toml, .env and data/ are (default: the current folder)',
    )
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check', help='run every search once and email new listings, or print them')
    commands.add_parser('web', help='serve the web page on this computer')
    args = parser.parse_args(argv)
    try:
        return web(args.folder) if args.command == 'web' else check(args.folder)
    except ModuleNotFoundError as error:
        print(f'{error.name} is missing. Install the app too, as the README shows.', file=sys.stderr)
        return 1


def check(folder: Path) -> int:
    from environs import Env

    from . import monitor
    from .database import Database
    from .settings import SettingsError, load

    try:
        settings = load(folder / 'settings.toml')
        send = monitor.show
        if settings.email:
            env = Env()
            env.read_env(str(folder / '.env'), recurse=False)
            password = env.str('SMTP_PASSWORD', '')
            if not password or not password.isascii():
                raise SettingsError(
                    f'to send email, set SMTP_PASSWORD in {folder / ".env"}'
                    + (
                        ': it has a character passwords for email cannot have, perhaps a copied space'
                        if password
                        else ''
                    )
                )
            send = monitor.emailer(settings.email, password)
    except SettingsError as error:
        print(error, file=sys.stderr)
        return 2
    return 0 if monitor.check(settings, Database(folder / 'data' / 'db.sqlite3'), send) else 1


def web(folder: Path) -> int:
    from .web import run

    run(folder)
    return 0
