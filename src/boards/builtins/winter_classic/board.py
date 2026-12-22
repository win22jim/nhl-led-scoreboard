"""Winter Classic countdown board.

Shows only when the preferred team plays in this season's Winter Classic, and
drops out of the rotation once the puck drops.

Screens: the logo's "Winter" lettering with the time left, the badge beside a
big day count, and the NHL's matchup graphic.

Artwork is downloaded on first use and cached under assets/logos/ (git-ignored),
the same way team logos are, so none of it lives in the repository.
"""

import logging
import os
import random
import time
from datetime import datetime, timezone
from io import BytesIO

import requests
from PIL import Image, ImageDraw, ImageEnhance

from boards.base_board import BoardBase
from boards.builtins._external_fetch import DEFAULT_HEADERS, fetch_json
from boards.builtins._team import current_season_id, preferred_team_abbrev

from . import __board_name__, __description__, __version__

debug = logging.getLogger("scoreboard")

SCHEDULE_URL = "https://api-web.nhle.com/v1/club-schedule-season/{abbrev}/{season}"
CACHE_DIR = "assets/logos/winter_classic"
SCHEDULE_TTL = 6 * 3600
RETRY_AFTER = 600
FRAME_SECONDS = 0.15

ICE = (120, 190, 240)
GOLD = (225, 195, 140)
WHITE = (255, 255, 255)

# Parts of the primary logo, as fractions of its width and height.
NHL_SHIELD = [(0.13, 0.04), (0.40, 0.04), (0.40, 0.205), (0.287, 0.308), (0.13, 0.26)]
LETTERING_BOX = (0.02, 0.247, 0.96, 0.603)
# Slivers of "CLASSIC", the red rocks and the badge's border that fall inside that box.
LETTERING_ERASE = [(0.245, 0.588, 0.80, 0.70), (0.83, 0.565, 1.0, 0.70), (0.925, 0.20, 1.0, 0.42)]

# The pixel font's 9 reads like a "q" at this size, so the digits are drawn here (5x7).
DIGITS = {
    "0": "01110 10001 10001 10001 10001 10001 01110",
    "1": "00100 01100 00100 00100 00100 00100 01110",
    "2": "01110 10001 00001 00110 01000 10000 11111",
    "3": "11110 00001 00001 01110 00001 00001 11110",
    "4": "00010 00110 01010 10010 11111 00010 00010",
    "5": "11111 10000 11110 00001 00001 10001 01110",
    "6": "00110 01000 10000 11110 10001 10001 01110",
    "7": "11111 00001 00010 00100 01000 01000 01000",
    "8": "01110 10001 10001 01110 10001 10001 01110",
    "9": "01110 10001 10001 01111 00001 00010 01100",
    ":": "0 0 1 0 1 0 0",
}


