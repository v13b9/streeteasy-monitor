from pathlib import Path

import pytest

from streeteasymonitor import cli
from streeteasymonitor.reader import Query
from streeteasymonitor.settings import Email, SettingsError, load

EXAMPLE = Path(__file__).parent.parent / 'settings.example.toml'


@pytest.fixture
def read(tmp_path):
    def write_and_load(text):
        path = tmp_path / 'settings.toml'
        path.write_text(text)
        return load(path)

    return write_and_load


def test_searches(read):
    """settings 1.1: each search has its own name, filters and texts to skip"""
    settings = read("""
        [email]
        to = "a@example.com"
        user = "b@example.com"
        [[search]]
        name = "One"
        areas = ["Park Slope", "Gowanus"]
        max_price = 4000
        amenities = ["pets"]
        skip = ["Atlantic"]
        [[search]]
        name = "Two"
        min_beds = 0
    """)
    one, two = settings.searches
    assert (one.name, one.skip) == ('One', ('Atlantic',))
    assert one.query == Query(areas=('Park Slope', 'Gowanus'), max_price=4000, amenities=('pets',))
    assert (two.name, two.query) == ('Two', Query(min_beds=0))
    assert settings.email == Email(to='a@example.com', user='b@example.com', host='smtp.gmail.com', port=465)


@pytest.mark.parametrize(
    ('text', 'message'),
    [
        ('', r'add at least one \[\[search\]\]'),
        ('search = 3', 'add at least one'),
        ('not toml', 'settings.toml: '),
        ('serach = 1', 'unknown setting "serach"'),
        ('[[search]]\nmin_price = 1', 'search 1 needs a name'),
        ('[[search]]\nname = "A"\nmax_prise = 1', 'search "A": unknown setting "max_prise"'),
        ('[[search]]\nname = "A"\nmax_price = "4000"', 'search "A": max_price must be a whole number'),
        ('[[search]]\nname = "A"\nmin_beds = true', 'search "A": min_beds must be a whole number'),
        ('[[search]]\nname = "A"\nmin_beds = 2\nmax_beds = 1', 'search "A": min_beds is above max_beds'),
        ('[[search]]\nname = "A"\nareas = "Gowanus"', 'search "A": areas must be a list'),
        ('[[search]]\nname = "A"\nareas = ["Park Slop"]', 'search "A": "Park Slop" is not one of the areas'),
        ('[[search]]\nname = "A"\namenities = ["moat"]', 'search "A": "moat" is not one of the amenities'),
        ('[[search]]\nname = "A"\nskip = [""]', 'search "A": skip must be a list'),
        ('[[search]]\nname = "A"\nskip = [" "]', 'search "A": skip must be a list'),
        ('[email]\nto = " "\nuser = "b"\n[[search]]\nname = "A"', 'to must be text'),
        ('[email]\nto = "a"\nuser = "b"\nport = 99999\n[[search]]\nname = "A"', 'port must be a number'),
        ('[[search]]\nname = "A"\n[[search]]\nname = "A"', 'two searches are named "A"'),
        ('email = 1\n[[search]]\nname = "A"', 'email must be a section'),
        ('[email]\nto = "a@b.c"\n[[search]]\nname = "A"', r'\[email\] needs user'),
        ('[email]\nto = "a"\nuser = "b"\nport = "465"\n[[search]]\nname = "A"', 'port must be a number'),
        ('[email]\nto = "a"\nuser = "b"\npassword = "x"\n[[search]]\nname = "A"', 'unknown setting "password"'),
    ],
)
def test_mistakes(read, text, message):
    """settings 1.2: the message says what is wrong, and where"""
    with pytest.raises(SettingsError, match=message):
        read(text)


def test_mistake_stops_the_command(tmp_path, capsys):
    """settings 1.2: nothing is fetched"""
    assert cli.main(['--folder', str(tmp_path), 'check']) == 2
    assert 'settings.toml not found: copy settings.example.toml' in capsys.readouterr().err
    assert not (tmp_path / 'data').exists()


def test_example(read):
    """settings 1.3: valid as it is, and with its email section switched on"""
    assert load(EXAMPLE).email is None
    before, section = EXAMPLE.read_text().split('# [email]\n')
    section, after = section.split('\n\n', 1)
    switched_on = section.replace('# ', '')
    assert read(f'{before}[email]\n{switched_on}\n\n{after}').email == Email('you@example.com', 'you@gmail.com')


def test_unreadable(tmp_path):
    """settings 1.2: a folder in the file's place"""
    with pytest.raises(SettingsError, match='directory'):
        load(tmp_path)


@pytest.mark.parametrize('password', ['', 'abcd\xa0efgh'], ids=['none', 'copied with an odd space'])
def test_no_password(tmp_path, capsys, password):
    """settings 1.4: says where the password goes"""
    (tmp_path / '.env').write_text(f'SMTP_PASSWORD={password}\n')
    (tmp_path / 'settings.toml').write_text('[email]\nto = "a@b.c"\nuser = "a@b.c"\n[[search]]\nname = "A"')
    assert cli.main(['--folder', str(tmp_path), 'check']) == 2
    assert 'set SMTP_PASSWORD in' in capsys.readouterr().err
