"""
The basketball screens: big team logos on each side, dimmed and running off the
edges, with the clock and scores over the middle. Popups use the same style.

Text is drawn on a 64x32 canvas and scaled by whole pixels for larger panels;
logos are drawn underneath so they keep the panel's full resolution.
"""

import logging
import os
import time
import unicodedata
from datetime import datetime
from io import BytesIO

import requests
from PIL import Image, ImageDraw, ImageEnhance

from basketball import espn

debug = logging.getLogger("scoreboard")

CACHE_DIR = "assets/logos/nba"
LOGO_RETRY = 600
LOGO_SIZE = 30
LOGO_BLEED = 6  # how far each logo runs off its side
LOGO_BRIGHTNESS = 0.6
POPUP_LOGO_BRIGHTNESS = 0.3
SCORE_GAP = 8
# Teams shown with their colour logo instead of ESPN's white-on-dark one
COLOR_LOGOS = {"utah": "https://a.espncdn.com/i/teamlogos/nba/500/utah.png"}

WHITE = (255, 255, 255)
GRAY = (110, 110, 110)
GREEN = (40, 220, 80)
RED = (235, 50, 50)
BLACK = (0, 0, 0)
# Ticker position dots, in the hockey ticker's colours
DOT_ON = (255, 50, 50)
DOT_OFF = (70, 70, 70)
AMBER = (255, 190, 60)
SUMMARY_SIZE = (37, 67)  # the scrolling column, as on the hockey team summary
TEAM_COLOR = "4e008e"

_logos = {}
_failed = {}


def _download(abbrev):
    url = COLOR_LOGOS.get(abbrev.lower()) or espn.LOGO_URL.format(abbrev=abbrev.lower())
    response = requests.get(url, timeout=8)
    response.raise_for_status()
    return Image.open(BytesIO(response.content)).convert("RGBA")


def logo(abbrev, scale, size=None):
    """A team logo sized for the panel, or None while it can't be fetched."""
    size = size or LOGO_SIZE * scale
    key = (abbrev, size)
    if key in _logos:
        return _logos[key]
    suffix = "-color" if abbrev.lower() in COLOR_LOGOS else ""
    path = os.path.join(CACHE_DIR, f"{abbrev.lower()}{suffix}.png")
    try:
        if os.path.exists(path):
            image = Image.open(path).convert("RGBA")
        else:
            if time.monotonic() - _failed.get(abbrev, -LOGO_RETRY) < LOGO_RETRY:
                return None
            image = _download(abbrev)
            try:
                os.makedirs(CACHE_DIR, exist_ok=True)
                image.save(path)
            except OSError as e:
                debug.debug(f"NBA: couldn't cache the {abbrev} logo: {e}")
    except (OSError, requests.RequestException) as e:
        debug.warning(f"NBA: no logo for {abbrev}: {e}")
        _failed[abbrev] = time.monotonic()
        return None
    image = image.crop(image.getbbox())
    image.thumbnail((size, size), Image.LANCZOS)
    _logos[key] = image
    return image


def status_lines(game, time_format):
    """The lines above the scores."""
    if game.state == "in":
        if game.status == "STATUS_HALFTIME":
            return ["HALF"]
        if game.status == "STATUS_END_PERIOD":
            return ["END", game.period_label]
        return [game.period_label, game.clock]
    if game.is_final:
        return ["FINAL", game.period_label] if game.period > 4 else ["FINAL"]
    if game.state == "post":
        return ["PPD" if "POSTPONED" in game.status else "OFF"]
    start = game.start.astimezone()
    tip = start.strftime(time_format).lstrip("0")
    if start.date() == datetime.now().astimezone().date():
        return ["TODAY", tip]
    return [start.strftime("%b %d").upper(), tip]


