"""Keeps track of one team's games, polling only as often as the moment needs."""

import logging
import time
from datetime import datetime, timedelta, timezone

from basketball import espn

debug = logging.getLogger("scoreboard")

SCHEDULE_TTL = 6 * 3600
SCHEDULE_RETRY = 300
LIVE_POLL = 10
RECORD_DELAY = 120  # after a final, how long until the record includes it
STALE_AFTER = 180  # don't hold the screen on a score we can no longer refresh
GAME_WINDOW = timedelta(hours=5)


class Tracker:
    def __init__(self, team):
        self.team = team.upper()
        self._schedule = []
        self.info = espn.TeamInfo()
        self._schedule_due = 0.0
        self._updates = {}  # game id -> newest scoreboard version
        self._scoreboard = []  # every game on the day last polled
        self._polled = 0.0
        self._updated = 0.0

    def games(self):
        """The season in date order, with anything newer from the scoreboard."""
        if time.monotonic() >= self._schedule_due:
            fetched = espn.fetch_schedule(self.team)
            if fetched is None:
                debug.warning(f"NBA: couldn't load the {self.team} schedule")
                self._schedule_due = time.monotonic() + SCHEDULE_RETRY
            else:
                games, self.info = fetched
                self._schedule = sorted(games, key=lambda g: g.start)
                self._schedule_due = time.monotonic() + SCHEDULE_TTL
        return [self._updates.get(g.id, g) for g in self._schedule]

    def refresh(self):
        """Poll the scoreboard while a game could be in progress."""
        now = datetime.now(timezone.utc)
        for game in self.games():
            if game.state == "post" or not game.start - timedelta(minutes=1) <= now <= game.start + GAME_WINDOW:
                continue
            if time.monotonic() - self._polled < LIVE_POLL:
                return
            self._polled = time.monotonic()
            scoreboard = espn.fetch_scoreboard(game.start)
            if scoreboard:
                self._scoreboard = scoreboard
            for latest in scoreboard or []:
                if latest.id == game.id:
                    if latest.state == "post":
                        # Reload soon, for the new record
                        self._schedule_due = min(self._schedule_due, time.monotonic() + RECORD_DELAY)
                    self._updates[game.id] = latest
                    self._updated = time.monotonic()
            return

    def live_game(self):
        self.refresh()
        if time.monotonic() - self._updated > STALE_AFTER:
            return None
        return next((g for g in self.games() if g.state == "in"), None)

    def other_games(self, game_id):
        """The rest of the league's games on the same day."""
        return [g for g in self._scoreboard if g.id != game_id]

    def game(self, game_id):
        return next((g for g in self.games() if g.id == game_id), None)

    def today(self):
        day = datetime.now().astimezone().date()
        return next((g for g in self.games() if g.start.astimezone().date() == day), None)

    def last_result(self):
        return next((g for g in reversed(self.games()) if g.is_final), None)

    def next_game(self):
        now = datetime.now(timezone.utc)
        return next((g for g in self.games() if g.state == "pre" and g.start > now), None)


_trackers = {}


def tracker_for(team):
    """One shared tracker per team, so the board and takeover share their data."""
    key = team.upper()
    if key not in _trackers:
        _trackers[key] = Tracker(key)
    return _trackers[key]
