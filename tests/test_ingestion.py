import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

URL = "/v1/signals"


@pytest.fixture
def key(monkeypatch):
    value = token_urlsafe(32)
    monkeypatch.setenv("QUANTFLOW_INGESTION_API_KEY", value)
    monkeypatch.delenv("QUANTFLOW_INGESTION_MAX_BODY_BYTES", raising=False)
    return value


@pytest.fixture
def client(key):
    return TestClient(create_app())


def payload(**overrides):
    return {
        "signal_id": "provider-001",
        "symbol": "XAUUSD",
        "side": "BUY",
        "timeframe": "5m",
        "timestamp": datetime.now(timezone(timedelta(hours=7))).isoformat(),
        "entry": 4200,
        "stop_loss": 4195,
        "take_profit": 4210,
        "data_source": "forexcom",
        **overrides,
    }


def test_valid_key_returns_unique_receipts_and_utc_timestamps(client, key):
    signal = payload()
    receipts = []
    for _ in range(2):
        response = client.post(URL, headers={"X-API-Key": key}, json=signal)
        assert response.status_code == 200
        receipts.append(response.json())

    assert receipts[0]["ingestion_id"] != receipts[1]["ingestion_id"]
    for receipt in receipts:
        assert UUID(receipt["ingestion_id"]).version == 4
        evaluation = receipt["evaluation"]
        assert evaluation["signal_id"] == signal["signal_id"]
        assert evaluation["decision"] == "WAIT"
        assert evaluation["model_used"] is False
        for timestamp in (receipt["received_at"], evaluation["evaluated_at"]):
            assert datetime.fromisoformat(timestamp).utcoffset() == timedelta(0)


@pytest.mark.parametrize("credential", ["missing", "empty", "malformed", "incorrect", "duplicate"])
def test_invalid_credentials_are_rejected_before_body_parsing(client, key, credential):
    headers = {
        "missing": [],
        "empty": [("X-API-Key", "")],
        "malformed": [("X-API-Key", "invalid format")],
        "incorrect": [("X-API-Key", token_urlsafe(32))],
        "duplicate": [("X-API-Key", key), ("X-API-Key", key)],
    }[credential]
    response = client.post(URL, headers=headers, content=b"\xff")
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "APIKey"
    assert response.json() == {
        "error": {
            "code": "invalid_credentials",
            "message": "A valid X-API-Key header is required.",
        },
    }


def test_unconfigured_ingestion_is_closed_but_existing_routes_work(monkeypatch):
    monkeypatch.delenv("QUANTFLOW_INGESTION_API_KEY", raising=False)
    monkeypatch.delenv("QUANTFLOW_INGESTION_MAX_BODY_BYTES", raising=False)
    client = TestClient(create_app())
    response = client.post(URL, json=payload())
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ingestion_unavailable"
    assert client.get("/health").status_code == 200
    assert client.post("/v1/evaluate", json=payload()).json()["decision"] == "WAIT"


@pytest.mark.parametrize(
    "change",
    [
        {"entry": "4200"},
        {"entry": True},
        {"entry": -1},
        {"timestamp": 1_800_000_000},
        {"timestamp": "2026-12-14T12:00:00"},
        {"timestamp": "2026-12-14T12:00:00+01:60"},
        {"signal_id": " "},
        {"symbol": "\ud800"},
        {"side": "buy"},
        {"unknown": "sensitive value"},
        {"evidence": [{"name": "delta", "value": "positive", "extra": "sensitive value"}]},
    ],
)
def test_strict_validation(client, key, change):
    response = client.post(
        URL,
        headers={"X-API-Key": key, "Content-Type": "application/json"},
        content=json.dumps(payload(**change)),
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_payload"
    assert "sensitive" not in response.text


@pytest.mark.parametrize(
    "body",
    [b"", b"{", b"[]", b"\xff", b'{"signal_id":"a","signal_id":"b"}', b'{"entry":NaN}'],
)
def test_invalid_json(client, key, body):
    response = client.post(
        URL, headers={"X-API-Key": key, "Content-Type": "application/json"}, content=body
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_payload"


def test_duplicate_key_cannot_override_a_valid_payload(client, key):
    body = json.dumps(payload())[:-1] + ', "entry": 4201}'
    response = client.post(
        URL, headers={"X-API-Key": key, "Content-Type": "application/json"}, content=body
    )
    assert response.status_code == 422


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Content-Type": "text/plain"},
        {"Content-Type": "application/json", "Content-Encoding": "gzip"},
    ],
)
def test_unsupported_media(client, key, headers):
    response = client.post(URL, headers={"X-API-Key": key, **headers}, content=b"{}")
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "unsupported_media_type"


