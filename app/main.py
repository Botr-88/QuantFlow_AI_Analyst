"""HTTP interface. Development-only: no authentication or persistence in V0.1."""
from fastapi import FastAPI

from app.models import Evaluation, Signal
from app.policy import evaluate_signal

app = FastAPI(title="QuantFlow AI Analyst", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "advisory-only"}


@app.post("/v1/evaluate", response_model=Evaluation)
def evaluate(signal: Signal) -> Evaluation:
    return evaluate_signal(signal)
