from decimal import Decimal
from pathlib import Path

import pytest

from travel_campaign.catalog import load_trip, parse_price

DATA = Path(__file__).resolve().parents[1] / 'data'


def test_seed_briefs_use_the_same_approved_facts():
    complete = load_trip(DATA, 'japan-spring')
    missing = load_trip(DATA, 'japan-spring-missing-price')
    assert complete.price == parse_price('1299.50', 'USD')
    assert missing.price is None
    exclude = {'trip_id', 'price'}
    assert complete.model_dump(exclude=exclude) == missing.model_dump(exclude=exclude)


@pytest.mark.parametrize('trip_id', ['japan', '../japan-spring', 'Japan-Spring'])
def test_trip_selection_requires_exact_id(trip_id):
    with pytest.raises(ValueError, match='Unknown trip'):
        load_trip(DATA, trip_id)


@pytest.mark.parametrize('amount', ['', '0', '-1', 'NaN', 'Infinity'])
def test_price_validation(amount):
    with pytest.raises(ValueError):
        parse_price(amount, 'USD')


def test_price_currency_is_normalized_and_validated():
    price = parse_price('1299.50', 'usd')
    assert price.amount == Decimal('1299.50')
    assert price.currency == 'USD'
    with pytest.raises(ValueError):
        parse_price('1', 'ZZZ')
