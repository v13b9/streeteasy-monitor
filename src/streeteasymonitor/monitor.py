from .config import Config
from .database import Database
from .reader import Listing, Query, Reader


def wanted(listing: Listing) -> bool:
    """Whether a listing passes the filters StreetEasy doesn't offer. Ads are left out: they ignore the search."""
    texts = {'address': listing.address, 'neighborhood': listing.neighborhood or ''}
    return not listing.sponsored and not any(
        part in texts[name] for name, parts in Config.filters.items() for part in parts
    )


def find_new(query: Query, db: Database, reader: Reader | None = None) -> list[Listing]:
    """Listings that match and haven't been contacted, newest first."""
    contacted = db.get_existing_ids()
    results = (reader or Reader()).search(query)
    return [listing for listing in results.listings if wanted(listing) and str(listing.id) not in contacted]
