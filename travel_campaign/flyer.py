from functools import partial
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from travel_campaign.catalog import Price, TripBrief
from travel_campaign.copy import ResolvedCopy, format_dates, format_price

_INK = '#202b2a'
_RUST = '#9e3e36'
_PAPER = '#fff5e8'


class FlyerLayoutError(ValueError):
    def __init__(self, field: str, reason: str = 'Text is too long'):
        self.field = field
        super().__init__(f'{reason} for {field}.')


def _fit(draw: ImageDraw.ImageDraw, text: str, box: tuple[int, int, int, int], field: str,
         size: int, minimum: int, color: str, font_path: Path) -> None:
    x, y, width, height = box
    for font_size in range(size, minimum - 1, -2):
        font = ImageFont.truetype(font_path, font_size)
        if font_size == size:
            missing = bytes(font.getmask('\U0010ffff'))
            if any(bytes(font.getmask(char)) == missing for char in set(text)
                   if not char.isascii() and not char.isspace()):
                raise FlyerLayoutError(field, 'Unsupported characters')
        lines: list[str] = []
        line = ''
        for word in text.split():
            candidate = f'{line} {word}' if line else word
            if draw.textlength(candidate, font=font) <= width:
                line = candidate
            else:
                if line:
                    lines.append(line)
                line = word
        if line:
            lines.append(line)
        content = '\n'.join(lines)
        spacing = max(5, font_size // 5)
        left, top, right, bottom = draw.multiline_textbbox((0, 0), content, font=font, spacing=spacing)
        if right - left <= width and bottom - top <= height:
            draw.multiline_text((x - left, y - top), content, font=font, spacing=spacing, fill=color)
            return
    raise FlyerLayoutError(field)


def render_flyer(copy: ResolvedCopy, brief: TripBrief, price: Price | None, asset_dir: Path) -> bytes:
    image = Image.new('RGB', (1080, 1350), _PAPER)
    photo_id = brief.trip_id.removesuffix('-missing-price')
    with Image.open(asset_dir / f'{photo_id}.jpg') as source:
        photo = ImageOps.exif_transpose(source).convert('RGB')
        image.paste(ImageOps.fit(photo, (1080, 650), centering=(0.5, 0.36)), (0, 0))
    draw = ImageDraw.Draw(image)
    fit = partial(_fit, draw, font_path=asset_dir / 'flyer-font.ttf')
    draw.rectangle((0, 642, 1080, 650), fill=_RUST)
    fit(brief.title.upper(), (72, 698, 936, 42), 'trip_title', 30, 22, _RUST)
    fit(copy.flyer_headline, (72, 759, 936, 178), 'flyer_headline', 85, 47, _INK)
    fit(copy.flyer_line, (72, 951, 936, 92), 'flyer_line', 39, 27, _INK)
    draw.line((72, 1064, 1008, 1064), fill='#d6b9a2', width=2)
    details = format_dates(brief)
    if price is not None:
        details = f'{details}  ·  {format_price(price)}'
    fit(details, (72, 1095, 936, 57), 'trip_details', 38, 26, _INK)
    draw.rounded_rectangle((72, 1190, 1008, 1292), radius=15, fill=_INK)
    fit(brief.cta, (110, 1224, 860, 51), 'trip_cta', 37, 25, _PAPER)
    output = BytesIO()
    image.save(output, format='PNG', optimize=True)
    return output.getvalue()
