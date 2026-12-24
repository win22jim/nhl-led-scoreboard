"""
Hands the whole screen to a live NBA game.

The NHL comes first: this never runs while a preferred NHL team is playing,
and gives the screen back as soon as one starts.

Halftime works like a hockey intermission: around the score, the rest of the
day's NBA games and then the intermission boards.
"""

import logging
import time

from basketball.foul import FoulRenderer
from basketball.plays import PlayWatcher
from basketball.screen import show_game, show_popup
from basketball.tracker import tracker_for

debug = logging.getLogger("scoreboard")

REDRAW = 5
NHL_CHECK = 30
FINAL_HOLD = 60
POPUP_HOLD = 4
# Free throws stay up until the last shot: shots are often 30 seconds apart
SHOT_POLL = 2
SHOT_POLLS = 60  # give up after two minutes without the last shot
SHOTS_HOLD = 5
HALFTIME_SCORE_HOLD = 10
TICKER_HOLD = 5
HALFTIME = "STATUS_HALFTIME"


def settings(data):
    """The user's "nba" board config, or None if basketball isn't set up."""
    return getattr(data.config, "_boards_raw", {}).get("nba")


def nhl_is_live(data):
    """True while the NHL game being followed today is in progress."""
    if data.is_nhl_offday() or (data.is_pref_team_offday() and not data.is_finals_game_day()):
        return False
    data.refresh_overview()
    overview = getattr(data, "overview", None) or {}
    return overview.get("gameState") in ("LIVE", "CRIT")


def _interrupted(data, sleepEvent):
    """Something the board rotation handles is waiting."""
    return (
        sleepEvent.is_set() or data.pb_trigger or data.mqtt_trigger
        or data.wx_alert_interrupt or data.screensaver
    )


class _NhlWatch:
    """Looks for a live NHL game, no more than every NHL_CHECK seconds."""

    def __init__(self, data):
        self.data = data
        self.checked = time.monotonic()

    def started(self):
        if time.monotonic() - self.checked < NHL_CHECK:
            return False
        self.checked = time.monotonic()
        if not nhl_is_live(self.data):
            return False
        debug.info("NBA takeover: NHL game is live, handing back the screen")
        return True


def _halftime(data, matrix, sleepEvent, tracker, game_id, boards, nhl):
    """
    One pass through the other NBA games and the intermission boards, ending
    early once play resumes.

    Returns True for a live NHL game, False for anything else the rotation has
    to handle, and None to carry on with the takeover.
    """

    def ticker(index, other):
        show_game(data, matrix, other, (index, len(others)))
        sleepEvent.wait(TICKER_HOLD)

    others = tracker.other_games(game_id)
    steps = [lambda i=i, other=other: ticker(i, other) for i, other in enumerate(others)]
    for step in steps + list(boards):
        if _interrupted(data, sleepEvent):
            return False
        if nhl.started():
            return True
        game = tracker.live_game()
        if game is None or game.status != HALFTIME:
            break
        step()
    return None


def _popups(data, matrix, sleepEvent, watcher, nhl):
    """
    Show whatever just happened.

    Returns True for a live NHL game, False for anything else the rotation has
    to handle, and None to carry on with the takeover.
    """
    queue = list(watcher.poll())
    while queue:
        if _interrupted(data, sleepEvent):
            return False
        popup = queue.pop(0)
        if popup.foul:
            FoulRenderer(data, matrix, sleepEvent, popup).render()
            continue
        show_popup(data, matrix, popup)
        if not popup.marks:
            sleepEvent.wait(POPUP_HOLD)
            continue
        for _ in range(SHOT_POLLS):
            if not popup.shooting:
                break
            sleepEvent.wait(SHOT_POLL)
            if _interrupted(data, sleepEvent):
                return False
            if nhl.started():
                return True
            for later in watcher.poll(SHOT_POLL):
                if later.trip == popup.trip:
                    popup = later
                    show_popup(data, matrix, popup)
                else:
                    queue.append(later)
            if any(p.marks for p in queue):  # someone else is at the line: this trip is over
                break
        sleepEvent.wait(SHOTS_HOLD)
    return None


def run(data, matrix, sleepEvent, boards=()):
    """
    Show the live game until it ends. `boards` are callables that each show one
    intermission board, for halftime.

    Returns True when it stopped because an NHL game went live, so the caller
    can leave its rotation straight away. Returns False otherwise.
    """
    config = settings(data)
    if config is None or not config.get("takeover", True) or not data.config.live_mode:
        return False
    if _interrupted(data, sleepEvent):
        return False
    tracker = tracker_for(config.get("team", "UTAH"))
    game = tracker.live_game()
    if game is None or nhl_is_live(data):
        return False

    debug.info(f"NBA takeover: {game.away.abbrev} at {game.home.abbrev}")
    screensaver_blocked = data.screensaver_livegame
    data.screensaver_livegame = True
    nhl = _NhlWatch(data)
    watcher = PlayWatcher(game.id, config.get("team", "UTAH")) if config.get("popups", True) else None
    try:
        while game is not None:
            if _interrupted(data, sleepEvent):
                return False
            if watcher:
                result = _popups(data, matrix, sleepEvent, watcher, nhl)
                if result is not None:
                    return result
            show_game(data, matrix, game)
            if game.status == HALFTIME:
                sleepEvent.wait(HALFTIME_SCORE_HOLD)
                result = _halftime(data, matrix, sleepEvent, tracker, game.id, boards, nhl)
                if result is not None:
                    return result
            else:
                sleepEvent.wait(REDRAW)
            if nhl.started():
                return True
            game_id, game = game.id, tracker.live_game()

        final = tracker.game(game_id)
        if final is not None and final.is_final and not _interrupted(data, sleepEvent):
            show_game(data, matrix, final)
            sleepEvent.wait(FINAL_HOLD)
        return False
    finally:
        data.screensaver_livegame = screensaver_blocked
