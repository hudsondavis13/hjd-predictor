import pytest

from app import edges


def summary(*, home_spread=-3.0, home_margin=3.0, home_ml=-150, away_ml=130, win=0.62, total=44.5, p_over=0.55, played=False, **extra):
    from app import odds

    p_home_book = odds.remove_vig([home_ml, away_ml])[0] if home_ml and away_ml else None
    return {
        "played": played, "home": "HOM", "away": "AWY", "game_id": "g",
        "market": {
            "home_spread": home_spread, "home_spread_odds": -110, "away_spread_odds": -110,
            "home_moneyline": home_ml, "away_moneyline": away_ml, "total": total, "over_odds": -110, "under_odds": -110,
        },
        "model": {"home_margin": home_margin, "home_win_prob": win, "home_edge": None if p_home_book is None else win - p_home_book, "market_home_prob": p_home_book},
        "total": {"p_over": p_over, "p_under": 1 - p_over, "market_over_prob": 0.5} if total is not None else None,
        **extra,
    }


def test_cover_probability_is_even_when_the_model_agrees_with_the_spread():
    assert edges.cover_probability(3.0, -3.0) == pytest.approx(0.5)
    assert edges.cover_probability(7.0, -3.0) > 0.6
    assert edges.cover_probability(-1.0, -3.0) < 0.5


def test_rams_style_gap_picks_the_underdog_the_model_likes():
    # Home is a 2.5-point underdog in the book, but the model has it winning by 4.
    out = edges.game_edges(summary(home_spread=2.5, home_margin=4.0, home_ml=108, away_ml=-127, win=0.63))
    spread = next(e for e in out if e["market"] == "Spread")
    assert spread["pick"] == "HOM" and spread["line"] == "+2.5" and spread["edge"] > 0.15
    ml = next(e for e in out if e["market"] == "Moneyline")
    assert ml["pick"] == "HOM" and ml["line"] == "+108" and ml["price"] == 108
    assert ml["ev_per_unit"] > 0


def test_picks_flip_to_the_other_side_when_the_model_likes_the_visitor():
    out = edges.game_edges(summary(home_spread=-3.0, home_margin=-4.0, win=0.35))
    spread = next(e for e in out if e["market"] == "Spread")
    assert spread["pick"] == "AWY" and spread["line"] == "+3"
    assert next(e for e in out if e["market"] == "Moneyline")["pick"] == "AWY"


def test_total_picks_over_or_under_and_sorting_is_by_edge():
    over = edges.game_edges(summary(p_over=0.7))
    assert [e["edge"] for e in over] == sorted((e["edge"] for e in over), reverse=True)
    t = next(e for e in over if e["market"] == "Total")
    assert t["pick"] == "Over" and t["line"] == "44.5" and t["edge"] == pytest.approx(0.2)
    assert next(e for e in edges.game_edges(summary(p_over=0.3)) if e["market"] == "Total")["pick"] == "Under"


def test_flags_follow_the_thresholds():
    t = next(e for e in edges.game_edges(summary(p_over=0.7)) if e["market"] == "Total")
    assert t["lean"] and t["large"]
    small = next(e for e in edges.game_edges(summary(p_over=0.51)) if e["market"] == "Total")
    assert not small["lean"] and not small["large"]


def test_played_games_and_missing_lines_give_nothing():
    assert edges.game_edges(summary(played=True)) == []
    out = edges.game_edges(summary(home_spread=None, home_ml=None, away_ml=None, total=None))
    assert out == []
    assert {e["market"] for e in edges.game_edges(summary(total=None))} == {"Spread", "Moneyline"}


def test_week_edges_flattens_and_ranks_across_games():
    a = {**summary(p_over=0.7), "game_id": "a", "gameday": "2026-12-06", "gametime": "13:00"}
    b = {**summary(p_over=0.52), "game_id": "b", "gameday": "2026-12-06", "gametime": "16:25"}
    a["edges"], b["edges"] = edges.game_edges(a), edges.game_edges(b)
    top = edges.week_edges([a, b], limit=3)
    assert len(top) == 3 and top[0]["game_id"] == "a" and top[0]["market"] == "Total"
    assert [e["edge"] for e in top] == sorted((e["edge"] for e in top), reverse=True)
