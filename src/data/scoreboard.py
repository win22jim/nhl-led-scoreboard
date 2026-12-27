import logging
from datetime import datetime

from data.periods import Periods
from data.team import TeamScore
from nhl_api.data import get_game
from utils import convert_time

debug = logging.getLogger("scoreboard")

def filter_plays(plays, away_id, home_id):
    """
        Take a list of scoring plays and split them into their corresponding team.
        return two list, one for each team.
    """
    scoring_plays = []
    penalty_plays = []
    away_goal_plays = []
    away_penalties  = []
    home_goal_plays = []
    home_penalties = []

    # Filter the scoring plays out of all the plays
    for play in plays:
        if play["typeDescKey"] == "goal":
            scoring_plays.append(play)
        if play["typeDescKey"] == "penalty":
            penalty_plays.append(play)

    away_goal_plays = [ x for x in scoring_plays if x["details"]["eventOwnerTeamId"] == away_id]
    home_goal_plays = [ x for x in scoring_plays if x["details"]["eventOwnerTeamId"] == home_id]
    away_penalties = [ x for x in penalty_plays if x["details"]["eventOwnerTeamId"] == away_id]
    home_penalties = [ x for x in penalty_plays if x["details"]["eventOwnerTeamId"] == home_id]

    return away_goal_plays, away_penalties, home_goal_plays, home_penalties


def get_shootout_attempts(plays, away_id, home_id, players=None):
    """
        Every shootout attempt in the order taken, as ("away" | "home", scored, shooter).
        A save, a miss and a failed attempt all count as not scored.
        shooter is the roster entry from players, or None if it isn't listed.
    """
    sides = {away_id: "away", home_id: "home"}
    attempt_types = ("goal", "shot-on-goal", "missed-shot", "failed-shot-attempt")
    attempts = []
    for play in sorted(plays, key=lambda p: p.get("sortOrder", 0)):
        if play.get("periodDescriptor", {}).get("periodType") != "SO" or play.get("typeDescKey") not in attempt_types:
            continue
        details = play.get("details", {})
        side = sides.get(details.get("eventOwnerTeamId"))
        if side:
            shooter_id = details.get("scoringPlayerId") or details.get("shootingPlayerId")
            attempts.append((side, play["typeDescKey"] == "goal", (players or {}).get(shooter_id)))
    return attempts


def get_goal_players(play_details, roster, opposing_roster):
    """
        Grab the list of players involved in a goal and return their Id except for assists which is a list of Ids
    """
    scorer = {}
    assists = []
    goalie = {}

    scorer["info"] = roster[play_details["scoringPlayerId"]]
    # Likely need to check if these are None first
    if play_details.get("assist1PlayerId"):
        assists.append({"info": roster[play_details["assist1PlayerId"]]})
    if play_details.get("assist2PlayerId"):
        assists.append({"info": roster[play_details["assist2PlayerId"]]})
    # Turns out if it's an empty net goal, there's no goalie in net
    if play_details.get("goalieInNetId"):
        goalie = opposing_roster[play_details["goalieInNetId"]]
    elif not play_details.get("goalieInNetId"):
        goalie = 'ON'

    return {"scorer":scorer, "assists":assists, "goalie":goalie}

def get_penalty_players(play_details, roster):
    player_id = ""
    if play_details.get("committedByPlayerId"):
        player_id = play_details["committedByPlayerId"]
    if play_details.get("servedByPlayerId"):
        player_id = play_details["servedByPlayerId"]
    return roster[player_id]

