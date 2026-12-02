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

**Dashboard** (`frontend/`): React + TypeScript (Vite). It opens with a plain-language verdict on the model-vs-market backtest, then a calibration chart, simulated betting results (KPIs, bankroll curve, closing-line-value histogram, sortable bets table), and a matchup tool that calls the model and the Kelly and de-vig endpoints. Charts are hand-built SVG on `d3-scale` and `d3-shape`, with no charting framework.

Design decisions worth knowing about:

- **Honest axes.** Log loss differences are small, so they are shown as a dot plot with a labeled non-zero axis rather than truncated bars.
- **Accessible by default.** Every chart has a table view, hover details are also reachable by keyboard, win/loss states pair an icon with a word, and the chart palette was validated for color-vision deficiency in both light and dark themes.
- **One filter row.** The season filter scopes the KPIs, both charts, and the table together, so the numbers always agree.
- **Tested logic.** Formatting, season filtering, KPIs, bankroll curve, and histogram binning are pure functions with unit tests.

## Player props

Projections for four markets (passing yards, rushing yards, receiving yards, receptions) from free nflverse weekly player stats, 2006 to the current season. Walk-forward, like the game model: each game is projected using only earlier games.

**The model.** A recency-weighted average of the player's own games (half-life of 6 games), shrunk toward the position average when history is short, then scaled by team efficiency: the player's own offense and the opposing defense, each as trailing EPA per play (run efficiency for rushing yards, pass efficiency for passing and receiving). The weights on those two ratings are learned walk-forward with a ridge regression, so they start at zero and only move as evidence accumulates. Over/under probabilities come from a gamma distribution whose spread is learned walk-forward, because yardage is right-skewed (a line at the mean goes over less than half the time).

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
- **A simpler opponent adjustment did not help.** Scaling by how much a defense has over- or under-allowed against projections (`model_with_opponent`) was worse in three of four markets.
- **A coin-flip benchmark would have flattered the model.** Yardage is skewed, so over-rates sit at 41-48%, not 50%. Skill is measured against a constant over-rate instead.
- **Early exits count.** Games where a player barely appeared stay in both the history and the scoring, because a bettor cannot know in advance who will get hurt.

![Player props view](docs/props-light.png)

The dashboard's **Player props** tab (top right, or `#props` in the URL) shows the accuracy comparison, a player lookup that sets a fair line for the next scheduled game, and calibration charts per stat. The lookup shows the recent games, the team ratings, and each step behind the number.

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
python scripts/seed_demo.py      # load simulated demo bets
uvicorn app.main:app --reload    # API docs at http://localhost:8000/docs

pytest                           # 78 tests
```

**Dashboard** (Node 22.12+), in a second terminal with the API running:

```bash
cd frontend
npm install
npm run dev                      # http://localhost:5173 (proxies /api to port 8000)

npm test                         # 34 tests
npm run build                    # type-check + production build
```

To host the dashboard separately from the API, set `VITE_API_URL` to the API's origin at build time and add the dashboard's origin to `HJD_CORS_ORIGINS` on the API.

## Project layout

```
app/
  odds.py           betting math (pure functions)
  props.py          player-prop projections, gamma over/under, backtest
  props_service.py  cached loaders for the props endpoints
  elo.py            Elo rating model
  backtest.py       walk-forward evaluation, log loss, Brier, calibration
  data.py           nflverse loader, market probabilities
  model_service.py  trains Elo on full history, serves predictions
  stats.py          aggregate bet analytics
  models.py         SQLAlchemy Bet model
  schemas.py        Pydantic request/response models
  main.py           FastAPI routes
scripts/            fetch_data, run_backtest, run_props_backtest, seed_demo
tests/              odds, elo, backtest, props, model service, stats, API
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
- Player props have no historical lines, so there is no market benchmark for them. Injuries, snap counts, and weather are not modeled, and the pseudo-line is a stand-in, not a sportsbook.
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
- [ ] Spread model with cover-probability calibration
