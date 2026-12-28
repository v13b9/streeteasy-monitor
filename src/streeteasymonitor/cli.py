"""The `streeteasy-monitor` command."""

import argparse
import sys

from .reader import ReadError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='streeteasy-monitor', description='Watch StreetEasy for new rentals.')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('search', help='print new listings for the search in config.py')
    commands.add_parser('web', help='open the web page on this computer')
    command = parser.parse_args(argv).command
    try:
        if command == 'web':
            from .web import run

            run()
        else:
            search()
    except ModuleNotFoundError as error:
        print(f'{error.name} is missing. Install the app too, as the README shows.', file=sys.stderr)
        return 1
    except ReadError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


def search() -> None:
    from .config import Config
    from .database import Database
    from .monitor import find_new

    listings = find_new(Config.search, Database())
    for listing in listings:
        price = 'price not given' if listing.price is None else f'${listing.price:,}'
        print(f'{listing.address}, {listing.neighborhood}: {price}  {listing.url}')
    print(f'{len(listings)} new listings')
