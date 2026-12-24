"""NBA board for the rotation: the live or upcoming game, else the last result and the next one."""

import logging

from basketball.screen import draw_summary, logo, show_game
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
        self.team = str(self.get_config_value("team", "UTAH")).upper()
        self.scroll_speed = self.get_config_value("scroll_speed", 0.1)
        self.rotation_rate = self.get_config_value("rotation_rate", 5)

    def render(self):
        try:
            self._render_inner()
        except Exception as e:
            debug.error(f"NBABoard: render failed: {e}", exc_info=True)

    def _render_inner(self):
        tracker = tracker_for(self.team)
        live = tracker.live_game()
        game = live or tracker.today()
        if game:
            show_game(self.data, self.matrix, game)
            if self.sleepEvent.wait(self.duration) or live:
                return
        self._summary(tracker)

    def _summary(self, tracker):
        """Logo on the right, with the record, last game and next game scrolling up beside it."""
        last, upcoming = tracker.last_result(), tracker.next_game()
        if not (last or upcoming):
            self.sleepEvent.wait(0.1)
            return
        column = draw_summary(
            self.team, tracker.info, last, upcoming, self.data.config.layout.font, self.data.config.time_format
        )
        # The whole logo, in the space the column leaves free
        size = min(self.matrix.height, self.matrix.width - column.width)
        team_logo = logo(self.team, 1, size)

        def draw(offset):
            self.matrix.clear()
            if team_logo:
                x = self.matrix.width - (size + team_logo.width) // 2
                self.matrix.draw_image((x, (self.matrix.height - team_logo.height) // 2), team_logo)
            self.matrix.draw_image((0, offset), column)
            self.matrix.render()

        draw(0)
        if self.sleepEvent.wait(self.rotation_rate):
            return
        for offset in range(-1, self.matrix.height - column.height - 1, -1):
            draw(offset)
            if self.sleepEvent.wait(self.scroll_speed):
                return
        self.sleepEvent.wait(self.rotation_rate)
