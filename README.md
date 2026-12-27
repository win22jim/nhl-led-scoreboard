
# NHL-LED-scoreboard

![scoreboard demo](assets/images/scoreboard.jpg)

---

## Changes in this Fork

The following bug fixes and features have been contributed on top of upstream `falkyre/nhl-led-scoreboard`.

### Bug Fixes

**Seriesticker timezone crash on TBD playoff games** ([`86e1178`](https://github.com/win22jim/nhl-led-scoreboard/commit/86e1178))
TBD playoff games (e.g. conference finals home team not yet known) arrive from the NHL API with a date-only `gameDate` and no `startTimeUTC`, which produced a naive `datetime`. `Series.get_game_overview` then compared it against `datetime.now(timezone.utc)` and crashed with `TypeError: can't compare offset-naive and offset-aware datetimes`. `Game.from_api` now normalises `game_date` to a tz-aware UTC value at the parsing boundary so every downstream comparison is consistent.

**Seriesticker crash on API failure** ([`688a7c2`](https://github.com/win22jim/nhl-led-scoreboard/commit/688a7c2))
When the NHL API fails to return data for a specific playoff series during startup, `Series.__init__` returns early without setting any attributes. The partially-constructed object was still being added to the series list, causing an `AttributeError` crash whenever `seriesticker` tried to render it. The fix filters these invalid objects out at both the data layer and the render loop.

**NHL API HTTP 500 crash loop** ([`d8223b5`](https://github.com/win22jim/nhl-led-scoreboard/commit/d8223b5))
The play-by-play endpoint (`gamecenter/<id>/play-by-play`) intermittently returns HTTP 500 during live games. Four call sites — `GameSummaryBoard.__init__`, `Data.check_game_priority()`, `Data.refresh_overview()`, and `MainRenderer` — had no error handling, causing the scoreboard to crash and restart in a loop. All four are now wrapped with try/except so the scoreboard logs the error and continues.

**rgbmatrix build fails on fresh install with Pillow 10+** ([`98aa529`](https://github.com/win22jim/nhl-led-scoreboard/commit/98aa529))
`core.cpp` and `graphics.cpp` are not tracked in git and must be generated from `.pyx` sources before the rgbmatrix wheel can be built. Without this step, `pip install` fails with a missing file error, and any pre-compiled eggs linked against Pillow < 10 crash at runtime with `AttributeError: 'ImagingCore' object has no attribute 'unsafe_ptrs'`. The `sb-init` script now runs `cython3 --cplus` to pre-generate both files before `make build-python`.

**Playoff series data uses correct API endpoint** ([`9379eee`](https://github.com/win22jim/nhl-led-scoreboard/commit/9379eee))
Switched series information retrieval from the NHL Records API (which returns per-game records and no longer updates with playoff data) to the correct web API endpoint `/v1/schedule/playoff-series/{season}/{letter}`, which returns series summaries with `topSeedTeam`, `bottomSeedTeam`, and `neededToWin`.

**Dashboard board rotation allows duplicate board assignments** ([`1d1b2d1`](https://github.com/win22jim/nhl-led-scoreboard/commit/1d1b2d1))
In the web dashboard board rotation UI, available boards were single-use — once dropped into any state they became non-draggable. Fixed so pool boards remain draggable and duplicate prevention is scoped per-state only (matching how `config.json` actually works).

**NHL API outage caused a permanent crash loop** ([`86297c6`](https://github.com/win22jim/nhl-led-scoreboard/commit/86297c6))
Every network retry loop in `data.py` was written against the old `requests`-based API layer, which signalled failure with `ValueError`. The client is now httpx-based and raises `NHLAPIError`, a direct subclass of `Exception` — so all six `except ValueError` handlers were dead code. The first failed request killed the process, and during the NHL API outage of 2026-08-13 the scoreboard restarted every ~45 seconds for hours. All six loops now catch a shared `NETWORK_ERRORS` tuple. `get_teams()` additionally retries with escalating capped backoff and raises an explicit, actionable error rather than returning `None` (which previously resurfaced as a confusing `AttributeError` in `get_teams_by_code()`), and `refresh_games()`/`refresh_playoff()` seed their state before the retry loop so exhausting the retries can't leave attributes undefined.

### New Features

**Winter Classic countdown** — add `winter_classic` to a board rotation. When your team plays in this season's Winter Classic it shows the days (then hours and minutes) to puck drop with the event artwork and falling snow, and leaves the rotation once the game starts. The artwork is downloaded on first use, not stored in the repository.

**NBA** — follow a basketball team alongside your NHL team. Add an `nba` section under `boards`, and add `nba` to any board rotation. Like the hockey team summary, it shows your team's logo beside a scrolling column with the record, last game and next game; on game day the matchup or final score shows first, and a live game shows the score instead:

```json
"nba": { "team": "UTAH", "takeover": true, "popups": true }
```

`team` is ESPN's abbreviation (`UTAH`, `DEN`, `LAL`…). With `takeover` on, a live game fills the screen until it ends. Your NHL team comes first: its live game is never interrupted, and it takes the screen back within about 30 seconds of starting. A takeover begins between boards, so it can lag tip-off by the length of one board. It needs `live_mode` on and stays off while the screensaver is showing. At halftime it works like a hockey intermission: the score, then the day's other NBA games, then your `intermission` boards, repeating until play resumes. With `popups` on, the takeover also interrupts the score for free throws (shooter and each make or miss, staying up until the last shot), technical and flagrant fouls, ejections, foul-outs, your team's 4th and 5th personal fouls, coach's challenges, and go-ahead baskets in the last two minutes. They run a little behind the TV, as fast as ESPN publishes them. Scores come from ESPN's unofficial API and logos are downloaded on first use.

**4-on-4 and 3-on-3 tag** — while both teams are skating four or three a side (matching penalties, or regular-season overtime), a 4 or 3 appears for each team in its colour, where the power play badge sits, with a countdown to that team's next skater returning (the countdown needs `show_power_play_details`). Regular-season overtime is always 3-on-3, so no 3 is shown there. No configuration needed.

**Shootout screen** — during a live shootout the scoreboard shows every attempt for both teams (green square for a goal, red X for a miss or save), with a round number in sudden death. Each scorer gets the same name card as a regular goal. No configuration needed.

**Phone-friendly web dashboard** — on a phone, `http://<pi-ip>:5000/dashboard` uses a bottom tab bar and single-column forms, with "Add board" and arrow buttons in place of drag and drop. Use your browser's "Add to Home Screen" to open it like an app.

**Team News rewritten — readable headlines instead of a 45-second crawl**
The board showed one story per visit as a scrolling headline followed by the API's `summary` field. That summary is a ~300-character wire paragraph — about 1100px in the 8px pixel font — which took **40-47 seconds** to crawl along the bottom of an otherwise-blank screen. It read as a stray flickering line at the bottom and as the board having hung. The stray "line" had a second cause too: the scroll cleared only its own region, so the previous item's truncated summary stayed frozen on the rows it didn't own.
- **Headlines only.** Summaries are dropped; the headline carries the information.
- **Word-wrapped and static.** Most headlines fit three lines and can simply be read. Long ones page through two or three lines at a time with progress dots, instead of crawling. A marquee is now the last resort, used only when a single unbreakable word is wider than the panel.
- **Timed by content, not a fixed slot.** Each headline (and each page) is held proportionally to its own length — short ones are never padded out.
- **Several headlines per visit** with a `2/5` counter. A typical visit is ~14s for three headlines, versus ~55s for one item before.
- Full clear between items, so nothing is left frozen on rows the next item doesn't draw over.

**Draft Tracker — correct data, and it stands down after the draft**
Three real accuracy bugs, all fixed:
- It labelled the round from `selectableRounds[-1]`, which is just the highest *selectable* round — always 7. Round-1 picks were displayed as **"R7"**. The round is per-pick and now comes from the pick itself.
- It showed `picks[-5:]` — the *tail*. For a completed round that's picks #28-32. A finished draft now shows the top of round 1; only a live draft shows the most recent picks.
- It fell back to prospect rankings whenever picks were empty, which post-draft meant presenting the already-drafted class as though they were still prospects. Rankings are now used **only** before the draft.
- It also ignored the `state` and `broadcastStartTimeUTC` fields entirely, so it couldn't tell pre-draft from post-draft. It now uses both, and **skips itself once the draft is over** — `skip_days_after_draft` (default **7**, set `0` to show year-round).

**Four new off-season boards**
- **`season_opener`** — days until *your* team's first game, in the season-countdown style: team logo on the right behind a gradient, big day count on the left, and the matchup below. Counts down to preseason first, then the regular-season opener, and skips itself once the season is under way.
- **`draft_class`** — your team's full haul from the most recent draft (round, overall pick, position and junior/college club), paged a few at a time. Stays interesting all summer, unlike the draft tracker.
- **`season_recap`** — how the season that just ended finished: record, points, goal differential, division/conference placing, and whether they made the playoffs.
- **`team_leaders`** — last season's points, goals and assists leaders plus the starting goalie's record, one category per screen.

All four resolve the preferred team through a shared `_team.py` helper and render an empty state rather than raising if a source is unavailable.

**Graceful NHL API outage handling + `api_status` board**
The NHL API goes down for real — on 2026-08-13 every NHL-hosted endpoint (`api-web.nhle.com`, `api.nhle.com`, `records.nhl.com`) stopped answering for hours. Rather than dying, the scoreboard now degrades:
- **It always boots.** If the team list can't be fetched at startup, the scoreboard falls back to the bundled `backup_teams_data.json` and starts anyway, instead of exiting and letting supervisord restart it forever.
- **New `api_status` board** — NHL logo, a "WE'LL BE BACK" headline, and a scrolling `NHL API IS CURRENTLY DOWN, WE WILL TRY AGAIN LATER` line along the bottom, optionally followed by how long the outage has lasted. You do **not** add this board to any state list: it's substituted automatically in place of boards that need live NHL data, and never appears while the API is healthy.
- **The rotation keeps moving.** The first NHL-dependent board in a pass shows the notice; further NHL boards in the same pass are skipped (default: at most one notice per 60s, `API_DOWN_NOTICE_INTERVAL`), so the display moves straight on to boards that still work — clock, weather, holiday, event countdown, and `free_agency` (which scrapes spotrac.com, not an NHL host).
- **Red corner indicator.** While the API is unreachable a small red square is stamped in the top-right of *every* frame, drawn centrally in `Matrix.render()` so it appears regardless of which board is on screen. It only lights if the outage actually affects you — a clock-and-weather-only rotation never sees it.
- **It self-heals.** Each data refresh probes the API once; the moment it answers, the real team table (and preferred-team ids) are reloaded, the notice stops and the indicator clears — no restart required. Recovery also pulls the NHL background workers forward immediately and recomputes the playoff/season phase: `standings`, `team_summary` and `stats_leaders` render from worker caches and `StandingsWorker` only refreshes hourly, so without that nudge those boards would sit on "unavailable" for up to an hour *after* the notice had already switched off. (The old crash loop got this for free by restarting; now that the process survives an outage, recovery has to do it explicitly.)

Configurable via the `api_status` board config: `headline_line1`, `headline_line2`, `scroll_text`, `headline_color`, `scroll_color`, `show_outage_duration`, `scroll_speed`, `display_seconds`.

**Open-Meteo weather provider + weather worker hardening**
- New `openmeteo` option for `weather_data_feed`. Free, no API key, no signup, global coverage. Recommended for everyone — OpenWeatherMap's One Call endpoint now requires a paid v3 subscription, and Environment Canada's free feed only covers Canadian lat/lons.
- Existing OWM and EC options stay so nothing breaks.
- Every weather worker constructor (OWM, EC, NWS, Open-Meteo, forecast) is now individually guarded in the scheduler. If a third-party endpoint changes shape and breaks one worker, the rest of the service still comes up — preventing the all-too-frequent "weather provider broke the whole scoreboard" pattern.
- The OWM forecast worker specifically now detects HTTP 401 (One Call 3.0 subscription required) and logs an actionable message instead of crash-looping.

**Event Countdown board + Christmas skip threshold**
- New `event_countdown` board: configure a title, date, optional time, and pick one of 12 curated icons (star, heart, gift, trophy, calendar, clock, fire, rocket, puck, balloon, flag, none). Auto-skips after the event passes; optional "skip if more than N days out" so annual events don't sit in the rotation year-round.
- The existing Christmas Countdown board now has a `skip_if_more_than_days` setting (default 30) so it only appears in December instead of running 11 months a year.

**Holiday board, collapsible state cards, and richer board hover tooltips**
- New `holiday` board: themed icon + greeting on US/CA holidays, configurable to skip non-holidays (default) or show a generic message daily. Graphics are programmatic — no asset downloads required.
- Board Rotation state columns are now collapsible — click the header to fold a state away. Collapsed state persists across reloads.
- Available-board chips now show a rich hover popover with the display name, board id, and a description sourced from each board's `plugin.json`, replacing the old single-line browser tooltip. Legacy board descriptions filled out so every chip has something useful to read.

**Season-phase states and four off-season boards** ([`cdcd5ee`](https://github.com/win22jim/nhl-led-scoreboard/commit/cdcd5ee))
Adds three new board-rotation states the renderer picks automatically from the NHL playoff carousel and schedule:
- `post_season_active` — playoff off-day while at least one of your preferred teams is still alive in the bracket
- `post_season_eliminated` — playoffs still running but your preferred team has been eliminated
- `off_season` — between the Stanley Cup and the next regular-season opener

States default to empty so they only activate once you populate them in the Board Rotation tab. When empty, the renderer falls back to `off_day` — existing configs keep working unchanged.

Four new boards ship as builtins and appear in the dashboard automatically:
- `draft_tracker` — live NHL Entry Draft picks (api-web.nhle.com), with optional highlighting for your preferred teams; falls back to pre-draft rankings
- `awards` — Stanley Cup / Hart / Norris / Vezina / etc. trophies (records.nhl.com) with the most-recent winner parsed from the description
- `free_agency` — recent signings and top remaining unsigned players (spotrac.com, scraped — no official NHL feed exists)
- `team_news` — recent NHL.com headlines for your first preferred team (NHL Forge content API, the official replacement for the retired team RSS feeds)

Every new board wraps all fetch/parse/render paths in try/except and renders an empty state on failure — they cannot crash the rotation. A shared rotation helper in `boards.py` adds the same guard around all phase-state board renders.

**Web dashboard now exposes all registered boards automatically** ([`cdcd5ee`](https://github.com/win22jim/nhl-led-scoreboard/commit/cdcd5ee))
The dashboard's available-boards picker and state columns were hardcoded in JavaScript and silently dropped any board that wasn't in the list (`pbdisplay`, `wxforecast`, `screensaver`, `christmas`, `ovi_tracker`, plus every new plugin). Added `GET /api/scoreboard/available-boards` and `GET /api/scoreboard/states` to `logo_editor.py`; the dashboard fetches them on load. Adding a builtin or plugin now requires zero front-end work.

**Web management dashboard** ([`62bd559`](https://github.com/win22jim/nhl-led-scoreboard/commit/62bd559))
A full-featured dashboard served at `http://<pi-ip>:5000/dashboard` by the existing Flask server (`logo_editor.py`). Features include:
- Live service status, uptime display, and start/stop/restart controls
- Config editor with tabs for Preferences, Board Rotation (drag-and-drop across all 4 game states), Board Settings, Advanced I/O (MQTT, screensaver, dimmer, pushbutton)
- Live log viewer (stdout/stderr) with auto-scroll and filtering
- Auto-backup of `config.json` on save (5-version rotation)

**Logo editor and dashboard auto-start via supervisord** ([`1cebe55`](https://github.com/win22jim/nhl-led-scoreboard/commit/1cebe55))
Adds `scripts/supervisor/logo-editor.conf` so the Flask server (logo editor + dashboard) starts automatically with the Pi and restarts on failure. `sb-init` now installs the supervisor config on fresh installs so no manual setup is required.

### Using the new boards and states

Open the web dashboard at `http://<pi-ip>:5000/dashboard`. Every change below is made from the **Board Rotation** and **Boards** tabs there — no manual `config.json` editing required. Save and restart the scoreboard from the dashboard's status bar when done.

**Season-phase states.** Three new columns appear in the **Board Rotation** tab alongside Off Day / Scheduled / Intermission / Post Game:

| State | When the scoreboard switches to it |
|---|---|
| 🏆 Playoffs — Team In (`post_season_active`) | Playoffs are running, at least one of your preferred teams is still alive in the bracket, and they're not playing today. |
| 🥲 Playoffs — Team Out (`post_season_eliminated`) | Playoffs are running but your preferred team has been eliminated (or never made it). |
| ☀️ Off Season (`off_season`) | Between Stanley Cup award and the next regular-season opener. |

Detection is fully automatic from the NHL playoff carousel and schedule — there is nothing to configure. The states default to **empty**, which means the scoreboard falls back to your existing `off_day` rotation. **Drag boards into a phase column to activate it for that phase**; common picks:
- Playoffs — Team In: `seriesticker`, `team_summary`, `standings`, `player_stats`
- Playoffs — Team Out: `seriesticker`, `awards`, `draft_tracker`, `team_news`
- Off Season: `season_countdown`, `draft_tracker`, `awards`, `free_agency`, `team_news`

**Configuring the new boards.** All four appear as draggable chips in the **Available Boards** pool and have settings panels under the **Boards** tab:

- **Draft Tracker (`draft_tracker`)** — Shows live NHL Entry Draft picks during the draft, prospect rankings outside it.
  - *Picks to Show*: how many recent picks fit on screen (default 5).
  - *Highlight Preferred Team Picks*: ON colours your team's picks in gold (default ON).
  - Most useful in Off Season and Playoffs — Team Out states. Source: official NHL API (`api-web.nhle.com/v1/draft/picks/now`).

- **Awards (`awards`)** — Cycles through NHL trophies (Stanley Cup, Hart, Norris, Vezina, …) with the most recent winner.
  - *Trophies*: `major` (the big eight) or `all`. Default `major`.
  - Refreshes once a day — quiet most of the year, lights up after awards night in late June. Source: `records.nhl.com`.

- **Free Agency (`free_agency`)** — Recent signings and/or top remaining unsigned free agents.
  - *Show*: `Recent signings`, `Top remaining`, or `Both`. Default `Recent signings`.
  - *Max Entries* (default 10), *Preferred Team Only* toggle.
  - Source: `spotrac.com` (no official NHL feed exists). HTML-scraped, so the board renders "no data" if the page redesigns — never crashes.

- **Team News (`team_news`)** — Recent NHL.com headlines for the first team in your Preferences.
  - *Headlines* (1–20, default 5), *Refresh (minutes)* (default 30).
  - Replaces the retired NHL team RSS feeds. Source: NHL Forge content API (`forge-dapi.d3.nhle.com`).
  - The team is whichever appears first in your Preferences → Preferred Teams list.

- **Christmas Countdown (`christmas`)** — The existing Christmas board, now configurable to skip itself when too far out.
  - *Skip if more than N days away* (default 30): suppresses the board outside the configured window so it only appears in December. Set to `0` to show year-round.

- **Event Countdown (`event_countdown`)** — Counts down to a user-configured event (birthday, anniversary, vacation, road trip…).
  - *Title*: short label shown beside the count (e.g. `VEGAS TRIP`).
  - *Target Date*: `YYYY-MM-DD`. Use the dashboard date picker.
  - *Target Time* (optional): when set, the day-of rendering shows hours/minutes remaining instead of just `TODAY`.
  - *Icon*: pick from a curated set (star, heart, gift, trophy, calendar, clock, fire, rocket, puck, balloon, flag, or no icon). Drawn programmatically — emoji/uploaded images aren't supported here because pixel-font LED matrices can't render them crisply at this size.
  - *Skip if more than N days away* (default 0 = never skip).
  - *Skip after event has passed* (default ON): once the date passes, the board hides itself so old events don't sit in the rotation.

- **Holiday (`holiday`)** — Shows a themed icon and "Happy {Holiday}" greeting on supported holidays.
  - *Country*: `United States` (default) or `Canada`. Picks the calendar — shared holidays (Christmas, Valentine's, Easter, Halloween, New Year) appear in both.
  - *Display Duration* (seconds, default 8).
  - *Skip on Non-Holidays*: ON by default — board silently skips when today isn't a holiday so the rotation moves past it. Turn OFF to show your configured *Non-Holiday Message* daily.
  - *Non-Holiday Message*: text shown only when "Skip" is OFF (default "HAVE A GREAT DAY").
  - US holidays recognized: New Year's Eve/Day, MLK Day, Valentine's Day, Presidents' Day, St. Patrick's Day, Easter, Memorial Day, Juneteenth, Independence Day, Labor Day, Halloween, Veterans Day, Thanksgiving, Christmas Eve, Christmas.
  - Canadian holidays recognized: New Year's Eve/Day, Valentine's Day, Family Day, St. Patrick's Day, Easter, Victoria Day, Canada Day, Civic Holiday, Labour Day, Thanksgiving (CA), Halloween, Remembrance Day, Christmas Eve, Christmas, Boxing Day.
  - All graphics are drawn from PIL primitives — no extra assets to install.

All boards are crash-hardened: any fetch or parse failure renders an empty state (e.g. "no data") and the rotation moves on. The free agency board falls back to "needs bs4" if `beautifulsoup4` isn't installed, but standard installs (`sb-init` / `sb-upgrade`) pull it in automatically.

---

> [!NOTE]
> **This fork is actively maintained.** Bug fixes, new features, and compatibility updates will continue here. See the [Changes in this Fork](#changes-in-this-fork) section above for what's been added.

# Releases

Click on button to go to release notes.

[![GitHub release (latest by date)](https://img.shields.io/github/v/release/win22jim/nhl-led-scoreboard?sort=date&display_name=release&cacheSeconds=600)](https://github.com/win22jim/nhl-led-scoreboard/releases/latest)

[![discord button](assets/images/discord_button.png)](https://discord.gg/CWa5CzK)
# IMPORTANT (PLEASE READ)
## No seriously, really read the next lines
> [!WARNING]
> I mean it, don't say I didn't warn you

# HARD REQUIREMENTS
## Only Supported Raspberry Pi Hardware
* Raspberry Pi Zero 2w
* Raspberry Pi 3A+, 3B
* Raspberry Pi 4
* Raspberry Pi 5 (experimental and best with 128x64 boards)
## Only Supported RGB Adapters
* Adafruit RGB Bonnet or HAT
* Adafruit Triple LED Matrix Bonnet
* [Electrodragon RGB Matrix Panel Drive board](https://www.electrodragon.com/product/rgb-matrix-panel-drive-board-for-raspberry-pi-v2/)
## Only Supported OS (these have been tested)
* rpi OS Bookworm (32 bit only, 64 bit not tested) or higher (Trixie 32 bit or 64 bit) - **lite version only**
> [!NOTE]
> If you get a segmentation fault on using apt to install packages, reboot your pi and try again.  There maybe some locked files
* Dietpi V9.9.0 or higher (dietpi V9.17.2 is Debian trixie and the board has been tested under this OS)
> [!NOTE]
> Make sure when you setup your dietpi installation for the first time, change this setting in the /boot/dietpi.txt:
> AUTO_UNMASK_LOGIND=0 to AUTO_UNMASK_LOGIND=1
> This makes sure that the systemd-logind is running which provides dbus. 
> Or run sudo systemctl unmask systemd-logind.service if you didn't put that in your original setup

## Only supported Python
* Python 3.11 or higher
* Running in a virtual environment


# Required skills for hardware installation
[Skills needed](#skill-requirements-please-read)

# Installation
The following makes the assumption that you are comfortable with a Linux terminal and command line and the ability to use git.  You are also expected to know how to edit a json file to create a config.json. 
> [!NOTE]
> The _nhl_setup_ binary has been removed from this repository and into it's own.  It has been updated to allow for selecion of Mammoth as a team and there are also now 2 binarries, a 32 bit and 64 bit.  The install.sh will download the proper version for the OS you are running.  Although a little dated, the configuration items in config.json are listed here:  https://github.com/riffnshred/nhl-led-scoreboard/wiki/Configuration

## Clean Install
1. Read the release notes of the release you are installing.  There can be information on breaking changes or procedures that are needed for the release.
2. Install git on your fresh OS.  `sudo apt install git -y`
3. Clone this repository with git :  `git clone --depth 1 https://github.com/falkyre/nhl-led-scoreboard.git` for only latest version (quickest way to clone but you don't get any other branches)
4. Change to the nhl-led-scoreboard directory
5. Run the scripts/install.sh script.  Pay attention to it's output as there is critical information if there are any errors.
6. If the install.sh script has no failures, you can try the samples to see if your board works.  If the samples don't work, the scoreboard code won't either.  
   
> [!NOTE]
> Under Debian 13 Trxie, you will get this error from the install script.  It can be safely ignored

`ERROR: pip's dependency resolver does not currently take into account all the packages that are installed. This behaviour is the source of the following dependency conflicts.
types-requests 2.32 requires urllib3>=2, but you have urllib3 1.26.20 which is incompatible.
types-docker 7.1 requires urllib3>=2, but you have urllib3 1.26.20 which is incompatible.
types-influxdb-client 1.45 requires urllib3>=2, but you have urllib3 1.26.20 which is incompatible.`

## To run the sample code 
The commands below will show you which python to use, how to run a sample code that is included with the matrix submodule.  The --led* options are specific to this one board so you will need to adjust them accordingly.

```
rpi@nhl-led-scoreboard-office:~ $ cd nhl-led-scoreboard/
(nhlsb-venv) rpi@nhl-led-scoreboard-office:~/nhl-led-scoreboard $ which python
/home/rpi/nhlsb-venv/bin/python
(nhlsb-venv) rpi@nhl-led-scoreboard-office:~/nhl-led-scoreboard $ cd submodules/matrix/bindings/python/samples/
(nhlsb-venv) rpi@nhl-led-scoreboard-office:~/nhl-led-scoreboard/submodules/matrix/bindings/python/samples $ sudo env "PATH=$PATH" python runtext.py --led-gpio-mapping=adafruit-hat-pwm --led-brightness=60 --led-slowdown-gpio=3 --led-rgb-sequence=rgb --led-rows=64 --led-cols=128 --led-pwm-bits=10
Press CTRL-C to stop sample
```


   
## Upgrade
>[!CAUTION]
> You can only upgrade over top of this repository's code. If you are running someone else's fork, or the original nhl-led-scoreboard, you will not be able to upgrade.  You will quickly run into some very obvious pain points.

The scripts/install.sh will offer a new install or upgrade.  It should work on an upgrade **unless you are directed to do a _clean install_ in the release notes (see point 1 of clean install)**

## Directed to do clean install
1. Make a copy of your config.json file.
2. Delete the /home/pi/nhlsb_venv folder
3. Delete the /home/pi/nhl-led-scoreboard folder
4. Follow the steps for a clean install
  
**OR - if you want really clean install:**

1. Make a copy of your config.json file to local computer
2. Download OS of choice (32 or 64 bit raspiOS), set that up
3. Follow steps for clean install

## Random notes on the install
Some of the python libraries that we are using are created using an older method of packing.  As a result, you may see warnings in the output of the install.sh script similar to this:

`DEPRECATION: Wheel filename 'regex-2013_12_31-cp37-cp37m-linux_armv6l.whl' is not correctly normalised. Future versions of pip will raise the following error:
  Invalid wheel filename (invalid version): 'regex-2013_12_31-cp37-cp37m-linux_armv6l'`

These warnings can be ignored.

# Troubleshooting
**Rule #1:  W.A.E.F.R.T.F.M ---> read the readme again**

If you need help, there is a Discord that still runs.  See above for the link.  However, please be prepared with some information other than a generic, my board has crashed.  There is a script in the scripts/sbtools folder called issueUpload.sh.  This will gather information from your installation and paste it to a pastebin.  Plewse do that and provide the pastebin link that the script gives you.  Also, ensure that you have read the latest release notes in case there is something there you have missed.

>[!IMPORTANT]
> The NHL API, which drives the data for the scoreboard is unofficially publically available and can be unreliable at times.  We have no control over it nor if it will still remain open to the public.  We joke that the NHL Interns are breaking it when things go wrong, but who knows?  We were blind sided in 2023 when the NHL switched to a new API.  It's great that the community came together and mapped out the new version.


<details>
<summary>Historical notes from upstream maintainers</summary>

> **Note from this fork's maintainer:** The upstream project went through several periods of uncertainty. Those notices are preserved below for historical context. **This fork (win22jim/nhl-led-scoreboard) is actively maintained** — the abandonment notices no longer apply here.

---

## (2025-07-08) We now have an image and some Mammoth team names.
Effective release 2025.7.0, the minimum supported version of Python is 3.11.  If you run the latest rpiOS built on Debian Bookworm, you are ok.  Anything lower than Python 3.11, the install script WILL NOT COMPLETE with the proper Python libraries required to run the scoreboard.

I've switched over to using CALVER(https://calver.org/) versioning.  This will follow the YYYY.MM.minor numbering scheme.  So anything released in March of 2025 will have a 2025.3.x version number.  I've done this to step away from the old versioning and not keep updating the last V1.9.xxxxxx.

As of 2025.3.0, you can now download and run the scoreboard in a web browser using docker or podman.  The images are published here and are two platforms (linux/amd64 or linux/arm64).  This is completely separate from running the scoreboard on physical hardware and is just another way to enjoy this tremendous application.

## (2025-01-10) It's ALIVE ... All hail V1.9.0
This version of the NHL LED Scoreboard has been updated to work with the latest changes to the NHL API along with other additions that were planned for the next release.  This includes MQTT, a change to remove pyowm library as the OWM API it used has been deprecated.  Also removed the use of the geocoder library as it was failing on doing a location lookup.  This release also adds the RGB Emulator code so you can run the Web version of the NHL LED Scoreboard (use the --emulated command line).

## ~~(2024-05-17) THE END ... For now~~
~~After what seems to be some minor change in the NHL API, new issues arose which rendered the software unusable. I have been working on a new version built from the ground up and decided to put my focus on it instead of fixing and supporting this one. I therefore decided to Archive this repository.~~

*This fork picked up where upstream left off. Development continues.*

## ~~(2023-11-09) Old stats API dead, starting from scratch~~
~~Old stats api is officially dead. The plan is to start from scratch for the next version. No time frame on anything for now.~~

## ~~(2023-10-11) Indefinitely on Hold~~
~~Over the last few weeks, we discovered that the NHL API has changed to a new one and the previous version is now unreliable. Due to unforeseen events in my life, I no longer have the same amount of free time to dedicate to this project, keep it up to date and make it easy to use.~~


## Compatible Raspberry pi OS
V1.9.0 has been tested and used on the latest bookworm from Raspberry Pi (November 2024) as well as DietPi V9.9.0 (based on bookworm).
For v1.6.x and lower, use Raspberry Pi OS Lite (Legacy). The newer version of Raspberry pi OS (Bullseye) is not supported at the moment.  


### Supported Raspberry Pi models

The models we support are the Raspberry Pi Zero 2W, all the Raspberry pi 3 and the Pi 4 models. 

If you are looking to replace your raspberry pi Zero, I personally recommend the Raspberry pi 3A+. If you use the RGB Bonnet along with that, make sure to isolate the bottom of it with a few layers of Kapton tape or a layer of electrical tape.

## Description

This is a Python software made to display NHL live scores, stats, and more of your favorite teams, on a Raspberry Pi driven RGB LED matrix. An LED matrix panel (also called a Dot led matrix or dot matrix) is a panel of LEDs used to build huge displays as you see in arenas, malls, time square, etc...

## Skill requirements (PLEASE READ)
I reckon that a lot of interest come from users that have little to no experience with a raspberry pi or computers and how to set up and use electronic devices in general. To help yourself here are some basic skills you need in order to set up and use this software and the device you are about to build. 

* Basic knowledge of Bash command language and terminal navigation. Here is a starting point https://www.raspberrypi.org/documentation/linux/usage/commands.md
* Basic Knowledge of Electronics. 
* Willingness to fail and keep trying.
* (Optional but recommended) Basic soldering skill. 

This documentation offers technical information related to the installation and execution of this software only. You will need to figure out other unrelated technical processes through tutorials or searching on google.


## Disclaimer

This project relies on an undocumented NHL API which is also what nhl.com use. The data is not always accurate and might have delays and errors that's out of our control.

  

## Tutorials from other source

>"I followed instructions from somewhere else and I'm having issues"

  

This project is new and is in constant evolution. Please read the documentation and instructions to install and run this software provided here.

  

## Support and community

<a  href="assets/images/community_4.jpg"  target="_blank"><img  width="115"  src="assets/images/community_4.jpg"></a> <a  href="assets/images/community_2.jpg"  target="_blank"> <img  width="220"  src="assets/images/community_2.jpg"></a><a  href="assets/images/community_1.jpg"  target="_blank"> <img  width="220"  src="assets/images/community_1.jpg"></a> <a  href="assets/images/community_3.jpg"  target="_blank"> <img  width="220"  src="assets/images/community_3.jpg"></a>

**NEW on MARCH 2 2020***
The Discord Channel still exist, But We now use the new [Discussions](https://github.com/riffnshred/nhl-led-scoreboard/discussions) section. If you need help, are looking for resources, show off your setup or want to keep up with what's going on with the project, this is where it's all about.

## Requirements

Installation in a python virtual enviroment is now the preferred way of installation due to the upcoming Raspberry Pi OS Bookworm and Python 3.11.  The install.sh script will handle this for you (the venv will be installed in the directory ``nhlsb_venv`` in the home directory of the user doing the install).  This will change how the scoreboard is launched as you now need to reference the venv python and not the global python install. 

**Previous way with everything globally install as root user**

> `sudo python3 ./src/main.py [command line options]`

**Now with the venv**
> `sudo /home/pi/nhlsb-venv/bin/python3 ./src/main.py [command line options]`

Since version V1.0.0 you need python 3.3 and up.


## Time and data accuracy
The scoreboard refreshes the data at a faster rate (15 seconds by default, don't go faster than 10). This does not change the fact that the data from the API is refreshed every minute. The faster refresh rate allows catching the new data from the API faster.

Syncing the scoreboard with a TV Broadcast is, to my knowledge, impossible. The delay between the actual game and the TV broadcast is different depending on where you are in relation to the game's location. This also means that you will see the goal animation before it happens on TV sometimes. I'm working on this issue and looking to find a solution to implement a delay at some point. 

Also, it might happen the data shown on board might be wrong for a short time, even goals. That is because the API is drunk. If you see data that might be wrong, compare it to the nhl.com and see if it's different.


## Hardware and Assembly
Please refer to the [Hardware page](https://github.com/riffnshred/nhl-led-scoreboard/wiki/Hardware) in the wiki section. You will find everything you need to order and build your scoreboard.  

**IMPORTANT NOTE**: Even tho there are other ways to run an rgb led matrix, I only support for the Adafruit HAT and Adafruit Bonnet. They have a great tutorial on how to install both of them on their website. Follow these steps until **STEP 5** to assemble your setup. https://learn.adafruit.com/adafruit-rgb-matrix-bonnet-for-raspberry-pi/driving-matrices

If you create an issue because you are having trouble running your setup and you are using something different, I will close it and tell you to buy the appropriate parts or to check the [rpi-rgb-led-matrix ](https://github.com/hzeller/rpi-rgb-led-matrix) repo.


## Software Installation

### Method 1 - Using the nhl-led-scoreboard-img (Recommended)
You can now install, connect, configure and run the scoreboard using the new [nhl-led-scoreboard-img](https://github.com/falkyre/nhl-led-scoreboard-img)
PLEASE READ THE DOCUMENTATION AND TAKE YOUR TIME TO GO THROUGH THE PROCESS.
**NOTE**: This image has been tested but is still in Beta. If you have issues, Open a new issue on His repository. 

Download the image [HERE](https://github.com/falkyre/nhl-led-scoreboard-img/releases)


**Note that this images is generated AFTER I release a new update. keep an eye on the Badges at the top of the page or on the repository it self to see when the new image comes out**

### Method 2 - Standard installation and setup (For Dev and Modders).
This is the classic way to install and configure the scoreboard. If you want to do your own thing and add or modify components to your scoreboard, I recommend fallowing this guide to install, configure and run your scoreboard. 

[Step by step installation guide](https://github.com/riffnshred/nhl-led-scoreboard/wiki/Step-by-step-guide.)

### Method 3 - Software Emulation
You can install the software to run in an emulated mode via a variety of display adapters by using [RGBMatrixEmulator](https://github.com/ty-porter/RGBMatrixEmulator).

Installation is straight-forward using the emulator installer script appropriate for your operating system:

MacOS / Linux:

```sh
sh scripts/emulator_setup.sh
```

Windows:

```sh
TODO
```

Once your emulated software is installed, you can continue with [Step 5 of the manual setup guide].

Running the emulated version of the board is easy:

```sh
python3 src/main.py --emulated
```

See [RGBMatrixEmulator customization options] for further customization of the display.
 

## Shout-out

First, these two for making this repo top notch and already working on future versions:

- [Josh Kay](https://github.com/joshkay)

- [Sean Ostermann](https://github.com/falkyre)

This project was inspired by the [mlb-led-scoreboard](https://github.com/MLB-LED-Scoreboard/mlb-led-scoreboard). Go check it out and try it on your board, even if you are not a baseball fan, it's amazing.

I also used this [nhlscoreboard repo](https://github.com/quarterturn/nhlscoreboard) as a guide at the very beginning as I was learning python.
You all can thank [Drew Hynes](https://gitlab.com/dword4) for his hard work on documenting the free [nhl api](https://gitlab.com/dword4/nhlapi).

## Licensing

This project uses the GNU Public License. If you intend to sell these, the code must remain open source.
</details>
