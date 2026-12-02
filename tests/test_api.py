import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.data import DEFAULT_PATH
from app.db import get_db, init_db
from app.main import app

BET = {
    "placed_on": "2025-09-07",
    "market": "moneyline",
    "selection": "KC ML",
    "odds": -150,
    "closing_odds": -165,
    "stake": 30,
    "model_prob": 0.64,
}


@pytest.fixture()
def client():
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    init_db(engine)
    Session = sessionmaker(bind=engine, autoflush=False)

    def override():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override
    yield TestClient(app)  # no context manager: lifespan (default DB) is not run
    app.dependency_overrides.clear()


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_create_and_fetch_bet_with_derived_fields(client):
    r = client.post("/bets", json=BET)
    assert r.status_code == 201
    body = r.json()
    assert body["result"] == "pending" and body["profit"] is None
    assert body["clv"] > 0  # got -150, closed -165
    assert body["edge"] == pytest.approx(0.64 * (100 / 150) - 0.36)
    assert client.get(f"/bets/{body['id']}").json()["selection"] == "KC ML"


@pytest.mark.parametrize(
    "patch",
    [
        {"odds": -50},         # not a valid American price
        {"stake": 0},          # must be positive
        {"market": "parlay"},  # unsupported market
        {"model_prob": 1.2},   # not a probability
    ],
)
def test_validation_rejects_bad_input(client, patch):
    assert client.post("/bets", json={**BET, **patch}).status_code == 422


def test_settle_bet_via_patch(client):
    bet_id = client.post("/bets", json=BET).json()["id"]
    r = client.patch(f"/bets/{bet_id}", json={"result": "win"})
    assert r.status_code == 200
    assert r.json()["profit"] == pytest.approx(20.0)  # 30 at -150 wins 20


def test_filtering_and_stats(client):
    client.post("/bets", json=BET)
    client.post("/bets", json={**BET, "market": "spread", "odds": -110, "result": "loss"})
    assert len(client.get("/bets").json()) == 2
    assert len(client.get("/bets", params={"market": "spread"}).json()) == 1
    stats = client.get("/stats").json()
    assert stats["bets"] == 2 and stats["settled"] == 1
    assert stats["profit"] == -30.0


def test_delete_and_404(client):
    bet_id = client.post("/bets", json=BET).json()["id"]
    assert client.delete(f"/bets/{bet_id}").status_code == 204
    assert client.get(f"/bets/{bet_id}").status_code == 404
    assert client.delete(f"/bets/{bet_id}").status_code == 404
    assert client.patch("/bets/999", json={"result": "win"}).status_code == 404


def test_devig_endpoint(client):
    body = client.get("/tools/devig", params={"home": -110, "away": -110}).json()
    assert body["home_fair_prob"] == pytest.approx(0.5)
    assert client.get("/tools/devig", params={"home": -50, "away": 120}).status_code == 422


def test_kelly_endpoint(client):
    body = client.get(
        "/tools/kelly", params={"bankroll": 1000, "prob": 0.6, "odds": 100, "max_pct": 0.03}
    ).json()
    assert body["full_kelly_fraction"] == pytest.approx(0.2)
    assert body["suggested_stake"] == pytest.approx(30.0)


@pytest.mark.skipif(not DEFAULT_PATH.exists(), reason="run scripts/fetch_data.py first")
def test_model_ratings_and_backtest_endpoints(client):
    ratings = client.get("/model/ratings").json()
    assert 30 <= len(ratings["teams"]) <= 36
    assert ratings["teams"][0]["rating"] >= ratings["teams"][-1]["rating"]
    backtest = client.get("/model/backtest").json()
    assert backtest["first_season"] == 2006
    assert len(backtest["market_calibration"]) > 0


@pytest.mark.skipif(not DEFAULT_PATH.exists(), reason="run scripts/fetch_data.py first")
def test_model_predict_endpoint(client):
    r = client.get("/model/predict", params={"home": "KC", "away": "BUF"})
    assert r.status_code == 200
    body = r.json()
    assert body["home_win_prob"] + body["away_win_prob"] == pytest.approx(1.0, abs=1e-3)
