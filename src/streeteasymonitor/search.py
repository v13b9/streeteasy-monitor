import json
import re

from bs4 import BeautifulSoup

from .config import Config
from .utils import build_url, get_datetime, get_area_map


class ScrapeError(RuntimeError):
    """StreetEasy could not be searched, as opposed to having no new listings."""


class Search:
    """A search based on the current session, database instance, and keyword arguments for constructing a StreetEasy search URL.

    Attributes:
        area_map (dict[str, str]): A mapping of StreetEasy's neighborhood names and corresponding codes used for URL construction.
    """

    area_map: dict[str, str] = get_area_map()

    def __init__(self, monitor) -> None:
        """Initializes the search.

        Args:
            monitor (Monitor): A Monitor instance encapsulating a session, a database connection, and keyword arguments for constructing a search URL.

        Attributes:
            session (requests.Session): The session instance.
            db (Database): The database instance.
            kwargs (dict[str, str]): The search parameter components.
            codes (list[str, str]): The StreetEasy neighborhood codes corresponding to selected neighborhood names.

            price (str): The price range component of the search URL.
            area (str): The neighborhood code component of the search URL.
            beds (str): The number of beds component of the search URL.

            parameters (dict[str, str]): Dictionary mapping query components for URL construction.
            url (str): Search URL for the current query.
            listings (list[dict[str, str]]): Listings corresponding to the current search - initially empty.
        """

        self.session = monitor.session
        self.db = monitor.db
        self.kwargs = monitor.kwargs

        # Validate required parameters
        if not self.kwargs.get('areas'):
            raise ValueError('At least one area must be specified for the search')

        # Validate that all areas exist in the area map
        invalid_areas = [area for area in self.kwargs['areas'] if area not in Search.area_map]
        if invalid_areas:
            raise ValueError(f'Invalid area(s): {", ".join(invalid_areas)}')

        self.codes = [Search.area_map[area] for area in self.kwargs['areas']]

        # Validate price range
        min_price = self.kwargs.get('min_price', 0)
        max_price = self.kwargs.get('max_price', 0)
        if min_price < 0 or max_price < 0:
            raise ValueError('Price values must be non-negative')
        if max_price > 0 and min_price > max_price:
            raise ValueError('Minimum price cannot be greater than maximum price')

        # Validate bedroom range
        min_beds = self.kwargs.get('min_beds', 0)
        max_beds = self.kwargs.get('max_beds', 0)
        if min_beds < 0 or max_beds < 0:
            raise ValueError('Bedroom values must be non-negative')
        if max_beds > 0 and min_beds > max_beds:
            raise ValueError('Minimum beds cannot be greater than maximum beds')

        self.area = ','.join(self.codes)
        self.price = f"{self.kwargs['min_price']}-{self.kwargs['max_price']}"
        self.beds = f"{self.kwargs['min_beds']}-{self.kwargs['max_beds']}"
        self.baths = f">={self.kwargs['baths']}"
        self.amenities = f"{','.join(self.kwargs.get('amenities', []))}"
        self.no_fee = f"{1 if self.kwargs.get('no_fee') == True else ''}"


        self.parameters = {
            'status': 'open',
            'price': self.price,
            'area': self.area,
            'beds': self.beds,
            'baths': self.baths,
            'amenities': self.amenities,
            'no_fee': self.no_fee,
        }

        self.url = build_url(**self.parameters)
        self.listings = []

    def fetch(self) -> list[dict[str, str]]:
        """Check the search URL for new listings.

        Raises:
            ScrapeError: If every attempt was blocked, failed, or returned an unreadable page.
        """
        import time

        print(f'Running script with parameters:\n{json.dumps(self.parameters, indent=2)}\n')
        print(f'URL: {self.url}')

        # Retry logic with exponential backoff
        max_retries = 3
        retry_delay = 2  # seconds

        failure = None

        for attempt in range(max_retries):
            try:
                # Always visit homepage first to establish session like a real user
                # This helps avoid 403 errors
                if attempt == 0:
                    # First attempt - visit homepage to establish cookies
                    self.session.get('https://streeteasy.com/', timeout=30)
                    time.sleep(1.5)  # Small delay between requests
                else:
                    print(f'{get_datetime()} Retry attempt {attempt}/{max_retries - 1}...')
                    time.sleep(retry_delay * (2 ** (attempt - 1)))  # Exponential backoff
                    # Visit homepage again to refresh session
                    self.session.get('https://streeteasy.com/for-rent/nyc', timeout=30)
                    time.sleep(2)

                self.r = self.session.get(self.url, timeout=30)
                
                if self.r.status_code == 200:
                    parser = Parser(self.r.content, self.db, self.kwargs)
                    self.listings = parser.listings
                    failure = None
                    break  # Success, exit retry loop
                failure = f'StreetEasy returned status code {self.r.status_code}'
                if self.r.status_code in [403, 429]:
                    print(f'{get_datetime()} Error: Received status code {self.r.status_code}')
                    if attempt < max_retries - 1:
                        print(f'{get_datetime()} Will retry with exponential backoff...\n')
                        continue
                    else:
                        print(f'{get_datetime()} Max retries reached.\n')
                else:
                    print(f'{get_datetime()} Error: Received status code {self.r.status_code}\n')
                    break
                    
            except Exception as e:
                failure = str(e) or type(e).__name__
                print(f'{get_datetime()} Error fetching listings: {e}')
                if attempt < max_retries - 1:
                    print(f'{get_datetime()} Will retry...\n')
                    continue
                else:
                    print(f'{get_datetime()} Max retries reached.\n')
                    break

        if failure:
            raise ScrapeError(f'Search failed: {failure}')

        if not self.listings:
            print(f'{get_datetime()} No new listings.\n')

        return self.listings


