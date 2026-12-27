from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from functools import cache, partial
from pathlib import Path

import streamlit as st
from langchain_openai import OpenAIEmbeddings

from travel_campaign.catalog import TripBrief
from travel_campaign.copy import format_dates, format_price
from travel_campaign.flyer import render_flyer
from travel_campaign.models import make_model_steps
from travel_campaign.retrieval import ContextRetriever
from travel_campaign.service import Action, CampaignActionError, CampaignService, CampaignView, open_campaigns
from travel_campaign.settings import Settings, load_settings
from travel_campaign.workflow import SetupError, WorkflowServices

ROOT = Path(__file__).resolve().parent
DATA = ROOT / 'data'
LOCAL = ROOT / '.local'
OpenService = Callable[[], AbstractContextManager[CampaignService]]


def _require_key(settings: Settings) -> None:
    if not settings.openai_api_key:
        raise SetupError('Add OPENAI_API_KEY to .env in the app folder, then retry.')


def _live_services(settings: Settings) -> WorkflowServices:
    @cache
    def retrieval():
        _require_key(settings)
        embeddings = OpenAIEmbeddings(model=settings.embedding_model, api_key=settings.openai_api_key,
                                      request_timeout=30, max_retries=0)
        return ContextRetriever(DATA, LOCAL / 'retrieval', embeddings, settings.embedding_model)

    @cache
    def models():
        _require_key(settings)
        return make_model_steps(settings.chat_model, api_key=settings.openai_api_key)

    return WorkflowServices(
        retrieve=lambda brief: retrieval().retrieve(brief),
        draft=lambda *args: models().draft(*args), review=lambda *args: models().review(*args),
        render=partial(render_flyer, asset_dir=DATA / 'assets'),
    )


def _trip_label(trip: TripBrief) -> str:
    return trip.title if trip.price is not None else f'{trip.title} (price missing)'


def download_current(open_service: OpenService, campaign_id: str, version: int, index: int) -> bytes:
    with open_service() as service:
        package = service.exports(campaign_id, version)
    if package is None:
        raise CampaignActionError('This campaign version is no longer approved. Refresh the campaign.')
    return package[index]


def _submit(service: CampaignService, view: CampaignView, kind: str, **values) -> None:
    try:
        with st.spinner('Updating campaign…'):
            service.submit(view.campaign_id, Action(
                kind=kind, expected_version=view.version,
                expected_pending_id=view.pending.id if view.pending else None, **values,
            ))
    except CampaignActionError as error:
        st.session_state.action_error = str(error)
    st.rerun()


def _preview(view: CampaignView) -> None:
    if view.copy is None:
        return
    copy = view.copy
    content, flyer = st.columns([3, 2], gap='large')
    with content:
        instagram, whatsapp = st.tabs(['Instagram', 'WhatsApp'])
        with instagram:
            st.subheader('Carousel')
            for index, slide in enumerate(copy.slides, start=1):
                with st.expander(f'Slide {index} · {slide.headline}', expanded=index == 1):
                    st.text(slide.body)
            st.subheader('Caption')
            st.text(copy.caption)
        with whatsapp:
            st.subheader('Message')
            st.text(copy.whatsapp_message)
    with flyer:
        st.subheader('WhatsApp flyer')
        if view.png:
            st.image(view.png, width='stretch')
        else:
            st.caption('The flyer will appear here after review and rendering.')


def _sources(view: CampaignView) -> None:
    with st.expander('Sources and review'):
        brief = view.brief
        st.text(f'{brief.trip_id} · {format_dates(brief)}')
        st.text(f'Call to action · {brief.cta}')
        if view.price is not None:
            st.text(f'Approved price · {format_price(view.price)} ({view.price_origin})')
        for fact in (*brief.highlights, *brief.inclusions):
            st.text(f'{fact.id} · {fact.text}')
        if view.passages:
            st.markdown('**Retrieved context**')
            for passage in view.passages:
                st.caption(f'{passage.kind} · {passage.source_id}')
                st.text(passage.text)
        if view.copy and view.copy.source_ids:
            st.markdown('**Claim references**')
            for location, citations in view.copy.source_ids.items():
                st.text(f'{location} · {", ".join(citations)}')
        if view.findings:
            st.markdown('**Review findings**')
            for finding in view.findings:
                sources = f' ({", ".join(finding.source_ids)})' if finding.source_ids else ''
                st.text(f'{finding.asset_path} · {finding.message}{sources}')
        elif view.png:
            st.success('Review passed.')


