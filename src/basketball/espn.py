"""Parsing and fetching for ESPN's public (undocumented) NBA API."""

from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from boards.builtins._external_fetch import fetch_json

BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba"
LOGO_URL = "https://a.espncdn.com/i/teamlogos/nba/500-dark/{abbrev}.png"
# ESPN files a game under its US Eastern date
ESPN_ZONE = ZoneInfo("America/New_York")


@dataclass
class Team:
    abbrev: str
    score: int


@dataclass
class TeamInfo:
    record: str = ""  # e.g. "8-23"
    color: str = ""  # hex, without the "#"


@dataclass
class Game:
    id: str
    start: datetime
    state: str  # "pre", "in" or "post"
    status: str  # e.g. "STATUS_HALFTIME"
    period: int
    clock: str
    away: Team
    home: Team

    @property
    def is_final(self):
        return self.state == "post" and self.status.startswith("STATUS_FINAL")

    @property
    def period_label(self):
        if self.period <= 4:
            return f"Q{self.period}"
        extra = self.period - 4
        return "OT" if extra == 1 else f"{extra}OT"


def _score(value):
    """The schedule wraps scores in an object; the scoreboard sends a string."""
    if isinstance(value, dict):
        value = value.get("value")
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def parse_event(event):
    """One schedule or scoreboard event as a Game, or None if it is unusable."""
    try:
        competition = event["competitions"][0]
        status = competition.get("status") or event["status"]
        sides = {c["homeAway"]: c for c in competition["competitors"]}
        teams = {
            side: Team(c["team"]["abbreviation"], _score(c.get("score")))
            for side, c in sides.items()
        }
        start = datetime.strptime(event["date"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)
        return Game(
            id=str(event["id"]),
            start=start,
            state=status["type"]["state"],
            status=status["type"]["name"],
            period=int(status.get("period") or 0),
            clock=status.get("displayClock", ""),
            away=teams["away"],
            home=teams["home"],
        )
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def _events(payload):
    if payload is None:
        return None
    return [game for game in map(parse_event, payload.get("events") or []) if game]


def fetch_schedule(team):
    """The team's season and record as (games, TeamInfo), or None if it could not be fetched."""
    payload = fetch_json(f"{BASE_URL}/teams/{team.lower()}/schedule", timeout=6, attempts=1)
    if payload is None:
        return None
    details = payload.get("team") or {}
    info = TeamInfo(details.get("recordSummary") or "", details.get("color") or "")
    return _events(payload), info


def fetch_scoreboard(start):
    """Every game on the date a tip-off time falls on, or None."""
    day = start.astimezone(ESPN_ZONE).strftime("%Y%m%d")
    return _events(fetch_json(f"{BASE_URL}/scoreboard?dates={day}", timeout=5, attempts=1))