class GameSummaryBoard:
    def __init__(self, game_details, data, game_obj=None):
        time_format = data.config.time_format

        # Only the full Scoreboard knows the skater counts; the ticker draws with this class too
        self.even_strength = None

        # Store game - create if not provided
        try:
            self._game = game_obj if game_obj else get_game(game_details["id"])
        except Exception as e:
            debug.error("GameSummaryBoard: failed to get game {}: {}".format(game_details.get("id"), e))
            self._game = None

        # away = linescore.teams.away
        away_team = game_details["awayTeam"]
        away_team_id = away_team["id"]
        if away_team.get("name"):
            away_team_name = away_team["name"]["default"]
        elif away_team.get("placeName"):
            away_team_name = away_team["placeName"]["default"]
        try:
            away_abbrev = data.teams_info[away_team_id].details.abbrev
        except KeyError:
            away_abbrev = away_team.get("abbrev", "???")
            debug.debug("Away team abbrev not found in teams_info for team ID {}. Using fallback abbrev: {}".format(away_team_id, away_abbrev))

        # home = linescore.teams.home
        home_team = game_details["homeTeam"]
        home_team_id = home_team["id"]
        if home_team.get("name"):
            home_team_name = home_team["name"]["default"]
        elif home_team.get("placeName"):
            home_team_name = home_team["placeName"]["default"]
        try:
            home_abbrev = data.teams_info[home_team_id].details.abbrev
        except KeyError:
            home_abbrev = home_team.get("abbrev", "???")
            debug.debug("Home team abbrev not found in teams_info for team ID {}. Using fallback abbrev: {}".format(home_team_id, home_abbrev))
        if game_details["homeTeam"].get("score") or game_details["awayTeam"].get("score"):
            self.away_team = TeamScore(away_team_id, away_abbrev, away_team_name, game_details["awayTeam"]["score"])
            self.home_team = TeamScore(home_team_id, home_abbrev, home_team_name, game_details["homeTeam"]["score"])
        else:
            self.away_team= TeamScore(away_team_id, away_abbrev, away_team_name, 0)
            self.home_team = TeamScore(home_team_id, home_abbrev, home_team_name, 0)


        self.date = datetime.strptime(game_details["gameDate"], '%Y-%m-%d').strftime("%b %d")
        start_dt = datetime.strptime(
            game_details["startTimeUTC"], '%Y-%m-%dT%H:%M:%SZ'
        )
        self.start_time = convert_time(start_dt).strftime(time_format)
        self.status = game_details["gameState"]
        self.periods = Periods(game_details)
        try:
            self.intermission = game_details["clock"]["inIntermission"] if game_details["clock"] else False
        except KeyError:
            self.intermission = False

        if game_details.get("gameState") in ("OFF", "FINAL", "OVER"):
            if game_details["awayTeam"]["score"] > game_details["homeTeam"]["score"]:
                self.winning_team_id = game_details["awayTeam"]["id"]
                self.winning_score = game_details["awayTeam"]["score"]
                self.losing_team_id = game_details["homeTeam"]["id"]
                self.losing_score = game_details["homeTeam"]["score"]
            else:
                self.losing_team_id = game_details["awayTeam"]["id"]
                self.losing_score = game_details["awayTeam"]["score"]
                self.winning_team_id = game_details["homeTeam"]["id"]
                self.winning_score = game_details["homeTeam"]["score"]

    # Game state properties - delegate to Game object
    @property
    def is_scheduled(self) -> bool:
        """Check if game is scheduled (not started)"""
        if self._game is None:
            return self.status in ("PRE", "FUTURE", "TBD")
        return self._game.is_scheduled

    @property
    def is_live(self) -> bool:
        """Check if game is currently live"""
        if self._game is None:
            return self.status in ("LIVE", "CRIT")
        return self._game.is_live

    @property
    def is_game_over(self) -> bool:
        """Check if game is over but not yet official"""
        # Note: Game object treats OVER as part of is_final
        # Keep backward compat by checking status string directly
        return self.status == "OVER"

    @property
    def is_final(self) -> bool:
        """Check if game is final"""
        if self._game is None:
            return self.status in ("FINAL", "OVER", "OFF")
        return self._game.is_final

    @property
    def is_irregular(self) -> bool:
        """Check if game has irregular status (postponed, cancelled, suspended, TBD)"""
        if self._game is None:
            return self.status in ("POSTPONED", "CANCELLED", "SUSPENDED", "TBD")
        return self._game.is_irregular

    def __str__(self):
        output = "<{} {}> {} (G {}, SOG {}) @ {} (G {}, SOG {}); Status: {}; Period : {} {};".format(
            self.__class__.__name__, hex(id(self)),
            self.away_team.name, str(self.away_team.goals), str(self.away_team.shot_on_goal),
            self.home_team.name, str(self.home_team.goals), str(self.home_team.shot_on_goal),
            self.status,
            self.periods.ordinal,
            self.periods.clock
        )
        return output

