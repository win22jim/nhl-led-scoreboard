"""The hockey penalty screen, referee and all, filled in for a basketball foul."""

from renderer.penalty import PenaltyRenderer


def _rgb(value):
    return {"r": int(value[0:2], 16), "g": int(value[2:4], 16), "b": int(value[4:6], 16)}


class FoulRenderer(PenaltyRenderer):
    TITLE = "FOUL"

    def __init__(self, data, matrix, sleepEvent, popup):
        # Deliberately not the hockey __init__: it reads an NHL team and clears
        # sleepEvent, which would drop a pending interrupt
        try:
            background = _rgb(popup.color)
        except (ValueError, IndexError):
            background = {"r": 60, "g": 60, "b": 60}
        light = 0.299 * background["r"] + 0.587 * background["g"] + 0.114 * background["b"] > 160
        self.team_bg_color = background
        self.team_txt_color = _rgb("000000" if light else "ffffff")
        self.teamAbbrev = popup.team
        self.player = {"sweaterNumber": popup.number, "lastName": {"default": popup.name}}
        self.periodTime = popup.clock
        self.big = popup.big
        self.severity = popup.label
        self.rotation_rate = 5
        self.disable_animation = data.config.disable_penalty_animation
        self.matrix = matrix
        self.layout = data.config.config.layout.get_board_layout("penalty")
        self.sleepEvent = sleepEvent

    def minutes_text(self):
        return self.big
