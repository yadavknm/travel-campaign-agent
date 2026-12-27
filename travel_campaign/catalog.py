from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pycountry
from pydantic import BaseModel, ConfigDict, Field, model_validator


class Price(BaseModel):
    model_config = ConfigDict(frozen=True)
    amount: Decimal = Field(gt=0, allow_inf_nan=False)
    currency: str

    @model_validator(mode='after')
    def check_currency(self):
        if pycountry.currencies.get(alpha_3=self.currency) is None:
            raise ValueError('Enter a valid three-letter currency code, such as USD.')
        return self


class SourceFact(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)
    id: str = Field(pattern=r'^[a-z][a-z0-9-]*$')
    text: str = Field(min_length=1)


class TripBrief(BaseModel):
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)
    trip_id: str = Field(pattern=r'^[a-z][a-z0-9-]*$')
    title: str = Field(min_length=1)
    start_date: date
    end_date: date
    price: Price | None
    highlights: tuple[SourceFact, ...] = Field(min_length=1)
    inclusions: tuple[SourceFact, ...]
    audience: str = Field(min_length=1)
    cta: str = Field(min_length=1)

    @model_validator(mode='after')
    def check_facts(self):
        if self.end_date < self.start_date:
            raise ValueError('The end date must fall on or after the start date.')
        fact_ids = [fact.id for fact in (*self.highlights, *self.inclusions)]
        if len(fact_ids) != len(set(fact_ids)):
            raise ValueError('Trip fact IDs must be unique.')
        return self


def parse_price(amount: str, currency: str) -> Price:
    try:
        value = Decimal(amount.strip())
    except InvalidOperation as error:
        raise ValueError('Enter a positive amount, such as 1299.50.') from error
    if not value.is_finite() or value <= 0 or abs(value.adjusted()) > 12:
        raise ValueError('Enter a positive amount in ordinary currency notation.')
    return Price(amount=value, currency=currency.strip().upper())


def list_trips(root: Path) -> tuple[TripBrief, ...]:
    trips = tuple(TripBrief.model_validate_json(path.read_bytes())
                  for path in sorted((root / 'trips').glob('*.json')))
    if len({trip.trip_id for trip in trips}) != len(trips):
        raise ValueError('Trip IDs must be unique.')
    return trips


def load_trip(root: Path, trip_id: str) -> TripBrief:
    for trip in list_trips(root):
        if trip.trip_id == trip_id:
            return trip
    raise ValueError(f'Unknown trip ID: {trip_id}')
