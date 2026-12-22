"""
Live shootout screen: one row per team showing every attempt taken.

Drawn on a 64x32 canvas and scaled up by whole pixels for larger panels, so it
stays crisp without a separate layout per matrix size.
"""

from types import SimpleNamespace

from PIL import Image, ImageDraw

from renderer.goal import GoalRenderer

BASE_WIDTH, BASE_HEIGHT = 64, 32
ROUNDS = 3  # attempts per team before sudden death
MAX_MARKERS = 5  # sudden death scrolls once a row is full
SCORER_SECONDS = 6

_GOAL = (50, 255, 50)
_MISS = (255, 50, 50)
_PENDING = (90, 90, 90)
_WHITE = (255, 255, 255)


def draw_shootout(attempts, away, home, font, hide_latest=False):
    """
    Build the shootout frame.

    Args:
        attempts: ordered list of ("away" | "home", scored, shooter) tuples
        away, home: (abbrev, background_rgb, text_rgb)
        font: the scoreboard's small pixel font
        hide_latest: leave out the newest marker (used to blink it)
    """
    image = Image.new("RGBA", (BASE_WIDTH, BASE_HEIGHT), (0, 0, 0, 255))
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"  # no anti-aliasing on an LED matrix

    by_side = {side: [scored for s, scored, _ in attempts if s == side] for side in ("away", "home")}
    rounds = max(ROUNDS, len(by_side["away"]), len(by_side["home"]))
    # In sudden death the round number replaces the plain title
    title = f"SO ROUND {rounds}" if rounds > ROUNDS else "SHOOTOUT"
    draw.text(((BASE_WIDTH - int(draw.textlength(title, font=font))) // 2, 1), title, fill=_WHITE, font=font)
    first = max(0, rounds - MAX_MARKERS)
    latest_side = attempts[-1][0] if attempts else None

    for side, (abbrev, background, text_color), top in (("away", away, 11), ("home", home, 22)):
        draw.rectangle([0, top, 16, top + 8], fill=background)
        draw.text((1, top + 1), abbrev, fill=text_color, font=font)

        taken = by_side[side]
        for slot, index in enumerate(range(first, min(rounds, first + MAX_MARKERS))):
            x, y = 19 + slot * 7, top + 2
            hidden = hide_latest and side == latest_side and index == len(taken) - 1
            if index >= len(taken) or hidden:
                draw.rectangle([x, y, x + 4, y + 4], outline=_PENDING)
            elif taken[index]:
                draw.rectangle([x, y, x + 4, y + 4], fill=_GOAL)
            else:
                draw.line([x, y, x + 4, y + 4], fill=_MISS)
                draw.line([x, y + 4, x + 4, y], fill=_MISS)

        goals = str(sum(taken))
        draw.text((BASE_WIDTH - int(draw.textlength(goals, font=font)), top + 1), goals, fill=_WHITE, font=font)

    return image


class ShootoutRenderer:
    def __init__(self, data, matrix, sleepEvent, scoreboard):
        self.data = data
        self.matrix = matrix
        self.sleepEvent = sleepEvent
        self.scoreboard = scoreboard
        self.font = data.config.layout.font
        self.team_colors = data.config.team_colors

    def _team(self, team):
        background = self.team_colors.color(f"{team.id}.primary")
        text = self.team_colors.color(f"{team.id}.text")
        return (
            team.abbrev,
            (background["r"], background["g"], background["b"]),
            (text["r"], text["g"], text["b"]),
        )

    def _show(self, hide_latest=False):
        frame = draw_shootout(
            self.scoreboard.shootout_attempts,
            self._team(self.scoreboard.away_team),
            self._team(self.scoreboard.home_team),
            self.font,
            hide_latest,
        )
        scale = max(1, min(self.matrix.width // BASE_WIDTH, self.matrix.height // BASE_HEIGHT))
        frame = frame.resize((BASE_WIDTH * scale, BASE_HEIGHT * scale), Image.NEAREST)
        self.matrix.clear()
        self.matrix.draw_image(((self.matrix.width - frame.width) // 2, (self.matrix.height - frame.height) // 2), frame)
        self.matrix.render()

    def _show_scorer(self, side, shooter):
        """The same player card as a regular goal."""
        team = self.scoreboard.away_team if side == "away" else self.scoreboard.home_team
        goal = SimpleNamespace(period="SO", periodTime="", scorer={"info": shooter}, assists=[])
        card = GoalRenderer(
            self.data, self.matrix, self.sleepEvent,
            SimpleNamespace(id=team.id, abbrev=team.abbrev, goal_plays=[goal]),
        )
        card.header = "SHOOTOUT GOAL"
        self.matrix.clear()
        card.draw_scorer()
        self.matrix.render()
        self.sleepEvent.wait(SCORER_SECONDS)

    def render(self, seen=None):
        """
        Draw the current state.

        seen is how many attempts were already on screen. Anything newer gets the
        scorer's card (goals only) and then blinks on the board. None skips both,
        so joining a shootout part way through doesn't replay it.
        """
        attempts = self.scoreboard.shootout_attempts
        new = attempts[seen:] if seen is not None else []
        for side, scored, shooter in new:
            if scored and shooter and not self.sleepEvent.is_set():
                self._show_scorer(side, shooter)
        if new:
            for _ in range(3):
                if self.sleepEvent.is_set():
                    break
                self._show(hide_latest=True)
                self.sleepEvent.wait(0.3)
                self._show()
                self.sleepEvent.wait(0.3)
        self._show()