def get_even_strength(overview):
    """4 or 3 while both teams are skating 4-on-4 or 3-on-3, otherwise None."""
    situation = overview.get("situation")
    if situation:
        away = situation["awayTeam"]["strength"]
        home = situation["homeTeam"]["strength"]
    else:
        # The newest play in this period carries [away goalie][away skaters][home skaters][home goalie]
        period = (overview.get("periodDescriptor") or {}).get("number")
        code = next(
            (
                play["situationCode"]
                for play in reversed(overview.get("plays") or [])
                if play.get("situationCode") and (play.get("periodDescriptor") or {}).get("number") == period
            ),
            "",
        )
        # Both goalies must be in net: a pulled goalie is not even strength
        if len(code) != 4 or not code.isdigit() or code[0] != "1" or code[3] != "1":
            return None
        away, home = int(code[1]), int(code[2])
    if away != home or away not in (3, 4):
        return None
    # Overtime is always 3-on-3, except in the playoffs, so there it goes without saying
    if away == 3 and (overview.get("periodDescriptor") or {}).get("periodType") == "OT" and overview.get("gameType") != 3:
        return None
    return away


def _seconds(clock):
    minutes, seconds = clock.split(":")
    return int(minutes) * 60 + int(seconds)


def get_penalty_times(overview, away_id, home_id):
    """(away, home): "MM:SS" until each team gets its next skater back, or None if unknown."""
    try:
        period = overview["periodDescriptor"]["number"]
        short_overtime = overview["periodDescriptor"].get("periodType") == "OT" and overview.get("gameType") != 3
        now = (period - 1) * 1200 + (300 if short_overtime else 1200) - overview["clock"]["secondsRemaining"]
        ends = {away_id: [], home_id: []}  # [end in game seconds, was it a minor]
        for play in overview["plays"]:
            kind = play.get("typeDescKey")
            if kind not in ("penalty", "goal"):
                continue
            at = (play["periodDescriptor"]["number"] - 1) * 1200 + _seconds(play["timeInPeriod"])
            details = play.get("details") or {}
            team = details.get("eventOwnerTeamId")
            if team not in ends:
                continue
            if kind == "penalty":
                # Misconducts and penalty shots leave the team at full strength
                if details.get("typeCode") in ("MIN", "BEN", "MAJ") and details.get("duration"):
                    ends[team].append([at + details["duration"] * 60, details["typeCode"] != "MAJ"])
                continue
            code = play.get("situationCode") or ""
            if len(code) != 4:
                continue
            scorer, other = (code[1], code[2]) if team == away_id else (code[2], code[1])
            if scorer <= other:
                continue
            # A power play goal releases the minor closest to ending
            victim = home_id if team == away_id else away_id
            minors = sorted(p for p in ends[victim] if p[1] and p[0] > at)
            if minors:
                ends[victim].remove(minors[0])
                if minors[0][0] - at > 120:  # a double minor still has its second half
                    ends[victim].append([at + 120, True])
        times = []
        for team in (away_id, home_id):
            left = min((end - now for end, _ in ends[team] if end > now), default=None)
            times.append(None if left is None else "{:02d}:{:02d}".format(*divmod(left, 60)))
        return tuple(times)
    except (KeyError, TypeError, ValueError):
        return None, None


