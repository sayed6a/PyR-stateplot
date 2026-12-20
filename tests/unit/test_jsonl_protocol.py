"""The JSON Lines protocol: what is accepted, what is refused, and how it is written."""

from __future__ import annotations

import json

import pytest

from pyr_stateplot.interfaces.jsonl import protocol
from pyr_stateplot.interfaces.jsonl.backend import LANES, USES_PROJECT, Backend
from pyr_stateplot.shared.ids import new_id


def line(**changes) -> bytes:
    message = {
        "protocol_version": "1.0",
        "request_id": "r1",
        "operation": "dataset.list",
        "params": {},
    } | changes
    return json.dumps(message).encode() + b"\n"


def refused(data: bytes) -> protocol.ProtocolError:
    with pytest.raises(protocol.ProtocolError) as caught:
        protocol.parse_request(data)
    return caught.value


def test_a_valid_request_is_read():
    request = protocol.parse_request(
        line(
            operation="dataset.rows",
            params={"dataset_version_id": new_id(), "start": 0, "count": 512},
        )
    )
    assert (request.request_id, request.operation) == ("r1", "dataset.rows")
    assert (request.params.start, request.params.count) == (0, 512)


@pytest.mark.parametrize(
    "data",
    [
        b"not json\n",
        b"[]\n",
        b'"text"\n',
        b"\xff\xfe\n",
        b'{"protocol_version": NaN}\n',
        b"[" * 60_000 + b"\n",
    ],
)
def test_unreadable_messages_are_refused(data):
    assert refused(data).code == "malformed_message"


def test_an_oversized_message_is_refused_before_it_is_parsed():
    assert refused(b"x" * (protocol.MAX_REQUEST_BYTES + 1)).code == "message_too_large"


def test_another_protocol_version_is_refused():
    error = refused(line(protocol_version="2.0"))
    assert error.code == "unsupported_protocol" and error.request_id == "r1"


@pytest.mark.parametrize(
    "operation", ["shell", "project.delete", "", "__class__", "dataset.rows ", "DATASET.LIST"]
)
def test_only_listed_operations_are_accepted(operation):
    assert refused(line(operation=operation)).code == "unknown_operation"


@pytest.mark.parametrize("request_id", ["", "a b", "x" * 65, "../x", "a\n", 7, None])
def test_request_ids_are_restricted(request_id):
    assert refused(line(request_id=request_id)).code == "invalid_request"


def test_unknown_fields_are_refused():
    assert refused(line(shell=True)).code == "invalid_request"


ROWS = {"dataset_version_id": new_id(), "start": 0, "count": 1}


@pytest.mark.parametrize(
    "changes",
    [
        {"dataset_version_id": "../../etc/passwd"},
        {"dataset_version_id": new_id().upper()},
        {"start": -1},
        {"start": "0"},
        {"start": 0.0},
        {"start": True},
        {"count": 0},
        {"count": protocol.MAX_ROWS + 1},
        {"path": "/"},
    ],
)
def test_bad_parameters_are_refused_without_echoing_them(changes):
    error = refused(line(operation="dataset.rows", params=ROWS | changes))
    assert error.code == "invalid_params"
    assert "passwd" not in error.message


def test_missing_parameters_are_refused():
    assert refused(line(operation="dataset.rows")).code == "invalid_params"


def test_messages_are_single_lines_of_strict_json():
    text = protocol.encode(protocol.response("r1", {"text": "one\ntwo\r three"}))
    assert text.count(b"\n") == 1 and text.endswith(b"\n")
    assert json.loads(text)["result"]["text"] == "one\ntwo\r three"
    with pytest.raises(ValueError):
        protocol.encode(protocol.response("r1", {"value": float("nan")}))


def test_every_operation_has_a_handler(tmp_path):
    handlers = set(Backend(None, None, None, None, None, tmp_path)._operations)
    assert handlers == set(protocol.OPERATIONS) - {"cancel"}
    assert set(LANES) <= handlers and USES_PROJECT < set(LANES)
