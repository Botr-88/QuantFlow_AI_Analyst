from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app
from app.models import Decision, Signal
from app.policy import evaluate_signal


def sample(**overrides):
    data = {
        "signal_id": "sample-01",
        "symbol": "XAUUSD",
        "side": "BUY",
        "timeframe": "5m",
        "timestamp": datetime.now(timezone.utc),
        "entry": 4200.0,
        "stop_loss": 4195.0,
        "take_profit": 4210.0,
        "data_source": "forexcom",
        "evidence": [],
    }
    data.update(overrides)
    return Signal.model_validate(data)


def test_unverified_broker_signal_waits_not_approves():
    result = evaluate_signal(sample())
    assert result.decision == Decision.WAIT
    assert result.model_used is False


def test_synthetic_data_rejected():
    assert evaluate_signal(sample(data_source="simulation")).decision == Decision.REJECT


def test_stale_signal_rejected():
    timestamp = datetime.now(timezone.utc) - timedelta(minutes=3)
    assert evaluate_signal(sample(timestamp=timestamp)).decision == Decision.REJECT


def test_bad_buy_geometry_rejected():
    assert evaluate_signal(sample(stop_loss=4205)).decision == Decision.REJECT


def test_bad_sell_geometry_rejected():
    assert evaluate_signal(sample(side="SELL", stop_loss=4190, take_profit=4195)).decision == Decision.REJECT


def test_insufficient_reward_risk_rejected():
    assert evaluate_signal(sample(take_profit=4205)).decision == Decision.REJECT


def test_no_timezone_rejected():
    try:
        sample(timestamp=datetime(2026, 12, 14))
    except ValueError:
        pass
    else:
        raise AssertionError("Naive signal timestamp must not validate")


def test_api_response():
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    data = sample().model_dump(mode="json")
    response = client.post("/v1/evaluate", json=data)
    assert response.status_code == 200
    assert response.json()["decision"] == "WAIT"
