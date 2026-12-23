"""Pre-parser ASGI caps for every request body."""
import json
from typing import Awaitable, Callable, Dict, Optional, Sequence, Tuple

from starlette.concurrency import run_in_threadpool


MULTIPART_ENVELOPE_ALLOWANCE_BYTES = 1024 * 1024

# FastAPI reads a JSON body whole before it resolves the sign-in dependency, so
# without a cap anybody who can reach the port decides how much memory a request
# takes. The largest one the workspace sends is a video summary being exported
# to slides: 500,000 characters, at most six bytes each once JSON-escaped, plus
# a label and two ids per scene.
MAX_OTHER_BODY_MB = 8


class _UploadBodyTooLarge(Exception):
    """Signal that the wrapped receiver crossed its byte boundary."""


class UploadBodyLimitMiddleware:
    """Reject oversized request bodies before FastAPI parses them."""

    def __init__(
        self,
        app: Callable,
        max_file_size_bytes: int,
        configured_limit_mb: int,
        is_signed_in: Callable[[Optional[str]], bool],
        multipart_overhead_bytes: int = MULTIPART_ENVELOPE_ALLOWANCE_BYTES,
    ):
        """Configure the exact file cap plus bounded multipart framing room.

        Args:
            app: Downstream ASGI application.
            max_file_size_bytes: Exact file-content limit enforced by the
                document service after form parsing.
            configured_limit_mb: User-facing configured file limit.
            is_signed_in: Tells whether an Authorization header value belongs to
                an active account. Called in a worker thread.
            multipart_overhead_bytes: Small allowance for multipart headers and
                boundaries outside the file content.
        """
        if max_file_size_bytes < 0 or multipart_overhead_bytes < 0:
            raise ValueError("upload body limits cannot be negative")
        self.app = app
        self.max_body_bytes = max_file_size_bytes + multipart_overhead_bytes
        self.configured_limit_mb = configured_limit_mb
        self.is_signed_in = is_signed_in

    async def __call__(self, scope: Dict, receive: Callable, send: Callable) -> None:
        """Apply the cap for this route to the request body.

        Args:
            scope: ASGI connection scope.
            receive: ASGI request-message receiver.
            send: ASGI response-message sender.

        Returns:
            None after either refusing the request or completing the downstream
            app.
        """
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        if self._is_source_upload(scope):
            max_body_bytes = self.max_body_bytes
            detail = "File size exceeds maximum of %sMB" % self.configured_limit_mb
        else:
            max_body_bytes = MAX_OTHER_BODY_MB * 1024 * 1024
            detail = "Request body exceeds maximum of %sMB" % MAX_OTHER_BODY_MB

        declared_length = self._content_length(scope)
        if declared_length is not None and declared_length > max_body_bytes:
            await self._send_refusal(send, 413, detail)
            return

        # The routes take in the whole body before they ask who is calling, so
        # room for a large one is only given to somebody with an account.
        anonymous_bytes = MAX_OTHER_BODY_MB * 1024 * 1024
        if max_body_bytes > anonymous_bytes:
            if declared_length is not None and declared_length <= anonymous_bytes:
                max_body_bytes = anonymous_bytes
            elif not await self._signed_in(scope):
                await self._send_refusal(
                    send,
                    401,
                    "Could not validate credentials",
                    [(b"www-authenticate", b"Bearer")],
                )
                return

        consumed = 0
        exceeded = False
        response_started = False

        async def capped_receive():
            nonlocal consumed, exceeded
            message = await receive()
            if message.get("type") == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > max_body_bytes:
                    exceeded = True
                    raise _UploadBodyTooLarge()
            return message

        async def guarded_send(message):
            nonlocal response_started
            # FastAPI turns an error while reading a JSON body into a 400 of its
            # own. Hold that back so every route answers with the same 413.
            if exceeded and not response_started:
                return
            response_started = True
            await send(message)

        try:
            await self.app(scope, capped_receive, guarded_send)
        except _UploadBodyTooLarge:
            pass
        if exceeded and not response_started:
            # Crucially, do not drain more frames: continuing would defeat the
            # ingress memory cap.
            await self._send_refusal(send, 413, detail)

    async def _signed_in(self, scope: Dict) -> bool:
        """Return whether the request's credentials belong to an account."""
        value = self._header(scope, b"authorization")
        authorization = None if value is None else value.decode("latin-1")
        return await run_in_threadpool(self.is_signed_in, authorization)

    def _is_source_upload(self, scope: Dict) -> bool:
        """Return whether this request carries a source of the configured size."""
        if scope.get("method") != "POST":
            return False
        path = scope.get("path", "").rstrip("/")
        # Pasted text arrives as JSON but is a source like any uploaded file.
        if path.endswith("/upload-text"):
            return True
        if not path.endswith("/upload"):
            return False
        content_type = self._header(scope, b"content-type") or b""
        return content_type.lower().startswith(b"multipart/form-data")

    def _content_length(self, scope: Dict):
        """Return a valid non-negative declared length, if supplied."""
        value = self._header(scope, b"content-length")
        if value is None:
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed >= 0 else None

    @staticmethod
    def _header(scope: Dict, name: bytes):
        """Return the first case-insensitive ASGI header value."""
        for key, value in scope.get("headers", []):
            if key.lower() == name:
                return value
        return None

    @staticmethod
    async def _send_refusal(
        send: Callable[[Dict], Awaitable[None]],
        status: int,
        detail: str,
        headers: Sequence[Tuple[bytes, bytes]] = (),
    ) -> None:
        """Emit the same JSON error a route would, without reading the body."""
        body = json.dumps({"detail": detail}).encode("utf-8")
        await send({
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode("ascii")),
                *headers,
            ],
        })
        await send({"type": "http.response.body", "body": body})
