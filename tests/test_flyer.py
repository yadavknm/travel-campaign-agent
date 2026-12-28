from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageOps

from travel_campaign.catalog import load_trip
from travel_campaign.copy import ResolvedCopy
from travel_campaign.flyer import FlyerLayoutError, render_flyer

DATA = Path(__file__).resolve().parents[1] / 'data'


def flyer_copy(headline='Spring in Japan'):
    return ResolvedCopy(angle='Spring', slides=[], caption='', whatsapp_message='',
                        flyer_headline=headline, flyer_line='A fresh look at Japan.', source_ids={})


def test_flyer_png_has_expected_dimensions():
    trip = load_trip(DATA, 'japan-spring')
    png = render_flyer(flyer_copy(), trip, trip.price, DATA / 'assets')
    with Image.open(BytesIO(png)) as image:
        assert image.format == 'PNG'
        assert image.size == (1080, 1350)


@pytest.mark.parametrize(('trip_id', 'photo_name'), [
    ('japan-spring-missing-price', 'japan-spring.jpg'),
    ('lisbon-coast', 'lisbon-coast.jpg'),
    ('swiss-alps-rail', 'swiss-alps-rail.jpg'),
])
def test_flyer_uses_the_selected_destination_photo(trip_id, photo_name):
    trip = load_trip(DATA, trip_id)
    copy = flyer_copy(trip.title).model_copy(update={'flyer_line': 'Explore with a group.'})
    assets = DATA / 'assets'
    png = render_flyer(copy, trip, trip.price, assets)
    with Image.open(assets / photo_name) as photo, Image.open(BytesIO(png)) as flyer:
        expected = ImageOps.fit(ImageOps.exif_transpose(photo).convert('RGB'), (1080, 650), centering=(0.5, 0.36))
        photo_bounds = (0, 0, 1080, 642)
        assert ImageChops.difference(flyer.crop(photo_bounds), expected.crop(photo_bounds)).getbbox() is None


def test_optional_price_and_unbroken_headline(monkeypatch):
    trip = load_trip(DATA, 'japan-spring-missing-price')
    monkeypatch.setattr('travel_campaign.flyer.format_price', lambda _: pytest.fail('Unexpected price'))
    assert render_flyer(flyer_copy(), trip, None, DATA / 'assets')
    with pytest.raises(FlyerLayoutError, match='flyer_headline'):
        render_flyer(flyer_copy('W' * 500), trip, None, DATA / 'assets')


def test_flyer_reports_unsupported_glyphs_as_layout_errors():
    trip = load_trip(DATA, 'japan-spring')
    with pytest.raises(FlyerLayoutError, match='flyer_headline'):
        render_flyer(flyer_copy('Spring in Japan 🗾'), trip, trip.price, DATA / 'assets')
