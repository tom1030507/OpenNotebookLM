"""Tell clients how long an idle connection may be reused."""
from typing import Callable, Dict

# uvicorn closes a connection that was idle for five seconds, without having said
# so. Next.js proxies /api over connections it keeps, and when it picked one in
# the instant it was being closed, the browser got a 500 for a request that never
# arrived. Node's client obeys this header, so it now lets go first.
KEEP_ALIVE_HINT_SECONDS = 3


class KeepAliveHintMiddleware:
    """Announce a shorter idle time than the server really allows."""

    def __init__(self, app: Callable):
        """Wrap an application.

        Args:
            app: Downstream ASGI application.
        """
        self.app = app

    async def __call__(self, scope: Dict, receive: Callable, send: Callable) -> None:
        """Add the header to every HTTP response that keeps its connection.

        Args:
            scope: ASGI connection scope.
            receive: ASGI request-message receiver.
            send: ASGI response-message sender.

        Returns:
            None once the downstream app has completed.
        """
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_hint(message: Dict) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                if not any(
                    name.lower() in (b"connection", b"keep-alive")
                    for name, _ in headers
                ):
                    headers.append(
                        (b"keep-alive", b"timeout=%d" % KEEP_ALIVE_HINT_SECONDS)
                    )
                    message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_hint)
