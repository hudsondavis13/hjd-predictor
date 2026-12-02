from app.model_service import fair_american, latest_season_ratings, train


def game(season, week, home, away, hs, as_):
    return {
        "season": season,
        "week": week,
        "gameday": f"{season}-09-{week:02d}",
        "home_team": home,
        "away_team": away,
        "home_score": hs,
        "away_score": as_,
        "neutral": False,
    }


def test_train_rewards_repeated_winners():
    model = train([game(2024, w, "A", "B", 30, 10) for w in range(1, 6)])
    assert model.rating("A") > 1500 > model.rating("B")


def test_latest_season_ratings_drops_defunct_teams_and_sorts():
    games = [
        game(2019, 1, "OAK", "SD", 20, 10),
        game(2024, 1, "KC", "BUF", 27, 24),
        game(2025, 1, "KC", "LV", 30, 10),
        game(2025, 2, "BUF", "LV", 24, 20),
    ]
    out = latest_season_ratings(train(games), games)
    teams = [t["team"] for t in out["teams"]]
    assert out["season"] == 2025
    assert set(teams) == {"KC", "BUF", "LV"}  # OAK and SD played before the window
    ratings = [t["rating"] for t in out["teams"]]
    assert ratings == sorted(ratings, reverse=True)


def test_fair_american_odds():
    assert fair_american(0.5) == 100
    assert fair_american(0.6) == -150
    assert fair_american(0.4) == 150
