"""HTTP interface for advisory evaluation and authenticated provider ingestion."""
from fastapi import FastAPI

from app.config import Settings
from app.ingestion import router as ingestion_router
from app.models import Evaluation, Signal
from app.policy import evaluate_signal


def health() -> dict[str, str]:
    return {"status": "ok", "mode": "advisory-only"}


def evaluate(signal: Signal) -> Evaluation:
    return evaluate_signal(signal)


def create_app() -> FastAPI:
    application = FastAPI(title="QuantFlow AI Analyst", version="0.1.0")
    application.state.settings = Settings.from_env()
    application.get("/health")(health)
    application.post("/v1/evaluate", response_model=Evaluation)(evaluate)
    application.include_router(ingestion_router)
    return application


app = create_app()
