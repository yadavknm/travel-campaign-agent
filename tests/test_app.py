from dataclasses import replace
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from travel_campaign.catalog import load_trip
from travel_campaign.service import CampaignActionError, CampaignView, Pending


class AppService:
    def __init__(self, status='price'):
        self.trip = load_trip(Path(__file__).resolve().parents[1] / 'data', 'japan-spring-missing-price')
        self.view = CampaignView('fixture', 0, self.trip, None, 'pending', (), None, (), None, None,
                                 Pending('pending-price', status) if status else None)
        self.actions = []

    def list_trips(self):
        return (self.trip,)

    def get(self, campaign_id):
        return self.view if campaign_id == self.view.campaign_id else None

    def submit(self, campaign_id, action):
        self.actions.append(action)
        if action.kind == 'approve':
            self.view = replace(self.view, version=1, pending=Pending('current', 'approval'))
            raise CampaignActionError('The campaign has changed.')
        self.view = replace(self.view, price_origin='omitted', pending=Pending('review-feedback', 'feedback'))
        return self.view

    def exports(self, campaign_id, version):
        if self.view.approval_version is not None and version == self.view.version == self.view.approval_version:
            return b'approved Markdown', b'approved PNG'
        return None


def mount(service):
    at = AppTest.from_string('from streamlit_app import show_app\nimport streamlit as st\nshow_app(st.session_state.stub)')
    at.session_state.stub = service
    return at.run()


def test_app_reopens_missing_price_campaign():
    service = AppService()
    at = mount(service)
    at.text_input(key='campaign_to_open').set_value('fixture')
    next(button for button in at.button if button.label == 'Reopen').click().run()
    assert not at.exception
    next(button for button in at.button if button.label == 'Omit price').click().run()
    assert len(service.actions) == 1
    assert service.actions[0].expected_pending_id == 'pending-price'
    assert service.actions[0].expected_version == 0
    assert service.actions[0].kind == 'omit_price'
    assert not at.exception


def test_app_only_shows_downloads_for_eligible_version():
    service = AppService('approval')
    at = mount(service)
    at.session_state.campaign_id = 'fixture'
    at.run()
    assert not at.get('download_button')
    next(button for button in at.button if button.label == 'Approve version').click().run()
    assert len(service.actions) == 1
    assert any('changed' in widget.value for widget in at.error)
    assert not at.get('download_button')
    service.view = replace(service.view, pending=None, approval_version=service.view.version)
    at.run()
    assert len(at.get('download_button')) == 2
    assert len(service.actions) == 1


def test_download_rechecks_the_saved_version_at_click_time():
    from contextlib import nullcontext

    from streamlit_app import download_current

    service = AppService(None)
    service.view = replace(service.view, approval_version=0)
    assert download_current(lambda: nullcontext(service), 'fixture', 0, 0) == b'approved Markdown'
    service.view = replace(service.view, approval_version=None, version=1)
    with pytest.raises(CampaignActionError, match='no longer approved'):
        download_current(lambda: nullcontext(service), 'fixture', 0, 0)
