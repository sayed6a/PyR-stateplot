"""Message format, limits and parameter checks of the JSON Lines protocol (version 1.0).

Request::   {"protocol_version": "1.0", "request_id": "...", "operation": "...", "params": {}}
Response::  {"protocol_version": "1.0", "type": "response", "request_id": "...",
             "ok": true, "result": {}}
            or "ok": false with "error": {"code", "message", "user_action"}
Events::    "ready" (once, first), and "progress" with the request's ID

Standard output carries protocol messages only. Anything not listed in
:data:`OPERATIONS` is refused, and so is any parameter not declared here.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

from pyr_stateplot.shared.errors import PyrStateplotError
from pyr_stateplot.shared.ids import is_valid_id

PROTOCOL_VERSION = "1.0"
MAX_REQUEST_BYTES = 64 * 1024
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_ROWS = 512  # rows in one window; larger data stay in the project's files


class ProtocolError(PyrStateplotError):
    """A message the backend refuses. ``request_id`` is set when it could be read."""

    code = "invalid_request"

    def __init__(self, message: str, *, code: str | None = None, request_id: str | None = None):
        super().__init__(message, code=code)
        self.request_id = request_id


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


def _identifier(value: str) -> str:
    if not is_valid_id(value):
        raise ValueError("not a record identifier")
    return value


RecordId = Annotated[str, Field(max_length=36), AfterValidator(_identifier)]
RequestId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
GraphTypeName = Literal["strip", "box", "mean_ci"]
Dpi = Annotated[int, Field(ge=72, le=600)]  # of a preview; higher on sharper screens


class NoParams(_Strict):
    pass


class OpenProject(_Strict):
    path: Annotated[str, Field(min_length=1, max_length=4096)]


class Rows(_Strict):
    dataset_version_id: RecordId
    start: Annotated[int, Field(ge=0, le=2**40)]
    count: Annotated[int, Field(ge=1, le=MAX_ROWS)]


class RunAnalysis(_Strict):
    experiment_id: RecordId
    dataset_version_id: RecordId
    variance_model: Literal["welch", "equal"] = "welch"


class GetAnalysis(_Strict):
    analysis_id: RecordId
    revision: Annotated[int, Field(ge=1)]


class AnalysisGraph(_Strict):
    analysis_id: RecordId
    revision: Annotated[int, Field(ge=1)]
    graph_type: GraphTypeName
    dpi: Dpi = 144


class DatasetGraph(_Strict):
    dataset_version_id: RecordId
    x_column_id: RecordId
    y_column_id: RecordId
    graph_type: GraphTypeName
    dpi: Dpi = 144


class Cancel(_Strict):
    target_request_id: RequestId


OPERATIONS: dict[str, type[_Strict]] = {
    "backend.info": NoParams,
    "project.open": OpenProject,
    "project.close": NoParams,
    "dataset.list": NoParams,
    "dataset.rows": Rows,
    "experiment.list": NoParams,
    "analysis.run": RunAnalysis,
    "analysis.list": NoParams,
    "analysis.get": GetAnalysis,
    "graph.from_analysis": AnalysisGraph,
    "graph.from_dataset": DatasetGraph,
    "cancel": Cancel,
}


class _Envelope(_Strict):
    protocol_version: str
    request_id: RequestId
    operation: Annotated[str, Field(max_length=64)]
    params: dict[str, Any] = Field(default_factory=dict)


class Request(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    operation: str
    params: Any


def _problems(exc: ValidationError) -> str:
    """Where and what, without echoing the values that were sent."""
    return "; ".join(
        f"{'.'.join(str(p) for p in e['loc']) or 'message'}: {e['msg']}" for e in exc.errors()[:3]
    )


def _refuse_constant(name: str) -> None:
    raise ValueError(f"{name} is not JSON")


def parse_request(line: bytes) -> Request:
    if len(line) > MAX_REQUEST_BYTES:
        raise ProtocolError("The message is too large", code="message_too_large")
    try:
        data = json.loads(line.decode("utf-8"), parse_constant=_refuse_constant)
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise ProtocolError("The message is not valid JSON", code="malformed_message") from exc
    if not isinstance(data, dict):
        raise ProtocolError("The message is not a JSON object", code="malformed_message")
    request_id = data.get("request_id")
    known = request_id if isinstance(request_id, str) and len(request_id) <= 64 else None
    try:
        envelope = _Envelope.model_validate(data)
    except ValidationError as exc:
        raise ProtocolError(f"Invalid request: {_problems(exc)}", request_id=known) from exc
    if envelope.protocol_version != PROTOCOL_VERSION:
        raise ProtocolError(
            "This protocol version is not supported",
            code="unsupported_protocol",
            request_id=known,
        )
    model = OPERATIONS.get(envelope.operation)
    if model is None:
        raise ProtocolError("Unknown operation", code="unknown_operation", request_id=known)
    try:
        params = model.model_validate(envelope.params)
    except ValidationError as exc:
        raise ProtocolError(
            f"Invalid parameters: {_problems(exc)}", code="invalid_params", request_id=known
        ) from exc
    return Request(request_id=envelope.request_id, operation=envelope.operation, params=params)


def encode(message: dict[str, Any]) -> bytes:
    """One line of JSON. Line breaks inside text are escaped by JSON itself."""
    return (
        json.dumps(
            {"protocol_version": PROTOCOL_VERSION, **message},
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
        + b"\n"
    )


def response(request_id: str, result: dict[str, Any]) -> dict[str, Any]:
    return {"type": "response", "request_id": request_id, "ok": True, "result": result}


def failure(
    request_id: str | None, code: str, message: str, user_action: str | None = None
) -> dict[str, Any]:
    error = {"code": code, "message": message, "user_action": user_action}
    return {"type": "response", "request_id": request_id, "ok": False, "error": error}


def progress(request_id: str, label: str, fraction: float | None) -> dict[str, Any]:
    return {"type": "progress", "request_id": request_id, "label": label, "fraction": fraction}
