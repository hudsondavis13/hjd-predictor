import os

import pytest

# Keep the API from training the props models in a background thread during tests.
os.environ.setdefault("HJD_WARMUP", "0")


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never call the real weather API; forecasts fail closed unless a test supplies a fake."""
    from app import weather

    def refuse(url):
        raise RuntimeError("network is disabled in tests")

    monkeypatch.setattr(weather, "_get_json", refuse)
    weather._cache.clear()