def _decisions(service: CampaignService, view: CampaignView, open_service: OpenService) -> None:
    pending = view.pending
    widget_id = pending.id if pending else f'{view.campaign_id}-{view.version}'
    if pending and pending.kind == 'price':
        st.info('The brief has no approved price. Enter pricing or omit it from the campaign.')
        with st.form(f'price-{widget_id}'):
            amount, currency = st.columns([2, 1])
            amount_value = amount.text_input('Approved amount', placeholder='1299.50', max_chars=40)
            currency_value = currency.text_input('Currency code', placeholder='USD', max_chars=3)
            if st.form_submit_button('Use approved price', type='primary'):
                _submit(service, view, 'supply_price', amount=amount_value, currency=currency_value)
        if st.button('Omit price', key=f'omit-{widget_id}'):
            _submit(service, view, 'omit_price')
        return
    if pending and pending.message:
        st.warning(pending.message)
    if pending and pending.kind == 'failure':
        if st.button('Retry failed step', key=f'retry-{widget_id}', type='primary'):
            _submit(service, view, 'retry')
        return

    if pending and pending.kind == 'approval':
        if st.button('Approve version', key=f'approve-{widget_id}', type='primary'):
            _submit(service, view, 'approve')
    elif not pending and view.approval_version == view.version:
        st.success(f'Version {view.version} approved.')
        filename = f'campaign-{view.campaign_id}-v{view.version}'
        st.download_button('Download campaign copy', partial(download_current, open_service, view.campaign_id,
                                                            view.version, 0), f'{filename}.md', 'text/markdown')
        st.download_button('Download WhatsApp flyer', partial(download_current, open_service, view.campaign_id,
                                                             view.version, 1), f'{filename}.png', 'image/png')

    if (pending and pending.kind in {'feedback', 'layout', 'approval'}) or view.approval_version == view.version:
        kind = 'feedback' if pending and pending.kind == 'feedback' else 'request_changes'
        if kind == 'feedback':
            st.info('Review needs your input. Check the findings below before submitting feedback.')
        with st.form(f'changes-{widget_id}'):
            text = st.text_area('Revision feedback', max_chars=1500)
            label = 'Submit feedback' if kind == 'feedback' else 'Request changes'
            if st.form_submit_button(label):
                _submit(service, view, kind, text=text)


def show_app(service: CampaignService, open_service: OpenService | None = None) -> None:
    if open_service is None:
        open_service = lambda: nullcontext(service)
    st.title('Travel Campaign Agent')
    with st.sidebar:
        st.subheader('Start a campaign')
        trip = st.selectbox('Trip brief', service.list_trips(), format_func=_trip_label)
        if st.button('Generate', disabled=trip is None, type='primary'):
            with st.spinner('Preparing your campaign…'):
                st.session_state.campaign_id = service.start(trip.trip_id).campaign_id

        st.subheader('Reopen a campaign')
        with st.form('reopen'):
            campaign_to_open = st.text_input('Saved campaign ID', key='campaign_to_open')
            if st.form_submit_button('Reopen'):
                requested = campaign_to_open.strip()
                if service.get(requested) is None:
                    st.error('Campaign ID not found.')
                else:
                    st.session_state.campaign_id = requested

    campaign_id = st.session_state.get('campaign_id')
    if not campaign_id:
        st.info('Select a trip brief to generate a campaign, or reopen a saved campaign by ID.')
        return
    view = service.get(campaign_id)
    if view is None:
        st.error('The saved campaign is no longer available.')
        return
    with st.sidebar:
        st.caption('Current campaign ID')
        st.code(campaign_id, language=None)
    if message := st.session_state.pop('action_error', None):
        st.error(message)
    st.header(view.brief.title)
    if view.version:
        price_label = format_price(view.price) if view.price is not None else 'Price omitted'
        st.caption(f'Version {view.version} · {format_dates(view.brief)} · {price_label}')
    _preview(view)
    _decisions(service, view, open_service)
    _sources(view)


def main() -> None:
    st.set_page_config(page_title='Travel Campaign Agent', layout='wide')
    settings = load_settings(ROOT / '.env')
    if not settings.openai_api_key:
        st.sidebar.info('Add `OPENAI_API_KEY` to `.env` to generate campaigns. Use `.env.example` as a template.')
    open_service = partial(open_campaigns, LOCAL / 'campaigns.sqlite', DATA, _live_services(settings))
    with open_service() as service:
        show_app(service, open_service)


if __name__ == '__main__':
    main()
