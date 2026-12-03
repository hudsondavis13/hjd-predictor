# HJD Predictor

An NFL bet tracker with closing-line-value analytics and an Elo-based win-probability model, benchmarked honestly against the sportsbook market.

Built to answer one question properly: **does this model actually beat the market, and how would I know?**

![HJD Predictor dashboard in light mode](docs/dashboard-light.png)

<details>
<summary>Dark mode</summary>

![HJD Predictor dashboard in dark mode](docs/dashboard-dark.png)

</details>

> **Not betting advice.** All bets in the demo database are simulated (`sportsbook = "DemoBook"`). Nothing here is a claim that the model is profitable. See [Results](#results).

## Results

Walk-forward backtest on every NFL game from **2006 through the 2026 season to date** (5,459 decisive games with moneylines). Lower is better.

| Predictor | Log loss | Brier score |
| --- | --- | --- |
| Always predict the home-win rate | 0.6867 | – |
| **Elo model (this repo)** | **0.6292** | **0.2199** |
| Sportsbook closing line (de-vigged) | 0.6095 | 0.2111 |

What this says, plainly:

- The Elo model is **well calibrated** and clearly beats a naive baseline.
- It **does not beat the closing line**, which is the expected result. Closing lines are efficient, and a rating system built on scores alone doesn't have the information (injuries, QB changes, weather) that moves them.
- The demo bettor, which only bets when Elo disagrees with the market by 3%+, loses money (380 bets, about -7% ROI, with average CLV near zero by construction). The tracker surfacing that clearly is the point.

## What's in it

**Betting math** (`app/odds.py`): pure, unit-tested functions for odds conversion, proportional de-vigging, expected value and edge, Kelly sizing (fractional, with a hard cap), profit, ROI, and closing line value.

**Elo model** (`app/elo.py`): margin-of-victory adjusted, with home-field advantage and regression to the mean between seasons.

**Leakage-free backtest** (`app/backtest.py`): games are processed in chronological order. Each prediction uses only information available before kickoff, then the model updates. Scored with log loss, Brier score, and a calibration table. There is no random train/test split, which would leak future information in a time series.

**Bet tracker API** (`app/main.py`): FastAPI + SQLAlchemy + SQLite. CRUD for bets, a `/stats` endpoint (ROI, win rate, average CLV, percent of bets beating the close, breakdown by market, bankroll curve), plus `/model/predict`, `/model/ratings`, `/model/backtest`, `/tools/kelly`, and `/tools/devig`.

Derived values (profit, CLV, edge) are computed from stored facts rather than stored themselves, so they can never drift out of sync.

**Lineups** (`app/lineup.py`, `app/engine.py`): the game engine runs Elo, the totals model and a lineup model together. The lineup model rates each quarterback by his EPA per play (shrunk toward replacement level until he has a few hundred plays) and turns it into points for his team's offense; it also takes points off for running backs, receivers and tight ends listed Out or Doubtful, weighted by their recent yards, with the size learned from earlier seasons. If the listed starting quarterback is ruled out, the team's most-used other quarterback is assumed. Both Elo and the total learn from results against expectations that include these adjustments. `python scripts/run_lineup_backtest.py` compares the engine with and without them: on 2020 onward the win-probability log loss drops from 0.6351 to 0.6246 against the closing moneyline's 0.6078, and the total's average miss from 10.67 to 10.52 points against the closing total's 10.33. Betting the model's side of the spread still does not make money. Linemen, defenders and kickers are not covered.

**Edges** (`app/edges.py`, `#edges`): for each game the model's favorite side of the spread, moneyline and total is compared with the sportsbook's no-vig probability, and the week's biggest disagreements are ranked on the Edges tab and under each game's lines. `python scripts/run_edges_backtest.py` tests whether betting those picks since 2012 made money: it did not (about break-even on spreads, a small loss on moneylines), so the page presents them as disagreements to investigate, not as bets. Props aren't included because the data has no sportsbook prop lines.

**Your own sportsbook numbers:** on a game page, "Enter your sportsbook's numbers" takes a spread, moneyline and total with their odds and recomputes the disagreements against them (`/games/{id}/compare`). On the props board, each player has boxes for the book's line and its over and under odds, which give the model's chance against the book's no-vig chance and the edge. Entries are saved in the browser. One book at a time.

**Game totals** (`app/totals.py`): each team has an offense and a defense scoring rating that updates after every game, with weather and roof effects learned only from earlier seasons. It produces a projected total, a fair line, and over and under probabilities at the market's line. `python scripts/run_totals_backtest.py` scores it against the closing total on the same games. It is slightly less accurate than the market and its disagreements with the market have not predicted outcomes, so it is shown as a second opinion, not a bet signal.

**Sportsbook-style slate** (`app/slate.py`, `#slate` and `#game/<id>`): the app opens on the week's games with market spread, moneyline and total beside the model's win chance and edge. Each game page shows the market lines against the model's, then a props board with a tab per stat, fair lines, the factors behind each projection, a weather toggle, and a book-line input. Key injuries (QBs, RBs, WRs and TEs on the injury report) are listed for each team, and players ruled out are left off the board. The Props tab lists the week's games; open one to see its injuries and props without looking up players one at a time. Player lookup keeps the single-player view and the props backtest. Endpoints: `/slate` and `/games/{game_id}`.

**Dashboard** (`frontend/`): React + TypeScript (Vite). It opens with a plain-language verdict on the model-vs-market backtest, then a calibration chart, simulated betting results (KPIs, bankroll curve, closing-line-value histogram, sortable bets table), and a matchup tool that calls the model and the Kelly and de-vig endpoints. Charts are hand-built SVG on `d3-scale` and `d3-shape`, with no charting framework.

Design decisions worth knowing about:

- **Honest axes.** Log loss differences are small, so they are shown as a dot plot with a labeled non-zero axis rather than truncated bars.
- **Accessible by default.** Every chart has a table view, hover details are also reachable by keyboard, win/loss states pair an icon with a word, and the chart palette was validated for color-vision deficiency in both light and dark themes.
- **One filter row.** The season filter scopes the KPIs, both charts, and the table together, so the numbers always agree.
- **Tested logic.** Formatting, season filtering, KPIs, bankroll curve, and histogram binning are pure functions with unit tests.

## Player props

Projections for four markets (passing yards, rushing yards, receiving yards, receptions) from free nflverse weekly player stats, 2006 to the current season. Walk-forward, like the game model: each game is projected using only earlier games.

**The model.** A recency-weighted average of the player's own games (half-life of 6 games), shrunk toward the position average when history is short, then scaled by team efficiency and, where it helps, game-day weather: the player's own offense and the opposing defense, each as trailing EPA per play (run efficiency for rushing yards, pass efficiency for passing and receiving). Weather enters as three more graded inputs, how far sustained wind is above 10 mph, how far the temperature is below 40°F, and how much rain fell over the game (in 5 mm units), all zero for domes and closed roofs. Because the inputs scale with severity, a breeze or a drizzle moves a projection a little and a gale or a downpour moves it a lot. A role input compares his offensive snap share over the last two games with his usual share (nflverse snap counts, 2012 on), so a growing or shrinking role moves the projection before his yardage catches up. Injury inputs come from the weekly injury report (nflverse, 2009 on): whether he is listed questionable, how much usual snap share his teammates at the same position are missing because they are out or doubtful, whether his quarterback is out, and how much snap share other pass catchers are missing. Each projection in the backtest uses only the report posted before that game; live projections should be run after Friday's final report. The weights on all of these are learned walk-forward with a ridge regression, so they start at zero and only move as evidence accumulates. Past games are also cleaned of their weather effect before they enter a player's history, so one windy game doesn't drag down a later calm one. Over/under probabilities come from a gamma distribution whose spread is learned walk-forward, because yardage is right-skewed (a line at the mean goes over less than half the time).

**The honest caveat: no real lines.** There is no free source of historical prop lines, so this cannot say whether the model beats a sportsbook. Instead it asks two narrower questions:

1. Are the projections more accurate than simple baselines?
2. Are the over/under probabilities calibrated and sharper than a constant, measured against a **pseudo-line** set at the median of the player's last 8 games?

Qualifying player-games, 2008 onward (receiving markets 2009), starters only (recent average above a floor a book would post a line for):

| Market | Games | MAE, model | MAE, last 5 avg | Brier skill vs constant |
| --- | --- | --- | --- | --- |
| Passing yards | 8,911 | 63.8 | 67.2 | +3.7% |
| Rushing yards | 12,405 | 27.9 | 29.5 | +4.4% |
| Receiving yards | 30,030 | 26.2 | 27.9 | +3.9% |
| Receptions | 32,677 | 1.75 | 1.86 | +4.4% |

The projection is about 5-6% more accurate than the last-five average, and the probabilities carry a small but consistent edge over always predicting the over-rate. That is a real signal and a modest one. Sportsbooks set lines using injuries, game script, and matchup data this model never sees, so treat the table as "better than a naive average", not "beats the market".

Things the backtest found that are worth knowing:

- **Team efficiency helps, but only a little.** Against the same model using only the player's own history, it improved RMSE, Brier score, and log loss in all four markets, by roughly 0.1-0.5% on error and 0.0003-0.0010 on Brier. The clearest signal is run defense: a defense allowing 0.1 more EPA per rush than average is worth about +11% to an opposing back's yardage. A team's own run efficiency carried no positive weight for its backs.
- **Weather helps in some markets, and it matters most in the rare bad games.** Wind of 15 mph or more, or 32°F and colder, shows up in about 11% of outdoor games. There, quarterbacks threw about 15 fewer yards than the model projected, and weather cuts that error roughly in half. Overall accuracy improves by 0.3% for passing yards, 0.2% for receiving yards and 0.1% for receptions. **It did not improve rushing yards**, so the model leaves weather out there.
- **The weather result survives forecast error.** The backtest uses recorded conditions, but a real forecast is off. `python scripts/weather_robustness.py` adds seeded random error to every game's wind and temperature. At about 3 mph and 3°F the passing-yards gain falls from 0.32% to 0.24% and the receiving-yards gain from 0.21% to 0.19%. At 6 mph and 6°F it is 0.14% and 0.15%.
- **A simpler opponent adjustment did not help.** Scaling by how much a defense has over- or under-allowed against projections (`model_with_opponent`) was worse in three of four markets.
- **A coin-flip benchmark would have flattered the model.** Yardage is skewed, so over-rates sit at 41-48%, not 50%. Skill is measured against a constant over-rate instead.
- **Early exits count.** Games where a player barely appeared stay in both the history and the scoring, because a bettor cannot know in advance who will get hurt.

![Player props view](docs/props-light.png)

The dashboard's **Player props** tab (top right, or `#props` in the URL) shows the accuracy comparison, a player lookup that sets a fair line for the next scheduled game, and calibration charts per stat. The lookup shows the recent games, the team ratings, and each step behind the number.

**Live forecasts.** For the next scheduled game, `/props/project` fetches the kickoff-hour forecast from [Open-Meteo](https://open-meteo.com) (free, no API key) and applies it. Games more than 16 days out, domes, and neutral-site games get no forecast, and the response says why. Forecasts are cached for three hours. Because the sandbox this was built in could not reach Open-Meteo, the forecast client is tested against recorded responses, and the first live call happens on your machine.

API: `GET /props/backtest`, `GET /props/players?q=` and `GET /props/project?player=Mahomes&market=passing_yards&line=275.5` (opponent defaults to the next scheduled game). The projection response includes the efficiency factor and the two team ratings behind it.

## Methodology notes

**De-vigging.** Moneyline prices include the book's margin, so the two implied probabilities sum to more than 1. I remove it proportionally to get fair probabilities. Power and Shin methods exist but differ little on two-way markets.

**Closing line value (CLV).** `clv = closing_implied_prob - bet_implied_prob` for the side bet. Positive means you got a better price than the final market. Win/loss over a few hundred bets is mostly noise; CLV is a much faster signal of whether the process is sound.

**Kelly sizing.** Full Kelly is `(b*p - q) / b`. It is very sensitive to probability errors, so stakes use quarter Kelly with a hard cap on bankroll percentage, and negative edge sizes to zero.

**Demo data.** Real game results and real historical moneylines from [nflverse](https://github.com/nflverse/nfldata). The source file has one price per game, so "bet-time" odds are the recorded line plus small random noise. That makes CLV demonstrable but means demo CLV is not evidence of price-shopping skill.

## Quickstart

**Backend** (Python 3.11+):

```bash
python -m venv .venv
source .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt

python scripts/fetch_data.py     # download nflverse games, odds and player stats
python scripts/run_backtest.py   # reproduce the results table
python scripts/run_props_backtest.py  # player-prop projection backtest
python scripts/fetch_snap_counts.py  # one-time snap counts (under a minute)
python scripts/fetch_injuries.py     # injury reports; run again each week in season
python scripts/fetch_weather_history.py  # one-time rain download from Open-Meteo (~10 min)
python scripts/weather_robustness.py  # weather gain under forecast error
python scripts/seed_demo.py      # load simulated demo bets
uvicorn app.main:app --reload    # API docs at http://localhost:8000/docs

pytest                           # 97 tests
```

**Dashboard** (Node 22.12+), in a second terminal with the API running:

```bash
cd frontend
npm install
npm run dev                      # http://localhost:5173 (proxies /api to port 8000)

npm test                         # 37 tests
npm run build                    # type-check + production build
```

To host the dashboard separately from the API, set `VITE_API_URL` to the API's origin at build time and add the dashboard's origin to `HJD_CORS_ORIGINS` on the API.

## Project layout

```
app/
  odds.py           betting math (pure functions)
  props.py          player-prop projections, gamma over/under, backtest
  snaps.py          snap shares joined to player stats
  injuries.py       weekly injury reports
  weather.py        historical conditions, rain archive helpers, Open-Meteo forecast client
  engine.py         Elo + totals + lineup models run together
  lineup.py         quarterback and skill-player adjustments
  edges.py          model-vs-book disagreements by market
  totals.py         game totals: scoring ratings, weather effect, backtest
  slate.py          weekly schedule, market vs model lines per game
  props_service.py  cached loaders for the props endpoints
  elo.py            Elo rating model
  backtest.py       walk-forward evaluation, log loss, Brier, calibration
  data.py           nflverse loader, market probabilities
  model_service.py  trains Elo on full history, serves predictions
  stats.py          aggregate bet analytics
  models.py         SQLAlchemy Bet model
  schemas.py        Pydantic request/response models
  main.py           FastAPI routes
scripts/            fetch_data, fetch_snap_counts, fetch_injuries, fetch_weather_history, run_backtest, run_props_backtest, run_totals_backtest, run_edges_backtest, run_lineup_backtest, weather_robustness, seed_demo
tests/              lineup, edges, totals, slate, odds, elo, backtest, props, weather, snaps, injuries, model service, stats, API
frontend/
  src/api.ts        typed API client
  src/lib/          formatting, stats helpers (with tests), hooks
  src/components/   charts, tables, matchup tool, shared pieces
  src/styles.css    design tokens (light and dark) and layout
docs/               dashboard screenshots
```

## Known limitations

- Elo uses scores only. It knows nothing about injuries, starting quarterback, rest, or weather.
- Game model is moneyline only. Spreads and totals are accepted by the tracker but not modeled.
- Weather is limited to wind and temperature. Historical precipitation isn't in the data, so rain and snow are shown in the forecast but not modeled. The forecast wind is a 10 meter reading, not the wind inside the stadium.
- Player props have no historical lines, so there is no market benchmark for them. Injury status is only as current as the last report loaded, there is no depth-chart input (nflverse's weekly depth charts stopped in 2025), and the pseudo-line is a stand-in, not a sportsbook.
- One price per game in the source data, so real line movement isn't available for historical CLV.
- No authentication; this is a single-user local tool.
- The dashboard loads every bet at once and filters in the browser. That is fine for thousands of bets; beyond that it should filter on the server.

## Roadmap

- [x] React + TypeScript dashboard (bankroll curve, CLV chart, calibration plot)
- [ ] Add features beyond Elo (rest days, QB-adjusted ratings) and measure the log-loss improvement against the market
- [ ] Scheduled odds ingestion so real closing lines are captured automatically
- [x] Player-prop projections with a walk-forward backtest
- [ ] Capture real prop lines going forward (odds API free tier) to score against a market
- [x] Props view in the dashboard
- [x] Weather inputs (wind, cold and rain, graded by severity) with a live forecast for the next game
- [x] Snap-share role input
- [x] Injury report inputs (own status, teammates out)
- [ ] Report the rain result once the history has been downloaded and backtested
- [ ] Spread model with cover-probability calibration

## Backup inflation and injured reserve (v1.13)

- **A backup's hot games no longer count at face value.** When a regular at his position was out (listed Out or Doubtful, or simply missing from the game), the backup's yards and snap share from that game are divided by `1 + 0.4 × units of absence` before they enter his history. That stops a fill-in's three big games from reading as his normal level. Measured honestly (the only inputs for the game being predicted are those known before kickoff; who actually played is used only to clean history afterwards), on 2015+ the average miss went from 26.10 to 25.89 on rushing yards and from 24.88 to 24.64 on receiving yards. It made passing yards (63.4 to 65.8) and receptions (1.746 to 1.752) worse, so those two markets leave history uncleaned. A game where a regular played under half his usual snaps (left early, limited) counts as a partial absence, so in-game injuries are covered for rushing and receiving.
- **Absences the report misses are inferred.** A player with at least 30% of his team's usual snaps at his position who played within the last 4 weeks but is not in the game counts as absent. This only runs when injury data is loaded.
- **Players presumed out.** Injured-reserve players drop off the weekly report, so a regular who has missed his team's last 2 or more games and is not listed Questionable or Doubtful on a posted report is left off the board and treated as out for his teammates. The board says so. Once a report lists him as playable he comes back.
- If the report for the week is not posted yet, the board still assumes the current absences continue.

## Injured reserve (v1.14)

Players on injured reserve drop off the weekly injury report, so the report alone never says they are out. The weekly rosters from nflverse do: a player's `status` is `RES` while he is on IR, and the file is set before each week's games, so it is known in advance.

- `python scripts/fetch_rosters.py` downloads them (2009 on). Run it each week along with `fetch_injuries.py`, then restart the API.
- IR players are added to the "out" list with status `IR`, unless the report already lists them. They feed both models: the props board leaves them off and lifts their teammates, and the game model counts a missing starting quarterback or skill player even before the Friday report is posted.
- **Game model:** only a player's first 3 weeks on IR count. After that the team's rating has already adapted to losing him, and counting him again overstates the effect. 2020+ win-probability log loss 0.6246 to 0.6242, total miss 10.52 to 10.51.
- **Props model:** every week on IR counts. Mean absolute miss since 2015: rushing yards 25.80 to 25.79, receiving yards 24.69 to 24.64, receptions unchanged at 1.742.
- Both gains are small. IR is mostly already reflected in what the models see; the value is in not projecting players who cannot play.
- The rule from v1.13 (a regular who missed 2+ straight games and is on no posted report as playable is presumed out) stays as a fallback for players the roster doesn't mark.

## Starting quarterback on the props board (v1.16)

The passing prop now goes to the quarterback the schedule names as the starter, not whoever led the team recently. He is projected even with little recent playing time, a recent drop in his snaps is not held against him (he was the backup), and the quarterbacks he replaces are listed as "Not starting" and count as out for their teammates' projections. Running backs, receivers and tight ends have no depth chart in the data, so they are still chosen by recent usage and the injury and roster inputs.

## Sportsbook lines from The Odds API (v1.18)

- `python scripts/fetch_lines.py` saves the slate's spreads, totals and moneylines from about nine US sportsbooks to `data/lines/lines_<date>_<time>.csv`. It needs a free key from the-odds-api.com in `data/odds_api_key.txt` (not committed). A plain run costs about 3 of the 500 free monthly credits, refuses to run again within 6 hours, and `--props` asks before spending credits on player props.
- The app reads every file in `data/lines/` and uses the **median across books** for each game: the median spread and total, and the median price at that number. A newer file replaces an older one game by game. The game page says which source the lines came from and when they were fetched.
- Numbers typed into the game page still override the file, one at a time. Order of precedence: typed, then saved sportsbook lines, then the nflverse schedule file.

## Sportsbook prop lines (v1.20)

- `python scripts/fetch_lines.py --props-only` fetches player props (passing, rushing and receiving yards, receptions) for games starting in the next 5 days (`--days 3` for fewer) and saves them to `data/lines/props_<date>_<time>.csv`. Finding the games is free; each game costs 1 credit per market, so about 4 per game. It tells you the total and asks before spending.
- The props board shows the median line across books next to the model's fair line, with both prices at that line, and calculates the edge. Names are matched without suffixes or punctuation ("Kenneth Walker III" matches "Kenneth Walker"). Typed numbers still override.
- A props file never replaces a game's spread, total or moneyline, and a newer props file replaces an older one game by game.

## Bigger roles absorb more, and the model is pulled toward the book (v1.21)

- **Role split.** Teammates-out adjustments are now multiplied by his usual role (his usual snap share against a typical starter's), so an every-down player gets more of what a missing teammate leaves than a bit player does. Kept only where it helped on the 2015+ backtest: receiving yards 24.636 to 24.616, receptions 1.746 to 1.743. It made passing and rushing slightly worse (63.406 to 63.417, 25.894 to 25.900), so those stay off. The gain is small.
- **Blend with the sportsbook.** When a line is known (saved from the API or typed), the projection is pulled toward it: 35% model by default, 20% where a role or injury adjustment moved the projection by a quarter or more, and 10% where the model's median is 35% or more away from the line, with a "Check news" flag, because a gap that large usually means news the model doesn't have. A posted line is treated as the middle of the distribution. The page shows the blended chance and the model-alone chance side by side.
- **These weights are judgment calls, not measured.** There is no history of prop lines to learn them from. Save each week's prop file and they can be tested later.

## Every listed player gets a projection, and the best line is shown (v1.22)

- Any player a sportsbook posts a prop for is projected, even if he is outside the top few on his team or his recent numbers are below the usual cutoff (Darnell Mooney is the example). On the week 13 file, 281 matched entries had a line and only 4 could not be projected: CJ Daniels (fewer than 3 games of history) and Max Klare (not in the stats data). Anyone the model cannot project is listed under the board with the reason, so nothing is silently missing.
- Each prop shows the best over (the lowest line, then the best price) and the best under (the highest line, then the best price), with the sportsbook. Hovering shows every book's line and prices.

## Anytime touchdowns (v1.23)

Every upcoming game's page now has an anytime-touchdown table (a rushing or receiving touchdown; passing touchdowns do not count, as at the books). Each player gets a chance, fair American odds, his touchdowns in his last five games, and, when `fetch_lines.py --props` has been run, the best book price and the edge against it.

- **Model: plain player history.** Walk-forward backtest, 2015 on, 53,324 player-games, base rate 22.0% (Brier / log loss): constant rate 0.1715 / 0.5266; player history only 0.1620 / 0.5020; full model with opponent, role and injury terms 0.1629 / 0.5071; the full model rescaled to the observed rate 0.1624 / 0.5040. The extra terms did not help, so the board uses the history rate (`1 - exp(-expected touchdowns)`). It beats a constant by a modest margin; touchdowns are noisy.
- **Edge is not free money.** A book's price includes its margin, so the edge shown is the model's chance minus the chance the *best* price implies. The model has not been tested against closing touchdown prices (there is no price history), so treat a large edge as a prompt to check the player's status, not as a bet signal.
- **Prices:** `player_anytime_td` is now one of five markets in `fetch_lines.py` (5 credits per game instead of 4). It is a one-sided "Yes" price with no line, read separately from the over/under props.
- Players the book prices but the model cannot project (rookies, fewer than the minimum games) are listed under the table with the reason.
