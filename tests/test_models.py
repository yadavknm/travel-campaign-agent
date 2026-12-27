import json
from pathlib import Path

from travel_campaign.catalog import load_trip
from travel_campaign.copy import Finding, ResolvedCopy
from travel_campaign.models import Review, make_model_steps


def test_model_review_receives_rendered_claims_and_price_authority(monkeypatch):
    class ChatStub:
        def __init__(self, **kwargs):
            assert kwargs['max_retries'] == 0
            assert kwargs['api_key'] == 'test-key-from-settings'

        def with_structured_output(self, schema, **kwargs):
            if schema is Review:
                return self
            return None

        def invoke(self, messages):
            payload = json.loads(messages[-1][1])
            assert payload['effective_price'] is None
            assert payload['visible_copy']['caption'] == 'Old offer USD 499'
            finding = Finding(asset_path='caption', message='Unsupported price.', source_ids=[])
            return {'parsed': Review(findings=[finding]), 'parsing_error': None}

    monkeypatch.setattr('travel_campaign.models.ChatOpenAI', ChatStub)
    trip = load_trip(Path(__file__).resolve().parents[1] / 'data', 'japan-spring-missing-price')
    copy = ResolvedCopy(angle='Spring', slides=[], caption='Old offer USD 499', whatsapp_message='',
                        flyer_headline='', flyer_line='', source_ids={})
    findings = make_model_steps('fake', api_key='test-key-from-settings').review(trip, None, (), copy)
    assert findings[0].asset_path == 'caption'