class Scoreboard(GameSummaryBoard):
    """Full scoreboard with play-by-play details, extends GameSummaryBoard"""

    def __init__(self, overview, data, game_obj=None):
        # Call parent constructor to get basic game info
        super().__init__(overview, data, game_obj)

        # Now add the detailed play-by-play parsing that only Scoreboard needs
        away_team = overview["awayTeam"]
        away_team_id = away_team["id"]
        home_team = overview["homeTeam"]
        home_team_id = home_team["id"]

        away_goal_plays = []
        home_goal_plays = []
        away_penalties = []
        home_penalties = []

        self.in_shootout = (overview.get("periodDescriptor") or {}).get("periodType") == "SO"

        # Parse rosters
        self.away_roster = {}
        self.home_roster = {}
        for player in overview["rosterSpots"]:
            if player["teamId"] == home_team_id:
                self.home_roster[player["playerId"]] = player
            else:
                self.away_roster[player["playerId"]] = player

        self.shootout_attempts = get_shootout_attempts(
            overview["plays"], away_team_id, home_team_id, {**self.away_roster, **self.home_roster}
        )

        # Parse plays (goals and penalties)
        home_skaters = 5
        away_skaters = 5
        if len(overview["plays"]) > 0:
            plays = overview["plays"]
            away_scoring_plays, away_penalty_plays, home_scoring_plays, home_penalty_plays = filter_plays(
                plays,
                away_team_id,
                home_team_id,
            )

            # Get the Away Goal details
            for play in away_scoring_plays:
                try:
                    players = get_goal_players(play["details"], self.away_roster, self.home_roster)
                    away_goal_plays.append(Goal(play, players))
                except KeyError:
                    debug.error("Failed to get Goal details for current live game. will retry on data refresh")
                    away_goal_plays = []
                    break

            # Get the Home Goal details
            for play in home_scoring_plays:
                try:
                    players = get_goal_players(play["details"], self.home_roster, self.away_roster)
                    home_goal_plays.append(Goal(play, players))
                except KeyError:
                    debug.error("Failed to get Goal details for current live game. will retry on data refresh")
                    home_goal_plays = []
                    break

            # Get penalties
            for play in away_penalty_plays:
                try:
                    player = get_penalty_players(play["details"], self.away_roster)
                    away_penalties.append(Penalty(play, player))
                except KeyError:
                    debug.error("Failed to get Penalty details for current live game. will retry on data refresh")
                    away_penalties = []
                    break

            for play in home_penalty_plays:
                try:
                    player = get_penalty_players(play["details"], self.home_roster)
                    home_penalties.append(Penalty(play, player))
                except KeyError:
                    debug.error("Failed to get Penalty details for current live game. will retry on data refresh")
                    home_penalties = []
                    break

        # Parse game situation (power plays, goalie pulled, etc.)
        home_pp = False
        away_pp = False
        # this really should be stored at the situation level, but because of how we are currently handling penalties,
        # we are going to store it with the teams data.
        home_pp_time_remaining = None
        away_pp_time_remaining = None
        home_goalie_pulled = False
        away_goalie_pulled = False

        try:
            if overview.get("situation"):
                home_skaters = overview["situation"]["homeTeam"]["strength"]
                away_skaters = overview["situation"]["awayTeam"]["strength"]
                if overview["situation"]["homeTeam"].get("situationDescriptions"):
                    if "PP" in overview["situation"]["homeTeam"]["situationDescriptions"]:
                        home_pp = True
                        home_pp_time_remaining = overview["situation"].get("timeRemaining")
                    if "EN" in overview["situation"]["homeTeam"]["situationDescriptions"]:
                        home_goalie_pulled = True
                if overview["situation"]["awayTeam"].get("situationDescriptions"):
                    if "PP" in overview["situation"]["awayTeam"]["situationDescriptions"]:
                        away_pp = True
                        away_pp_time_remaining = overview["situation"].get("timeRemaining")
                    if "EN" in overview["situation"]["awayTeam"]["situationDescriptions"]:
                        away_goalie_pulled = True
        except Exception:
            debug.info("Situation Load Error")
            exit()

        self.even_strength = get_even_strength(overview)
        self.even_strength_times = (
            get_penalty_times(overview, away_team_id, home_team_id) if self.even_strength else (None, None)
        )

        # Override parent's TeamScore with enriched version (includes goals, penalties, etc.)
        away_team_sog = away_team["sog"] if away_team.get("sog") else 0
        home_team_sog = home_team["sog"] if home_team.get("sog") else 0
        self.away_team = TeamScore(
            away_team_id,
            self.away_team.abbrev,  # Get abbrev from parent
            self.away_team.name,     # Get name from parent
            overview["awayTeam"]["score"],
            away_team_sog,
            away_penalties,
            away_pp,
            away_pp_time_remaining,
            away_skaters,
            away_goalie_pulled,
            away_goal_plays
        )
        self.home_team = TeamScore(
            home_team_id,
            self.home_team.abbrev,  # Get abbrev from parent
            self.home_team.name,     # Get name from parent
            overview["homeTeam"]["score"],
            home_team_sog,
            home_penalties,
            home_pp,
            home_pp_time_remaining,
            home_skaters,
            home_goalie_pulled,
            home_goal_plays
        )

class Goal:
    def __init__(self, play, players):
        self.scorer = players["scorer"]
        self.assists = players["assists"]
        self.goalie = players["goalie"]
        self.team = play["details"]["eventOwnerTeamId"]
        self.period = play["periodDescriptor"]["number"]
        self.periodTime = play["timeInPeriod"]

class Penalty:
    def __init__(self, play, player):
        self.player = player
        self.penaltyType = play["details"]["descKey"]
        self.severity = play["details"]["typeCode"]
        self.penaltyMinutes = str(play["details"]["duration"])
        self.team_id = play["details"]["eventOwnerTeamId"]
        self.period = play["periodDescriptor"]["number"]
        self.periodTime = play["timeInPeriod"]