def find_winter_classic(games):
    """The Winter Classic in a club schedule, as a dict, or None."""
    for game in games or []:
        event = game.get("specialEvent") or {}
        if "winter classic" not in (event.get("name") or {}).get("default", "").lower():
            continue
        try:
            start = datetime.strptime(game["startTimeUTC"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        return {
            "start": start,
            "state": game.get("gameState", ""),
            "away": (game.get("awayTeam") or {}).get("abbrev", ""),
            "home": (game.get("homeTeam") or {}).get("abbrev", ""),
            "matchup_url": (event.get("lightLogoUrl") or {}).get("default"),
        }
    return None


class WinterClassicBoard(BoardBase):
    def __init__(self, data, matrix, sleepEvent):
        super().__init__(data, matrix, sleepEvent)

        self.board_name = __board_name__
        self.board_version = __version__
        self.board_description = __description__

        self.duration = max(2, int(self.get_config_value("duration", 8)))
        self.logo_url = self.get_config_value("logo_url", "")
        self.logo_season = str(self.get_config_value("logo_season", ""))
        self.font = data.config.layout.font

        self.game = None
        self.game_checked = None
        self.images = {}
        self.image_failed = {}
        self.snow = [(random.randrange(64), random.randrange(32), random.choice((0.5, 1.0))) for _ in range(14)]

    def render(self):
        try:
            self._render_inner()
        except Exception as e:
            debug.error(f"WinterClassicBoard: render failed: {e}", exc_info=True)

    def _render_inner(self):
        season = current_season_id(self.data)
        game = self._find_game(season)
        now = datetime.now(timezone.utc)
        if not game or now >= game["start"] or game["state"] in ("LIVE", "CRIT", "OFF", "FINAL"):
            self.sleepEvent.wait(0.1)
            return

        start = game["start"].astimezone()
        days = (start.date() - now.astimezone().date()).days
        lettering, badge = self._logo_parts(season)
        matchup = self._matchup(season, game["matchup_url"])

        screens = [self._lettering_screen(lettering, start, days)]
        if badge:
            screens.append(self._badge_screen(badge, start, days))
        if matchup:
            screens.append(self._matchup_screen(matchup, game))

        for screen in screens:
            if self._show(screen):
                return

    # ── Data ────────────────────────────────────────────────────────────────

    def _find_game(self, season):
        abbrev = preferred_team_abbrev(self.data)
        if not abbrev or not season:
            return None
        key = (abbrev, season)
        if self.game_checked:
            checked_key, checked_at, ok = self.game_checked
            if checked_key == key and time.monotonic() - checked_at < (SCHEDULE_TTL if ok else RETRY_AFTER):
                return self.game

        payload = fetch_json(SCHEDULE_URL.format(abbrev=abbrev, season=season))
        if payload is not None:
            self.game = find_winter_classic(payload.get("games"))
        elif self.game_checked and self.game_checked[0] != key:
            self.game = None
        self.game_checked = (key, time.monotonic(), payload is not None)
        return self.game

    def _cached_image(self, name, url, load):
        """An image from memory, then disk, then the network. None if unavailable."""
        if name in self.images:
            return self.images[name]
        path = os.path.join(CACHE_DIR, name)
        try:
            if not os.path.exists(path):
                if not url or time.monotonic() - self.image_failed.get(name, -RETRY_AFTER) < RETRY_AFTER:
                    return None
                os.makedirs(CACHE_DIR, exist_ok=True)
                load(url).save(path)
            self.images[name] = Image.open(path).convert("RGBA")
        except Exception as e:
            self.image_failed[name] = time.monotonic()
            debug.warning(f"WinterClassicBoard: could not load {name}: {e}")
            return None
        return self.images[name]

    @staticmethod
    def _download_png(url):
        response = requests.get(url, headers=DEFAULT_HEADERS, timeout=15)
        response.raise_for_status()
        return Image.open(BytesIO(response.content)).convert("RGBA")

    @staticmethod
    def _download_svg(url):
        # Imported here so a missing cairo library only costs the matchup screen.
        import cairosvg

        out = BytesIO()
        cairosvg.svg2png(url=url, write_to=out, output_width=1116)
        return Image.open(out).convert("RGBA")

    def _logo_parts(self, season):
        """The lettering and the whole badge, or (None, None) without this season's logo."""
        if season != self.logo_season:
            return None, None
        logo = self._cached_image(f"{season}_logo.png", self.logo_url, self._download_png)
        if logo is None:
            return None, None
        w, h = logo.size
        clean = logo.copy()
        ImageDraw.Draw(clean).polygon([(w * x, h * y) for x, y in NHL_SHIELD], fill=(0, 0, 0, 0))
        for x0, y0, x1, y1 in LETTERING_ERASE:
            ImageDraw.Draw(clean).rectangle([w * x0, h * y0, w * x1, h * y1], fill=(0, 0, 0, 0))
        left, top, right, bottom = LETTERING_BOX
        lettering = clean.crop((int(w * left), int(h * top), int(w * right), int(h * bottom)))
        return lettering, logo

    def _matchup(self, season, url):
        return self._cached_image(f"{season}_matchup.png", url, self._download_svg)

    # ── Drawing (everything is laid out on a 64x32 grid) ────────────────────

    @property
    def scale(self):
        return max(1, min(self.matrix.width // 64, self.matrix.height // 32))

    def _art(self, image, box, sharpness):
        """Shrink artwork to fit a box given in 64x32 units, boosted to read on LEDs."""
        art = image.copy()
        art.thumbnail((box[0] * self.scale, box[1] * self.scale), Image.LANCZOS)
        rgb = ImageEnhance.Color(art.convert("RGB")).enhance(1.25)
        rgb = ImageEnhance.Sharpness(rgb).enhance(sharpness)
        out = Image.new("RGBA", art.size, (0, 0, 0, 0))
        out.paste(rgb, (0, 0), art.getchannel("A"))
        return out

    def _layer(self):
        layer = Image.new("RGBA", (64, 32), (0, 0, 0, 0))
        draw = ImageDraw.Draw(layer)
        draw.fontmode = "1"
        return layer, draw

    def _center(self, draw, x0, x1, y, text, fill):
        width = int(draw.textlength(text, font=self.font))
        draw.text((x0 + (x1 - x0 - width + 1) // 2, y), text, font=self.font, fill=fill)

    @staticmethod
    def _number_width(text, size):
        return sum((len(DIGITS[c].split()[0]) + 1) * size for c in text) - size

    @staticmethod
    def _number(draw, x, y, text, size, fill):
        for char in text:
            rows = DIGITS[char].split()
            for row, bits in enumerate(rows):
                for col, bit in enumerate(bits):
                    if bit == "1":
                        left, top = x + col * size, y + row * size
                        draw.rectangle([left, top, left + size - 1, top + size - 1], fill=fill)
            x += (len(rows[0]) + 1) * size

    def _compose(self, art, layer):
        """Join artwork (panel resolution) and a 64x32 text layer. art is (image, x, y) in 64x32 units."""
        s = self.scale
        frame = Image.new("RGBA", (64 * s, 32 * s), (0, 0, 0, 0))
        for image, x, y in art:
            frame.alpha_composite(image, (x * s, y * s))
        frame.alpha_composite(layer.resize(frame.size, Image.NEAREST))
        return frame

    def _lettering_screen(self, lettering, start, days):
        layer, draw = self._layer()
        art = []
        if lettering:
            image = self._art(lettering, (64, 23), 2.4)
            art.append((image, (64 - image.width // self.scale) // 2, 0))
        else:
            self._center(draw, 0, 64, 4, "WINTER", WHITE)
            self._center(draw, 0, 64, 13, "CLASSIC", GOLD)

        if days == 0:
            clock = start.strftime(self.data.config.time_format).lstrip("0")
            self._center(draw, 0, 64, 24, f"TODAY {clock}", GOLD)
        else:
            number = str(days)
            word = "DAY" if days == 1 else "DAYS"
            number_width = self._number_width(number, 1)
            x = (64 - (number_width + 4 + int(draw.textlength(word, font=self.font)))) // 2
            self._number(draw, x, 24, number, 1, ICE)
            draw.text((x + number_width + 4, 24), word, font=self.font, fill=ICE)
        return self._compose(art, layer)

    def _badge_screen(self, badge, start, days):
        layer, draw = self._layer()
        image = self._art(badge, (32, 32), 1.8)
        if days == 0:
            seconds = max(0, int((start - datetime.now(timezone.utc)).total_seconds()))
            # Round up so the last minute doesn't read 0:00.
            hours, minutes = divmod((seconds + 59) // 60, 60)
            number, label, when = f"{hours}:{minutes:02d}", "TO GO", "TODAY"
        else:
            number = str(days)
            label, when = ("DAY" if days == 1 else "DAYS"), start.strftime("%b %-d").upper()
        self._number(draw, 33 + (31 - self._number_width(number, 2 if days else 1)) // 2, 1 if days else 4,
                     number, 2 if days else 1, WHITE)
        self._center(draw, 33, 64, 16, label, ICE)
        self._center(draw, 33, 64, 24, when, GOLD)
        return self._compose([(image, 0, 0)], layer)

    def _matchup_screen(self, matchup, game):
        layer, draw = self._layer()
        image = self._art(matchup, (64, 32), 2.0)
        draw.text((0, 24), game["away"], font=self.font, fill=WHITE)
        draw.text((64 - int(draw.textlength(game["home"], font=self.font)), 24), game["home"], font=self.font,
                  fill=WHITE)
        s = self.scale
        return self._compose([(image, 0, (32 - image.height // s) // 2)], layer)

    def _show(self, screen):
        """Hold a screen with snow falling behind it. True if the board was interrupted."""
        s = self.scale
        x0 = (self.matrix.width - 64 * s) // 2
        y0 = (self.matrix.height - 32 * s) // 2
        for _ in range(int(self.duration / FRAME_SECONDS)):
            frame = Image.new("RGBA", screen.size, (0, 0, 0, 255))
            draw = ImageDraw.Draw(frame)
            self.snow = [((x + random.choice((0, 0, 0, 1, -1))) % 64, (y + speed * 0.5) % 32, speed)
                         for x, y, speed in self.snow]
            for x, y, speed in self.snow:
                shade = (90, 110, 140) if speed < 1 else (140, 165, 200)
                draw.rectangle([x * s, int(y) * s, x * s + s - 1, int(y) * s + s - 1], fill=shade)
            frame.alpha_composite(screen)

            self.matrix.clear()
            self.matrix.draw_image((x0, y0), frame)
            self.matrix.render()
            if self.sleepEvent.wait(FRAME_SECONDS):
                return True
        return False
