from pathlib import Path

import pytest

from travel_campaign.catalog import load_trip
from travel_campaign.copy import CopyIssues, Draft, Slide, as_markdown, resolve_copy

DATA = Path(__file__).resolve().parents[1] / 'data'


@pytest.fixture
def draft():
    return Draft(
        angle='First time in Japan',
        slides=[Slide(headline='Spring in Japan', body='{{dates}}')] * 4
        + [Slide(headline='Come along', body='{{cta}}')],
        caption='See Japan in spring. {{cta}}', whatsapp_message='Join us. {{cta}}',
        flyer_headline='Spring in Japan', flyer_line='Time to explore.',
    )


def test_copy_resolves_five_slides_and_approved_facts(draft):
    trip = load_trip(DATA, 'japan-spring')
    copy = resolve_copy(draft, trip, trip.price)
    assert len(copy.slides) == 5
    assert trip.cta in copy.slides[-1].body and trip.cta in copy.caption and trip.cta in copy.whatsapp_message
    assert copy.source_ids['slides.1.body'] == ('trip.dates',)
    assert trip.cta in as_markdown(copy).decode()


@pytest.mark.parametrize(('change', 'location'), [
    ({'slides': []}, 'slides'),
    ({'caption': '{{highlight:unknown}} {{cta}}'}, 'caption'),
    ({'whatsapp_message': 'Join us.'}, 'whatsapp_message'),
    ({'flyer_line': 'From {{price}}'}, 'flyer_line'),
    ({'flyer_line': 'From USD 1,399'}, 'flyer_line'),
])
def test_invalid_copy_has_located_findings(draft, change, location):
    trip = load_trip(DATA, 'japan-spring-missing-price')
    with pytest.raises(CopyIssues) as error:
        resolve_copy(draft.model_copy(update=change), trip, None)
    assert location in {finding.asset_path for finding in error.value.findings}
