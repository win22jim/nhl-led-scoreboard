"""NBA board for the rotation: the live or upcoming game, else the last result and the next one."""

import logging

from basketball.screen import show_game
from basketball.tracker import tracker_for
from boards.base_board import BoardBase

from . import __board_name__, __description__, __version__

debug = logging.getLogger("scoreboard")


class NBABoard(BoardBase):
    def __init__(self, data, matrix, sleepEvent):
        super().__init__(data, matrix, sleepEvent)

        self.board_name = __board_name__
        self.board_version = __version__
        self.board_description = __description__

        self.duration = max(2, int(self.get_config_value("duration", 8)))
        self.team = str(self.get_config_value("team", "UTAH"))

    def render(self):
        try:
            self._render_inner()
        except Exception as e:
            debug.error(f"NBABoard: render failed: {e}", exc_info=True)

    def _render_inner(self):
        tracker = tracker_for(self.team)
        live = tracker.live_game()
        today = tracker.today()
        if live:
            games = [live]
        elif today:
            games = [today]
        else:
            games = [g for g in (tracker.last_result(), tracker.next_game()) if g]

        if not games:
            self.sleepEvent.wait(0.1)
            return
        for game in games:
            show_game(self.data, self.matrix, game)
            if self.sleepEvent.wait(self.duration):
                return
