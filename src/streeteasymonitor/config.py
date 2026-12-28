from environs import Env
from fake_useragent import UserAgent


class Config:
    defaults = {
        'min_price': 2000,
        'max_price': 4500,
        'min_beds': 1,
        'max_beds': 2,
        'baths': 1,
        'areas': [
            # 'Carroll Gardens',
            # 'Clinton Hill',
            # 'Cobble Hill',
            # 'Crown Heights',
            # 'East Village',
            # 'Fort Greene',
            # 'Gowanus',
            # 'Greenpoint',
            # 'Park Slope',
            # 'Prospect Heights',
            # 'Prospect Lefferts Gardens',
            # 'Williamsburg',
            # 'Bedford-Stuyvesant',
            # 'Boerum Hill',
            # 'DUMBO',
            # 'Downtown Brooklyn',
            # 'Ridgewood',
            # 'Brooklyn Heights',
            # 'Lower East Side',
            # 'Upper East Side',
        ],
        'amenities': [
            # 'pets',
            # 'doorman',
            # 'laundry',
            # 'elevator',
            # 'private_outdoor_space',
            # 'dishwasher',
            # 'washer_dryer',
            # 'gym',
        ],
        'no_fee': False,
    }

    filters = {
        'is_featured': [True],  # Exclude featured listings
        'address': [
            # 'Herkimer',
            # 'Fulton',
        ],
        'neighborhood': [
            # 'Ocean Hill',
            # 'Flatbush',
            # 'Bushwick',
            # 'Weeksville',
            # 'Stuyvesant Heights',
            # 'New Development',
        ],
    }

    def __init__(self):
        self.env = Env()
        self.env.read_env()
        self._ua = UserAgent()  # Cache UserAgent instance for performance

    def get_headers(self):
        # Rotate user agents to avoid detection
        # Use fake-useragent library to get realistic, rotating user agents
        try:
            user_agent = self._ua.random
        except Exception:
            # Fallback to a recent Chrome user agent if fake-useragent fails
            user_agent = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

        return {
            'User-Agent': user_agent,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            # No 'br': requests can't decode Brotli without an extra package
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Referer': 'https://www.google.com/',  # Make it look like traffic from Google
            'DNT': '1',
            'Cache-Control': 'max-age=0',
        }

    def get_email_config(self):
        port_str = self.env('SMTP_PORT', default='587')
        port = int(port_str) if port_str else 587
        return {
            'server': self.env('SMTP_SERVER', default='smtp.gmail.com'),
            'port': port,
            'username': self.env('SMTP_USERNAME', default=''),
            'password': self.env('SMTP_PASSWORD', default=''),
            'recipient': self.env('EMAIL_RECIPIENT', default=''),
            'maps_api_key': self.env('MAPS_STATIC_API_KEY', default=''),
        }

    def _parse_list(self, value: str):
        """Parse a CSV or JSON-style list from an environment string."""
        if not value:
            return []
        v = value.strip()
        if v.startswith('['):
            try:
                import json

                return json.loads(v)
            except Exception:
                pass
        return [item.strip() for item in v.split(',') if item.strip()]

    def get_search_params(self):
        """Load search parameters from environment (or fall back to defaults).

        Returns a dict suitable to pass into `main(**params)`.
        """
        # numeric fields - fall back to defaults if not set or empty
        def _int_env(name, default):
            s = self.env(name, default=str(default))
            return int(s) if s and str(s).strip() != '' else int(default)

        return {
            'min_price': _int_env('MIN_PRICE', self.defaults['min_price']),
            'max_price': _int_env('MAX_PRICE', self.defaults['max_price']),
            'min_beds': _int_env('MIN_BEDS', self.defaults['min_beds']),
            'max_beds': _int_env('MAX_BEDS', self.defaults['max_beds']),
            'baths': _int_env('BATHS', self.defaults['baths']),
            'areas': self._parse_list(self.env('AREAS', default=','.join(self.defaults['areas']))),
            'amenities': self._parse_list(self.env('AMENITIES', default=','.join(self.defaults['amenities']))),
            'no_fee': self.env('NO_FEE', default=str(self.defaults.get('no_fee', False))).lower() in ('1', 'true', 'yes'),
        }
