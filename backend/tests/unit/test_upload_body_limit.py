"""ASGI-level multipart upload body-limit tests."""
import asyncio

import pytest
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient

from app.middleware.upload_body_limit import UploadBodyLimitMiddleware

MEBIBYTE = 1024 * 1024


def _upload_scope(content_length=None, origin=None):
    """Build an HTTP upload scope with optional declared length.

    Args:
        content_length: Optional declared request-body byte count.
        origin: Optional browser Origin header.

    Returns:
        Minimal ASGI HTTP scope for the PDF upload route.
    """
    headers = [(b"content-type", b"multipart/form-data; boundary=boundary")]
    if content_length is not None:
        headers.append((b"content-length", str(content_length).encode("ascii")))
    if origin is not None:
        headers.append((b"origin", origin.encode("ascii")))
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/api/projects/project/upload",
        "raw_path": b"/api/projects/project/upload",
        "query_string": b"",
        "headers": headers,
        "client": ("203.0.113.10", 1234),
        "server": ("testserver", 80),
    }


def test_declared_oversize_is_rejected_without_reading_or_calling_app():
    """A declared oversized multipart body never reaches parsing or auth."""
    receive_calls = 0
    app_calls = 0
    sent = []

    async def receive():
        nonlocal receive_calls
        receive_calls += 1
        raise AssertionError("declared oversized body was read")

    async def downstream(scope, receive, send):
        nonlocal app_calls
        app_calls += 1
        raise AssertionError("declared oversized body reached downstream app")

    async def send(message):
        sent.append(message)

    middleware = UploadBodyLimitMiddleware(
        downstream,
        max_file_size_bytes=8,
        multipart_overhead_bytes=4,
        configured_limit_mb=50,
        is_signed_in=lambda authorization: True,
    )
    asyncio.run(middleware(_upload_scope(content_length=13), receive, send))

    assert receive_calls == 0
    assert app_calls == 0
    assert sent[0]["status"] == 413
    assert b"50MB" in sent[1]["body"]


def test_actual_multimessage_body_stops_at_first_frame_crossing_cap():
    """A lying/chunked body cannot feed parser frames after crossing the cap."""
    messages = [
        {"type": "http.request", "body": b"aaaa", "more_body": True},
        {"type": "http.request", "body": b"bbbb", "more_body": True},
        {"type": "http.request", "body": b"ccccc", "more_body": True},
        {"type": "http.request", "body": b"must-not-be-read", "more_body": False},
    ]
    receive_calls = 0
    downstream_bytes = 0
    handler_reached = False
    sent = []

    async def receive():
        nonlocal receive_calls
        message = messages[receive_calls]
        receive_calls += 1
        return message

    async def downstream(scope, receive, send):
        nonlocal downstream_bytes, handler_reached
        while True:
            message = await receive()
            downstream_bytes += len(message.get("body", b""))
            if not message.get("more_body", False):
                break
        handler_reached = True

    async def send(message):
        sent.append(message)

    middleware = UploadBodyLimitMiddleware(
        downstream,
        max_file_size_bytes=8,
        multipart_overhead_bytes=4,
        configured_limit_mb=50,
        is_signed_in=lambda authorization: True,
    )
    asyncio.run(middleware(_upload_scope(), receive, send))

    assert receive_calls == 3
    assert downstream_bytes == 8
    assert handler_reached is False
    assert sent[0]["status"] == 413


def _run_json_request(
    body_frames,
    declared_length=None,
    path="/api/query",
    is_signed_in=lambda authorization: True,
):
    """Send a JSON body through the guard into a real FastAPI JSON route.

    Args:
        body_frames: Body chunks in arrival order.
        declared_length: Optional Content-Length header value.
        path: Request path.
        is_signed_in: Stands in for the check of the Authorization header.

    Returns:
        Response status, response body, and how many frames were read.
    """
    app = FastAPI()

    @app.post("/api/query")
    @app.post("/api/projects/project/upload-text")
    async def accept(payload: dict):
        return {"length": len(payload["query"])}

    headers = [(b"content-type", b"application/json")]
    if declared_length is not None:
        headers.append((b"content-length", str(declared_length).encode("ascii")))
    scope = _upload_scope()
    scope.update(path=path, raw_path=path.encode("ascii"), headers=headers)
    frames_read = 0
    sent = []

    async def receive():
        nonlocal frames_read
        frame = body_frames[frames_read]
        frames_read += 1
        return {
            "type": "http.request",
            "body": frame,
            "more_body": frames_read < len(body_frames),
        }

    async def send(message):
        sent.append(message)

    middleware = UploadBodyLimitMiddleware(
        app,
        max_file_size_bytes=20 * MEBIBYTE,
        configured_limit_mb=20,
        is_signed_in=is_signed_in,
    )
    asyncio.run(middleware(scope, receive, send))
    assert [message["type"] for message in sent] == [
        "http.response.start", "http.response.body",
    ]
    return sent[0]["status"], sent[1]["body"], frames_read


