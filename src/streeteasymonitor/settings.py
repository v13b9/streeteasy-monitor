"""The settings file: which searches to run, and where to send new listings."""

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from .reader import AMENITIES, Listing, Query, areas


class SettingsError(ValueError):
    """Something in the settings file is wrong, with the message saying what and where."""


@dataclass(frozen=True)
class Search:
    name: str
    query: Query
    skip: tuple[str, ...] = ()  # leave out listings whose address or neighborhood contains one of these

    def wants(self, listing: Listing) -> bool:
        """Whether to show a listing. Ads are left out: they ignore the search."""
        text = f'{listing.address}\n{listing.neighborhood or ""}'.lower()
        return not listing.sponsored and not any(part.lower() in text for part in self.skip)


@dataclass(frozen=True)
class Email:
    to: str
    user: str
    host: str = 'smtp.gmail.com'
    port: int = 465


@dataclass(frozen=True)
class Settings:
    searches: tuple[Search, ...] = field(default=())
    email: Email | None = None


_NUMBERS = ('min_price', 'max_price', 'min_beds', 'max_beds', 'min_baths')
_LISTS = ('areas', 'amenities', 'skip')


def load(path: Path) -> Settings:
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise SettingsError(f'{path} not found: copy settings.example.toml to it and edit it') from None
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise SettingsError(f'{path}: {error}') from error
    _known(data, ('search', 'email'), str(path))
    tables = data.get('search')
    if not isinstance(tables, list) or not tables or not all(isinstance(table, dict) for table in tables):
        raise SettingsError(f'{path}: add at least one [[search]]')
    searches = tuple(_search(table, number) for number, table in enumerate(tables, 1))
    names = [search.name for search in searches]
    if repeated := [name for name in names if names.count(name) > 1]:
        raise SettingsError(f'two searches are named "{repeated[0]}"')
    return Settings(searches, _email(data['email']) if 'email' in data else None)


def _search(table: dict[str, Any], number: int) -> Search:
    name = table.get('name')
    if not isinstance(name, str) or not name.strip():
        raise SettingsError(f'search {number} needs a name')
    where = f'search "{name}"'
    _known(table, ('name', *_NUMBERS, *_LISTS), where)
    for key in _NUMBERS:
        if key in table and (type(table[key]) is not int or table[key] < 0):
            raise SettingsError(f'{where}: {key} must be a whole number')
    for key in _LISTS:
        value = table.get(key, [])
        if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
            raise SettingsError(f'{where}: {key} must be a list of names, like ["..."]')
    for key, known in (('areas', areas()), ('amenities', AMENITIES)):
        if unknown := [item for item in table.get(key, []) if item not in known]:
            raise SettingsError(f'{where}: "{unknown[0]}" is not one of the {key} StreetEasy has')
    for low, high in (('min_price', 'max_price'), ('min_beds', 'max_beds')):
        if low in table and high in table and table[low] > table[high]:
            raise SettingsError(f'{where}: {low} is above {high}')
    query = Query(
        areas=tuple(table.get('areas', ())),
        amenities=tuple(table.get('amenities', ())),
        **{key: table[key] for key in _NUMBERS if key in table},
    )
    return Search(name, query, tuple(table.get('skip', ())))


def _email(table: Any) -> Email:  # noqa: ANN401  (whatever the file holds)
    if not isinstance(table, dict):
        raise SettingsError('email must be a section: [email]')
    _known(table, tuple(f.name for f in fields(Email)), '[email]')
    for key in ('to', 'user'):
        if key not in table:
            raise SettingsError(f'[email] needs {key}')
    for key, value in table.items():
        if key == 'port':
            if type(value) is not int or not 0 < value < 65536:
                raise SettingsError('[email]: port must be a number from 1 to 65535')
        elif not isinstance(value, str) or not value.strip():
            raise SettingsError(f'[email]: {key} must be text')
    return Email(**table)


def _known(table: dict[str, Any], keys: tuple[str, ...], where: str) -> None:
    if unknown := [key for key in table if key not in keys]:
        raise SettingsError(f'{where}: unknown setting "{unknown[0]}"')
