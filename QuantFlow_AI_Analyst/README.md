# QuantFlow AI Analyst

Independent advisory-only validation service for QuantFlow signals, built with Python and FastAPI.

**Status:** Version 0.1 scaffold. It does not fetch live signals, call an LLM, place trades, or establish profitable trading performance. Signals must be supplied by a trusted exporter or adapter.

## Install

Python 3.11 or newer required.

```bash
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -e '.[dev]'
uvicorn app.main:app --reload
pytest
```

Browse http://127.0.0.1:8000/docs for interactive API documentation.

## API

- `GET /health`: simple health probe.
- `POST /v1/evaluate`: input validation and conservative decision.

All results are advisory, not trading instructions. This first version never returns APPROVE: without independent, trustworthy real-time market context, a signal cannot be endorsed. Synthetic and proxy feeds cannot be silently treated as a live XAUUSD feed.

Sample request (illustrative numbers, not a live quote):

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

## Next engineering milestones

1. Authenticated QuantFlow exporter, event IDs, replay protection, durable journal.
2. Independent XAUUSD market-data feed with timestamps and provenance.
3. Deterministic risk policy and structured AI analysis restricted by policy gates.
4. Paper-trading evaluation, audit logging, Telegram alerts and deployment hardening.

Never commit API credentials or expose this development server to the internet without authentication and rate limits.
