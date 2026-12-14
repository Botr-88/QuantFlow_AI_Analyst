"""Deterministic pre-trade validation. Does not approve trades in V0.1."""
from datetime import UTC, datetime
from math import isfinite

from app.models import DataSource, Decision, Evaluation, EvidenceQuality, Signal

MAX_SIGNAL_AGE_SECONDS = 120
MAX_FUTURE_SKEW_SECONDS = 10


def evaluate_signal(signal: Signal, now: datetime | None = None) -> Evaluation:
    now = now or datetime.now(UTC)
    age = (now - signal.timestamp).total_seconds()
    reasons: list[str] = []
    rejected = False

    if signal.symbol != "XAUUSD":
        reasons.append("Only XAUUSD is supported in V0.1.")
        rejected = True

    if age > MAX_SIGNAL_AGE_SECONDS:
        reasons.append(f"Signal is stale ({age:.0f}s old; maximum {MAX_SIGNAL_AGE_SECONDS}s).")
        rejected = True
    elif age < -MAX_FUTURE_SKEW_SECONDS:
        reasons.append("Signal timestamp is in the future beyond clock-skew tolerance.")
        rejected = True

    if signal.side.value == "BUY":
        valid_levels = signal.stop_loss < signal.entry < signal.take_profit
        risk = signal.entry - signal.stop_loss
        reward = signal.take_profit - signal.entry
    else:
        valid_levels = signal.take_profit < signal.entry < signal.stop_loss
        risk = signal.stop_loss - signal.entry
        reward = signal.entry - signal.take_profit

    if not valid_levels:
        reasons.append("Entry, stop loss and take profit are not ordered correctly for this side.")
        rejected = True

    rr = round(reward / risk, 3) if valid_levels and risk > 0 else None
    if rr is not None and rr < 1.5:
        reasons.append("Reward-to-risk ratio is below the V0.1 policy threshold (1.5).")
        rejected = True

    if signal.data_source in {DataSource.SIMULATION, DataSource.UNKNOWN}:
        reasons.append("Underlying price data is synthetic or of unknown provenance.")
        rejected = True

    if signal.data_source == DataSource.BINANCE_PAXG:
        reasons.append("PAXG proxy-market candles are not independently verified XAUUSD prices.")

    if signal.data_source in {DataSource.FOREXCOM, DataSource.BROKER}:
        reasons.append("Broker feed is source-declared but not independently authenticated or verified.")

    suspect = [item.name for item in signal.evidence if item.quality != EvidenceQuality.VERIFIED]
    if suspect:
        reasons.append("Unverified or approximate evidence: " + ", ".join(suspect[:10]) + (" ..." if len(suspect) > 10 else "") + ".")

    if rejected:
        decision = Decision.REJECT
    else:
        decision = Decision.WAIT
        reasons.append("No independent market confirmation is implemented. V0.1 cannot approve signals.")

    return Evaluation(
        signal_id=signal.signal_id,
        decision=decision,
        reasons=reasons,
        evaluated_at=now,
        data_quality="UNVERIFIED",
        risk_reward=rr if rr is not None and isfinite(rr) else None,
        model_used=False,
    )
