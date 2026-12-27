from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import RLock
from typing import Literal
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, StateSnapshot

from travel_campaign.catalog import Price, TripBrief, load_trip, parse_price
from travel_campaign.copy import Finding, ResolvedCopy, as_markdown
from travel_campaign.retrieval import Passage
from travel_campaign.workflow import PriceOrigin, WorkflowServices, build_graph

_LOCKS = tuple(RLock() for _ in range(64))
_ACTIONS = {
    'price': {'supply_price', 'omit_price'}, 'feedback': {'feedback'}, 'failure': {'retry'},
    'layout': {'request_changes'}, 'approval': {'approve', 'request_changes'},
}


class CampaignActionError(ValueError):
    pass


@dataclass(frozen=True)
class Action:
    kind: Literal['supply_price', 'omit_price', 'feedback', 'retry', 'request_changes', 'approve']
    expected_version: int
    expected_pending_id: str | None
    text: str = ''
    amount: str = ''
    currency: str = ''


@dataclass(frozen=True)
class Pending:
    id: str
    kind: str
    message: str | None = None


@dataclass(frozen=True)
class CampaignView:
    campaign_id: str
    version: int
    brief: TripBrief
    price: Price | None
    price_origin: PriceOrigin
    passages: tuple[Passage, ...]
    copy: ResolvedCopy | None
    findings: tuple[Finding, ...]
    png: bytes | None
    approval_version: int | None
    pending: Pending | None


def _config(campaign_id: str) -> RunnableConfig:
    return {'configurable': {'thread_id': campaign_id}, 'recursion_limit': 64}


def _pending(snapshot: StateSnapshot) -> Pending | None:
    if snapshot.interrupts:
        item = snapshot.interrupts[0]
        return Pending(item.id, item.value['kind'], item.value.get('message'))
    return None


def _view(campaign_id: str, snapshot: StateSnapshot) -> CampaignView:
    state = snapshot.values
    return CampaignView(
        campaign_id=campaign_id, version=state['version'], brief=TripBrief.model_validate(state['brief']),
        price=Price.model_validate(state['price']) if state['price'] else None, price_origin=state['price_origin'],
        passages=tuple(Passage(**item) for item in state.get('passages', ())),
        copy=ResolvedCopy.model_validate(state['copy']) if state.get('copy') is not None else None,
        findings=tuple(Finding.model_validate(item) for item in state.get('findings', ())),
        png=state.get('png'), approval_version=state.get('approval_version'), pending=_pending(snapshot),
    )


class CampaignService:
    def __init__(self, graph: CompiledStateGraph, data_dir: Path):
        self.graph = graph
        self.data_dir = data_dir

    def list_trips(self) -> tuple[TripBrief, ...]:
        from travel_campaign.catalog import list_trips

        return list_trips(self.data_dir)

    def start(self, trip_id: str) -> CampaignView:
        brief = load_trip(self.data_dir, trip_id)
        campaign_id = uuid4().hex
        config = _config(campaign_id)
        with _LOCKS[hash(campaign_id) % len(_LOCKS)]:
            self.graph.invoke({
                'brief': brief.model_dump(mode='json'), 'version': 0, 'revisions': 0,
                'price': brief.price.model_dump(mode='json') if brief.price is not None else None,
                'price_origin': 'brief' if brief.price is not None else 'pending',
            }, config=config, durability='sync')
            return _view(campaign_id, self.graph.get_state(config))

    def get(self, campaign_id: str) -> CampaignView | None:
        with _LOCKS[hash(campaign_id) % len(_LOCKS)]:
            snapshot = self.graph.get_state(_config(campaign_id))
            return _view(campaign_id, snapshot) if snapshot.values else None

    def submit(self, campaign_id: str, action: Action) -> CampaignView:
        config = _config(campaign_id)
        with _LOCKS[hash(campaign_id) % len(_LOCKS)]:
            snapshot = self.graph.get_state(config)
            state = snapshot.values
            if not state or state['version'] != action.expected_version:
                raise CampaignActionError('The campaign has changed. Review the current version and try again.')

            pending = _pending(snapshot)
            request: dict = {'kind': action.kind}
            if action.kind in {'feedback', 'request_changes'}:
                request['text'] = action.text.strip()
                if not request['text']:
                    raise CampaignActionError('Enter the change you want before continuing.')
            if pending is None:
                if (action.kind != 'request_changes' or action.expected_pending_id is not None
                        or not _exportable(snapshot, action.expected_version)):
                    raise CampaignActionError('This decision is no longer pending.')
                self.graph.invoke({'change_after_approval': request['text']}, config=config, durability='sync')
            else:
                if action.expected_pending_id != pending.id or action.kind not in _ACTIONS[pending.kind]:
                    raise CampaignActionError('This decision is no longer pending. Review the current campaign.')
                if action.kind == 'approve' and not _has_reviewed_package(state, state['version']):
                    raise CampaignActionError('The current campaign still needs a passed review and flyer.')
                if action.kind == 'supply_price':
                    try:
                        request['price'] = parse_price(action.amount, action.currency).model_dump(mode='json')
                    except ValueError as error:
                        raise CampaignActionError('Enter a positive amount and a valid three-letter currency code.') from error
                elif action.kind == 'omit_price':
                    request['price'] = None
                self.graph.invoke(Command(resume={pending.id: request}), config=config, durability='sync')
            return _view(campaign_id, self.graph.get_state(config))

    def exports(self, campaign_id: str, version: int) -> tuple[bytes, bytes] | None:
        with _LOCKS[hash(campaign_id) % len(_LOCKS)]:
            snapshot = self.graph.get_state(_config(campaign_id))
            if not _exportable(snapshot, version):
                return None
            state = snapshot.values
            return as_markdown(ResolvedCopy.model_validate(state['copy'])), state['png']


def _has_reviewed_package(state: dict, version: int) -> bool:
    return (version == state.get('reviewed_version') == state.get('rendered_version')
            and state.get('copy') is not None and bool(state.get('png')))


def _exportable(snapshot: StateSnapshot, version: int) -> bool:
    state = snapshot.values
    return (not snapshot.next and not snapshot.interrupts
            and version == state.get('version') == state.get('approval_version')
            and _has_reviewed_package(state, version))


@contextmanager
def open_campaigns(db_path: Path, data_dir: Path, services: WorkflowServices) -> Iterator[CampaignService]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with SqliteSaver.from_conn_string(str(db_path)) as saver:
        yield CampaignService(build_graph(services, saver), data_dir)
