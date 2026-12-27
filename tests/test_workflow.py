from collections import Counter
from pathlib import Path

import pytest

from travel_campaign.copy import Draft, Finding, Slide
from travel_campaign.flyer import FlyerLayoutError
from travel_campaign.service import Action, CampaignActionError, open_campaigns
from travel_campaign.workflow import WorkflowServices

DATA = Path(__file__).resolve().parents[1] / 'data'


class Calls:
    def __init__(self):
        self.calls = Counter()
        self.failures = {}
        self.reject = 0

    def _call(self, name):
        self.calls[name] += 1
        failures = self.failures.get(name, [])
        if failures:
            raise failures.pop(0)

    def retrieve(self, brief):
        self._call('retrieve')
        return ()

    def draft(self, brief, price, passages, previous, findings, feedback):
        self._call('draft')
        offer = 'Join us. {{price}}. {{cta}}' if price else 'Join us. {{cta}}'
        return Draft(angle='A first visit', slides=[Slide(headline='Japan', body='{{dates}}')] * 4 +
                     [Slide(headline='Come along', body='{{cta}}')], caption=offer, whatsapp_message=offer,
                     flyer_headline='Japan in spring', flyer_line='Take a closer look.')

    def review(self, brief, price, passages, copy):
        self._call('review')
        if self.reject:
            self.reject -= 1
            return (Finding(asset_path='caption', message='Unsupported claim.', source_ids=[]),)
        return ()

    def render(self, copy, brief, price):
        self._call('render')
        return str(price.amount if price else 'omitted').encode()

    def services(self):
        return WorkflowServices(self.retrieve, self.draft, self.review, self.render)


def action(view, kind, **payload):
    return Action(kind=kind, expected_version=view.version,
                  expected_pending_id=view.pending.id if view.pending else None, **payload)


@pytest.mark.parametrize('provide', [True, False])
def test_reopen_resumes_price_decision(tmp_path, provide):
    db = tmp_path / 'campaigns.sqlite'
    calls = Calls()
    with open_campaigns(db, DATA, calls.services()) as service:
        original = service.start('japan-spring-missing-price')
        assert original.pending.kind == 'price'
        assert not calls.calls
    with open_campaigns(db, DATA, calls.services()) as service:
        reopened = service.get(original.campaign_id)
        assert reopened.pending == original.pending
        with pytest.raises(CampaignActionError):
            service.submit(reopened.campaign_id, action(reopened, 'supply_price', amount='NaN', currency='USD'))
        assert service.get(reopened.campaign_id).pending == reopened.pending
        decision = action(reopened, 'supply_price', amount='1750.25', currency='USD') if provide else action(reopened, 'omit_price')
        preview = service.submit(reopened.campaign_id, decision)
        assert preview.pending.kind == 'approval'
        assert preview.price_origin == ('coordinator' if provide else 'omitted')
        assert ('USD 1,750.25' in preview.copy.caption) == provide
        assert preview.png == (b'1750.25' if provide else b'omitted')
        assert preview.copy.source_ids.get('caption') == (('price.coordinator', 'trip.cta') if provide else ('trip.cta',))


def test_review_revises_once_then_pauses(tmp_path):
    calls = Calls()
    calls.reject = 3
    with open_campaigns(tmp_path / 'db', DATA, calls.services()) as service:
        paused = service.start('japan-spring')
        assert paused.pending.kind == 'feedback'
        assert paused.findings[0].asset_path == 'caption'
        assert calls.calls == {'retrieve': 1, 'draft': 2, 'review': 2}
        assert service.exports(paused.campaign_id, paused.version) is None
        preview = service.submit(paused.campaign_id, action(paused, 'feedback', text='Revise the caption.'))
        assert preview.pending.kind == 'approval'
        assert calls.calls == {'retrieve': 1, 'draft': 4, 'review': 4, 'render': 1}


@pytest.mark.parametrize('step', ['retrieve', 'draft', 'review', 'render'])
def test_recovery_retries_only_failed_step(tmp_path, step):
    calls = Calls()
    calls.failures[step] = [TimeoutError(), TimeoutError()]
    with open_campaigns(tmp_path / 'db', DATA, calls.services()) as service:
        failed = service.start('japan-spring')
        assert failed.pending.kind == 'failure'
        assert service.exports(failed.campaign_id, failed.version) is None
        assert calls.calls[step] == 2
        preview = service.submit(failed.campaign_id, action(failed, 'retry'))
        assert preview.pending.kind == 'approval'
        assert calls.calls == {name: (3 if name == step else 1) for name in ('retrieve', 'draft', 'review', 'render')}


def test_persistent_and_layout_failures_take_distinct_routes(tmp_path):
    calls = Calls()
    calls.failures['render'] = [OSError(), FlyerLayoutError('flyer_headline')]
    with open_campaigns(tmp_path / 'db', DATA, calls.services()) as service:
        failed = service.start('japan-spring')
        assert failed.pending.kind == 'failure' and calls.calls['render'] == 1
        layout = service.submit(failed.campaign_id, action(failed, 'retry'))
        assert layout.pending.kind == 'layout' and 'flyer_headline' in layout.pending.message
        preview = service.submit(layout.campaign_id, action(layout, 'request_changes', text='Shorter headline.'))
        assert preview.pending.kind == 'approval' and preview.version == layout.version + 1


def test_approval_matches_saved_version(tmp_path):
    calls = Calls()
    db = tmp_path / 'db'
    with open_campaigns(db, DATA, calls.services()) as service:
        preview = service.start('japan-spring')
        assert service.exports(preview.campaign_id, preview.version) is None
        approve = action(preview, 'approve')
        approved = service.submit(preview.campaign_id, approve)
        markdown, png = service.exports(approved.campaign_id, approved.version)
        assert b'## Instagram carousel' in markdown and png == preview.png
        with pytest.raises(CampaignActionError):
            service.submit(preview.campaign_id, approve)
    with open_campaigns(db, DATA, calls.services()) as service:
        assert service.exports(approved.campaign_id, approved.version) == (markdown, png)
        revised = service.submit(approved.campaign_id, action(approved, 'request_changes', text='Change the angle.'))
        assert revised.version == approved.version + 1
        assert service.exports(revised.campaign_id, revised.version) is None
        assert service.exports(revised.campaign_id, approved.version) is None
        with pytest.raises(CampaignActionError):
            service.submit(revised.campaign_id, approve)
