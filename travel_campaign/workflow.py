from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, interrupt
from openai import APIConnectionError, APIStatusError, OpenAIError

from travel_campaign.catalog import Price, TripBrief
from travel_campaign.copy import CopyIssues, Draft, Finding, ResolvedCopy, resolve_copy
from travel_campaign.flyer import FlyerLayoutError
from travel_campaign.retrieval import Passage

PriceOrigin = Literal['pending', 'brief', 'coordinator', 'omitted']


class Failure(TypedDict):
    step: str
    message: str


class CampaignState(TypedDict, total=False):
    brief: dict
    price: dict | None
    price_origin: PriceOrigin
    version: int
    passages: list[dict]
    draft: dict | None
    copy: dict | None
    findings: list[dict]
    finding_version: int
    revisions: int
    feedback: str | None
    change_after_approval: str | None
    png: bytes | None
    reviewed_version: int | None
    rendered_version: int | None
    approval_version: int | None
    failure: Failure | None
    layout_field: str | None


@dataclass(frozen=True)
class WorkflowServices:
    retrieve: Callable[[TripBrief], tuple[Passage, ...]]
    draft: Callable[[TripBrief, Price | None, tuple[Passage, ...], Draft | None, tuple[Finding, ...], str | None], Draft]
    review: Callable[[TripBrief, Price | None, tuple[Passage, ...], ResolvedCopy], tuple[Finding, ...]]
    render: Callable[[ResolvedCopy, TripBrief, Price | None], bytes]


class SetupError(ValueError):
    """A safe configuration message to show to the coordinator."""


_LABELS = {'retrieve': 'Retrieval', 'draft': 'Drafting', 'review': 'Review', 'render': 'Flyer rendering'}


def _with_retry(step: str, operation: Callable[[], CampaignState]) -> Command | CampaignState:
    for attempt in range(2):
        try:
            return operation()
        except (CopyIssues, FlyerLayoutError):
            raise
        except (TimeoutError, ConnectionError, APIConnectionError):
            transient = True
            reason = 'The service could not be reached.'
        except APIStatusError as error:
            transient = error.status_code in {408, 409, 429} or error.status_code >= 500
            reason = f'The service returned HTTP {error.status_code}.'
        except SetupError as error:
            transient = False
            reason = str(error)
        except (OSError, OpenAIError, ValueError):
            transient = False
            reason = 'The step could not finish. Check its inputs, configuration, and local files.'
        if not transient or attempt == 1:
            failure: Failure = {'step': step, 'message': f'{_LABELS[step]} failed. {reason}'}
            return Command(update={'failure': failure}, goto='wait_for_retry')
    raise AssertionError('Retry loop must return or report a failure.')


def _facts(state: CampaignState) -> tuple[TripBrief, Price | None]:
    brief = TripBrief.model_validate(state['brief'])
    price = Price.model_validate(state['price']) if state['price'] else None
    return brief, price


def _findings(state: CampaignState, findings: tuple[Finding, ...]) -> Command:
    update: CampaignState = {'findings': [finding.model_dump() for finding in findings],
                             'finding_version': state['version']}
    if state['revisions'] == 0:
        update['revisions'] = 1
        return Command(update=update, goto='prepare_draft')
    return Command(update=update, goto='wait_for_feedback')


def _new_cycle(feedback: str) -> Command:
    return Command(update={'feedback': feedback, 'revisions': 0, 'approval_version': None}, goto='prepare_draft')


