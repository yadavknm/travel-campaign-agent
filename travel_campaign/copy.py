import re

import pycountry
from pydantic import BaseModel, ConfigDict

from travel_campaign.catalog import Price, TripBrief

_TOKEN = re.compile(r'\{\{([^{}]+)\}\}')
_NUMBER = r'\d[\d,.]*'
_CURRENCY_CODES = '|'.join(sorted(currency.alpha_3 for currency in pycountry.currencies))
_CURRENCY = rf'(?:\b(?:{_CURRENCY_CODES})\b|[$€£¥₹₩])'
_LITERAL_PRICE = re.compile(rf'(?:{_CURRENCY}\s*{_NUMBER}|{_NUMBER}\s*{_CURRENCY})')


class Slide(BaseModel):
    model_config = ConfigDict(extra='forbid')
    headline: str
    body: str


class Draft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    angle: str
    slides: list[Slide]
    caption: str
    whatsapp_message: str
    flyer_headline: str
    flyer_line: str


class ResolvedCopy(Draft):
    source_ids: dict[str, tuple[str, ...]]


class Finding(BaseModel):
    model_config = ConfigDict(extra='forbid')
    asset_path: str
    message: str
    source_ids: list[str]


class CopyIssues(ValueError):
    def __init__(self, findings: tuple[Finding, ...]):
        self.findings = findings
        super().__init__('Campaign copy has validation findings.')


def format_dates(brief: TripBrief) -> str:
    start, end = brief.start_date, brief.end_date
    if start == end:
        return f'{start:%b} {start.day}, {start.year}'
    if (start.year, start.month) == (end.year, end.month):
        return f'{start:%b} {start.day}–{end.day}, {start.year}'
    if start.year == end.year:
        return f'{start:%b} {start.day}–{end:%b} {end.day}, {end.year}'
    return f'{start:%b} {start.day}, {start.year} – {end:%b} {end.day}, {end.year}'


def format_price(price: Price) -> str:
    return f'{price.currency} {price.amount:,f}'


def resolve_copy(draft: Draft, brief: TripBrief, price: Price | None) -> ResolvedCopy:
    values = {'dates': ('trip.dates', format_dates(brief)), 'cta': ('trip.cta', brief.cta)}
    values.update({f'highlight:{fact.id}': (fact.id, fact.text) for fact in brief.highlights})
    values.update({f'inclusion:{fact.id}': (fact.id, fact.text) for fact in brief.inclusions})
    if price is not None:
        origin = 'price.brief' if brief.price is not None else 'price.coordinator'
        values['price'] = (origin, format_price(price))

    findings: list[Finding] = []
    source_ids: dict[str, tuple[str, ...]] = {}

    def resolve(path: str, text: str, *, needs_cta: bool = False) -> str:
        refs: list[str] = []

        def replace(match: re.Match[str]) -> str:
            token = match.group(1)
            if token not in values:
                message = 'Pricing was omitted.' if token == 'price' else f'Unknown source reference: {token}'
                findings.append(Finding(asset_path=path, message=message, source_ids=[]))
                return ''
            source_id, approved_text = values[token]
            refs.append(source_id)
            return approved_text

        literal = _TOKEN.sub('', text)
        if _LITERAL_PRICE.search(literal):
            findings.append(Finding(asset_path=path, message='Use the approved pricing reference for monetary claims.',
                                    source_ids=[]))
        if '{{' in literal or '}}' in literal:
            findings.append(Finding(asset_path=path, message='Malformed source reference.', source_ids=[]))
        result = _TOKEN.sub(replace, text).strip()
        if not result:
            findings.append(Finding(asset_path=path, message='This field is empty.', source_ids=[]))
        if needs_cta and 'trip.cta' not in refs:
            findings.append(Finding(asset_path=path, message='Include the approved call to action reference.',
                                    source_ids=['trip.cta']))
        if refs:
            source_ids[path] = tuple(dict.fromkeys(refs))
        return result

    if len(draft.slides) != 5:
        findings.append(Finding(asset_path='slides', message='The carousel must have exactly five slides.',
                                source_ids=[]))
    slides = [
        Slide(headline=resolve(f'slides.{index}.headline', slide.headline),
              body=resolve(f'slides.{index}.body', slide.body, needs_cta=index == 5))
        for index, slide in enumerate(draft.slides, start=1)
    ]
    if len(slides) == 5 and 'trip.cta' in source_ids.get('slides.5.body', ()) and not slides[4].body.endswith(brief.cta):
        findings.append(Finding(asset_path='slides.5.body', message='End with the approved call to action.',
                                source_ids=['trip.cta']))
    copy = ResolvedCopy(
        angle=resolve('angle', draft.angle), slides=slides,
        caption=resolve('caption', draft.caption, needs_cta=True),
        whatsapp_message=resolve('whatsapp_message', draft.whatsapp_message, needs_cta=True),
        flyer_headline=resolve('flyer_headline', draft.flyer_headline),
        flyer_line=resolve('flyer_line', draft.flyer_line), source_ids=source_ids,
    )
    if findings:
        raise CopyIssues(tuple(findings))
    return copy


def as_markdown(copy: ResolvedCopy) -> bytes:
    slides = [f'### Slide {index} — {slide.headline}\n\n{slide.body}'
              for index, slide in enumerate(copy.slides, start=1)]
    sections = ['# Campaign copy', '## Instagram carousel', *slides,
                f'## Instagram caption\n\n{copy.caption}', f'## WhatsApp message\n\n{copy.whatsapp_message}']
    return ('\n\n'.join(sections) + '\n').encode('utf-8')
