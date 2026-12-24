"""
Picks the plays worth a popup out of ESPN's play-by-play.

Free throws, the fouls that change a game, coach's challenges and late
go-ahead baskets. Ordinary baskets and fouls are left to the score screen.
"""

import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from basketball import espn
from boards.builtins._external_fetch import fetch_json

debug = logging.getLogger("scoreboard")

POLL = 5
FRESH = 90  # seconds; anything older is old news, not a popup
MAX_PER_POLL = 4
FOUL_OUT = 6
FOUL_TROUBLE = (4, 5)  # shown for the followed team only
CLUTCH_SECONDS = 120


@dataclass
class Popup:
    team: str
    title: str
    name: str = ""
    detail: str = ""
    marks: list = field(default_factory=list)  # free throws: True, False or None (still to come)


def _clock_seconds(clock):
    """ "4:12" or "23.9" as seconds, or None."""
    try:
        minutes, _, seconds = clock.rpartition(":")
        return int(minutes or 0) * 60 + float(seconds)
    except (AttributeError, ValueError):
        return None


def _age(play):
    try:
        when = datetime.strptime(play["wallclock"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (KeyError, ValueError):
        return 0
    return (datetime.now(timezone.utc) - when).total_seconds()


def _roster(summary):
    """Team abbreviations by id, and each player's name and foul count."""
    teams, players = {}, {}
    for block in (summary.get("boxscore") or {}).get("players") or []:
        team = block.get("team") or {}
        teams[str(team.get("id"))] = team.get("abbreviation", "")
        for group in block.get("statistics") or []:
            keys = group.get("keys") or []
            for entry in group.get("athletes") or []:
                athlete = entry.get("athlete") or {}
                stats = entry.get("stats") or []
                try:
                    fouls = int(stats[keys.index("fouls")])
                except (ValueError, IndexError, TypeError):
                    fouls = 0
                full = athlete.get("displayName", "")
                players[str(athlete.get("id"))] = {
                    "name": full.partition(" ")[2] or full,
                    "fouls": fouls,
                }
    return teams, players


class PlayWatcher:
    """Turns the plays that arrive during one game into popups, each one once."""

    def __init__(self, game_id, team):
        self.game_id = game_id
        self.team = team.upper()
        self._seen = None  # play ids; None until the first reply sets the starting point
        self._trips = {}  # free throw trip -> marks
        self._fouls = set()  # (player id, foul count) already announced
        self._polled = 0.0

    def poll(self):
        if time.monotonic() - self._polled < POLL:
            return []
        self._polled = time.monotonic()
        summary = fetch_json(f"{espn.BASE_URL}/summary?event={self.game_id}", timeout=5, attempts=1)
        if not summary:
            return []
        try:
            return self.read(summary)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as e:
            debug.warning(f"NBA: couldn't read the play-by-play: {e}")
            return []

    def read(self, summary):
        plays = summary.get("plays") or []
        if self._seen is None:
            self._seen = {p.get("id") for p in plays}
            return []
        new = [p for p in plays if p.get("id") not in self._seen]
        if not new:
            return []
        self._seen.update(p.get("id") for p in new)

        teams, players = _roster(summary)
        popups, trips = [], {}
        for play in new:
            if _age(play) > FRESH:
                continue
            popup = self._popup(play, plays, teams, players, trips)
            if popup:
                popups.append(popup)
        return popups[-MAX_PER_POLL:]

    def _popup(self, play, plays, teams, players, trips):
        kind = (play.get("type") or {}).get("text", "")
        team = teams.get(str((play.get("team") or {}).get("id")), "")
        athletes = play.get("participants") or []
        athlete_id = str(athletes[0]["athlete"]["id"]) if athletes else ""
        player = players.get(athlete_id, {})
        label = player.get("name", "")

        if kind.startswith("Free Throw"):
            return self._free_throw(play, kind, team, athlete_id, label, trips)
        if not team:
            return None
        if "Challenge" in kind:
            result = "OVERTURNED" if "Overturned" in kind else ""
            result = result or ("CALL STANDS" if "Stands" in kind or "Supported" in kind else "UNDER REVIEW")
            return Popup(team, "CHALLENGE", detail=result)
        if kind == "Ejection":
            return Popup(team, "EJECTED", label)
        if "Flagrant" in kind:
            return Popup(team, f"FLAGRANT {kind.split()[-1]}", label)
        if "Technical" in kind:
            title = "DOUBLE TECH" if "Double" in kind else "TECHNICAL"
            return Popup(team, title, label, "FOUL")
        if kind.endswith("Foul"):  # "Offensive Foul Turnover" repeats "Offensive Foul"
            fouls = player.get("fouls", 0)
            if (athlete_id, fouls) in self._fouls:  # the box score can trail the plays
                return None
            self._fouls.add((athlete_id, fouls))
            if fouls >= FOUL_OUT:
                return Popup(team, "FOULED OUT", label)
            if fouls in FOUL_TROUBLE and team == self.team:
                return Popup(team, "FOUL TROUBLE", label, f"{fouls} FOULS")
            return None
        if play.get("scoringPlay") and self._go_ahead(play, plays):
            return Popup(team, "GO AHEAD!", label, f"{play['awayScore']}-{play['homeScore']}")
        return None

    def _free_throw(self, play, kind, team, athlete_id, label, trips):
        match = re.search(r"(\d) of (\d)", kind)
        attempt, total = (int(match[1]), int(match[2])) if match else (1, 1)
        if not team or not 1 <= attempt <= total:
            return None
        flavour = "TECH" if "Technical" in kind else "FLAGRANT" if "Flagrant" in kind else ""
        period, clock = (play.get("period") or {}).get("number"), (play.get("clock") or {}).get("displayValue")
        key = (period, clock, athlete_id, flavour)
        marks = self._trips.setdefault(key, [None] * total)
        marks[attempt - 1] = bool(play.get("scoringPlay"))
        # Attempts that arrive together share one popup
        if key in trips:
            trips[key].marks = list(marks)
            return None
        title = f"{flavour} FREE THROW" if flavour == "TECH" else "FREE THROWS"
        trips[key] = Popup(team, title, label, marks=list(marks))
        return trips[key]

    def _go_ahead(self, play, plays):
        """A basket in the last two minutes that puts the scorer's side in front."""
        seconds = _clock_seconds((play.get("clock") or {}).get("displayValue"))
        if (play.get("period") or {}).get("number", 0) < 4 or seconds is None or seconds > CLUTCH_SECONDS:
            return False
        index = plays.index(play)
        if index == 0:
            return False
        before, after = plays[index - 1], play
        lead_before = before["homeScore"] - before["awayScore"]
        lead_after = after["homeScore"] - after["awayScore"]
        return (lead_after > 0 and lead_before <= 0) or (lead_after < 0 and lead_before >= 0)
