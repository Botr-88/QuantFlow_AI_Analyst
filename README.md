# QuantFlow AI Analyst

Independent advisory-only validation service for QuantFlow signals, built with Python and FastAPI.

Version 0.1 supports authenticated ingestion from a QuantFlow exporter or adapter and deterministic, advisory-only evaluation. The service has no live feed, LLM integration, or trade execution.

## Install

Python 3.11 or newer required.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -e '.[dev]'
python -m pytest -q
python -m ruff check app tests
```

## Configure and run

Configure the shared key in the service and provider environments using your secret store. For a local PowerShell session, this generates a fresh key without printing it and starts the API on loopback.

```powershell
$env:QUANTFLOW_INGESTION_API_KEY = python -c "from secrets import token_urlsafe; print(token_urlsafe(32))"
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

[.env.example](.env.example) lists the supported environment variables. If your deployment uses an environment file, copy the template to a private `.env`, fill in the values, and have your launcher export them before startup.

| Variable | Behavior |
| --- | --- |
| `QUANTFLOW_INGESTION_API_KEY` | Shared secret of 32–256 URL-safe characters (`A–Z`, `a–z`, `0–9`, underscore, hyphen). Empty or unset disables ingestion. A nonempty invalid value fails startup. |
| `QUANTFLOW_INGESTION_MAX_BODY_BYTES` | Maximum request body size in bytes for ingestion. Defaults to 65,536 when empty or unset. Valid range is 1–1,048,576. |

Open [interactive API documentation](http://127.0.0.1:8000/docs) and use **Authorize** for the ingestion route. For a remote provider, use HTTPS through a trusted proxy, disable request header and body capture, and apply deployment-level rate limits. Restrict access to the legacy evaluation route and interactive docs at the network boundary.

## API

- `GET /health` returns service health and advisory mode.
- `POST /v1/evaluate` retains the existing unauthenticated evaluation contract.
- `POST /v1/signals` authenticates the provider, validates the submitted signal, and returns a receipt with the existing policy evaluation.

All results are advisory. The policy returns `WAIT` or `REJECT` until independent market confirmation is available. Synthetic underlying price data yields `REJECT`, and proxy prices remain unverified.

### Submit a provider signal

Send exactly one `X-API-Key` header and a UTF-8 JSON object with `Content-Type: application/json`. The limit applies to bytes received, including when the sender omits `Content-Length`. Content encoding and duplicate JSON fields are rejected.

The provider supplies `signal_id`, `symbol`, `side`, `timeframe`, `timestamp`, `entry`, `stop_loss` and `take_profit`. Use `BUY` or `SELL`, finite positive JSON numbers for prices, and an RFC 3339 timestamp with seconds and an explicit UTC offset or `Z`. An optional fractional second may contain up to six digits. `data_source` defaults to `unknown`, and `evidence` defaults to an empty list. Extra fields are rejected, including within evidence items.

The example uses illustrative prices and a simulation source, which the policy evaluates as `REJECT`.

```json
{
  "signal_id": "demo-001",
  "symbol": "XAUUSD",
  "side": "BUY",
  "timeframe": "5m",
  "timestamp": "2026-12-14T00:00:00Z",
  "entry": 4200,
  "stop_loss": 4195,
  "take_profit": 4210,
  "data_source": "simulation",
  "evidence": [{"name": "delta", "value": "positive", "quality": "estimated"}]
}
```

Save the example as `signal.json` and submit it from a PowerShell session that has the provider key.

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/v1/signals `
  -Headers @{'X-API-Key' = $env:QUANTFLOW_INGESTION_API_KEY} `
  -ContentType 'application/json' -InFile signal.json
```

HTTP 200 returns a server-generated UUIDv4 `ingestion_id`, a UTC `received_at` timestamp assigned after validation, and an `evaluation` object. The evaluation includes the provider's `signal_id`, the policy decision, reasons, a UTC `evaluated_at` timestamp, data quality, risk/reward, and `model_used`. Both `WAIT` and `REJECT` are successful submissions at the HTTP layer. A repeated submission receives a new receipt ID.

Ingestion errors use the shape `{"error":{"code":"invalid_credentials","message":"A valid X-API-Key header is required."}}`.

| HTTP status | Error code | Condition |
| --- | --- | --- |
| 401 | `invalid_credentials` | Missing, invalid or duplicate key header. Includes `WWW-Authenticate: APIKey`. |
| 413 | `payload_too_large` | Declared or streamed body exceeds the configured byte limit. |
| 415 | `unsupported_media_type` | Missing or unsupported content type, or content encoding is present. |
| 422 | `invalid_payload` | Malformed JSON, duplicate fields, or signal validation failure. |
| 503 | `ingestion_unavailable` | The service has no configured ingestion key. |

Ingestion logs contain a generated receipt ID and decision for accepted requests or an error code for rejected requests. Receipts are returned inline. Durable storage, deduplication, and replay protection are pending.

## Next engineering milestones

1. Implement the QuantFlow exporter, replay protection, and a durable receipt journal.
2. Independent XAUUSD market-data feed with timestamps and provenance.
3. Deterministic risk policy and structured AI analysis restricted by policy gates.
4. Paper-trading evaluation, audit logging, Telegram alerts and deployment hardening.

Never commit API credentials or expose this development server to the internet without authentication and rate limits.
