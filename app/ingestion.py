"""Authenticated HTTP ingestion for signals submitted by the provider."""

import json
import logging
import re
from datetime import UTC, datetime
from secrets import compare_digest
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field, StrictFloat, field_validator

from app.config import Settings
from app.models import Evaluation, Signal
from app.policy import evaluate_signal

logger = logging.getLogger("uvicorn.error.quantflow.ingestion")
api_key_header = APIKeyHeader(name="X-API-Key", scheme_name="QuantFlowApiKey", auto_error=False)


class IngestionSignal(Signal):
    entry: StrictFloat = Field(gt=0, allow_inf_nan=False)
    stop_loss: StrictFloat = Field(gt=0, allow_inf_nan=False)
    take_profit: StrictFloat = Field(gt=0, allow_inf_nan=False)
    timestamp: datetime = Field(description="RFC 3339 timestamp with an explicit UTC offset")

    @field_validator("timestamp", mode="before")
    @classmethod
    def require_timestamp_string(cls, value: object) -> object:
        if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
            r"(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})",
            value,
        ):
            raise ValueError("timestamp must be an RFC 3339 string with a UTC offset")
        return value

    @field_validator("signal_id", "symbol", "timeframe")
    @classmethod
    def require_trimmed_text(cls, value: str) -> str:
        if value != value.strip():
            raise ValueError("value must be nonblank without surrounding whitespace")
        return value


class IngestionReceipt(BaseModel):
    ingestion_id: UUID
    received_at: datetime
    evaluation: Evaluation


class IngestionErrorDetail(BaseModel):
    code: str
    message: str


class IngestionErrorResponse(BaseModel):
    error: IngestionErrorDetail


ERRORS = {
    401: ("invalid_credentials", "A valid X-API-Key header is required."),
    413: ("payload_too_large", "Request body exceeds the configured byte limit."),
    415: ("unsupported_media_type", "Content-Type must be application/json with no content encoding."),
    422: ("invalid_payload", "Request body must be a valid signal JSON object."),
    503: ("ingestion_unavailable", "Signal ingestion is unavailable."),
}


class IngestionRequest(Request):
    async def json(self) -> object:
        try:
            return json.loads((await self.body()).decode("utf-8"), object_pairs_hook=unique_fields)
        except (ValueError, RecursionError):
            raise HTTPException(status_code=422) from None


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON field")
    return fields


class IngestionRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def ingest_request(request: Request) -> Response:
            settings: Settings = request.app.state.settings
            key = settings.ingestion_api_key
            try:
                if key is None:
                    raise HTTPException(status_code=503)
                supplied = request.headers.getlist(api_key_header.model.name)
                if len(supplied) != 1 or not compare_digest(
                    supplied[0].encode("latin-1"), key.encode("ascii")
                ):
                    raise HTTPException(status_code=401)

                content_types = request.headers.getlist("content-type")
                if (
                    len(content_types) != 1
                    or content_types[0].split(";", 1)[0].strip().lower() != "application/json"
                    or "content-encoding" in request.headers
                ):
                    raise HTTPException(status_code=415)

                limit = settings.ingestion_max_body_bytes
                declared_length = request.headers.get("content-length", "").lstrip("0")
                if declared_length.isascii() and declared_length.isdecimal():
                    limit_digits = str(limit)
                    if len(declared_length) > len(limit_digits) or (
                        len(declared_length) == len(limit_digits) and declared_length > limit_digits
                    ):
                        raise HTTPException(status_code=413)

                received_bytes = 0

                async def receive():
                    nonlocal received_bytes
                    message = await request.receive()
                    if message["type"] == "http.request":
                        received_bytes += len(message.get("body", b""))
                        if received_bytes > limit:
                            raise HTTPException(status_code=413)
                    return message

                return await handle(IngestionRequest(request.scope, receive))
            except RequestValidationError:
                return error_response(422)
            except HTTPException as exc:
                if exc.status_code == 400:
                    return error_response(422)
                if exc.status_code in ERRORS:
                    return error_response(exc.status_code)
                raise

        return ingest_request


def error_response(status: int) -> JSONResponse:
    code, message = ERRORS[status]
    logger.info("signal_ingestion_rejected code=%s", code)
    headers = {"WWW-Authenticate": "APIKey"} if status == 401 else None
    return JSONResponse(
        status_code=status, content={"error": {"code": code, "message": message}}, headers=headers
    )


router = APIRouter(route_class=IngestionRoute)


@router.post(
    "/v1/signals",
    response_model=IngestionReceipt,
    # The route checks credentials before reading the body. This dependency documents the scheme.
    dependencies=[Depends(api_key_header)],
    responses={
        status: {"model": IngestionErrorResponse, "description": message}
        for status, (_, message) in ERRORS.items()
    },
)
def ingest_signal(signal: IngestionSignal) -> IngestionReceipt:
    received_at = datetime.now(UTC)
    receipt = IngestionReceipt(
        ingestion_id=uuid4(),
        received_at=received_at,
        evaluation=evaluate_signal(signal),
    )
    logger.info(
        "signal_ingested ingestion_id=%s decision=%s",
        receipt.ingestion_id,
        receipt.evaluation.decision.value,
    )
    return receipt
