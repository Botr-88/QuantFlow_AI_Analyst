"""Typed signal contract and evaluation response."""
from datetime import datetime
from enum import Enum
from math import isfinite

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class DataSource(str, Enum):
    FOREXCOM = "forexcom"
    BROKER = "broker"
    BINANCE_PAXG = "binance_paxg"
    SIMULATION = "simulation"
    UNKNOWN = "unknown"


class EvidenceQuality(str, Enum):
    VERIFIED = "verified"
    ESTIMATED = "estimated"
    PROXY = "proxy"
    SYNTHETIC = "synthetic"
    UNKNOWN = "unknown"


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    value: str = Field(min_length=1, max_length=500)
    quality: EvidenceQuality = EvidenceQuality.UNKNOWN


class Signal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    signal_id: str = Field(min_length=1, max_length=128)
    symbol: str = Field(min_length=1, max_length=30)
    side: Side
    timeframe: str = Field(min_length=1, max_length=10)
    timestamp: datetime
    entry: float
    stop_loss: float
    take_profit: float
    data_source: DataSource = DataSource.UNKNOWN
    evidence: list[Evidence] = Field(default_factory=list, max_length=100)

    @field_validator("timestamp")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamp must include a UTC offset")
        return value

    @field_validator("entry", "stop_loss", "take_profit")
    @classmethod
    def require_positive_finite_price(cls, value: float) -> float:
        if not isfinite(value) or value <= 0:
            raise ValueError("price must be finite and positive")
        return value

    @model_validator(mode="after")
    def normalize_symbol(self):
        self.symbol = self.symbol.upper()
        return self


class Decision(str, Enum):
    WAIT = "WAIT"
    REJECT = "REJECT"
    APPROVE = "APPROVE"


class Evaluation(BaseModel):
    signal_id: str
    decision: Decision
    reasons: list[str]
    evaluated_at: datetime
    data_quality: str
    risk_reward: float | None = None
    model_used: bool = False