def test_an_ordinary_json_request_passes():
    """The largest documents the workspace sends as JSON still fit."""
    text = b"a" * (6 * MEBIBYTE)

    status, body, _ = _run_json_request([b'{"query":"', text, b'"}'])

    assert status == 200
    assert body == b'{"length":%d}' % len(text)


def test_an_oversized_json_request_is_refused_by_its_declared_length():
    """The body is parsed before sign-in is checked, so size comes first."""
    status, body, frames_read = _run_json_request(
        [b"unread"], declared_length=9 * MEBIBYTE,
    )

    assert status == 413
    assert b"8MB" in body
    assert frames_read == 0


def test_an_oversized_json_request_without_a_length_stops_being_read():
    """A chunked body is dropped at the cap instead of being buffered whole."""
    frames = [b"a" * MEBIBYTE] * 50

    status, body, frames_read = _run_json_request(frames)

    assert status == 413
    assert b"8MB" in body
    assert frames_read == 9


def test_pasted_text_keeps_the_larger_upload_allowance():
    """Pasted text is a source, so the configured file size applies to it."""
    text = b"a" * (15 * MEBIBYTE)

    status, _, _ = _run_json_request(
        [b'{"query":"', text, b'"}'], path="/api/projects/project/upload-text",
    )

    assert status == 200


@pytest.mark.parametrize("declared_length", [15 * MEBIBYTE, None])
def test_the_larger_allowance_is_only_for_signed_in_callers(declared_length):
    """The route reads the whole body before it would ask who is calling."""
    status, body, frames_read = _run_json_request(
        [b"unread"],
        declared_length=declared_length,
        path="/api/projects/project/upload-text",
        is_signed_in=lambda authorization: False,
    )

    assert status == 401
    assert body == b'{"detail": "Could not validate credentials"}'
    assert frames_read == 0


def test_a_small_source_leaves_the_sign_in_check_to_the_route():
    """Resolving the account twice is only worth it when much is at stake."""
    def unexpected(authorization):
        raise AssertionError("a small body was checked before the route")

    body = b'{"query":"short"}'
    status, _, _ = _run_json_request(
        [body],
        declared_length=len(body),
        path="/api/projects/project/upload-text",
        is_signed_in=unexpected,
    )

    assert status == 200


def test_a_streaming_response_is_not_disturbed():
    """The guard only watches the request, never a response already under way."""
    app = FastAPI()

    @app.post("/api/query/stream")
    def stream(payload: dict):
        return StreamingResponse(iter(["one ", "two"]), media_type="text/plain")

    app.add_middleware(
        UploadBodyLimitMiddleware,
        max_file_size_bytes=1,
        configured_limit_mb=1,
        is_signed_in=lambda authorization: True,
    )
    response = TestClient(app).post("/api/query/stream", json={"query": "x"})

    assert response.status_code == 200
    assert response.text == "one two"


def test_the_app_checks_who_sends_a_large_source():
    """The deployed app wires the guard to its real accounts."""
    from app.main import app

    sent = []

    async def receive():
        raise AssertionError("a large body without credentials was read")

    async def send(message):
        sent.append(message)

    scope = _upload_scope(content_length=20 * MEBIBYTE)
    asyncio.run(app(scope, receive, send))

    assert sent[0]["status"] == 401
    assert dict(sent[0]["headers"])[b"www-authenticate"] == b"Bearer"


def test_app_cors_wraps_preparser_upload_rejection():
    """Browser clients receive CORS headers even when the body guard rejects."""
    from app.main import app

    sent = []

    async def receive():
        raise AssertionError("declared oversized body was read")

    async def send(message):
        sent.append(message)

    scope = _upload_scope(
        content_length=60 * 1024 * 1024,
        origin="http://localhost:3000",
    )
    asyncio.run(app(scope, receive, send))

    response_start = sent[0]
    headers = dict(response_start["headers"])
    assert response_start["status"] == 413
    assert headers[b"access-control-allow-origin"] == b"http://localhost:3000"