def build_graph(services: WorkflowServices, checkpointer: BaseCheckpointSaver) -> CompiledStateGraph:
    def enter(state: CampaignState) -> Command:
        if state.get('change_after_approval'):
            return Command(update={'feedback': state['change_after_approval'], 'change_after_approval': None,
                                   'revisions': 0, 'approval_version': None}, goto='prepare_draft')
        return Command(goto='wait_for_price' if state['price_origin'] == 'pending' else 'retrieve')

    def wait_for_price(_state: CampaignState) -> Command:
        decision = interrupt({'kind': 'price'})
        origin = 'coordinator' if decision['price'] else 'omitted'
        return Command(update={'price': decision['price'], 'price_origin': origin}, goto='retrieve')

    def retrieve(state: CampaignState) -> Command:
        brief, _ = _facts(state)
        result = _with_retry('retrieve', lambda: {'passages': [asdict(passage) for passage in services.retrieve(brief)]})
        if isinstance(result, Command):
            return result
        return Command(update=result, goto='prepare_draft')

    def prepare_draft(state: CampaignState) -> CampaignState:
        return {'version': state['version'] + 1, 'copy': None, 'png': None, 'reviewed_version': None,
                'rendered_version': None, 'approval_version': None, 'layout_field': None}

    def draft(state: CampaignState) -> Command:
        brief, price = _facts(state)
        passages = tuple(Passage(**passage) for passage in state['passages'])
        previous = Draft.model_validate(state['draft']) if state.get('draft') else None
        findings = tuple(Finding.model_validate(item) for item in state.get('findings', ()))

        try:
            result = _with_retry('draft', lambda: {
                'draft': services.draft(brief, price, passages, previous, findings, state.get('feedback')).model_dump(),
            })
        except CopyIssues as error:
            return _findings(state, error.findings)
        if isinstance(result, Command):
            return result
        return Command(update=result, goto='resolve')

    def resolve(state: CampaignState) -> Command:
        brief, price = _facts(state)
        try:
            copy = resolve_copy(Draft.model_validate(state['draft']), brief, price)
        except CopyIssues as error:
            return _findings(state, error.findings)
        return Command(update={'copy': copy.model_dump()}, goto='review')

    def review(state: CampaignState) -> Command:
        brief, price = _facts(state)
        passages = tuple(Passage(**passage) for passage in state['passages'])
        copy = ResolvedCopy.model_validate(state['copy'])
        result = _with_retry('review', lambda: {
            'findings': [item.model_dump() for item in services.review(brief, price, passages, copy)],
        })
        if isinstance(result, Command):
            return result
        if result['findings']:
            return _findings(state, tuple(Finding.model_validate(item) for item in result['findings']))
        return Command(update={'findings': [], 'finding_version': state['version'],
                               'reviewed_version': state['version']}, goto='render')

    def render(state: CampaignState) -> Command:
        brief, price = _facts(state)
        copy = ResolvedCopy.model_validate(state['copy'])
        try:
            result = _with_retry('render', lambda: {'png': services.render(copy, brief, price)})
        except FlyerLayoutError as error:
            return Command(update={'layout_field': error.field}, goto='wait_for_layout_feedback')
        if isinstance(result, Command):
            return result
        return Command(update={**result, 'rendered_version': state['version']}, goto='wait_for_approval')

    def wait_for_retry(state: CampaignState) -> Command:
        failure = state['failure']
        interrupt({'kind': 'failure', 'message': failure['message']})
        return Command(update={'failure': None}, goto=failure['step'])

    def wait_for_feedback(_state: CampaignState) -> Command:
        action = interrupt({'kind': 'feedback'})
        return _new_cycle(action['text'])

    def wait_for_layout_feedback(state: CampaignState) -> Command:
        message = f'The flyer text is too long for {state["layout_field"]}.'
        action = interrupt({'kind': 'layout', 'message': message})
        return _new_cycle(action['text'])

    def wait_for_approval(state: CampaignState) -> Command:
        action = interrupt({'kind': 'approval'})
        if action['kind'] == 'request_changes':
            return _new_cycle(action['text'])
        return Command(update={'approval_version': state['version']}, goto=END)

    graph = StateGraph(CampaignState)
    graph.add_node(enter, destinations=('wait_for_price', 'retrieve', 'prepare_draft'))
    graph.add_node(wait_for_price, destinations=('retrieve',))
    graph.add_node(retrieve, destinations=('prepare_draft', 'wait_for_retry'))
    graph.add_node(prepare_draft)
    graph.add_node(draft, destinations=('resolve', 'wait_for_retry', 'prepare_draft', 'wait_for_feedback'))
    graph.add_node(resolve, destinations=('review', 'prepare_draft', 'wait_for_feedback'))
    graph.add_node(review, destinations=('render', 'wait_for_retry', 'prepare_draft', 'wait_for_feedback'))
    graph.add_node(render, destinations=('wait_for_approval', 'wait_for_retry', 'wait_for_layout_feedback'))
    graph.add_node(wait_for_retry, destinations=tuple(_LABELS))
    graph.add_node(wait_for_feedback, destinations=('prepare_draft',))
    graph.add_node(wait_for_layout_feedback, destinations=('prepare_draft',))
    graph.add_node(wait_for_approval, destinations=('prepare_draft', END))
    graph.add_edge(START, 'enter')
    graph.add_edge('prepare_draft', 'draft')
    return graph.compile(checkpointer=checkpointer)
