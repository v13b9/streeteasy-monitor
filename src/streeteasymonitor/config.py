from environs import Env

from .reader import Query


class Config:
    # The search `streeteasy-monitor search` runs.
    search = Query(
        areas=('Carroll Gardens', 'Cobble Hill', 'Park Slope'),
        min_price=2000,
        max_price=4500,
        min_beds=1,
        max_beds=2,
    )

    # Leave out listings whose address or neighborhood contains one of these, e.g. 'address': ['Atlantic'].
    filters: dict[str, list[str]] = {'address': [], 'neighborhood': []}

    def __init__(self) -> None:
        self.env = Env()
        self.env.read_env()

    def get_field_values(self) -> dict[str, str | None]:
        return {
            'message': self.env('MESSAGE', default=''),
            'phone': self.env('PHONE', default=''),
            'email': self.env('EMAIL', default=''),
            'name': self.env('NAME', default=''),
            'search_partners': None,
        }