class _Text:
    """A transparent 64x32 layer of outlined pixel text."""

    def __init__(self):
        self.image = Image.new("RGBA", (64, 32), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)
        self.draw.fontmode = "1"  # no anti-aliasing on an LED matrix

    def width(self, text, font):
        box = self.draw.textbbox((0, 0), text, font=font)
        return box[2] - box[0]

    def put(self, x, y, text, font, color):
        """Write text with its top left pixel at x, y."""
        box = self.draw.textbbox((0, 0), text, font=font)
        self.draw.text((x - box[0], y - box[1]), text, font=font, fill=color, stroke_width=1, stroke_fill=BLACK)

    def centered(self, text, y, font, color):
        self.put(32 - self.width(text, font) // 2, y, text, font, color)


def _paste_logo(frame, abbrev, scale, x, brightness):
    """Draw a logo vertically centred with its left edge at x, which may be off the panel."""
    image = logo(abbrev, scale)
    if image is None:
        return False
    alpha = image.getchannel("A")
    image = ImageEnhance.Brightness(image).enhance(brightness)
    image.putalpha(alpha)
    y = (32 * scale - image.height) // 2
    frame.alpha_composite(image, (max(x, 0), y), (max(-x, 0), 0))
    return True


def _scale(width, height):
    return max(1, min(width // 64, height // 32))


def _compose(frame, text, scale):
    frame.alpha_composite(text.image.resize((64 * scale, 32 * scale), Image.NEAREST))
    return frame


def _draw_dots(text, index, count):
    """A dot per ticker game along the bottom row, the one on screen in red."""
    spacing = 2 if count > 10 else 3
    left = 32 - (spacing * (count - 1) + 1) // 2
    for i in range(count):
        text.draw.point((left + i * spacing, 31), fill=DOT_ON if i == index else DOT_OFF)


def draw_game(game, width, height, fonts, time_format, position=None):
    """`position` is (index, count) for a game shown as part of a ticker."""
    scale = _scale(width, height)
    frame = Image.new("RGBA", (64 * scale, 32 * scale), (0, 0, 0, 255))
    text = _Text()

    for i, line in enumerate(status_lines(game, time_format)):
        text.centered(line, 1 + i * 8, fonts.font, AMBER if i == 0 else WHITE)

    for right, team in enumerate((game.away, game.home)):
        image = logo(team.abbrev, scale)
        if image:
            x = (64 + LOGO_BLEED) * scale - image.width if right else -LOGO_BLEED * scale
            _paste_logo(frame, team.abbrev, scale, x, LOGO_BRIGHTNESS)

    if game.state == "pre":
        sides = [(team.abbrev, fonts.font, WHITE) for team in (game.away, game.home)]
        gap, y = 12, 22
    else:
        sides = []
        for team, other in ((game.away, game.home), (game.home, game.away)):
            lost = game.is_final and team.score < other.score
            sides.append((str(team.score), fonts.font_large, GRAY if lost else WHITE))
        gap, y = SCORE_GAP, 16 if position else 18  # the dots need the bottom row
    (away, away_font, away_color), (home, home_font, home_color) = sides
    away_width = text.width(away, away_font)
    x = 32 - (away_width + gap + text.width(home, home_font)) // 2
    text.put(x, y, away, away_font, away_color)
    text.put(x + away_width + gap, y, home, home_font, home_color)

    # Without a logo, say which team is which
    if game.state != "pre":
        for right, team in enumerate((game.away, game.home)):
            if logo(team.abbrev, scale) is None:
                x = 63 - text.width(team.abbrev, fonts.font) if right else 1
                text.put(x, 1, team.abbrev, fonts.font, WHITE)
    if position:
        _draw_dots(text, *position)
    return _compose(frame, text, scale)


def _plain(text):
    """Upper case without accents, which the pixel font lacks."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).upper()


def draw_popup(popup, width, height, fonts):
    scale = _scale(width, height)
    frame = Image.new("RGBA", (64 * scale, 32 * scale), (0, 0, 0, 255))
    image = logo(popup.team, scale)
    if image:
        _paste_logo(frame, popup.team, scale, (64 * scale - image.width) // 2, POPUP_LOGO_BRIGHTNESS)
    text = _Text()

    def fitted(line, y, color):
        while line and text.width(line, fonts.font) > 62:
            line = line[:-1]
        text.centered(line.strip(), y, fonts.font, color)

    fitted(popup.title, 2, AMBER)
    fitted(_plain(popup.name) or popup.team, 11, WHITE)
    fitted(popup.detail, 21, WHITE)

    if popup.marks:
        size, gap = 7, 4
        x = 32 - (len(popup.marks) * (size + gap) - gap) // 2
        for made in popup.marks:
            box = (x, 22, x + size - 1, 22 + size - 1)
            if made is None:
                text.draw.ellipse(box, fill=BLACK, outline=GRAY)
            elif made:
                text.draw.ellipse(box, fill=GREEN)
            else:
                text.draw.rectangle(box, fill=BLACK)
                text.draw.line((box[0], box[1], box[2], box[3]), fill=RED, width=2)
                text.draw.line((box[0], box[3], box[2], box[1]), fill=RED, width=2)
            x += size + gap
    return _compose(frame, text, scale)


def _header_colors(color):
    """The section bar colour and a text colour that reads on it."""
    try:
        r, g, b = (int((color or TEAM_COLOR)[i : i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        r, g, b = (int(TEAM_COLOR[i : i + 2], 16) for i in (0, 2, 4))
    return (r, g, b), BLACK if 0.299 * r + 0.587 * g + 0.114 * b > 150 else WHITE


def _matchup(team, game):
    """(our side, their side, "@ XXX" or "VS XXX")"""
    if game.away.abbrev == team:
        return game.away, game.home, f"@ {game.home.abbrev}"
    return game.home, game.away, f"VS {game.away.abbrev}"


def draw_summary(team, info, last, upcoming, font, time_format):
    """The record, last game and next game column, laid out like the hockey team summary."""
    image = Image.new("RGB", SUMMARY_SIZE)
    draw = ImageDraw.Draw(image)
    bar, bar_text = _header_colors(info.color)

    def header(y, label, right):
        draw.rectangle([0, y, right, y + 6], fill=bar)
        draw.text((1, y), label, fill=bar_text, font=font)

    def line(y, text, color=WHITE, x=0):
        draw.text((x, y), text, fill=color, font=font)

    header(0, "RECORD:", 26)
    try:
        wins, losses = (int(n) for n in info.record.split("-")[:2])
        line(7, f"GP:{wins + losses}")
        line(13, info.record)
    except ValueError:
        line(7, "--------", GRAY, 1)

    header(21, "LAST GAME:", 36)
    if last:
        ours, theirs, opponent = _matchup(team, last)
        won = ours.score > theirs.score
        result = "W" if won else "L"
        line(28, opponent)
        line(34, result, GREEN if won else RED)
        line(34, f"{last.away.score}-{last.home.score}", x=int(draw.textlength(result, font=font)) + 1)
    else:
        line(27, "--------", GRAY, 1)

    header(42, "NEXT GAME:", 36)
    if upcoming:
        start = upcoming.start.astimezone()
        line(49, start.strftime("%b %d").upper())
        line(55, start.strftime(time_format).lstrip("0"))
        line(61, _matchup(team, upcoming)[2])
    else:
        line(52, "--------", GRAY, 1)
    return image


def _render(matrix, frame):
    matrix.clear()
    matrix.draw_image(((matrix.width - frame.width) // 2, (matrix.height - frame.height) // 2), frame)
    matrix.render()


def show_game(data, matrix, game, position=None):
    fonts, time_format = data.config.layout, data.config.time_format
    _render(matrix, draw_game(game, matrix.width, matrix.height, fonts, time_format, position))


def show_popup(data, matrix, popup):
    _render(matrix, draw_popup(popup, matrix.width, matrix.height, data.config.layout))