class Parser:
    """Separates parsing functionality from search.

    Attributes:
        price_pattern (re.Pattern): Regular expression used for stripping commas and dollar signs from listing price.
    """

    price_pattern = re.compile(r'[$,]')

    def __init__(self, content: bytes, db, kwargs: dict = None) -> None:
        """Initialize the parse object.

        Args:
            content (bytes): HTML content of a successful GET request to the search URL.
            db (Database): Database instance used for fetching listing IDs that already exist in the database.
            kwargs (dict): Search parameters including areas for filtering.

        Attributes:
            soup (bs4.BeautifulSoup): Beautiful Soup object for parsing HTML contents.
            existing_ids (list[str]): Listing IDs that have already been stored in the database.
            kwargs (dict): Search parameters for filtering.
        """

        self.soup = BeautifulSoup(content, 'html.parser')
        self.existing_ids = db.get_existing_ids()
        self.kwargs = kwargs or {}

    def parse(self, card) -> dict[str, str]:
        """Parse the contents of one listing."""
        # Find the link to get URL and extract listing ID from it
        link = card.find('a', href=re.compile(r'/building/[^/]+/\w+'))
        if not link:
            return None
        
        url = link['href']
        # Extract building slug and unit ID from URL (e.g., /building/foo-bar/123)
        match = re.search(r'/building/([^/]+)/(\w+)', url)
        if match:
            building_slug = match.group(1)
            unit_id = match.group(2)
            listing_id = f"{building_slug}_{unit_id}"
        else:
            return None
        
        # Find price (look for span with $ symbol)
        price_elem = None
        for elem in card.find_all('span'):
            text = elem.get_text(strip=True)
            if text.startswith('$') and text[1:].replace(',', '').isdigit():
                price_elem = elem
                break
        
        if not price_elem:
            return None
        
        price = Parser.price_pattern.sub('', price_elem.get_text())
        
        # Get all text from card
        all_text = list(card.stripped_strings)
        
        # Find address (look for text with street/avenue and apartment number like "#4A")
        address = 'N/A'
        for text in all_text:
            # Skip "in [Neighborhood]" pattern
            if text.startswith('in '):
                continue
            # Look for street addresses or building names with unit numbers
            if ('#' in text or any(word in text.lower() for word in ['street', 'avenue', 'road', 'st ', 'ave '])) and len(text) > 10 and len(text) < 80:
                address = text
                break
        
        # If no address with # found, look for any address-like text
        if address == 'N/A':
            for text in all_text:
                if text.startswith('in '):
                    continue
                if any(word in text for word in ['East', 'West', 'North', 'South']) and any(char.isdigit() for char in text) and len(text) > 10 and len(text) < 80:
                    address = text
                    break
        
        # Find neighborhood (usually appears after "in" in the text)
        neighborhood = 'N/A'
        full_text = ' '.join(all_text)
        neighborhood_match = re.search(r' in ([A-Z][^|$]+?)(?:\s+\d+|\||$)', full_text)
        if neighborhood_match:
            neighborhood = neighborhood_match.group(1).strip()
        
        # Find listed by (broker/management company)
        listed_by = 'N/A'
        for i, text in enumerate(all_text):
            if text.lower() == 'listing by' and i + 1 < len(all_text):
                listed_by = all_text[i + 1]
                break
        
        # Detect if listing is featured (has "Featured" badge or special styling)
        is_featured = False
        if 'featured' in full_text.lower():
            is_featured = True
        # Also check for special badge elements that might indicate featured status
        for elem in card.find_all(['span', 'div', 'p']):
            if 'featured' in elem.get_text().lower():
                is_featured = True
                break

        return {
            'listing_id': listing_id,
            'url': f"https://streeteasy.com{url}" if not url.startswith('http') else url,
            'price': price,
            'address': address,
            'neighborhood': neighborhood,
            'listed_by': listed_by,
            'is_featured': is_featured,
        }

    def filter(self, target) -> bool:
        """Filter a listing based on attributes not captured by StreetEasy's interface natively."""
        if target['listing_id'] in self.existing_ids:
            return False

        # STRICT: Only allow listings from neighborhoods we're actually searching for
        # This prevents StreetEasy from including sponsored/similar listings from other areas
        searched_neighborhoods = self.kwargs.get('areas', [])
        if searched_neighborhoods and target.get('neighborhood') not in searched_neighborhoods:
            print(f"  Filtering out {target.get('address')} - {target.get('neighborhood')} (not in search areas)")
            return False

        for key, filter_values in Config.filters.items():
            target_value = target.get(key, '')
            
            # Handle boolean filters (like is_featured)
            if isinstance(target_value, bool):
                if target_value in filter_values:
                    return False
            # Handle string filters (like address, neighborhood, url)
            else:
                if any(substring in str(target_value) for substring in filter_values):
                    return False

        return True

    def has_no_results_message(self) -> bool:
        """Check whether StreetEasy says the search matched nothing."""
        return any(
            heading.get_text(strip=True).lower() == 'no results'
            for heading in self.soup.find_all(['h1', 'h2', 'h3'])
        )

    @property
    def listings(self) -> dict[str, str]:
        """Return all parsed and filtered listings."""
        # Updated selector for new CSS modules-based class names
        cards = self.soup.find_all('li', class_=re.compile(r'ListingCardsList_listCardWrapper'))
        parsed = [listing for card in cards if (listing := self.parse(card)) is not None]

        # Nothing readable: fine if the page says so, otherwise it's a
        # challenge page or StreetEasy changed its layout
        if not parsed and (cards or not self.has_no_results_message()):
            raise ScrapeError(
                f'could not read the results page ({len(cards)} listing cards found, none readable)'
            )

        filtered = [card for card in parsed if self.filter(card)]
        return filtered
