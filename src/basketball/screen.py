"""
The basketball screen: logos up top, the clock between them, scores underneath.

Text is drawn on a 64x32 canvas and scaled by whole pixels for larger panels;
logos are pasted afterwards so they keep the panel's full resolution.
"""

import logging
import os
import time
from datetime import datetime
from io import BytesIO

import requests
from PIL import Image, ImageDraw

from basketball import espn

debug = logging.getLogger("scoreboard")

CACHE_DIR = "assets/logos/nba"
LOGO_RETRY = 600
LOGO_W, LOGO_H = 19, 18

WHITE = (255, 255, 255)
GRAY = (110, 110, 110)
AMBER = (255, 190, 60)

_logos = {}
_failed = {}


def _download(abbrev):
    response = requests.get(espn.LOGO_URL.format(abbrev=abbrev.lower()), timeout=8)
    response.raise_for_status()
    return Image.open(BytesIO(response.content)).convert("RGBA")


def logo(abbrev, scale):
    """A team logo sized for the panel, or None while it can't be fetched."""
    key = (abbrev, scale)
    if key in _logos:
        return _logos[key]
    path = os.path.join(CACHE_DIR, f"{abbrev.lower()}.png")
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
    image.thumbnail((LOGO_W * scale, LOGO_H * scale), Image.LANCZOS)
    _logos[key] = image
    return image


def status_lines(game, time_format):
    """The two lines between the logos."""
    if game.state == "in":
        if game.status == "STATUS_HALFTIME":
            return "HALF", ""
        if game.status == "STATUS_END_PERIOD":
            return "END", game.period_label
        return game.period_label, game.clock
    if game.is_final:
        return "FINAL", game.period_label if game.period > 4 else ""
    if game.state == "post":
        return "PPD" if "POSTPONED" in game.status else "OFF", ""
    start = game.start.astimezone()
    tip = start.strftime(time_format).lstrip("0")
    if start.date() == datetime.now().astimezone().date():
        return "TODAY", tip
    return start.strftime("%b %d").upper(), tip


def draw_game(game, width, height, fonts, time_format):
    scale = max(1, min(width // 64, height // 32))
    base = Image.new("RGBA", (64, 32), (0, 0, 0, 255))
    draw = ImageDraw.Draw(base)
    draw.fontmode = "1"  # no anti-aliasing on an LED matrix

    def centered(text, y, color):
        draw.text(((64 - int(draw.textlength(text, font=fonts.font))) // 2, y), text, font=fonts.font, fill=color)

    top, bottom = status_lines(game, time_format)
    centered(top, 2, AMBER)
    centered(bottom, 10, WHITE)

    sides = (("left", game.away, game.home), ("right", game.home, game.away))
    for side, team, other in sides:
        if game.state == "pre":
            text, font, y, color = team.abbrev, fonts.font, 23, WHITE
        else:
            text, font, y = str(team.score), fonts.font_large, 32 - 13
            color = GRAY if game.is_final and team.score < other.score else WHITE
        box = draw.textbbox((0, 0), text, font=font)
        x = 1 if side == "left" else 63 - box[2]
        draw.text((x, y if game.state == "pre" else 31 - box[3]), text, font=font, fill=color)

    frame = base.resize((64 * scale, 32 * scale), Image.NEAREST)
    for side, team, _ in sides:
        image = logo(team.abbrev, scale)
        x = 0 if side == "left" else (64 - LOGO_W) * scale
        if image:
            offset = (x + (LOGO_W * scale - image.width) // 2, (LOGO_H * scale - image.height) // 2)
            frame.alpha_composite(image, offset)
        elif game.state != "pre":
            ImageDraw.Draw(frame).text((x + scale, 6 * scale), team.abbrev, font=fonts.font, fill=WHITE)
    return frame


def show_game(data, matrix, game):
    frame = draw_game(game, matrix.width, matrix.height, data.config.layout, data.config.time_format)
    matrix.clear()
    matrix.draw_image(((matrix.width - frame.width) // 2, (matrix.height - frame.height) // 2), frame)
    matrix.render()