def test_payload_at_limit_and_declared_over_limit(monkeypatch, key):
    body = json.dumps(payload()).encode()
    monkeypatch.setenv("QUANTFLOW_INGESTION_MAX_BODY_BYTES", str(len(body)))
    client = TestClient(create_app())
    headers = {"X-API-Key": key, "Content-Type": "application/json"}
    assert client.post(URL, headers=headers, content=body).status_code == 200
    response = client.post(URL, headers=headers, content=body + b" ")
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


@pytest.mark.parametrize("declared_length", [None, "10"])
def test_streaming_limit_with_missing_or_inaccurate_length(monkeypatch, key, declared_length):
    monkeypatch.setenv("QUANTFLOW_INGESTION_MAX_BODY_BYTES", "10")
    headers = {"X-API-Key": key, "Content-Type": "application/json"}
    if declared_length is not None:
        headers["Content-Length"] = declared_length

    async def body():
        yield b" " * 10
        yield b" "
        pytest.fail("The server continued reading after the byte limit")

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=create_app()), base_url="http://testserver"
        ) as client:
            return await client.post(URL, headers=headers, content=body())

    response = asyncio.run(request())
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"


def test_synthetic_signals_still_rejected(client, key):
    response = client.post(URL, headers={"X-API-Key": key}, json=payload(data_source="simulation"))
    assert response.status_code == 200
    assert response.json()["evaluation"]["decision"] == "REJECT"


def test_unrepresentable_risk_reward_remains_json_serializable(client, key):
    response = client.post(
        URL,
        headers={"X-API-Key": key},
        json=payload(entry=1e-300, stop_loss=5e-301, take_profit=1e300),
    )
    assert response.status_code == 200
    assert response.json()["evaluation"]["decision"] == "WAIT"
    assert response.json()["evaluation"]["risk_reward"] is None


def test_logs_and_errors_omit_credentials_and_payload(client, key, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.quantflow.ingestion")
    supplied = token_urlsafe(32)
    signal = payload(signal_id="private-provider-id", evidence=[{"name": "private-name", "value": key}])
    assert client.post(URL, headers={"X-API-Key": key}, json=signal).status_code == 200
    invalid_body = client.post(URL, headers={"X-API-Key": key}, json={**signal, key: supplied})
    invalid_key = client.post(URL, headers={"X-API-Key": supplied}, json=signal)

    assert invalid_body.status_code == 422
    assert invalid_key.status_code == 401
    for sensitive in (key, supplied, "private-provider-id", "private-name"):
        assert sensitive not in caplog.text
        assert sensitive not in invalid_body.text
        assert sensitive not in invalid_key.text
    assert "signal_ingested" in caplog.text
    assert "signal_ingestion_rejected" in caplog.text


def test_invalid_configuration_does_not_disclose_key(monkeypatch):
    invalid_key = token_urlsafe(8)
    monkeypatch.setenv("QUANTFLOW_INGESTION_API_KEY", invalid_key)
    with pytest.raises(ValueError) as exc:
        create_app()
    assert invalid_key not in str(exc.value)


def test_config_repr_and_invalid_body_limit(monkeypatch, key):
    monkeypatch.setenv("QUANTFLOW_INGESTION_MAX_BODY_BYTES", "")
    settings = Settings.from_env()
    assert settings.ingestion_max_body_bytes == 65_536
    assert key not in repr(settings)
    monkeypatch.setenv("QUANTFLOW_INGESTION_MAX_BODY_BYTES", "1048577")
    with pytest.raises(ValueError, match="QUANTFLOW_INGESTION_MAX_BODY_BYTES"):
        create_app()


def test_openapi_includes_ingestion_contract(client):
    schema = client.get("/openapi.json").json()
    operation = schema["paths"][URL]["post"]
    assert operation["security"] == [{"QuantFlowApiKey": []}]
    assert schema["components"]["securitySchemes"]["QuantFlowApiKey"]["name"] == "X-API-Key"
    assert operation["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/IngestionSignal",
    }
    assert set(operation["responses"]) == {"200", "401", "413", "415", "422", "503"}
